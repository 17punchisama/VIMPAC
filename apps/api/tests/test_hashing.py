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
    assert c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD}).status_code == 200
    with db.read() as conn:
        stored = users_repo.get_by_username(conn, "alice")["password_hash"]
    assert stored.startswith("$argon2id$") and verify_password(PASSWORD, stored)
    assert c.post(f"{API}/auth/login", json={"username": "alice", "password": PASSWORD}).status_code == 200


def test_failed_login_does_not_rehash(app_client, db):
    legacy = legacy_scrypt_hash(PASSWORD)
    with db.transaction() as conn:
        users_repo.create_user(conn, "alice", legacy)
    c = TestClient(app_client.app, headers={"Origin": ORIGIN})
    assert c.post(f"{API}/auth/login", json={"username": "alice", "password": "wrong wrong wrong"}).status_code == 401
    with db.read() as conn:
        assert users_repo.get_by_username(conn, "alice")["password_hash"] == legacy
