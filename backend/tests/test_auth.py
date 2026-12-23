import re
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from config import env
from conftest import PASSWORDS
from main import app

ADMIN_ONLY = [
    ("/campaign/create", {}), ("/campaigns/1/launch", None), ("/receipt", {}), ("/chat", {}),
    ("/customers/1/reveal", {"field": "email"}), ("/ingest/customers", None), ("/ingest/orders", None),
    ("/agent/runs", None), ("/agent/runs/1/answer", {}), ("/agent/runs/1/check", {}), ("/agent/runs/1/continue", None),
    ("/agent/runs/1/cancel", None), ("/agent/plans/1/start", None), ("/agent/templates", {}), ("/agent/templates/1", {}),
    ("/agent/templates/1/copy", None), ("/agent/templates/1/archive", None),
]


def api_routes():
    """(method, path) of every route, read from the API description."""
    return {
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items() for method in methods
    }


def test_only_health_and_login_are_public(client):
    routes = api_routes()
    assert len(routes) >= 15
    public = set()
    for method, path in routes:
        url = path.replace("{customer_id}", "1").replace("{campaign_id}", "1")
        if client.request(method, url).status_code != 401:
            public.add((method, path))
    assert public == {("GET", "/"), ("POST", "/auth/login")}
    assert client.get("/docs").status_code == client.get("/openapi.json").status_code == 404


@pytest.mark.parametrize("role", ["admin", "viewer"])
def test_login(client, role):
    email = f"{role}@example.com"
    response = client.post("/auth/login", json={"email": email, "password": PASSWORDS[role]})
    assert response.status_code == 200
    assert response.json()["role"] == role
    token = response.json()["access_token"]
    assert client.get("/customers", headers={"Authorization": f"Bearer {token}"}).status_code == 200


@pytest.mark.parametrize("email, password", [
    ("admin@example.com", "wrong"), ("admin@example.com", "x" * 100),
    ("admin@example.com", PASSWORDS["viewer"]), ("nobody@example.com", PASSWORDS["admin"]),
])
def test_wrong_login(client, email, password):
    assert client.post("/auth/login", json={"email": email, "password": password}).status_code == 401


def make_token(secret=None, algorithm="HS256", **changes):
    claims = {
        "sub": "viewer@example.com", "role": "viewer",
        "exp": datetime.now(timezone.utc) + timedelta(hours=1), **changes,
    }
    return jwt.encode(claims, env("JWT_SECRET") if secret is None else secret, algorithm=algorithm)


def test_bad_tokens(client):
    def status(token):
        return client.get("/customers", headers={"Authorization": f"Bearer {token}"}).status_code

    assert status(make_token()) == 200
    assert status(make_token(secret="x" * 40)) == 401
    assert status(make_token(secret="", algorithm="none")) == 401
    assert status(make_token(exp=datetime.now(timezone.utc) - timedelta(seconds=1))) == 401
    assert status(make_token(role="admin")) == 401  # .env says viewer
    assert status(make_token(sub="removed@example.com")) == 401


@pytest.mark.parametrize("path, body", ADMIN_ONLY)
def test_viewer_cannot_change_anything(viewer, path, body):
    assert viewer.post(path, json=body).status_code == 403


def test_every_post_route_is_admin_only():
    posts = {path for method, path in api_routes() if method == "POST"} - {"/auth/login"}
    listed = {re.sub(r"/1(?=/|$)", "/{id}", path) for path, _ in ADMIN_ONLY}
    assert {re.sub(r"{\w+}", "{id}", p) for p in posts} == listed


@pytest.mark.parametrize("name, value", [("JWT_SECRET", ""), ("JWT_SECRET", "replace_me"), ("ADMIN_PASSWORD_HASH", "replace_me")])
def test_login_without_setup_is_a_clear_error(client, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    if name == "ADMIN_PASSWORD_HASH":
        monkeypatch.setenv("VIEWER_PASSWORD_HASH", value)
    response = client.post("/auth/login", json={"email": "admin@example.com", "password": PASSWORDS["admin"]})
    assert response.status_code == 503
    assert ".env" in response.json()["detail"]


def test_cors_allows_only_listed_origins(client):
    ok = client.get("/", headers={"Origin": "http://localhost:5173"})
    other = client.get("/", headers={"Origin": "https://evil.example"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in other.headers
