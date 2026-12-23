import logging

import pytest

from models import AuditLog
from services.privacy import HideQueryString, mask_email, mask_phone


def test_masks():
    assert mask_email("john@gmail.com") == "j***@gmail.com"
    assert mask_email("broken") == mask_phone("123") == "***"
    assert mask_phone("+919746317213") == "********13"
    assert mask_email(None) is None and mask_phone(None) is None


@pytest.mark.parametrize("role", ["admin", "viewer"])
def test_contacts_are_masked_for_everyone(request, customers, role):
    client = request.getfixturevalue(role)
    for path in ("/customers", "/customers/1", "/campaigns", "/campaign-events", "/analytics", "/orders"):
        text = client.get(path).text
        assert "secret" not in text and "9746317" not in text, path
    assert client.get("/customers/1").json()["email_addr"] == "s***@mail.test"


@pytest.mark.parametrize("field, value", [("email", "secret1@mail.test"), ("phone", "+919746317201")])
def test_admin_reveal_writes_audit_log(admin, customers, db, field, value):
    response = admin.post("/customers/1/reveal", json={"field": field})
    assert response.json() == {"customer_id": 1, "field": field, "value": value}
    row = db.query(AuditLog).one()
    assert (row.actor_email, row.actor_role, row.action) == ("admin@example.com", "admin", "reveal_contact")
    assert (row.customer_id, row.field) == (1, field)
    assert row.created_at is not None


def test_no_reveal_without_audit_log(admin, customers, db):
    AuditLog.__table__.drop(db.get_bind())
    with pytest.raises(Exception, match="audit_logs") as error:
        admin.post("/customers/1/reveal", json={"field": "email"})
    assert "secret1" not in str(error.value) and "admin@example.com" not in str(error.value)


def test_viewer_cannot_reveal(viewer, customers, db):
    assert viewer.post("/customers/1/reveal", json={"field": "email"}).status_code == 403
    assert db.query(AuditLog).count() == 0


@pytest.mark.parametrize("search", ["secret1@mail.test", "secret1", "97463172"])
def test_only_admin_can_search_by_contact(admin, viewer, customers, search):
    assert viewer.get("/customers", params={"search": search}).json() == []
    assert len(admin.get("/customers", params={"search": search}).json()) >= 1


def test_viewer_can_search_by_name(viewer, customers):
    assert len(viewer.get("/customers", params={"search": "person 2"}).json()) == 1


def test_access_log_hides_the_search_text():
    args = ("127.0.0.1:1", "GET", "/customers?search=secret1%40mail.test", "1.1", 200)
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d', args, None)
    HideQueryString().filter(record)
    assert record.getMessage() == '127.0.0.1:1 - "GET /customers HTTP/1.1" 200'
