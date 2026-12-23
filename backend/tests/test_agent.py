"""The win-back agent, with a small made-up table and a fake model."""
import importlib
import json

import langsmith.utils
import numpy as np
import pytest

import agent
from agent import nodes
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


def test_tracing_stays_off_even_if_env_turns_it_on(monkeypatch):
    for name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
        monkeypatch.setenv(name, "true")
    langsmith.utils.get_env_var.cache_clear()
    assert langsmith.utils.tracing_is_enabled()  # the test can see tracing when it is on
    importlib.reload(agent)
    langsmith.utils.get_env_var.cache_clear()
    assert not langsmith.utils.tracing_is_enabled()
