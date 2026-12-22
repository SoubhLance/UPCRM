import json

import pytest
from sqlalchemy import event
from sqlalchemy.dialects import mysql
from sqlalchemy.schema import CreateTable

from database import engine
from models import Base, Campaign, CampaignEvent, Order
from services import ai_agent, campaign_service, channel_client


@pytest.fixture
def run_now(monkeypatch):
    """Dispatch at once instead of in a thread, without waiting."""
    monkeypatch.setattr(channel_client, "STEP_SECONDS", 0)
    monkeypatch.setattr(
        campaign_service, "start_dispatch",
        lambda c, ids: campaign_service.run_campaign_dispatch_in_background(c.campaign_id, ids, c.channel, c.message),
    )


def create(client, segment="inactive_customers"):
    response = client.post("/campaign/create", json={
        "campaign_name": "Test", "segment": segment, "channel": "auto", "message": "Private text for {name}",
    })
    assert response.status_code == 201, response.text
    return client.get(f"/campaigns/{response.json()['campaign_id']}").json()


def test_completed_and_nothing_private_in_logs(admin, customers, run_now, monkeypatch, caplog):
    caplog.set_level("DEBUG")
    monkeypatch.setattr(channel_client, "FAILURE_PROBABILITY", 0)
    campaign = create(admin)
    assert (campaign["status"], campaign["sent_count"], campaign["delivered_count"]) == ("completed", 1, 1)
    for private in ("secret3", "97463172", "Private text"):
        assert private not in caplog.text


def test_failed_when_no_message_arrives(admin, customers, run_now, monkeypatch):
    monkeypatch.setattr(channel_client, "FAILURE_PROBABILITY", 1)
    campaign = create(admin)
    assert (campaign["status"], campaign["failed_count"]) == ("failed", 1)


def test_failed_when_dispatch_crashes(admin, customers, run_now, monkeypatch):
    def crash(*args):
        raise RuntimeError("boom")

    monkeypatch.setattr(campaign_service, "personalize", crash)
    assert create(admin)["status"] == "failed"


def test_campaign_list_needs_the_same_queries_for_any_number(admin, db):
    def count_queries():
        queries = []
        listener = lambda *args: queries.append(args[2])  # noqa: E731
        event.listen(engine, "before_cursor_execute", listener)
        try:
            result = admin.get("/campaigns").json()
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(result), len(queries)

    db.add(Campaign(campaign_name="c"))
    db.commit()
    assert count_queries() == (1, 2)
    db.add_all([Campaign(campaign_name="c") for _ in range(20)])
    db.commit()
    assert count_queries() == (21, 2)


def test_sales_trend_is_per_day(admin, customers, db):
    for date, amount in (("2024-01-01 08:00:00", 10), ("2024-01-01 20:00:00", 5), ("2024-01-02 09:00:00", 7)):
        db.add(Order(customer_id=1, purchase_date=date, total_amount=amount, product_category="Books"))
    db.commit()
    assert admin.get("/analytics").json()["charts"]["sales_trend"] == [
        {"date": "2024-01-01", "revenue": 15}, {"date": "2024-01-02", "revenue": 7},
    ]
    assert len(admin.get("/orders", params={"search": "book"}).json()) == 3


def tool_call(name, **arguments):
    return {"role": "assistant", "tool_calls": [
        {"id": "1", "type": "function", "function": {"name": name, "arguments": json.dumps(arguments)}},
    ]}


def fake_llm(monkeypatch, answers):
    calls = []

    async def answer(messages, **kwargs):
        calls.append(messages[-1])
        return answers[min(len(calls), len(answers)) - 1]

    monkeypatch.setattr(ai_agent, "call_llm_with_fallback", answer)
    return calls


DRAFT = {"campaign_name": "Come back", "message_template": "Hi {name}", "channel": "auto", "days_inactive_min": 90}


def test_copilot_saves_a_draft_and_only_an_admin_launches_it(admin, customers, db, run_now, monkeypatch):
    monkeypatch.setattr(channel_client, "FAILURE_PROBABILITY", 0)
    fake_llm(monkeypatch, [tool_call("create_draft_campaign", **DRAFT), {"role": "assistant", "content": "Saved"}])
    assert admin.post("/chat", json={"message": "win them back"}).json() == {"response": "Saved"}
    campaign = db.query(Campaign).one()
    assert campaign.status == "draft" and db.query(CampaignEvent).count() == 0

    url = f"/campaigns/{campaign.campaign_id}/launch"
    assert admin.post(url).status_code == 200
    assert {e.customer_id for e in db.query(CampaignEvent)} == {3}  # the audience of the draft
    assert admin.post(url).status_code == 409
    assert admin.post("/campaigns/999/launch").status_code == 404


@pytest.mark.parametrize("tool, changes, message", [
    ("create_and_launch_campaign", {}, "Unknown tool"),
    ("launch_campaign", {}, "Unknown tool"),
    ("create_draft_campaign", {"segment": "nobody"}, "Unknown segment"),
    ("create_draft_campaign", {"gender": "Female"}, "gender"),
    ("create_draft_campaign", {"days_inactive_min": None}, "at least one filter"),
    ("create_draft_campaign", {"days_inactive_min": 5000}, "No customers"),
])
def test_copilot_tool_errors_create_nothing(customers, db, tool, changes, message):
    assert message in ai_agent.execute_tool(tool, {**DRAFT, **changes}, db)["error"]
    assert db.query(Campaign).count() == 0


def test_copilot_stops_after_6_steps(admin, customers, monkeypatch):
    calls = fake_llm(monkeypatch, [tool_call("preview_segment", segment="loyal")])
    response = admin.post("/chat", json={"message": "loop"})
    assert len(calls) == 6
    assert "stopped after 6 steps" in response.json()["response"]


@pytest.mark.parametrize("key", ["", "your_gemini_key_here"])
def test_copilot_without_key(admin, monkeypatch, key):
    monkeypatch.setenv("GEMINI_API_KEY", key)
    response = admin.post("/chat", json={"message": "hi"})
    assert response.status_code == 503
    assert "GEMINI_API_KEY or GROQ_API_KEY" in response.json()["detail"]


def test_mysql_can_create_all_tables():
    for table in Base.metadata.sorted_tables:
        CreateTable(table).compile(dialect=mysql.dialect())
