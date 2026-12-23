"""The win-back agent, with a small made-up table and a fake model."""
import asyncio
import importlib
import json
import re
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
from agent.drafting import OFFER_LINE, OPT_OUT_LINE, build_body
from agent.graph import build_graph, sqlite_checkpointer
from services import ai_agent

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
    assert customers[0] == {"customer_id": 106, "days_quiet": 60, "orders": 6, "buyer_type": "regular"}
    assert customers[1] == {"customer_id": 105, "days_quiet": 50, "orders": 1, "buyer_type": "one_time"}


def test_pick_changes_only_customers_and_keeps_plain_values(shop):
    changes = nodes.pick(EMPTY)
    assert set(changes) == {"customers"}
    for customer in changes["customers"]:
        assert set(customer) == {"customer_id", "days_quiet", "orders", "buyer_type"}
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
    "message": "It has been a while and we would like to see you again. Thank you for shopping with us.",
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
    message = GOOD["message"].replace("It has", f"As a {word} customer, it has")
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
    assert snapshot.values["decisions"][-1] == {"customer_id": 102, "decision": "rejected", "reason": "too short"}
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
    assert snapshot.values["decisions"] == [{"customer_id": 106, "decision": "approved", "reason": ""}]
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
