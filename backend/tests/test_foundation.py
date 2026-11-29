import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AuthSession, User
from app.main import app

AUTH = "/api/v1/auth/"
PROJECTS = "/api/v1/projects"
COOKIE = "researchos_refresh"


def credentials(account):
    return {k: account[k] for k in ("email", "password")}


def signed_in(client, account):
    assert client.post(AUTH + "register", json=account).status_code == 201
    response = client.post(AUTH + "login", json=credentials(account))
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_registration_and_duplicate_email(client, engine, account):
    response = client.post(AUTH + "register", json=account)
    assert response.status_code == 201
    user = response.json()
    assert user["full_name"] == account["full_name"]
    assert user["is_active"] and not user["is_verified"]
    assert "password" not in response.text
    with Session(engine) as db:
        assert db.scalar(select(User.hashed_password)).startswith("$argon2id$")
    assert (
        client.post(
            AUTH + "register", json={**account, "email": account["email"].upper()}
        ).status_code
        == 409
    )


def test_registration_validation_redacts_input(client, account):
    response = client.post(
        AUTH + "register", json={**account, "password": "too-short", "full_name": " "}
    )
    assert response.status_code == 422
    assert "too-short" not in response.text


def test_valid_login_and_me(client, account):
    header = signed_in(client, account)
    response = client.get(AUTH + "me", headers=header)
    assert response.status_code == 200 and response.json()["email"] == account["email"]
    assert "hashed_password" not in response.text


def test_invalid_login(client, account):
    client.post(AUTH + "register", json=account)
    for email in (account["email"], "unregistered@example.org"):
        response = client.post(
            AUTH + "login", json={"email": email, "password": "incorrect"}
        )
        assert response.status_code == 401


@pytest.mark.parametrize("path", [AUTH + "me", PROJECTS])
def test_protected_routes(client, path):
    assert client.get(path).status_code == 401
    assert (
        client.get(path, headers={"Authorization": "Bearer invalid"}).status_code == 401
    )


def test_rotation_and_logout(client, engine, account):
    first = signed_in(client, account)
    old_cookie = client.cookies[COOKIE]
    response = client.post(AUTH + "refresh")
    assert response.status_code == 200
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=strict" in response.headers["set-cookie"].lower()
    assert "path=/api/v1/auth" in response.headers["set-cookie"].lower()
    assert old_cookie != client.cookies[COOKIE]
    with Session(engine) as db:
        assert db.scalar(select(AuthSession.refresh_digest)) not in [
            old_cookie,
            client.cookies[COOKIE],
        ]
    new_cookie = client.cookies[COOKIE]
    assert (
        client.post(
            AUTH + "refresh", headers={"Cookie": f"{COOKIE}={old_cookie}"}
        ).status_code
        == 401
    )
    assert client.post(AUTH + "logout").status_code == 204
    assert COOKIE not in client.cookies
    assert client.get(AUTH + "me", headers=first).status_code == 401
    assert (
        client.post(
            AUTH + "refresh", headers={"Cookie": f"{COOKIE}={new_cookie}"}
        ).status_code
        == 401
    )
    assert client.post(AUTH + "logout").status_code == 204


def test_cookie_request_header(client, account):
    signed_in(client, account)
    for endpoint in ("refresh", "logout"):
        assert (
            client.post(
                AUTH + endpoint, headers={"X-ResearchOS-Request": ""}
            ).status_code
            == 403
        )


def test_concurrent_refresh_can_only_use_cookie_once(client, account):
    signed_in(client, account)
    headers = {
        "X-ResearchOS-Request": "1",
        "Cookie": f"{COOKIE}={client.cookies[COOKIE]}",
    }
    barrier = Barrier(2)

    def refresh():
        with TestClient(app, base_url="https://testserver") as http:
            barrier.wait(timeout=10)
            return http.post(AUTH + "refresh", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(refresh) for _ in range(2)]
        assert sorted(request.result() for request in requests) == [200, 401]


def test_expired_tokens_and_inactive_account(client, engine, account):
    header = signed_in(client, account)
    original = jwt.decode(
        header["Authorization"][7:],
        settings().jwt_secret.get_secret_value(),
        algorithms=["HS256"],
    )
    original.update(iat=int(time.time()) - 120, exp=int(time.time()) - 60)
    expired = jwt.encode(
        original, settings().jwt_secret.get_secret_value(), algorithm="HS256"
    )
    assert (
        client.get(
            AUTH + "me", headers={"Authorization": f"Bearer {expired}"}
        ).status_code
        == 401
    )
    assert client.post(AUTH + "refresh").status_code == 200
    with engine.begin() as conn:
        conn.execute(
            update(AuthSession).values(expires_at=datetime.now(UTC) - timedelta(days=1))
        )
    assert client.post(AUTH + "refresh").status_code == 401
    with engine.begin() as conn:
        conn.execute(update(User).values(is_active=False))
    assert client.post(AUTH + "login", json=credentials(account)).status_code == 401


def test_project_crud(client, account):
    header = signed_in(client, account)
    assert client.get(PROJECTS, headers=header).json() == []
    response = client.post(PROJECTS, headers=header, json={"name": "  Field notes  "})
    assert response.status_code == 201
    project = response.json()
    assert project["name"] == "Field notes" and project["description"] == ""
    path = PROJECTS + "/" + project["id"]
    assert client.get(path, headers=header).json() == project
    assert client.get(PROJECTS, headers=header).json() == [project]
    changed = client.patch(path, headers=header, json={"description": "Observations"})
    assert changed.status_code == 200 and changed.json()["name"] == project["name"]
    assert changed.json()["description"] == "Observations"
    for invalid in (
        {"name": " "},
        {"description": None},
        {},
        {"owner_id": str(uuid4())},
    ):
        assert client.patch(path, headers=header, json=invalid).status_code == 422
    assert client.delete(path, headers=header).status_code == 204
    assert client.get(path, headers=header).status_code == 404


def test_project_ownership(client, account):
    owner = signed_in(client, account)
    project = client.post(PROJECTS, headers=owner, json={"name": "Owner only"}).json()
    other = signed_in(client, {**account, "email": "second@example.org"})
    path = PROJECTS + "/" + project["id"]
    assert client.get(PROJECTS, headers=other).json() == []
    assert client.get(path, headers=other).status_code == 404
    assert (
        client.patch(path, headers=other, json={"name": "Updated"}).status_code == 404
    )
    assert client.delete(path, headers=other).status_code == 404
    assert client.get(path, headers=owner).json()["name"] == "Owner only"


@pytest.mark.parametrize("path", ["/health", "/api/v1/health"])
def test_health(client, path):
    assert client.get(path).json() == {"status": "ok"}
