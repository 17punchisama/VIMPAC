"""Password hashing and session tokens.

New hashes are argon2id (PHC string "$argon2id$..."). Older hashes in the self-describing "scrypt$..."
format (stdlib) still verify and are upgraded to argon2id on the next successful login (see needs_rehash).

Memory: one argon2id operation allocates ARGON2_MEMORY_KIB (64 MiB). The number of operations running at
once is capped (HashGate), so N parallel logins cannot allocate N x 64 MiB on a Pi. When the gate stays
full for `wait_seconds`, HashingBusy is raised and the API answers with the existing 429 rate_limited.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# Parameters are pinned to the argon2-cffi 25.x defaults (same values, so existing hashes stay valid and a
# library upgrade cannot silently change them). They are NOT weakened: measure on the Pi before changing
# (docs/hardware-checklist.md).
ARGON2_TIME_COST = 3
ARGON2_MEMORY_KIB = 64 * 1024
ARGON2_PARALLELISM = 4
_ARGON2 = PasswordHasher(time_cost=ARGON2_TIME_COST, memory_cost=ARGON2_MEMORY_KIB, parallelism=ARGON2_PARALLELISM)


class HashingBusy(Exception):
    """Too many password hash/verify operations are running; try again later."""


class HashGate:
    """Caps concurrent hash/verify operations. Waiters block (in a worker thread) up to `wait_seconds`."""

    def __init__(self, concurrency: int = 2, wait_seconds: float = 3.0) -> None:
        self.concurrency = max(1, concurrency)
        self.wait_seconds = wait_seconds
        self._sem = threading.BoundedSemaphore(self.concurrency)

    @contextmanager
    def slot(self) -> Iterator[None]:
        if not self._sem.acquire(timeout=self.wait_seconds):
            raise HashingBusy()
        try:
            yield
        finally:
            self._sem.release()


_gate = HashGate()


def configure_gate(concurrency: int, wait_seconds: float) -> None:
    global _gate  # noqa: PLW0603 - process-wide cap by design
    _gate = HashGate(concurrency, wait_seconds)


# Legacy scrypt parameters (verification of old hashes only).
_MAXMEM = 64 * 1024 * 1024


def hash_password(password: str) -> str:
    with _gate.slot():
        return _ARGON2.hash(password)


def _verify_scrypt(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(dk_b64)
        dk = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected), maxmem=_MAXMEM
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk, expected)


def verify_password(password: str, stored: str) -> bool:
    if stored.startswith("$argon2"):
        try:
            with _gate.slot():
                return _ARGON2.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False
    if stored.startswith("scrypt$"):
        with _gate.slot():
            return _verify_scrypt(password, stored)
    return False


def needs_rehash(stored: str) -> bool:
    """True for legacy scrypt hashes and for argon2 hashes made with outdated parameters."""
    if stored.startswith("$argon2"):
        try:
            return _ARGON2.check_needs_rehash(stored)
        except InvalidHashError:
            return True
    return True


# Verified against when the username does not exist, so response time does not reveal valid usernames.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def new_session_id() -> str:
    return secrets.token_urlsafe(32)


def hash_session_id(session_id: str) -> str:
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()
