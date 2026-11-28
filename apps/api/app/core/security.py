"""Password hashing and session tokens.

New hashes are argon2id (argon2-cffi defaults, PHC string "$argon2id$..."). Older hashes in the
self-describing "scrypt$..." format (stdlib) still verify and are upgraded to argon2id on the next
successful login (see needs_rehash).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_ARGON2 = PasswordHasher()  # argon2id with the library's current recommended parameters

# Legacy scrypt parameters (verification of old hashes only).
_MAXMEM = 64 * 1024 * 1024


def hash_password(password: str) -> str:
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
            return _ARGON2.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False
    if stored.startswith("scrypt$"):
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
