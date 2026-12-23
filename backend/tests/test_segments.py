import pytest

from agent.copilot import Turn
from models import Campaign
from services import campaign_service

PAYLOAD = {"campaign_name": "Test", "channel": "email", "message": "Hi {name}, 10% off"}


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(campaign_service, "start_dispatch", lambda campaign, ids: calls.append(ids))
    return calls


@pytest.mark.parametrize("segment", ["does_not_exist", "%", "_", " "])
def test_unknown_segment_is_an_error(admin, customers, db, launched, segment):
    response = admin.post("/campaign/create", json={**PAYLOAD, "segment": segment})
    assert response.status_code == 400
    assert "Unknown segment" in response.json()["detail"]
    assert admin.get("/customers", params={"segment": segment}).status_code == 400
    assert launched == [] and db.query(Campaign).count() == 0


def test_segment_without_customers_is_an_error(admin, customers, launched):
    response = admin.post("/campaign/create", json={**PAYLOAD, "segment": "vip_customers"})
    assert response.status_code == 400
    assert launched == []


@pytest.mark.parametrize("segment, ids", [("inactive_customers", [3]), ("Churned", [3]), ("loyal", [1])])
def test_known_segment_targets_only_its_customers(admin, customers, launched, segment, ids):
    assert admin.post("/campaign/create", json={**PAYLOAD, "segment": segment}).status_code == 201
    assert launched == [ids]


def test_inactive_is_more_than_90_days_everywhere(admin, customers):
    """The customers have 89, 90 and 91 days, so exactly one is inactive."""
    assert admin.get("/analytics").json()["kpis"]["inactive_customers"] == 1
    assert len(admin.get("/customers", params={"segment": "inactive_customers"}).json()) == 1
    assert len(admin.get("/customers", params={"days_inactive_min": 90}).json()) == 1
    turn = Turn([], [], "admin")
    turn.use("count_shop_customers", '{"days_inactive_min": 90}')
    assert turn.parts[0].startswith("**1 customer**")
