"""The win-back agent, with a small made-up table and a fake model."""
import importlib
import json
from types import SimpleNamespace

import langsmith.utils
import numpy as np
import pytest

import agent
from agent import drafting, nodes
from agent.checks import check_draft
from agent.graph import build_graph

EMPTY = {"customers": [], "drafts": [], "problems": [], "decisions": [], "results": []}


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
    customers = build_graph().invoke(EMPTY)["customers"]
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
    "body": "Hi {{first_name}},\n\nIt has been a while and we would like to see you again. "
    "Here is 10% off your next order.\n\nThe shop team",
}


@pytest.fixture
def llm(monkeypatch):
    """A fake LLM. Put replies in llm.replies, the last one repeats. llm.calls has what was sent."""

    fake = SimpleNamespace(replies=[json.dumps(GOOD)], calls=[])

    async def answer(messages, tools_schema=None, system_prompt=None):
        reply = fake.replies[min(len(fake.calls), len(fake.replies) - 1)]
        fake.calls.append({"messages": messages, "system_prompt": system_prompt})
        if isinstance(reply, Exception):
            raise reply
        return {"role": "assistant", "content": reply}

    monkeypatch.setattr(drafting, "call_llm_with_fallback", answer)
    return fake


def test_good_drafts_come_from_the_llm(shop, llm):
    state = build_graph().invoke(EMPTY)
    assert [d["customer_id"] for d in state["drafts"]] == [106, 105, 104, 103, 102]
    assert all(d["source"] == "llm" and d["attempts"] == 1 for d in state["drafts"])
    assert state["problems"] == [] and len(llm.calls) == 5


def test_llm_gets_only_buyer_type_and_days_quiet(shop, llm):
    build_graph().invoke(EMPTY)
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
    RuntimeError("down"), "not json", None, "[]", '{"subject": "Hi"}', '{"subject": 1, "body": "x"}',
])
def test_template_when_the_llm_fails(shop, llm, reply):
    llm.replies = [reply]
    state = build_graph().invoke(EMPTY)
    assert {d["source"] for d in state["drafts"]} == {"template"}
    assert state["problems"] == []


def test_template_without_an_api_key(shop):  # conftest.py sets empty keys
    assert {d["source"] for d in build_graph().invoke(EMPTY)["drafts"]} == {"template"}


def test_json_inside_a_code_block_is_read(shop, llm):
    llm.replies = [f"Sure!\n```json\n{json.dumps(GOOD)}\n```"]
    assert {d["source"] for d in build_graph().invoke(EMPTY)["drafts"]} == {"llm"}


BAD = json.dumps({**GOOD, "body": GOOD["body"].replace("10%", "50%")})


def test_only_the_failed_draft_is_written_again(shop, llm):
    llm.replies = [json.dumps(GOOD), BAD, json.dumps(GOOD)]
    state = build_graph().invoke(EMPTY)
    assert [d["attempts"] for d in state["drafts"]] == [1, 2, 1, 1, 1]
    assert state["problems"] == [] and len(llm.calls) == 6


def test_problem_is_recorded_after_one_redraft(shop, llm):
    llm.replies = [BAD]
    state = build_graph().invoke(EMPTY)
    assert len(llm.calls) == 10  # five drafts, five redrafts, then it stops
    assert [p["customer_id"] for p in state["problems"]] == [106, 105, 104, 103, 102]
    assert "50%" in state["problems"][0]["problems"][0]


@pytest.mark.parametrize("kind", ["one_time", "occasional", "regular"])
def test_templates_pass_the_check(kind):
    assert check_draft(**drafting.TEMPLATES[kind], buyer_type=kind) == []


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
    ("The shop team", "x" * 1300, "the body has"),
])
def test_check_finds_the_problem(old, new, problem):
    problems = check_draft(GOOD["subject"], GOOD["body"].replace(old, new), "regular")
    assert any(problem in p for p in problems), problems


def test_check_looks_at_the_subject_and_short_text():
    assert "50%" in check_draft("Take 50% off", GOOD["body"], "regular")[0]
    assert "one line" in check_draft("Hello\nBcc: x", GOOD["body"], "regular")[0]
    assert len(check_draft("", "Hi {{first_name}}", "regular")) == 2


@pytest.mark.parametrize("word", ["loyal", "loyalty", "regular"])
def test_only_regular_buyers_may_be_called_loyal(word):
    body = GOOD["body"].replace("It has", f"As a {word} customer, it has")
    assert check_draft(GOOD["subject"], body, "regular") == []
    for kind in ("one_time", "occasional"):
        assert "must not be called" in check_draft(GOOD["subject"], body, kind)[0]
