"""The win-back agent, with a small made-up table and a fake model."""
import asyncio
import importlib
import json
import re
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import httpx
import langsmith.utils
import numpy as np
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

import agent
from agent import drafting, nodes
from agent.checks import check_draft
from agent.drafting import OPT_OUT_LINE, build_body
from agent.graph import build_graph, sqlite_checkpointer
from agent.offers import OLD_OFFER, offer_line
from services import ai_agent

OFFER_LINE = offer_line(OLD_OFFER)
# Without a template: like a run from before there were templates
EMPTY = {"customers": [], "drafts": [], "problems": [], "decisions": [], "results": []}
CONFIG = {"configurable": {"thread_id": "test"}, "recursion_limit": 100}


def run(graph=None):
    """Run until the first pause at approve and return the state."""
    graph = graph or build_graph(InMemorySaver())
    graph.invoke(EMPTY, CONFIG)
    return graph.get_state(CONFIG).values


class FakeModel:
    """The churn score is the "score" column of the table."""

    def predict_proba(self, table):
        score = table["score"].to_numpy()
        return np.column_stack([1 - score, score])


@pytest.fixture
def shop(tmp_path, monkeypatch):
    """Seven customers with the same spend. The best score is 107, then 106, and so on.
    Customer 107 returned everything (net_spend 0), so it must be left out."""
    lines = ["customer_id,recency_days,frequency,net_spend,score,churn"]
    for n in range(1, 8):
        lines.append(f"{100 + n},{n * 10},{1 if n % 2 else n},{0 if n == 7 else 50},{n / 10},1")
    path = tmp_path / "retail_test.csv"
    path.write_text("\n".join(lines))
    monkeypatch.setattr(nodes, "RETAIL_TEST", path)
    features = ["recency_days", "frequency", "net_spend", "score"]
    monkeypatch.setattr(nodes, "load_model", lambda: (FakeModel(), features))


def test_pick_takes_the_top_5_in_order(shop):
    customers = run()["customers"]
    assert [c["customer_id"] for c in customers] == [106, 105, 104, 103, 102]
    assert customers[0] == {"customer_id": 106, "days_quiet": 60, "orders": 6, "buyer_type": "regular",
                            "group": "high"}
    assert customers[1] == {"customer_id": 105, "days_quiet": 50, "orders": 1, "buyer_type": "one_time",
                            "group": "high"}
    assert [c["group"] for c in customers[2:]] == ["other"] * 3


def test_pick_changes_only_customers_and_keeps_plain_values(shop):
    changes = nodes.pick(EMPTY)
    assert set(changes) == {"customers"}
    for customer in changes["customers"]:
        assert set(customer) == {"customer_id", "days_quiet", "orders", "buyer_type", "group"}
    json.dumps(changes)  # numpy numbers would fail here


@pytest.mark.parametrize("orders, expected", [
    (1, "one_time"), (2, "occasional"), (4, "occasional"), (5, "regular"), (155, "regular"),
])
def test_buyer_types(orders, expected):
    assert nodes.buyer_type(orders) == expected


def test_tracing_stays_off_even_if_env_turns_it_on(monkeypatch):
    for name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
        monkeypatch.setenv(name, "true")
    langsmith.utils.get_env_var.cache_clear()
    assert langsmith.utils.tracing_is_enabled()  # the test can see tracing when it is on
    importlib.reload(agent)
    langsmith.utils.get_env_var.cache_clear()
    assert not langsmith.utils.tracing_is_enabled()


# --- draft and check ---

GOOD = {
    "subject": "Nice to see you again",
    "message": "It is always nice to see you and we would like to see you again. Thank you for shopping with us.",
}
GOOD_BODY = build_body(GOOD["message"])


@pytest.fixture
def llm(monkeypatch):
    """A fake LLM. Put replies in llm.replies, the last one repeats. llm.calls has what was sent."""

    fake = SimpleNamespace(replies=[json.dumps(GOOD)], calls=[])

    async def answer(messages, tools_schema=None, system_prompt=None):
        reply = fake.replies[min(len(fake.calls), len(fake.replies) - 1)]
        fake.calls.append({"messages": messages, "system_prompt": system_prompt})
        if isinstance(reply, Exception):
            raise reply
        return {"role": "assistant", "content": reply, "provider": "Fake"}

    monkeypatch.setattr(drafting, "call_llm_with_fallback", answer)
    return fake


def test_good_drafts_come_from_the_llm(shop, llm):
    state = run()
    assert [d["customer_id"] for d in state["drafts"]] == [106, 105, 104, 103, 102]
    assert all((d["source"], d["provider"], d["attempts"]) == ("llm", "Fake", 1) for d in state["drafts"])
    assert state["problems"] == [] and len(llm.calls) == 5


def test_llm_gets_only_buyer_type_and_days_quiet(shop, llm):
    run()
    sent = [call["messages"] for call in llm.calls]
    assert all(len(messages) == 1 for messages in sent)
    assert [json.loads(m[0]["content"]) for m in sent][:3] == [
        {"buyer_type": "regular", "days_quiet": 60},
        {"buyer_type": "one_time", "days_quiet": 50},
        {"buyer_type": "occasional", "days_quiet": 40},
    ]
    for call, kind in zip(llm.calls, ("regular", "one_time", "occasional")):
        assert drafting.TONES[kind] in call["system_prompt"]
        assert not any(str(number) in call["system_prompt"] for number in range(101, 108))


@pytest.mark.parametrize("reply", [
    RuntimeError("down"), "not json", None, "[]", '{"subject": "Hi"}', '{"subject": 1, "message": "x"}',
])
def test_template_when_the_llm_fails(shop, llm, reply):
    llm.replies = [reply]
    state = run()
    assert {d["source"] for d in state["drafts"]} == {"template"}
    assert state["problems"] == []


def test_template_without_an_api_key(shop):  # conftest.py sets empty keys
    assert {d["source"] for d in run()["drafts"]} == {"template"}


def test_json_inside_a_code_block_is_read(shop, llm):
    llm.replies = [f"Sure!\n```json\n{json.dumps(GOOD)}\n```"]
    assert {d["source"] for d in run()["drafts"]} == {"llm"}


BAD = json.dumps({**GOOD, "message": GOOD["message"] + " Take 50% off."})


def test_only_the_failed_draft_is_written_again(shop, llm):
    llm.replies = [json.dumps(GOOD), BAD, json.dumps(GOOD)]
    state = run()
    assert [d["attempts"] for d in state["drafts"]] == [1, 2, 1, 1, 1]
    assert state["problems"] == [] and len(llm.calls) == 6


def test_problem_is_recorded_after_one_redraft(shop, llm):
    llm.replies = [BAD]
    state = run()
    assert len(llm.calls) == 10  # five drafts, five redrafts, then it stops
    assert [p["customer_id"] for p in state["problems"]] == [106, 105, 104, 103, 102]
    assert "50%" in state["problems"][0]["problems"][0]


@pytest.mark.parametrize("kind", ["one_time", "occasional", "regular"])
def test_templates_pass_the_check(kind):
    for days in (10, 281):  # 10 must not be confused with 10% off
        assert check_draft(**drafting.TEMPLATES[kind], buyer_type=kind, days_quiet=days) == []


@pytest.mark.parametrize("old, new, problem", [
    ("{{first_name}}", "Anna", "is missing"),
    ("{{first_name}}", "{{ first_name }}", "is missing"),
    ("The shop team", "{{shop_name}}", "another placeholder"),
    ("The shop team", "[Your name]", "another placeholder"),
    ("10%", "50%", "offer other than"),
    ("10%", "110%", "offer other than"),
    ("10%", "10-50%", "offer other than"),
    ("10%", "fifty percent", "offer other than"),
    ("10%", "50\uff05", "offer other than"),
    ("10% off", "half price on", "offer other than"),
    ("your next order", "your next order and free shipping", "offer other than"),
    ("10% off", "$20 off", "offer other than"),
    ("The shop team", "https://shop.test/x", "a link"),
    ("The shop team", "Visit myshop.com", "a link"),
    ("The shop team", "help@shop.test", "an email address"),
    ("The shop team", "Call +44 20 7946 0958", "a phone number"),
    (OFFER_LINE, OFFER_LINE + " " + OFFER_LINE, "offer line must appear exactly once"),
    (OPT_OUT_LINE, "", "opt-out line must appear exactly once"),
])
def test_check_finds_the_problem(old, new, problem):
    problems = check_draft(GOOD["subject"], GOOD["message"], "regular", 281, body=GOOD_BODY.replace(old, new))
    assert any(problem in p for p in problems), problems


def test_check_looks_at_the_subject_and_short_text():
    assert "50%" in check_draft("Take 50% off", GOOD["message"], "regular", 281)[0]
    assert "one line" in check_draft("Hello\nBcc: x", GOOD["message"], "regular", 281)[0]
    problems = check_draft("", "Come back.", "regular", 281)
    assert [p.split(" has ")[0] for p in problems[:2]] == ["the subject", "the message"]
    assert "full sentences, found 1" in problems[2]
    assert "the message has 405" in check_draft(GOOD["subject"], "x" * 400 + ". Ok.", "regular", 281)[0]


@pytest.mark.parametrize("word", ["loyal", "loyalty", "regular", "VIP", "valued member"])
def test_words_only_for_regular_buyers(word):
    message = GOOD["message"].replace("It is", f"As a {word} customer, it is")
    assert check_draft(GOOD["subject"], message, "regular", 281) == []
    for kind in ("one_time", "occasional"):
        assert word in check_draft(GOOD["subject"], message, kind, 281)[0]


def problems_with(sentence, days_quiet=281):
    return check_draft(GOOD["subject"], f"{GOOD['message']}\n{sentence}", "regular", days_quiet)


@pytest.mark.parametrize("words", ["a discount", "10 percent more joy", "110% off"])
def test_body_must_offer_10_percent_off(words):
    body = GOOD_BODY.replace(OFFER_LINE, f"Here is {words}.")
    # The offer in the subject alone is not enough
    problems = check_draft("Here is 10% off", GOOD["message"], "regular", 281, body=body)
    assert any("does not say" in p for p in problems), problems


@pytest.mark.parametrize("sentence", [
    "Only until we close.", "The offer ends in 3 hours.", "Hurry!", "This is your last chance.",
    "For a limited time.", "A limited-time offer.", "Limited\ntime only.", "It expires soon.", "Do not miss out.",
    "Come by on Friday.", "See you Sundays.", "Order by 31 December.", "Order by May 5th.", "Order before the 31st.",
    "Use it by 31/12.", "Use it by 2026-12-31.", "Use it within 7 days.",
])
def test_deadlines_and_pressure_are_rejected(sentence):
    assert any("pressure" in p for p in problems_with(sentence))


@pytest.mark.parametrize("sentence", [
    "Enjoy a free mug.", "Delivery is free.", "We added a gift.", "Get double points.", "Get bonus points.",
    "Take 20 pounds off.", "Take twenty pounds off.", "Save 5 euros.", "Take twenty off.", "Take 20\u20ac off.",
])
def test_free_items_points_and_money_are_rejected(sentence):
    assert any("offer other than" in p for p in problems_with(sentence))


@pytest.mark.parametrize("sentence, days", [
    ("It has been 281 days.", 281), ("281 days!", 281), ("It has been 10 days.", 10),
    ("It has been two hundred and eighty-one days.", 281),
])
def test_exact_days_are_rejected(sentence, days):
    assert any("exact number of days" in p for p in problems_with(sentence, days))


@pytest.mark.parametrize("sentence", [
    "Feel free to look around.", "It is hassle-free.", "Until next time!", "You may like it.", "We have missed you.",
    "It has been many days.",
])
def test_normal_sentences_pass(sentence):
    assert problems_with(sentence) == []


def test_redraft_sends_the_problems_but_no_customer_details(shop, llm):
    late = GOOD["message"] + " You were away for 50 days. Hurry!"
    llm.replies = [json.dumps(GOOD), json.dumps({**GOOD, "message": late}),
                   json.dumps(GOOD)]
    state = run()
    assert state["problems"] == [] and len(llm.calls) == 6
    facts, _, feedback = llm.calls[5]["messages"][0]["content"].partition("\n\n")
    assert json.loads(facts) == {"buyer_type": "one_time", "days_quiet": 50}  # the same two facts as before
    assert "Hurry" in feedback and "exact number of days" in feedback
    for detail in ("105", "50", "one_time"):  # customer_id, days and buyer type
        assert detail not in feedback


def test_fallback_says_which_provider_answered(monkeypatch):
    def answer(request):
        if "googleapis" in request.url.host:
            return httpx.Response(500)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Hi"}}]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(ai_agent.httpx, "AsyncClient",
                        lambda **kwargs: real_client(transport=httpx.MockTransport(answer), **kwargs))
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    message = asyncio.run(ai_agent.call_llm_with_fallback([{"role": "user", "content": "x"}]))
    assert message == {"role": "assistant", "content": "Hi", "provider": "Groq"}


# --- Part A: the LLM writes the feeling, the code writes the facts ---

def test_code_builds_the_email_around_the_message(shop, llm):
    for d in run()["drafts"]:
        assert d["message"] == GOOD["message"]
        assert d["body"] == build_body(GOOD["message"])
        assert d["body"].startswith("Hi {{first_name}},\n\n")
        assert d["body"].count(OFFER_LINE) == 1 and d["body"].count(OPT_OUT_LINE) == 1


@pytest.mark.parametrize("sentence, problem", [
    ("Use the discount at checkout.", "discount"),
    ("Your 10% off is waiting.", "discount"),
    ("Simply reply to this email.", "reply"),
    ("Let us know what you think.", "reply"),
    ("Thank you for shopping with us over the years.", "time together"),
    ("You have been with us a long time.", "time together"),
    ("Take a look at our newest arrivals.", "products"),
    ("Your favourites are back in stock.", "products"),
    ("Best wishes.", "sign-off"),
    ("It was truly incredible.", "words to avoid"),
    ("Thanks for being part of our community.", "words to avoid"),
])
def test_message_must_not_make_claims(sentence, problem):
    assert any(problem in p for p in problems_with(sentence)), problems_with(sentence)


@pytest.mark.parametrize("message", [
    "We miss you.", "One. Two. Three. Four.", "Hi there, we miss you. Come back soon.",
    "We miss you {{first_name}}. Ok.",
])
def test_message_shape(message):
    assert check_draft(GOOD["subject"], message, "regular", 281) != []


def test_llm_must_send_message_not_body(shop, llm):
    llm.replies = [json.dumps({"subject": "Hi", "body": GOOD_BODY})]
    assert {d["source"] for d in run()["drafts"]} == {"template"}


# --- Stage 3: approve ---

def answer(graph, **reply):
    graph.invoke(Command(resume=reply), CONFIG)
    return graph.get_state(CONFIG)


def test_approve_shows_one_draft_at_a_time(shop, llm):
    graph = build_graph(InMemorySaver())
    run(graph)
    question = graph.get_state(CONFIG).interrupts[0].value
    assert question["customer_id"] == 106
    assert {k: question[k] for k in ("buyer_type", "orders", "days_quiet", "problems")} == {
        "buyer_type": "regular", "orders": 6, "days_quiet": 60, "problems": []}
    assert question["body"] == GOOD_BODY

    for _ in range(4):
        snapshot = answer(graph, action="approve")
    assert snapshot.interrupts[0].value["customer_id"] == 102
    snapshot = answer(graph, action="reject", reason="  too   short ")
    assert snapshot.next == () and not snapshot.interrupts
    assert snapshot.values["decisions"][-1] == {"customer_id": 102, "decision": "rejected", "reason": "too short",
                                                "decided_by": "terminal"}
    assert [d["decision"] for d in snapshot.values["decisions"]] == ["approved"] * 4 + ["rejected"]


def test_reject_needs_a_reason(shop, llm):
    graph = build_graph(InMemorySaver())
    run(graph)
    snapshot = answer(graph, action="reject", reason="   ")
    assert snapshot.values["decisions"] == [] and snapshot.interrupts[0].value["customer_id"] == 106


def test_draft_with_problems_cannot_be_approved_and_edit_is_checked(shop, llm):
    llm.replies = [BAD]  # every draft fails, also after the redraft
    graph = build_graph(InMemorySaver())
    run(graph)
    calls = len(llm.calls)
    assert graph.get_state(CONFIG).interrupts[0].value["problems"]

    snapshot = answer(graph, action="approve")
    assert snapshot.values["decisions"] == []  # refused, asked again

    snapshot = answer(graph, action="edit", message="Thank you for your orders. Check out our new range!")
    question = snapshot.interrupts[0].value
    assert question["customer_id"] == 106 and any("products" in p for p in question["problems"])
    assert snapshot.values["drafts"][0]["source"] == "edited"

    snapshot = answer(graph, action="edit", subject="We miss you", message=GOOD["message"])
    question = snapshot.interrupts[0].value
    assert question["problems"] == [] and question["body"] == GOOD_BODY
    snapshot = answer(graph, action="approve")
    assert snapshot.values["decisions"] == [{"customer_id": 106, "decision": "approved", "reason": "",
                                              "decided_by": "terminal"}]
    assert snapshot.interrupts[0].value["customer_id"] == 105
    assert len(llm.calls) == calls  # editing and approving never call the LLM


def test_resume_from_the_sqlite_file_keeps_drafts_and_skips_the_llm(shop, llm, tmp_path):
    path = tmp_path / "runs.sqlite"
    with sqlite_checkpointer(path) as saver:
        graph = build_graph(saver)
        run(graph)
        answer(graph, action="approve")
        drafts = graph.get_state(CONFIG).values["drafts"]
    calls = len(llm.calls)

    llm.replies = [RuntimeError("must not be called")]
    with sqlite_checkpointer(path) as saver:  # a new process would do the same
        graph = build_graph(saver)
        snapshot = graph.get_state(CONFIG)
        assert snapshot.values["drafts"] == drafts
        assert snapshot.interrupts[0].value["customer_id"] == 105
        for _ in range(4):
            snapshot = answer(graph, action="approve")
    assert not snapshot.interrupts and len(snapshot.values["decisions"]) == 5
    assert len(llm.calls) == calls


def test_saved_file_has_no_email_address_or_name(shop, llm, tmp_path):
    path = tmp_path / "runs.sqlite"
    with sqlite_checkpointer(path) as saver:
        graph = build_graph(saver)
        run(graph)
        answer(graph, action="reject", reason="not now")
    data = path.read_bytes()
    assert b"{{first_name}}" in data  # the drafts are in the file, so the search below means something
    assert not re.search(rb"[\w.+-]+@[\w-]+\.[\w.]+", data)


# --- Stage 4: send and log ---

from agent import run_agent, sending  # noqa: E402
from database import engine  # noqa: E402
from models import AgentEmail  # noqa: E402
from services import email_service as sending_email_service  # noqa: E402

FIRST, SECOND = "first-agent@example.test", "second-agent@example.test"


@pytest.fixture
def mail(monkeypatch):
    """A fake send_email. The .env order is kept: SECOND is first, the repeat is dropped."""
    monkeypatch.setenv("TEST_EMAILS", f"Second-Agent@example.test, {FIRST}, {SECOND}")
    fake = SimpleNamespace(sent=[], crash=False)

    def send_email(receiver, subject, body, *, with_reason=False):
        fake.sent.append({"to": receiver, "subject": subject, "body": body})
        if fake.crash:
            fake.crash = False
            raise RuntimeError("the run stops while sending")
        return ("sent", "")

    monkeypatch.setattr(sending, "send_email", send_email)
    return fake


def decide(graph, *actions):
    """Answer the drafts in order: "a" approves, "r" rejects."""
    run(graph)
    for action in actions:
        reply = {"action": "approve"} if action == "a" else {"action": "reject", "reason": "no"}
        graph.invoke(Command(resume=reply), CONFIG)
    return graph.get_state(CONFIG).values


def rows():
    with sending.SessionLocal() as db:
        return {r.customer_id: (r.decision, r.status, r.reason) for r in db.query(AgentEmail)}


def test_send_only_approved_and_log_a_summary(shop, llm, mail):
    values = decide(build_graph(InMemorySaver()), "a", "r", "a", "a", "r")
    assert [m["to"] for m in mail.sent] == [SECOND, FIRST]  # 104 has no address left
    for m, name in zip(mail.sent, sending.FIRST_NAMES):
        assert m["subject"].startswith("[TEST] ") and "{{" not in m["subject"] + m["body"]
        assert m["body"].startswith(f"Hi {name},")
    assert [(r["customer_id"], r["status"]) for r in values["results"]] == [
        (106, "sent"), (105, "rejected"), (104, "sent"), (103, "skipped"), (102, "rejected")]
    assert values["summary"] == {"approved": 3, "rejected": 2, "sent": 2, "dry_run": 0, "refused": 0,
                                 "failed": 0, "skipped": 1, "unknown": 0}
    assert rows()[105] == ("rejected", "rejected", "rejected by the reviewer")
    assert rows()[103] == ("approved", "skipped", "no test address left")
    assert not any(m["to"] in str(values) or "Avery" in str(values) for m in mail.sent)


def test_draft_with_problems_is_checked_again_before_sending(shop, llm, mail, monkeypatch):
    graph = build_graph(InMemorySaver())
    run(graph)
    # The approved draft changes before it is sent: the check right before sending catches it
    monkeypatch.setattr(sending, "check_email", lambda *args, **kwargs: ["a problem"])
    values = decide(graph, "a", "a", "a", "a", "a")
    assert mail.sent == [] and {r["status"] for r in values["results"]} == {"skipped"}


def crash_once(monkeypatch, module, name):
    real = getattr(module, name)
    state = {"done": False}

    def wrapper(*args, **kwargs):
        if not state["done"]:
            state["done"] = True
            raise RuntimeError("crash")
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, wrapper)


def resume_after_crash(graph):
    assert graph.get_state(CONFIG).next == ("send",)  # stopped between steps, not finished
    assert run_agent.drive(graph, CONFIG, answer_fn=lambda q: pytest.fail("no question expected"))
    return graph.get_state(CONFIG).values


def test_crash_before_sending_sends_once(shop, llm, mail, monkeypatch):
    graph = build_graph(InMemorySaver())
    crash_once(monkeypatch, sending, "test_addresses")
    with pytest.raises(RuntimeError):
        decide(graph, "a", "a", "r", "r", "r")
    assert mail.sent == [] and 106 not in rows()
    values = resume_after_crash(graph)
    assert [m["to"] for m in mail.sent] == [SECOND, FIRST]
    assert values["summary"]["sent"] == 2


def test_crash_while_sending_never_sends_again(shop, llm, mail):
    graph = build_graph(InMemorySaver())
    mail.crash = True
    with pytest.raises(RuntimeError):
        decide(graph, "a", "a", "r", "r", "r")
    assert rows()[106][1] == "sending"
    values = resume_after_crash(graph)
    assert [m["to"] for m in mail.sent] == [SECOND, FIRST]  # 106 only once
    assert values["results"][0]["status"] == "unknown" and rows()[106][1] == "unknown"
    assert values["summary"]["unknown"] == 1 and values["summary"]["sent"] == 1


def test_crash_after_sending_never_sends_again(shop, llm, mail, monkeypatch):
    graph = build_graph(InMemorySaver())
    real_save = sending._save

    def save_then_crash(run_id, customer, decision, status, reason, **more):
        real_save(run_id, customer, decision, status, reason, **more)
        if status == "sent" and not getattr(save_then_crash, "done", False):
            save_then_crash.done = True
            raise RuntimeError("crash after the row was updated")

    monkeypatch.setattr(sending, "_save", save_then_crash)
    with pytest.raises(RuntimeError):
        decide(graph, "a", "r", "r", "r", "r")
    values = resume_after_crash(graph)
    assert len(mail.sent) == 1 and values["results"][0]["status"] == "sent"


def test_dry_run_sends_nothing(shop, llm, smtp, monkeypatch):
    monkeypatch.setenv("TEST_EMAILS", FIRST)  # DRY_RUN is true in conftest.py
    values = decide(build_graph(InMemorySaver()), "a", "r", "r", "r", "r")
    assert smtp == [] and values["results"][0] == {"customer_id": 106, "status": "dry_run",
                                                   "reason": "DRY_RUN is on"}
    assert sending.recently_emailed() == set()  # dry runs do not count for pick


def test_address_outside_test_emails_is_refused(shop, llm, smtp, monkeypatch):
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("TEST_EMAILS", FIRST)
    monkeypatch.setenv("SMTP_EMAIL", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "fake")
    monkeypatch.setattr(sending, "test_addresses", lambda: ["outsider@mail.test"])
    values = decide(build_graph(InMemorySaver()), "a", "r", "r", "r", "r")
    assert smtp == [] and values["results"][0]["status"] == "refused"
    assert values["results"][0]["reason"] == "the address is not in TEST_EMAILS"


def test_pick_skips_customers_emailed_in_the_last_30_days(shop, llm, mail):
    def save(run_id, number, status, days_ago):
        sending._save(run_id, {"customer_id": number, "buyer_type": "regular"}, "approved", status, "")
        with sending.SessionLocal() as db:
            db.query(AgentEmail).filter_by(run_id=run_id).update(
                {"time": sending._now() - timedelta(days=days_ago)})
            db.commit()

    save("old", 106, "sent", 1)
    save("maybe", 105, "unknown", 29)
    save("dry", 104, "dry_run", 1)
    save("long ago", 103, "sent", 31)
    customers = nodes.pick(EMPTY)["customers"]
    assert [c["customer_id"] for c in customers] == [104, 103, 102, 101]


def test_no_address_or_name_in_either_database(shop, llm, mail, tmp_path, capsys):
    path = tmp_path / "runs.sqlite"
    with sqlite_checkpointer(path) as saver:
        graph = build_graph(saver)
        run(graph)
        answers = iter([{"action": "approve"}] * 5)
        assert run_agent.drive(graph, CONFIG, answer_fn=lambda q: next(answers))
    assert len(mail.sent) == 2
    engine.dispose()
    files = {"checkpoints": path.read_bytes(), "app database": Path(engine.url.database).read_bytes()}
    files["terminal"] = capsys.readouterr().out.encode()
    for where, data in files.items():
        for secret in (FIRST.encode(), SECOND.encode()):
            assert secret not in data.lower(), where
        for name in (b"Avery", b"Rowan"):
            assert name not in data, where
    assert b"agent_emails" in files["app database"]  # the table is there, so the search means something


def test_unknown_from_the_mail_server_is_not_emailed_again(shop, llm, monkeypatch):
    """A broken connection during sendmail() gives "unknown", and the next pick skips that customer."""
    monkeypatch.setenv("DRY_RUN", "false")
    monkeypatch.setenv("TEST_EMAILS", FIRST)
    monkeypatch.setenv("SMTP_EMAIL", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "fake")

    class BrokenSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def login(self, user, password):
            pass

        def sendmail(self, sender, receiver, message):
            raise TimeoutError()

        def quit(self):
            pass

    monkeypatch.setattr(sending_email_service.smtplib, "SMTP_SSL", BrokenSMTP)
    values = decide(build_graph(InMemorySaver()), "a", "r", "r", "r", "r")
    assert values["results"][0]["status"] == "unknown" and rows()[106][1] == "unknown"
    assert 106 not in [c["customer_id"] for c in nodes.pick(EMPTY)["customers"]]


# --- Stage 5 ---

@pytest.mark.parametrize("sentence", [
    "Thank you for your orders recently.", "We loved your recent orders.", "You ordered a lot lately.",
    "Thanks for shopping with us over the past few months.", "In the last few weeks you were busy.",
    "Your favourites are back in stock.", "Our bags are back in store.",
    # Stage 6
    "Thank you for your order last month.", "It was nice to see you last week.", "We packed it yesterday.",
    "Thank you for the order you just placed.", "You ordered a few weeks ago.",
    "We missed you and loved your orders lately.", "We have missed you since you ordered recently.",
    "You have missed our emails lately.", "We missed your order recently.", "We have missed your recent orders.",
    "We have missed you. You shopped a lot lately.",
])
def test_false_time_claims_and_stock_are_rejected(sentence):
    assert problems_with(sentence), sentence


@pytest.mark.parametrize("sentence", [
    "We have missed you recently.", "We have missed you lately.", "We hope to see you back in the shop.",
    "It would be nice to have you back in our shop.",
    # Stage 6
    "We have missed seeing your name come through lately.", "We've really missed you lately.",
    "We have been missing you recently.", "Lately, we have missed you.", "You have been missed lately.",
])
def test_kind_time_words_pass(sentence):
    assert problems_with(sentence) == []


@pytest.mark.parametrize("sentence", [
    "Order today, only 2 days left.", "Only two days left.", "There are 3 hours left.", "Just a few days to go.",
    "One day left.", "Only 5 left.", "You have 2 weeks remaining.",
])
def test_time_left_is_pressure(sentence):
    assert any("pressure" in p for p in problems_with(sentence)), sentence


@pytest.mark.parametrize("subject, fine", [
    ("Your order last month", False), ("Only 2 days left", False), ("We have missed you lately", True),
])
def test_the_subject_has_the_same_time_rules(subject, fine):
    assert (check_draft(subject, GOOD["message"], "regular", 281) == []) is fine


def test_two_runs_with_the_same_customer_send_one_email(shop, llm, mail):
    graph = build_graph(InMemorySaver())
    configs = [{"configurable": {"thread_id": name}, "recursion_limit": 100} for name in ("one", "two")]
    for config in configs:  # both pick before either sends
        graph.invoke(EMPTY, config)
    for config in configs:
        for action in ({"action": "approve"}, *[{"action": "reject", "reason": "no"}] * 4):
            graph.invoke(Command(resume=action), config)
    first, second = (graph.get_state(c).values["results"][0] for c in configs)
    assert first["customer_id"] == second["customer_id"] == 106 and len(mail.sent) == 1
    assert first["status"] == "sent"
    assert (second["status"], second["reason"]) == ("skipped", "already emailed in another run")


@pytest.mark.parametrize("status, days_ago, blocked", [
    ("sent", 29, True), ("unknown", 1, True), ("sending", 1, True), ("sent", 31, False), ("dry_run", 1, False),
    ("failed", 1, False),
])
def test_which_earlier_emails_block_a_new_one(status, days_ago, blocked):
    sending._save("old", {"customer_id": 1, "buyer_type": "regular"}, "approved", status, "")
    with sending.SessionLocal() as db:
        db.query(AgentEmail).update({"time": sending._now() - timedelta(days=days_ago)})
        db.commit()
    assert sending.emailed_in_another_run("new", 1) is blocked
    assert not sending.emailed_in_another_run("old", 1) and not sending.emailed_in_another_run("new", 2)


def llm_server(monkeypatch, answers):
    """A fake Gemini and Groq. answers lists the Gemini status codes in order."""
    calls = []

    def answer(request):
        body = json.loads(request.content)
        calls.append(("Gemini" if "googleapis" in request.url.host else "Groq", body["model"]))
        if calls[-1][0] == "Gemini" and answers:
            status = answers.pop(0)
            if status != 200:
                return httpx.Response(status)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "Hi"}}]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(ai_agent.httpx, "AsyncClient",
                        lambda **kwargs: real_client(transport=httpx.MockTransport(answer), **kwargs))
    waits = []

    async def no_wait(seconds):
        waits.append(seconds)

    monkeypatch.setattr(ai_agent.asyncio, "sleep", no_wait)
    monkeypatch.setenv("GEMINI_API_KEY", "fake")
    monkeypatch.setenv("GROQ_API_KEY", "fake")
    return calls, waits


def ask_llm():
    return asyncio.run(ai_agent.call_llm_with_fallback([{"role": "user", "content": "x"}]))["provider"]


@pytest.mark.parametrize("busy", [503, 429])
def test_busy_gemini_is_tried_once_more(monkeypatch, busy):
    calls, waits = llm_server(monkeypatch, [busy, 200])
    assert ask_llm() == "Gemini" and [c[0] for c in calls] == ["Gemini", "Gemini"] and len(waits) == 1


def test_gemini_busy_twice_goes_to_groq(monkeypatch):
    calls, waits = llm_server(monkeypatch, [503, 429])
    assert ask_llm() == "Groq" and [c[0] for c in calls] == ["Gemini", "Gemini", "Groq"]


def test_other_gemini_errors_go_straight_to_groq(monkeypatch):
    calls, waits = llm_server(monkeypatch, [500])
    assert ask_llm() == "Groq" and [c[0] for c in calls] == ["Gemini", "Groq"] and waits == []


@pytest.mark.parametrize("names, expected", [
    ({}, ("gemini-3.5-flash-lite", "openai/gpt-oss-120b")),
    ({"GEMINI_MODEL": "gemini-test", "GROQ_MODEL": "groq-test"}, ("gemini-test", "groq-test")),
])
def test_model_names_come_from_env_with_defaults(monkeypatch, names, expected):
    calls, _ = llm_server(monkeypatch, [500])
    for name in ("GEMINI_MODEL", "GROQ_MODEL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in names.items():
        monkeypatch.setenv(name, value)
    ask_llm()
    assert calls == [("Gemini", expected[0]), ("Groq", expected[1])]
