"""argon2id hashing and the migration from legacy scrypt hashes."""

from __future__ import annotations

import base64
import hashlib
import secrets

from fastapi.testclient import TestClient

from app.core.security import hash_password, needs_rehash, verify_password
from app.repositories import users as users_repo
from tests.conftest import API, ORIGIN, PASSWORD


def legacy_scrypt_hash(password: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = 2**14, 8, 1
    dk = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=64 * 1024 * 1024)

    def b64(raw: bytes) -> str:
        return base64.b64encode(raw).decode()

    return f"scrypt${n}${r}${p}${b64(salt)}${b64(dk)}"


def login(client):
    body = {"username": "alice", "password": PASSWORD}
    return client.post(f"{API}/auth/login", json=body)


def test_new_hashes_are_argon2id_with_prefix():
    h = hash_password("a long enough pass")
    assert h.startswith("$argon2id$") and "a long enough pass" not in h
    assert verify_password("a long enough pass", h) and not verify_password("other", h)
    assert not needs_rehash(h)


def test_legacy_scrypt_still_verifies_and_needs_rehash():
    h = legacy_scrypt_hash("old password value")
    assert verify_password("old password value", h) and not verify_password("nope", h)
    assert needs_rehash(h)


def test_garbage_hashes_never_verify():
    for bad in ("", "plain", "$argon2id$broken", "scrypt$1$2", "$2b$12$abc"):
        assert not verify_password("x", bad)


def test_login_upgrades_scrypt_hash_to_argon2(app_client, db):
    with db.transaction() as conn:
        users_repo.create_user(conn, "alice", legacy_scrypt_hash(PASSWORD))
    c = TestClient(app_client.app, headers={"Origin": ORIGIN})
    assert login(c).status_code == 200
    with db.read() as conn:
        stored = users_repo.get_by_username(conn, "alice")["password_hash"]
    assert stored.startswith("$argon2id$") and verify_password(PASSWORD, stored)
    assert login(c).status_code == 200


def test_hash_gate_caps_concurrent_operations():
    import threading
    import time

    from app.core import security

    gate = security.HashGate(concurrency=2, wait_seconds=10)
    state = {"running": 0, "peak": 0}
    lock = threading.Lock()

    def work():
        with gate.slot():
            with lock:
                state["running"] += 1
                state["peak"] = max(state["peak"], state["running"])
            time.sleep(0.05)
            with lock:
                state["running"] -= 1

    threads = [threading.Thread(target=work) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert state["peak"] == 2


def test_saturated_gate_gives_429_rate_limited_without_leaking(app_client, db, monkeypatch):
    from app.core import security
    from app.manage import create_user

    create_user(db, "alice", PASSWORD)
    gate = security.HashGate(concurrency=1, wait_seconds=0.05)
    monkeypatch.setattr(security, "_gate", gate)
    with gate.slot():  # every slot is busy
        r = login(app_client)
        other = app_client.post(f"{API}/auth/login", json={"username": "ghost", "password": "wrong wrong wrong"})
    assert r.status_code == other.status_code == 429
    assert r.json() == other.json() and r.json()["code"] == "rate_limited"
    assert "set-cookie" not in r.headers and r.headers["retry-after"]
    assert login(app_client).status_code == 200  # recovers once a slot is free
    with db.read() as conn:  # a saturated attempt is not counted as a failed login
        assert conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'auth.login_failed'").fetchone()[0] == 0


def test_argon2_parameters_are_pinned_at_library_defaults():
    from argon2 import DEFAULT_MEMORY_COST, DEFAULT_PARALLELISM, DEFAULT_TIME_COST

    from app.core import security

    assert (security.ARGON2_TIME_COST, security.ARGON2_MEMORY_KIB, security.ARGON2_PARALLELISM) == (
        DEFAULT_TIME_COST,
        DEFAULT_MEMORY_COST,
        DEFAULT_PARALLELISM,
    )


def test_failed_login_does_not_rehash(app_client, db):
    legacy = legacy_scrypt_hash(PASSWORD)
    with db.transaction() as conn:
        users_repo.create_user(conn, "alice", legacy)
    c = TestClient(app_client.app, headers={"Origin": ORIGIN})
    assert c.post(f"{API}/auth/login", json={"username": "alice", "password": "wrong wrong wrong"}).status_code == 401
    with db.read() as conn:
        assert users_repo.get_by_username(conn, "alice")["password_hash"] == legacy
