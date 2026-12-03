"""Settings screen endpoints: user management (super_admin only), own password and the audit log."""

from __future__ import annotations

from app.manage import create_user

from .conftest import API, ORIGIN, PASSWORD

NEW_PASSWORD = " ".join(["another", "long", "phrase"])
RESET = {"password": NEW_PASSWORD}


def _login(client, username: str, password: str = PASSWORD) -> int:
    creds = {"username": username, "password": password}
    return client.post(f"{API}/auth/login", json=creds).status_code


def _ids(client) -> dict[str, int]:
    return {u["username"]: u["id"] for u in client.get(f"{API}/users").json()}


def _second_client(first):
    from fastapi.testclient import TestClient

    return TestClient(first.app, headers={"Origin": ORIGIN})


def test_plain_user_cannot_manage_users_or_read_audit(app_client, db):
    create_user(db, "boss", PASSWORD, "super_admin")
    create_user(db, "worker", PASSWORD, "user")
    assert _login(app_client, "worker") == 200
    body = {"username": "mallory", "password": PASSWORD, "role": "super_admin"}
    assert app_client.get(f"{API}/users").status_code == 403
    assert app_client.post(f"{API}/users", json=body).status_code == 403
    assert app_client.put(f"{API}/users/1/role", json={"role": "user"}).status_code == 403
    assert app_client.put(f"{API}/users/1/password", json=RESET).status_code == 403
    assert app_client.delete(f"{API}/users/1").status_code == 403
    assert app_client.get(f"{API}/audit").status_code == 403


def test_admin_creates_changes_role_and_cannot_touch_self(logged_in):
    r = logged_in.post(f"{API}/users", json={"username": "boss2", "password": PASSWORD, "role": "super_admin"})
    assert r.status_code == 201 and r.json()["role"] == "super_admin"
    ids = _ids(logged_in)
    r = logged_in.put(f"{API}/users/{ids['boss2']}/role", json={"role": "user"})
    assert r.status_code == 200 and r.json()["role"] == "user"
    for r in (
        logged_in.put(f"{API}/users/{ids['alice']}/role", json={"role": "user"}),
        logged_in.put(f"{API}/users/{ids['alice']}/password", json=RESET),
        logged_in.delete(f"{API}/users/{ids['alice']}"),
    ):
        assert r.status_code == 409 and r.json()["code"] == "own_account"
    assert logged_in.put(f"{API}/users/9999/role", json={"role": "user"}).status_code == 404


def test_admin_reset_password_ends_sessions(logged_in, db):
    create_user(db, "worker", PASSWORD, "user")
    other = _second_client(logged_in)
    assert _login(other, "worker") == 200
    uid = _ids(logged_in)["worker"]
    assert logged_in.put(f"{API}/users/{uid}/password", json=RESET).status_code == 204
    assert other.get(f"{API}/auth/me").status_code == 401
    assert _login(other, "worker", NEW_PASSWORD) == 200


def test_change_own_password_keeps_this_session_only(logged_in):
    other = _second_client(logged_in)
    assert _login(other, "alice") == 200
    wrong = {"current_password": "not the password", "new_password": NEW_PASSWORD}
    r = logged_in.put(f"{API}/auth/password", json=wrong)
    assert r.status_code == 403 and r.json()["code"] == "wrong_password"
    right = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    assert logged_in.put(f"{API}/auth/password", json=right).status_code == 204
    assert logged_in.get(f"{API}/auth/me").status_code == 200
    assert other.get(f"{API}/auth/me").status_code == 401
    assert _login(other, "alice") == 401
    assert _login(other, "alice", NEW_PASSWORD) == 200


def test_audit_log_lists_actions_without_passwords(logged_in):
    logged_in.post(f"{API}/users", json={"username": "worker", "password": NEW_PASSWORD})
    r = logged_in.get(f"{API}/audit?limit=5")
    assert r.status_code == 200
    first = r.json()[0]
    assert first["action"] == "users.create" and first["username"] == "alice" and first["target"] == "worker"
    assert NEW_PASSWORD not in r.text
    assert logged_in.get(f"{API}/audit?limit=1000").status_code == 422
