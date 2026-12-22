from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests_api_helpers import PASSWORD, World, login

pytestmark = pytest.mark.db


def test_login_refresh_logout(client: Any, world: World) -> None:
    r = client.post("/api/v1/auth/login", json={"email": world.admin_a, "password": PASSWORD})
    assert r.status_code == 200
    tokens = r.json()
    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == 15 * 60

    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200
    assert me.json()["memberships"][0]["role"] == "firm_admin"

    r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r2.status_code == 200
    rotated = r2.json()
    assert rotated["refresh_token"] != tokens["refresh_token"]

    # Reuso do token antigo revoga todas as sessões (inclusive a nova).
    reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert reuse.status_code == 401
    after = client.post("/api/v1/auth/refresh", json={"refresh_token": rotated["refresh_token"]})
    assert after.status_code == 401

    fresh = client.post(
        "/api/v1/auth/login", json={"email": world.admin_a, "password": PASSWORD}
    ).json()
    assert (
        client.post(
            "/api/v1/auth/logout", json={"refresh_token": fresh["refresh_token"]}
        ).status_code
        == 204
    )
    revoked = client.post("/api/v1/auth/refresh", json={"refresh_token": fresh["refresh_token"]})
    assert revoked.status_code == 401


def test_invalid_credentials_and_error_format(client: Any, world: World) -> None:
    r = client.post("/api/v1/auth/login", json={"email": world.admin_a, "password": "errada"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "invalid_credentials"
    unknown = client.post("/api/v1/auth/login", json={"email": "x@y.z", "password": "errada"})
    assert unknown.status_code == 401


def test_progressive_lockout(client: Any, world: World, owner_session: Session) -> None:
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"email": world.analyst_a, "password": "errada"})
    locked = client.post(
        "/api/v1/auth/login", json={"email": world.analyst_a, "password": PASSWORD}
    )
    assert locked.status_code == 423
    assert locked.json()["error"]["code"] == "account_locked"
    count = owner_session.execute(
        text("SELECT count(*) FROM audit_log WHERE action = 'auth.login_failed'")
    ).scalar_one()
    assert count == 5


def test_requires_token(client: Any, world: World) -> None:
    assert client.get("/api/v1/me").status_code == 401
    bad = client.get("/api/v1/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert bad.status_code == 401
    assert bad.json()["error"]["code"] == "unauthorized"


def test_demo_info(client: Any) -> None:
    info = client.get("/api/v1/auth/demo").json()
    assert info["enabled"] is True
    assert info["email"]


def test_security_headers(client: Any) -> None:
    r = client.get("/api/v1/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert "Strict-Transport-Security" in r.headers
    assert r.json()["database"] == "ok"


def test_login_audit_and_me_for_owner(client: Any, world: World) -> None:
    headers = login(client, world.owner_a1)
    me = client.get("/api/v1/me", headers=headers).json()
    assert me["memberships"][0]["role"] == "business_owner"
    assert me["memberships"][0]["firm_name"] == "Escritório A"
