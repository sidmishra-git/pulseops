"""Passwords and random tokens."""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

# Argon2id is slow and memory hungry on purpose, which makes guessing passwords expensive.
# These are the minimum values recommended by OWASP, small enough for a free server.
_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)

# Used when the email does not exist, so a failed login takes the same time either way.
_DUMMY_HASH = _hasher.hash("a-password-that-no-account-uses")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def new_token() -> str:
    """A long random string that cannot be guessed."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """We store this hash, never the token. A stolen database gives no usable links.

    A fast hash is fine here (unlike passwords) because tokens are long and random.
    """
    return hashlib.sha256(token.encode()).hexdigest()


def constant_time_equals(left: str, right: str) -> bool:
    return secrets.compare_digest(left.encode(), right.encode())
