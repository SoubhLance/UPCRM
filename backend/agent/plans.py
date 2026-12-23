"""Plans from the copilot: prepare one, and start it once. Everything on the card is built here, by code.

The chat can only prepare a plan. Starting is a separate step for an admin, see routers/winback.py.
The plan itself comes from runs.make_chosen_plan, the same as on the At risk page.
"""
import json
from datetime import timedelta

from agent import runs
from agent.offers import offer_for, offer_text
from agent.sending import QUIET_DAYS, _now, _session, recently_emailed
from config import dry_run
from models import CopilotPlan

VALID_MINUTES = 30
KEEP_HOURS = 24


def _build(request: dict) -> dict:
    """What would happen now. Raises the same errors as starting a run."""
    recent = recently_emailed()
    left_out = [number for number in request["customer_ids"] if number in recent]
    chosen = [number for number in request["customer_ids"] if number not in recent]
    if left_out and not chosen:
        raise runs.RunConflict(f"All of these customers were emailed in the last {QUIET_DAYS} days, so nobody is left")
    state = runs.make_chosen_plan(dict.fromkeys(chosen, request["template_id"]), request["offer"])
    return {"state": state, "left_out": left_out, "dry_run": dry_run()}


def _save(request: dict, content: dict, admin: str) -> dict:
    """Save it with a new ID, and return its card."""
    row = CopilotPlan(plan_id=runs.new_id(), created_by=admin, created_at=_now(),
                      request=json.dumps(request), content=json.dumps(content))
    with _session() as db:
        db.query(CopilotPlan).filter(CopilotPlan.created_at < _now() - timedelta(hours=KEEP_HOURS)).delete()
        card = _card(row, request, content)
        db.add(row)
        db.commit()
    return card


def _card(row: CopilotPlan, request: dict, content: dict) -> dict:
    customers = content["state"]["customers"]
    template = customers[0]["template"]  # the same one for everyone
    return {
        "plan_id": row.plan_id,
        "expires_at": row.created_at + timedelta(minutes=VALID_MINUTES),
        "template_name": template["name"], "occasion": template["occasion"], "valid_until": template["valid_until"],
        # Only for an offer that was typed in the chat
        "chat_offer": offer_text(request["offer"]) if request["offer"] else None,
        "percent_parts": request["percent_parts"],
        "customers": [{key: c[key] for key in ("customer_id", "group", "days_quiet", "orders")}
                      | {"offer": offer_text(offer_for(template, c["group"]))} for c in customers],
        "left_out": content["left_out"],
        "dry_run": content["dry_run"],
    }


def prepare_plan(customer_ids: list[int], template_id: int, offer: dict | None, percent_parts: list[int],
                 admin: str) -> dict:
    """Save a plan and return its card. Nothing starts. percent_parts: 25 and 25 for an offer of 50%."""
    request = {"customer_ids": list(dict.fromkeys(customer_ids)), "template_id": template_id, "offer": offer,
               "percent_parts": percent_parts}
    return _save(request, _build(request), admin)


def _changes(old: dict, new: dict) -> list[str]:
    """What is different now, in words."""
    changes = [f"Customer {number} was emailed in the last {QUIET_DAYS} days and is left out."
               for number in new["left_out"] if number not in old["left_out"]]
    before, now = ({c["customer_id"]: c for c in content["state"]["customers"]} for content in (old, new))
    if any(before[number]["template"] != now[number]["template"] for number in before.keys() & now.keys()):
        changes.append("The template was changed.")
    if old["dry_run"] != new["dry_run"]:
        changes.append("Test mode is on now, so nothing is really sent." if new["dry_run"]
                       else "Test mode is off now, so approved emails are really sent.")
    return changes or ["The customer data was changed."]


def start_plan(plan_id: str, admin: str) -> dict:
    """Start the run, or return a new plan if something is different now. A plan can start once."""
    with _session() as db:
        row = db.get(CopilotPlan, plan_id)
    if row is None or row.created_by != admin:
        raise runs.RunNotFound(f"No plan with ID {plan_id}")
    if runs.was_started(plan_id):
        raise runs.RunConflict("This plan was already started")
    if _now() > row.created_at + timedelta(minutes=VALID_MINUTES):
        raise runs.RunConflict(f"This plan is older than {VALID_MINUTES} minutes. Ask the copilot for a new one.")
    request, old = json.loads(row.request), json.loads(row.content)
    new = json.loads(json.dumps(_build(request)))  # as JSON, so it can be compared with the saved one
    if new != old:
        return {"run_id": None, "changes": _changes(old, new), "new_plan": _save(request, new, admin)}
    # The run gets the ID of the plan, so the database itself refuses a second start
    runs.start_run(admin, new["state"], run_id=plan_id)
    return {"run_id": plan_id, "changes": [], "new_plan": None}
