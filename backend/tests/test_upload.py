import io

import pandas as pd
import pytest

from models import Customer, Order

HEADER = "customer_id,name,email_addr,phone,channel_preference,segment,total_orders,total_spent,days_since_last_order\n"
ROW = "10,Ann,ann@mail.test,+911234567890,Email,Loyal,4,200,12\n"


def upload(client, path, content, name="data.csv"):
    if isinstance(content, str):
        content = content.encode()
    return client.post(path, files={"file": (name, content)})


def test_customers_come_from_the_uploaded_file(admin, db):
    response = upload(admin, "/ingest/customers", HEADER + ROW)
    assert response.status_code == 201, response.text
    assert (response.json()["added"], response.json()["skipped"]) == (1, 0)
    saved = db.query(Customer).one()
    assert (saved.customer_id, saved.name, saved.phone) == (10, "Ann", "+911234567890")
    assert (saved.segment, saved.channel_preference, saved.avg_order_value) == ("loyal", "email", 50)


def test_bad_and_repeated_customers_are_skipped_with_a_reason(admin):
    bad = "x,Bob,b@mail.test,1,email,new,1,1,1\n11,Cid,c@mail.test,1,email,new,many,1,1\n"
    body = upload(admin, "/ingest/customers", HEADER + ROW + ROW + bad).json()
    assert (body["added"], body["skipped"]) == (1, 3)
    assert body["skip_reasons"] == {
        "customer_id already exists": 1,
        "customer_id is not a valid number": 1,
        "total_orders is not a valid number": 1,
    }
    assert [r["row"] for r in body["skipped_rows"]] == [3, 4, 5]
    assert "mail.test" not in str(body)
    assert upload(admin, "/ingest/customers", HEADER + ROW).json()["added"] == 0


def test_excel_customers(admin):
    buffer = io.BytesIO()
    pd.read_csv(io.StringIO(HEADER + ROW)).to_excel(buffer, index=False)
    response = upload(admin, "/ingest/customers", buffer.getvalue(), "data.xlsx")
    assert response.status_code == 201, response.text
    assert response.json()["added"] == 1


def test_orders(admin, customers, db):
    text = (
        "customer_id,purchase_date,product_category,quantity,total_amount,returned\n"
        "1,2024-01-31 10:00:00,Books,2,50.5,1.0\n"
        "1,2024-01-31 10:00:00,Books,2,50.5,1.0\n"
        "99,2024-01-31,Books,1,10,\n"
        "2,yesterday,Books,1,10,\n"
    )
    body = upload(admin, "/ingest/orders", text).json()
    assert (body["added"], body["skipped"]) == (1, 3)
    assert set(body["skip_reasons"]) == {
        "order already exists", "customer_id does not exist",
        "purchase_date is not a date like 2024-01-31",
    }
    order = db.query(Order).one()
    assert (order.purchase_date, order.returned) == ("2024-01-31 10:00:00", True)
    assert upload(admin, "/ingest/orders", text).json()["added"] == 0
    assert len(admin.get("/orders").json()) == 1


@pytest.mark.parametrize("path", ["/ingest/customers", "/ingest/orders"])
@pytest.mark.parametrize("name, content, code, message", [
    ("data.txt", "a,b\n1,2\n", 415, "Only .csv and .xlsx"),
    ("data.csv", "", 400, "empty"),
    ("data.csv", "customer_id\n1\n", 400, "Missing columns"),
    ("data.csv", b"a,b\n\xff\xfe,1\n", 400, "UTF-8"),
    ("data.xlsx", "not a zip", 400, "could not be read"),
])
def test_bad_files(admin, path, name, content, code, message):
    response = upload(admin, path, content, name)
    assert response.status_code == code
    assert message in response.json()["detail"]


def test_header_without_rows(admin):
    assert "no data rows" in upload(admin, "/ingest/customers", HEADER).json()["detail"]


def test_too_large(admin, monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_MB", "1")
    response = upload(admin, "/ingest/customers", HEADER + "x" * 1024 * 1024)
    assert response.status_code == 413


def test_file_is_required(admin):
    assert admin.post("/ingest/customers").status_code == 422
