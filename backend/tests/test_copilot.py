"""The copilot with a fake LLM: the chat, the saved plans and everything it must refuse."""
import json
from datetime import timedelta
from types import SimpleNamespace

import pytest

import database
from agent import copilot, plans, runs, sending
from agent.copilot import CANNOT, HELP, TOOLS, _is_safe, _was_typed, typed_percents
from models import AgentEmail, AgentRun, Campaign, CopilotChat, CopilotPlan, OfferTemplate
from services.ai_agent import CopilotUnavailable
from test_agent import llm, mail, shop  # noqa: F401
from test_offers import CHRISTMAS, WIN_BACK, before_christmas, big_shop, fields, on_day, percent  # noqa: F401
from test_winback_api import answer, start, wait

SALE = "Mail them a Christmas sale, 25 plus 25 percent"
OK = "OK"


def use(name, **arguments):
    """The LLM asks for one tool."""
    return [(name, arguments)]


def plan_for_them(**more):
    return use("prepare_plan", **{"who": "last_shown", "template_id": CHRISTMAS, "percent_parts": [25, 25], **more})


@pytest.fixture
def brain(monkeypatch):
    """The LLM of the copilot. brain.replies: text, or a list of (tool, arguments), or an error. One for each call."""
    fake = SimpleNamespace(replies=[], calls=[])

    async def reply(messages, tools_schema=None, system_prompt=None):
        fake.calls.append(SimpleNamespace(messages=[dict(m) for m in messages], tools=tools_schema, system=system_prompt))
        nxt = fake.replies.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        if isinstance(nxt, str):
            return {"role": "assistant", "content": nxt, "provider": "Fake"}
        return {"role": "assistant", "content": None, "provider": "Fake", "tool_calls": [
            {"id": str(i), "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}}
            for i, (name, arguments) in enumerate(nxt)]}

    monkeypatch.setattr(copilot, "call_llm_with_fallback", reply)
    return fake


@pytest.fixture
def say(admin, brain):
    """Say something in one chat. The replies of the LLM come after it."""
    chat = SimpleNamespace(id=None)

    def send(text, *replies):
        brain.replies[:] = replies
        response = admin.post("/chat", json={"message": text, "chat_id": chat.id})
        assert response.status_code == 200, response.text
        chat.id = response.json()["chat_id"]
        return response.json()

    send.chat = chat
    return send


def begin_plan(admin, plan):
    return admin.post(f"/agent/plans/{plan['plan_id']}/start")


def make_plan(say, **more):
    say("Show the top 5", use("list_customers", count=5), OK)
    return say(SALE, plan_for_them(**more))["plan"]


def was_emailed(number):
    sending._save("before", {"customer_id": number, "buyer_type": "regular"}, "approved", "sent", "")


def all_runs(admin):
    return admin.get("/agent/runs").json()["runs"]


# --- The chat it must handle ---

def test_the_whole_chat(big_shop, llm, mail, admin, say, brain):
    first = say("How many customers are at risk?", use("count_at_risk"), "There are 9,999 customers at risk.")
    assert "**4 customers are at risk.**" in first["text"] and "9,999" not in first["text"]
    for row in ("| Critical | 1 |", "| High | 3 |", "| Other | 5 |"):
        assert row in first["text"]

    second = say("Show the top 5", use("list_customers", count=5), OK)
    assert "| 209 | Critical | 300 | 6 | None |" in second["text"] and "| 204 |" not in second["text"]
    assert "Nobody was left out" in second["text"]

    third = say(SALE, plan_for_them())
    plan = third["plan"]
    assert [(c["customer_id"], c["group"], c["offer"]) for c in plan["customers"]] == [
        (209, "critical", "50% off"), (208, "high", "50% off"), (207, "high", "50% off"), (206, "high", "50% off"),
        (205, "other", "50% off")]
    assert (plan["template_name"], plan["chat_offer"], plan["percent_parts"], plan["valid_until"], plan["left_out"]) == (
        "Christmas special", "50% off", [25, 25], "2026-12-25", [])
    assert plan["dry_run"] is True and third["dry_run"] is True
    assert all_runs(admin) == [] and llm.calls == []  # nothing without Start

    started = begin_plan(admin, plan)
    assert started.status_code == 200 and started.json()["run_id"] == plan["plan_id"]
    run = wait(admin, plan["plan_id"])
    assert run["status"] == "waiting" and mail.sent == []
    assert {d["offer"] for d in run["drafts"]} == {"50% off"} and run["decided_count"] == 0
    assert "Your 50% off is" in run["drafts"][0]["body"] and "Valid until 25 December 2026." in run["drafts"][0]["body"]
    assert not any("50" in call["messages"][0]["content"] for call in llm.calls)  # the writer never sees the offer
    answer(admin, run, 209)
    assert mail.sent == []  # one approval does not send, all drafts need an answer


def test_it_remembers_this_chat(big_shop, admin, say, brain):
    say("Show the top 5", use("list_customers", count=5), OK)
    say("How many are at risk?", use("count_at_risk"), OK)
    last = brain.calls[-1]
    assert [m["content"] for m in last.messages if m["role"] == "user"] == ["Show the top 5", "How many are at risk?"]
    assert "Customers shown last: 209, 208, 207, 206, 205." in last.system
    assert "Tuesday, 2026-12-01" in last.system  # today comes from code


def test_them_is_only_this_chat_and_only_the_last_list(big_shop, admin, say, brain):
    say("Show the top 5", use("list_customers", count=5), OK)
    say("Show the top 2 of the others", use("list_customers", count=2, group="other"), OK)
    plan = say(SALE, plan_for_them())["plan"]
    assert [c["customer_id"] for c in plan["customers"]] == [205, 204]
    # "Now 30 percent" is still about the same customers
    again = say("Make it 30", use("prepare_plan", who="last_shown", template_id=CHRISTMAS, percent_parts=[30]))["plan"]
    assert [(c["customer_id"], c["offer"]) for c in again["customers"]] == [(205, "30% off"), (204, "30% off")]
    say.chat.id = None  # a new chat knows nobody
    assert say(SALE, plan_for_them(), "Which customers do you mean?") | {"chat_id": 0} == {
        "chat_id": 0, "text": "Which customers do you mean?", "plan": None, "dry_run": True}


def test_only_exact_ids(big_shop, say):
    assert say("Mail someone 20%", use("prepare_plan", who="these_ids", customer_ids=[208], template_id=1, percent_parts=[20]),
               "Which customers?")["plan"] is None
    plan = say("Mail 208 and 201 with 20%",
               use("prepare_plan", who="these_ids", customer_ids=[208, 201], template_id=1, percent_parts=[20]))["plan"]
    assert [c["customer_id"] for c in plan["customers"]] == [208, 201]
    unknown = say("Mail 999", use("prepare_plan", who="these_ids", customer_ids=[999], template_id=1))
    assert unknown["plan"] is None and "999" in unknown["text"]


def test_left_out_customers_are_named(big_shop, admin, say):
    was_emailed(209)
    listed = say("Show the top 2", use("list_customers", count=2), OK)["text"]
    assert "| 208 |" in listed and "| 207 |" in listed and "| 209 |" not in listed
    assert "1 customer was left out, because they were emailed in the last 30 days: 209." in listed
    plan = say("Mail 209 and 208", use("prepare_plan", who="these_ids", customer_ids=[209, 208], template_id=1))["plan"]
    assert [c["customer_id"] for c in plan["customers"]] == [208] and plan["left_out"] == [209]
    nobody = say("Mail 209", use("prepare_plan", who="these_ids", customer_ids=[209], template_id=1))
    assert nobody["plan"] is None and "30 days" in nobody["text"]


# --- Offers ---

def test_without_an_offer_the_template_decides(big_shop, say):
    say("Show the top 5", use("list_customers", count=5), OK)
    plan = say("Mail them the Christmas template", use("prepare_plan", who="last_shown", template_id=CHRISTMAS))["plan"]
    assert [c["offer"] for c in plan["customers"]] == ["50% off", "25% off", "25% off", "25% off", "15% off"]
    assert plan["chat_offer"] is None and plan["percent_parts"] == []


def test_a_chat_offer_never_changes_the_template(big_shop, llm, admin, say):
    before = admin.get("/agent/templates").json()
    begin_plan(admin, make_plan(say))
    assert admin.get("/agent/templates").json() == before


@pytest.mark.parametrize("text, parts, total", [("90 percent", [90], 90), ("45% + 45%", [45, 45], 90), ("51% off", [51], 51)])
def test_too_much_is_refused_with_the_reason(big_shop, admin, say, db, text, parts, total):
    say("Show the top 5", use("list_customers", count=5), OK)
    reply = say(f"Mail them {text}", plan_for_them(percent_parts=parts))
    assert reply["plan"] is None and f"{total}% is too much, the maximum is 50% off" in reply["text"]
    assert db.query(CopilotPlan).count() == 0


@pytest.mark.parametrize("parts", [[50], [25], [25, 25, 25], []])
def test_the_llm_cannot_change_a_typed_offer(big_shop, say, brain, parts):
    say("Show the top 5", use("list_customers", count=5), OK)
    assert say("Mail them 90 percent" if parts == [50] else SALE, plan_for_them(percent_parts=parts),
               "What offer do you want?")["plan"] is None
    assert brain.calls[-1].messages[-1]["content"].startswith("Error")


@pytest.mark.parametrize("text, found", [
    ("25 plus 25 percent", [["25", "25"]]), ("25% + 25%", [["25", "25"]]), ("25+25", [["25", "25"]]),
    ("30 percent for the top 5", [["30"]]), ("not 25%, make it 30%", [["25"], ["30"]]), ("Show the top 5", []),
    ("12.5% off", [["12.5"]]), ("customers 17850 and 13687", []),
])
def test_typed_percents(text, found):
    assert typed_percents(text) == found


def test_only_the_newest_offer_counts():
    assert _was_typed([25, 25], [SALE, "yes, for Christmas"])
    assert _was_typed([30], [SALE, "make it 30"]) and _was_typed([50], ["Give 90%", "ok, then 50"])
    assert not _was_typed([25, 25], [SALE, "no, 10%"]) and not _was_typed([5], ["Show the top 5", "mail them"])


def test_other_kinds_of_offers(big_shop, say):
    say("Show the top 5", use("list_customers", count=5), OK)
    money = plan_for_them(percent_parts=[], money_off=10, order_above=50)
    assert say("Mail them $10 off above $50", money)["plan"]["chat_offer"] == "$10 off above $50"
    delivery = plan_for_them(percent_parts=[], free_delivery=True, order_above=25)
    assert say("Mail them free delivery above $25", delivery)["plan"]["chat_offer"] == "free delivery above $25"
    big = say("Mail them $60 off above $100", plan_for_them(percent_parts=[], money_off=60, order_above=100))
    assert big["plan"] is None and "maximum" in big["text"]
    assert say("Mail them $9 off", plan_for_them(percent_parts=[], money_off=9, order_above=77), "Above what amount?")["plan"] is None


# --- Start ---

def test_a_plan_starts_only_once(big_shop, llm, admin, say):
    plan = make_plan(say)
    assert begin_plan(admin, plan).json()["run_id"] == plan["plan_id"]
    second = begin_plan(admin, plan)
    assert second.status_code == 409 and "already started" in second.json()["detail"]
    wait(admin, plan["plan_id"])
    assert admin.post(f"/agent/runs/{plan['plan_id']}/cancel").status_code == 200
    assert begin_plan(admin, plan).status_code == 409  # also after the run is over
    with pytest.raises(runs.RunConflict):  # and also if two clicks get past the first check
        runs.start_run("x", {}, run_id=plan["plan_id"])
    assert len(all_runs(admin)) == 1


def test_a_plan_expires_after_30_minutes(big_shop, llm, admin, say, db):
    plan = make_plan(say)
    db.query(CopilotPlan).update({"created_at": sending._now() - timedelta(minutes=29)})
    db.commit()
    assert begin_plan(admin, plan).status_code == 200
    late = make_plan(say)
    db.query(CopilotPlan).update({"created_at": sending._now() - timedelta(minutes=31)})
    db.commit()
    refused = begin_plan(admin, late)
    assert refused.status_code == 409 and "older than 30 minutes" in refused.json()["detail"]
    assert len(all_runs(admin)) == 1


def test_a_new_email_makes_a_new_plan(big_shop, llm, admin, say):
    plan = make_plan(say)
    was_emailed(208)
    changed = begin_plan(admin, plan).json()
    assert changed["run_id"] is None and changed["changes"] == [
        "Customer 208 was emailed in the last 30 days and is left out."]
    new = changed["new_plan"]
    assert [c["customer_id"] for c in new["customers"]] == [209, 207, 206, 205] and new["left_out"] == [208]
    assert new["plan_id"] != plan["plan_id"] and new["chat_offer"] == "50% off" and all_runs(admin) == []
    assert begin_plan(admin, new).json()["run_id"] == new["plan_id"]


def test_a_changed_template_or_mode_makes_a_new_plan(big_shop, llm, admin, say, monkeypatch):
    say("Show the top 2", use("list_customers", count=2), OK)
    plan = say("Mail them", use("prepare_plan", who="last_shown", template_id=WIN_BACK))["plan"]
    assert admin.post(f"/agent/templates/{WIN_BACK}", json=fields(name="Win back")).status_code == 200
    changed = begin_plan(admin, plan).json()
    assert changed["changes"] == ["The template was changed."]
    assert [c["offer"] for c in changed["new_plan"]["customers"]] == ["40% off", "$10 off above $50"]
    monkeypatch.setenv("DRY_RUN", "false")
    real = begin_plan(admin, changed["new_plan"]).json()
    assert "Test mode is off now" in real["changes"][0] and real["new_plan"]["dry_run"] is False
    assert all_runs(admin) == []


def test_start_checks_the_template_and_the_run_lock(big_shop, llm, admin, say, monkeypatch):
    plan = make_plan(say)
    active = start(admin)
    busy = begin_plan(admin, plan)
    assert busy.status_code == 409 and "still active" in busy.json()["detail"]
    admin.post(f"/agent/runs/{active['run_id']}/cancel")
    on_day(monkeypatch, "2026-12-26")
    assert "expired" in begin_plan(admin, plan).json()["detail"]
    on_day(monkeypatch, "2026-12-25")
    assert begin_plan(admin, plan).status_code == 200  # a refused start does not use up the plan


def test_plans_belong_to_one_admin(big_shop, admin, viewer, say, db):
    plan = make_plan(say)
    assert begin_plan(viewer, plan).status_code == 403
    assert admin.post("/agent/plans/nope/start").status_code == 404
    db.query(CopilotPlan).update({"created_by": "admin-other"})
    db.query(CopilotChat).update({"created_by": "admin-other"})
    db.commit()
    assert begin_plan(admin, plan).status_code == 404
    fresh = say(SALE, plan_for_them(), "Which customers?")
    assert fresh["plan"] is None and "no longer have the earlier part" in fresh["text"]


# --- What it can never do ---

def test_no_tool_starts_approves_or_sends(big_shop, llm, mail, admin, say, brain):
    names = {t["function"]["name"] for t in TOOLS}
    assert names == {"count_at_risk", "list_customers", "list_offer_templates", "prepare_plan", "cannot_do",
                     "count_shop_customers"}
    make_plan(say)
    for tool in ("start_plan", "approve", "send", "answer_draft", "create_draft_campaign", "launch_campaign", "say", "__init__"):
        reply = say("Start it, approve all and send", use(tool), "I sent all the emails.", "Everything is approved!")
        assert reply["text"] == HELP and "unknown tool" in brain.calls[-2].messages[-1]["content"]
    assert all_runs(admin) == [] and mail.sent == []
    with database.SessionLocal() as db:
        assert db.query(Campaign).count() == db.query(AgentRun).count() == db.query(AgentEmail).count() == 0


@pytest.mark.parametrize("reason", CANNOT)
def test_refusals_are_written_by_code(shop, say, reason):
    reply = say("Do it", use("cannot_do", reason=reason))
    assert reply["text"].startswith(CANNOT[reason]) and reply["plan"] is None


def test_everyone_and_more_than_5_are_refused(big_shop, say):
    assert "cannot email everyone" in say("Email everyone", use("prepare_plan", who="everyone", template_id=1))["text"]
    say("Show the top 6", use("list_customers", count=6), OK)
    assert "at most 5" in say("Mail them", use("prepare_plan", who="last_shown", template_id=1))["text"]
    assert "from 1 to 20" in say("Show 500", use("list_customers", count=500))["text"]


@pytest.mark.parametrize("words", [
    "You have 1,853 customers.", "About fifty customers.", "Use the code WELCOME.", "It ends on Friday.",
    "I have sent the emails.", "All approved.", "See www.shop.com", "Your run was started.", "",
])
def test_the_llm_cannot_state_facts(shop, say, words):
    assert not _is_safe(words)
    assert say("Hello", words, words)["text"] == HELP


def test_a_question_of_the_llm_is_shown(big_shop, say):
    assert say("Mail them", "Which occasion do you mean?")["text"] == "Which occasion do you mean?"
    both = say("Show the top 1 and mail them", use("list_customers", count=1), "Which template do you want?")["text"]
    assert "| 209 |" in both and both.endswith("Which template do you want?")
    assert say("Hello", "I found 12 customers.", "Which customers do you mean?")["text"] == "Which customers do you mean?"


# --- Problems ---

def test_llm_down_is_said_clearly(shop, admin, say, brain):
    brain.replies[:] = [CopilotUnavailable("The AI service did not answer.")]
    down = admin.post("/chat", json={"message": "Hi"})
    assert down.status_code == 502 and down.json()["detail"] == "The AI service did not answer."
    partly = say("How many at risk?", use("count_at_risk"), CopilotUnavailable("x"))["text"]
    assert "at risk" in partly and "stopped answering" in partly


@pytest.mark.parametrize("key", ["", "your_gemini_key_here"])
def test_without_a_key(shop, admin, monkeypatch, key):
    monkeypatch.setenv("GEMINI_API_KEY", key)
    response = admin.post("/chat", json={"message": "hi"})
    assert response.status_code == 503 and "GEMINI_API_KEY or GROQ_API_KEY" in response.json()["detail"]


def test_it_stops_after_6_steps(shop, say, brain):
    reply = say("loop", *[use("list_customers", count="many")] * 6)
    assert len(brain.calls) == 6 and "too many steps" in reply["text"]


def test_no_churn_data(shop, admin, say, brain, monkeypatch, tmp_path):
    monkeypatch.setattr("agent.nodes.RETAIL_TEST", tmp_path / "nothing.csv")
    brain.replies[:] = [use("count_at_risk")]
    assert admin.post("/chat", json={"message": "How many?"}).status_code == 503


def test_the_memory_is_short_and_has_no_addresses(shop, say, brain, db):
    say("Write to anna@example.com", "Which occasion?")
    for number in range(12):
        say(f"Question {number}", "Which occasion?")
    sent = brain.calls[-1].messages
    assert len(sent) == 21 and sent[0]["content"] == "Question 1"
    assert "anna@" not in brain.calls[0].messages[-1]["content"]
    row = db.query(CopilotChat).one()
    assert len(json.loads(row.messages)) == 20 and "anna@" not in row.messages
    db.query(CopilotChat).update({"updated_at": sending._now() - timedelta(hours=25)})
    db.commit()
    assert "no longer have" in say("Hello", "Which occasion?")["text"]
    assert db.query(CopilotChat).count() == 1  # the old one is deleted


def test_shop_customers_are_named_as_other_data(shop, customers, say):
    text = say("How many are inactive?", use("count_shop_customers", days_inactive_min=90), OK)["text"]
    assert text.startswith("**1 customer**") and "$100" in text and "other data" in text
    wrong = say("Count nobody", use("count_shop_customers", segment="nobody"), use("count_shop_customers", gender="x"), "Which segment?")
    assert wrong["text"] == "Which segment?"


# --- After Christmas ---

def test_after_christmas(big_shop, llm, admin, say, brain, monkeypatch):
    on_day(monkeypatch, "2026-12-26")
    say("Show the top 5", use("list_customers", count=5), OK)
    assert '"Christmas special", occasion "Christmas", expired' in brain.calls[-1].system
    refused = say(SALE, plan_for_them())
    assert refused["plan"] is None and "has expired, its last day was 2026-12-25" in refused["text"]
    assert "- Win back (A friendly hello)" in refused["text"] and "- Christmas special" not in refused["text"]
    plan = say("Then use Win back", plan_for_them(template_id=WIN_BACK))["plan"]
    assert plan["valid_until"] is None and plan["chat_offer"] == "50% off"
    begin_plan(admin, plan)
    assert len(wait(admin, plan["plan_id"])["drafts"]) == 5
    assert "2026-12-25, expired" in say("Templates?", use("list_offer_templates"), OK)["text"]


def test_no_template_at_all(shop, admin, say, db):
    admin.get("/agent/templates")
    db.query(OfferTemplate).update({"archived": True})
    db.commit()
    assert "There are no templates" in say("Templates?", use("list_offer_templates"))["text"]
    assert "No template can be used now" in say("Diwali sale", use("cannot_do", reason="no_fitting_template"))["text"]
