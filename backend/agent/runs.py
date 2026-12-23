"""Win-back runs: start, list, show, answer, continue and cancel.

The graph and its checkpointer do the work. This file only decides when the graph may
run, runs it in a background thread for the API, and turns the saved state into plain
dictionaries. The terminal version, run_agent.py, uses the same rules.

Two things keep it to one run at a time, in the API and the terminal together:
- agent_runs.active is unique, so the database refuses a second active run.
- Whoever works on a run holds the work lock, see _try_lock. The terminal also holds a
  second lock, only so that the API can say who is working.
"""
import hashlib
import json
import logging
import sqlite3
import threading
import uuid
from contextlib import contextmanager

from langgraph.types import Command
from sqlalchemy.exc import IntegrityError

from agent.graph import CHECKPOINT_FILE, EMPTY_STATE, build_graph, run_config, sqlite_checkpointer
from agent.drafting import make_email
from agent.explain import explain
from agent.groups import GROUPS, Audience
from agent.nodes import TOP_N, as_customer, load_ranked, rewrites_left, template_of
from agent.offers import check_offer, is_expired, offer_for, offer_text
from agent.sending import QUIET_DAYS, _now, close_log, recently_emailed, saved_results
from agent.templates import copy_for_run
from database import SessionLocal
from models import AgentRun

logger = logging.getLogger(__name__)

ANSWER_WAIT = 2.0  # seconds. Most answers are done by then, the last one may still be sending
LOCK_WAIT = 1.0  # seconds. Enough for another quick request to finish
BUSY = "The run is working, or it is open in the terminal"

_threads: set[threading.Thread] = set()


class RunNotFound(Exception):
    pass


class RunConflict(Exception):
    """Not possible in the state the run is in now."""


class BadAnswer(Exception):
    """The answer is for the right draft, but it is not allowed."""


def admin_id(email: str) -> str:
    """A short ID for an admin, always the same for the same address. Addresses are never saved."""
    return "admin-" + hashlib.sha256(email.strip().lower().encode()).hexdigest()[:8]


# --- The work lock ---

WORK_LOCK = ".lock"
TERMINAL_LOCK = ".terminal.lock"


def _lock_file(kind: str, wait: float) -> sqlite3.Connection:
    """An empty SQLite file next to the saved runs, used only for its lock.

    The lock works between processes, and the system frees it if the process dies.
    """
    path = CHECKPOINT_FILE.with_suffix(kind)
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path, timeout=wait, isolation_level=None, check_same_thread=False)


def _try_lock(kind: str = WORK_LOCK) -> sqlite3.Connection | None:
    """Take the lock, or return None if someone else has it. close() gives it back."""
    lock = _lock_file(kind, LOCK_WAIT)
    try:
        lock.execute("BEGIN EXCLUSIVE")
    except sqlite3.OperationalError:
        lock.close()
        return None
    return lock


def _is_locked(kind: str = WORK_LOCK) -> bool:
    probe = _lock_file(kind, 0)
    try:
        probe.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return False
    except sqlite3.OperationalError:
        return True
    finally:
        probe.close()


# --- Status ---

def _find(run_id: str) -> AgentRun | None:
    with SessionLocal() as db:
        return db.get(AgentRun, run_id)


def _row(run_id: str) -> AgentRun:
    row = _find(run_id)
    if row is None:
        raise RunNotFound(f"No run with ID {run_id}")
    return row


def _snapshot(run_id: str):
    with sqlite_checkpointer(CHECKPOINT_FILE) as saver:
        return build_graph(saver).get_state(run_config(run_id))


def _look(run_id: str, have_lock: bool = False):
    """Return (status, snapshot). The status is working, waiting, stopped, finished or cancelled.

    stopped: steps are left, but nothing is running them, for example after a restart.
    """
    row = _find(run_id)
    # Before the snapshot, so the result of work that ends just now is not missed
    working = not have_lock and row is not None and row.active is not None and _is_locked()
    snapshot = _snapshot(run_id)
    if row is not None and row.cancelled_by:
        return "cancelled", snapshot
    if working:
        return "working", snapshot
    if snapshot.interrupts:
        return "waiting", snapshot
    if snapshot.next or not snapshot.values:
        return "stopped", snapshot
    return "finished", snapshot


# --- One active run ---

def _release(run_id: str, cancelled_by: str | None = None) -> None:
    """The run is over, so another one may start."""
    with SessionLocal() as db:
        db.query(AgentRun).filter_by(run_id=run_id).update({"active": None, "cancelled_by": cancelled_by})
        db.commit()


def _release_if_finished(run_id: str) -> None:
    """Call it only while holding the lock."""
    if _look(run_id, have_lock=True)[0] == "finished":
        _release(run_id)


def _active_run() -> str | None:
    with SessionLocal() as db:
        return db.query(AgentRun.run_id).filter_by(active=1).scalar()


def _another_is_active() -> RunConflict:
    other = _active_run()
    return RunConflict(f"Run {other} is still active. Finish or cancel it first." if other
                       else "Another run is still working. Try again soon.")


def make_plan(template_id: int, audience: Audience) -> dict:
    """The first state of a new run, with its own copy of the template."""
    return {**EMPTY_STATE, "template": copy_for_run(template_id), "audience": audience}


def make_chosen_plan(chosen: dict[int, int], offer: dict | None = None) -> dict:
    """The first state of a run for the customers an admin chose: {customer_id: template_id}.

    The customers are already in it, so pick has nothing to do.
    offer: everyone gets this one, in this run only. Without it the template decides for each group.
    """
    if not 1 <= len(chosen) <= TOP_N:
        raise BadAnswer(f"Choose from 1 to {TOP_N} customers")
    if recent := sorted(chosen.keys() & recently_emailed()):
        raise RunConflict(f"Emailed in the last {QUIET_DAYS} days, so not again now: customer "
                          f"{', '.join(map(str, recent))}")
    ranked = load_ranked()
    if unknown := [number for number in chosen if number not in ranked.index]:
        raise BadAnswer(f"No customer in the churn data with ID {', '.join(map(str, unknown))}")
    copies = {template_id: copy_for_run(template_id) for template_id in set(chosen.values())}
    if offer:
        try:
            offer = check_offer(offer)
        except ValueError as error:
            raise BadAnswer(str(error)) from None
        copies = {number: {**copy, "offers": dict.fromkeys(GROUPS, offer)} for number, copy in copies.items()}
    customers = [{**as_customer(row), "template": copies[chosen[int(row.Index)]]}
                 for row in ranked.loc[list(chosen)].itertuples()]
    return {**EMPTY_STATE, "audience": "chosen", "customers": customers}


def first_input(run_id: str) -> dict:
    """What a run starts with, also when it stopped before its first step was saved."""
    row = _find(run_id)
    return json.loads(row.plan) if row and row.plan else EMPTY_STATE


def _make_active(run_id: str, started_by: str, plan: dict | None = None) -> None:
    """Save the run as the active one. Call it only while holding the lock."""
    other = _active_run()
    if other:  # a crash may have come between its last step and _release
        _release_if_finished(other)
    with SessionLocal() as db:
        db.add(AgentRun(run_id=run_id, started_by=started_by, started_at=_now(), active=1,
                        plan=json.dumps(plan) if plan else None))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise _another_is_active() from None


# --- Background work for the API ---

def _work(run_id: str, run_input, lock: sqlite3.Connection) -> None:
    """In a thread: run the graph until it asks about a draft or ends."""
    try:
        with sqlite_checkpointer(CHECKPOINT_FILE) as saver:
            build_graph(saver).invoke(run_input, run_config(run_id))
        _release_if_finished(run_id)
    except Exception as error:  # the message could have details, so only the type is logged
        logger.error("Win-back run %s stopped: %s", run_id, type(error).__name__)
    finally:
        _threads.discard(threading.current_thread())
        lock.close()


def _launch(run_id: str, run_input, lock: sqlite3.Connection) -> threading.Thread:
    """Start the work. From here on the thread owns the lock and gives it back."""
    # Not a daemon: a normal shutdown waits, so an email is not cut off halfway
    thread = threading.Thread(target=_work, args=(run_id, run_input, lock), name=f"winback-{run_id}")
    _threads.add(thread)
    try:
        thread.start()
    except RuntimeError:
        _threads.discard(thread)
        raise
    return thread


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def was_started(run_id: str) -> bool:
    return _find(run_id) is not None


def start_run(started_by: str, plan: dict, run_id: str | None = None) -> dict:
    """plan comes from make_plan or make_chosen_plan. A run_id can be used only once."""
    run_id = run_id or new_id()
    lock = _try_lock()
    if lock is None:
        raise _another_is_active()
    try:
        if was_started(run_id):
            raise RunConflict("This plan was already started")
        _make_active(run_id, started_by, plan)
        _launch(run_id, plan, lock)
    except BaseException:
        lock.close()
        raise
    return get_run(run_id)


def continue_run(run_id: str) -> dict:
    """Go on with a run that stopped between steps. Drafts and sent emails are not repeated."""
    _row(run_id)
    lock = _try_lock()
    if lock is None:
        raise RunConflict(BUSY)
    try:
        status, snapshot = _look(run_id, have_lock=True)
        if status != "stopped":
            raise RunConflict(f"Only a stopped run can be continued, this one is {status}")
        # None means: go on from the last saved step
        _launch(run_id, None if snapshot.values else first_input(run_id), lock)
    except BaseException:
        lock.close()
        raise
    return get_run(run_id)


def answer_draft(run_id: str, customer_id: int, reply: dict, decided_by: str) -> dict:
    """Answer the current draft. customer_id must be the one the run is asking about."""
    _row(run_id)
    lock = _try_lock()  # a second click waits here, then finds the first one's work
    if lock is None:
        raise RunConflict(BUSY)
    try:
        status, snapshot = _look(run_id, have_lock=True)
        if status == "cancelled":
            raise RunConflict("The run was cancelled")
        if customer_id in {d["customer_id"] for d in snapshot.values.get("decisions", [])}:
            raise RunConflict(f"The draft for customer {customer_id} was already answered")
        if status != "waiting":
            raise RunConflict(f"The run is not waiting for an answer, it is {status}")
        question = snapshot.interrupts[0].value
        if question["customer_id"] != customer_id:
            raise RunConflict(f"The current draft is for customer {question['customer_id']}, not {customer_id}")
        if reply["action"] == "approve" and question["problems"]:
            raise BadAnswer("This draft has problems and cannot be approved. Edit or reject it.")
        if reply["action"] == "approve" and is_expired(question.get("valid_until")):
            raise BadAnswer("The offer has expired, so this draft cannot be approved. Reject it or cancel the run.")
        if reply["action"] in ("write_again", "change_template"):
            reply = _prepare_rewrite(reply, snapshot.values, customer_id)
        thread = _launch(run_id, Command(resume={**reply, "decided_by": decided_by}), lock)
    except BaseException:
        lock.close()
        raise
    thread.join(ANSWER_WAIT)
    return get_run(run_id)


def _one(items: list[dict], customer_id: int) -> dict:
    found = next((item for item in items if item["customer_id"] == customer_id), None)
    if found is None:
        raise RunNotFound(f"No draft for customer {customer_id} in this run")
    return found


def _prepare_rewrite(reply: dict, values: dict, customer_id: int) -> dict:
    """Refuse what is not allowed, and add the run's own copy of the new template."""
    if reply["action"] == "write_again":
        if not rewrites_left(_one(values["drafts"], customer_id)):
            raise BadAnswer("The AI has written this draft again as often as allowed. "
                            "Edit it, use the standard text or reject it.")
        return reply
    if not _one(values["customers"], customer_id).get("group"):
        raise BadAnswer("This run is from before there were templates, so its template cannot be changed")
    return {"action": "change_template", "template": copy_for_run(reply["template_id"])}


def check_text(run_id: str, customer_id: int, subject: str, message: str) -> dict:
    """What is wrong with this text for this customer. It saves nothing and changes nothing."""
    _row(run_id)
    values = _snapshot(run_id).values
    customer = _one(values.get("customers", []), customer_id)
    _one(values.get("drafts", []), customer_id)
    template = template_of(values, customer)
    offer = offer_for(template, customer.get("group"))
    # Saving an edit takes away the spaces at both ends, so they do not count here either
    email = make_email(subject, message, offer, template["valid_until"] if template else None)
    return {"issues": explain(email, customer, template)}


def cancel_run(run_id: str, cancelled_by: str) -> dict:
    """End a waiting or stopped run for good. Nothing more is sent, and the log is kept."""
    _row(run_id)
    lock = _try_lock()
    if lock is None:
        raise RunConflict(BUSY)
    try:
        status, snapshot = _look(run_id, have_lock=True)
        if status not in ("waiting", "stopped"):
            raise RunConflict(f"Only a waiting or stopped run can be cancelled, this one is {status}")
        close_log(run_id, snapshot.values)
        _release(run_id, cancelled_by)
    finally:
        lock.close()
    return get_run(run_id)


# --- The terminal ---

@contextmanager
def open_in_terminal(run_id: str, resume: bool, plan: dict | None = None):
    """For run_agent.py. The terminal has the lock until it quits, so nobody else can answer meanwhile."""
    lock = _try_lock()
    if lock is None:
        raise RunConflict(BUSY) if resume and _active_run() == run_id else _another_is_active()
    try:
        if resume:
            row = _find(run_id)
            status, snapshot = _look(run_id, have_lock=True)
            if row is None and not snapshot.values:
                raise RunNotFound(f"No saved run with ID {run_id}")
            if status == "cancelled":
                raise RunConflict(f"Run {run_id} was cancelled and cannot be continued")
            if row is None and status != "finished":  # saved before the terminal used agent_runs
                _make_active(run_id, "terminal")
        else:
            _make_active(run_id, "terminal", plan)
        # Always free here, because only the holder of the work lock takes it
        terminal = _try_lock(TERMINAL_LOCK)
        try:
            yield
        finally:
            if terminal:
                terminal.close()
            _release_if_finished(run_id)
    finally:
        lock.close()


# --- What the API shows ---

def _templates(values: dict) -> list[dict]:
    """The different templates in a run. Empty for runs from before there were templates."""
    found = [template_of(values, c) for c in values.get("customers", [])] or [values.get("template")]
    return [t for i, t in enumerate(found) if t and t not in found[:i]]


def _basics(row: AgentRun, status: str, values: dict) -> dict:
    # At the very start only the row has the plan
    templates = _templates(values or (json.loads(row.plan) if row.plan else {}))
    return {
        "run_id": row.run_id,
        "status": status,
        "started_at": row.started_at,
        "started_by": row.started_by,
        "cancelled_by": row.cancelled_by,
        # None: from before there were templates. dict.fromkeys leaves out equal names
        "template_name": ", ".join(dict.fromkeys(t["name"] for t in templates)) or None,
        # Only the active run can be working, so the terminal lock is about this run
        "open_in_terminal": status == "working" and _is_locked(TERMINAL_LOCK),
        "draft_count": len(values.get("drafts", [])),
        "decided_count": len(values.get("decisions", [])),
        "summary": values.get("summary") or None,
    }


def list_runs(limit: int) -> list[dict]:
    """The newest runs first, without their drafts."""
    with SessionLocal() as db:
        rows = db.query(AgentRun).order_by(AgentRun.started_at.desc(), AgentRun.run_id).limit(limit).all()
    runs = []
    for row in rows:
        status, snapshot = _look(row.run_id)
        runs.append(_basics(row, status, snapshot.values))
    return runs


def get_run(run_id: str) -> dict:
    """One run with its drafts, and what was decided and sent for each."""
    status, snapshot = _look(run_id)
    row = _row(run_id)
    values = snapshot.values

    def by_customer(items: list) -> dict:
        return {item["customer_id"]: item for item in items}

    customers, problems = by_customer(values.get("customers", [])), by_customer(values.get("problems", []))
    decisions = by_customer(values.get("decisions", []))
    # A cancelled run never finished its own list of results, the log has all of them
    results = by_customer(saved_results(run_id) if status == "cancelled" else values.get("results", []))
    plan = values or first_input(run_id)
    drafts = []
    for d in values.get("drafts", []):
        number = d["customer_id"]
        decision, result = decisions.get(number, {}), results.get(number, {})
        customer, template = customers[number], template_of(values, customers[number])
        valid_until = template["valid_until"] if template else None
        found = problems.get(number, {}).get("problems", [])
        drafts.append({
            **{key: value for key, value in customer.items() if key != "template"},
            "offer": offer_text(offer_for(template, customer.get("group"))),
            "template_id": template["template_id"] if template else None,
            "template_name": template["name"] if template else None,
            "valid_until": valid_until, "offer_expired": is_expired(valid_until),
            "subject": d["subject"], "message": d["message"], "body": d["body"], "source": d["source"],
            "problems": found,
            # The rules can be newer than a saved run, then only the old text is there
            "issues": found and (explain(d, customer, template)
                                 or [{"word": "", "text": problem, "places": []} for problem in found]),
            "rewrites_left": rewrites_left(d),
            "decision": decision.get("decision"),
            "reject_reason": decision.get("reason") or None,
            "decided_by": decision.get("decided_by"),
            "email_status": result.get("status"),
            "email_reason": result.get("reason") or None,
        })
    current = snapshot.interrupts[0].value["customer_id"] if status == "waiting" else None
    return {**_basics(row, status, values), "current_customer_id": current, "drafts": drafts,
            "rewriting_customer_id": (values.get("rewrite") or {}).get("customer_id") if status == "working" else None,
            "audience": plan.get("audience", "all"),
            "templates": [{key: t[key] for key in ("name", "occasion", "valid_until")} for t in _templates(plan)]}
