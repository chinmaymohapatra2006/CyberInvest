"""Username normalization, password policy, and Argon2id hashing.

Purpose:
    Centralizes username validation, password strength rules (without silent
    truncation), and constant-time Argon2id hashing/verification.
"""

from __future__ import annotations

import re

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.exceptions import ValidationAppError

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,63}$")
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256
PASSPHRASE_LENGTH = 20

# Precomputed Argon2id dummy hash for unknown-username timing equalization.
_DUMMY_ARGON2_PH = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)
_DUMMY_HASH = _DUMMY_ARGON2_PH.hash("CyberInvestDummyConstantTimeBaseline!2026")


def normalize_username(raw_username: str) -> str:
    """Normalize username to lowercase trimmed form and enforce character/length policy."""
    normalized = raw_username.strip().lower()
    if not USERNAME_RE.match(normalized):
        raise ValidationAppError(
            "Username must be 3-64 characters using lowercase letters, digits, '.', '_' or '-'."
        )
    return normalized


def validate_password_policy(password: str, username: str | None = None) -> None:
    """Enforce password length, passphrase support, and complexity without truncation."""
    if not password or password.strip() == "":
        raise ValidationAppError("Password cannot be empty or whitespace-only.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValidationAppError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValidationAppError(
            f"Password must not exceed {MAX_PASSWORD_LENGTH} characters."
        )
    if username:
        norm_user = username.strip().lower()
        if norm_user and norm_user in password.lower():
            raise ValidationAppError("Password must not contain the username.")

    # Long passphrases (>= 20 chars) with at least 2 character classes are accepted;
    # shorter passwords (12-19 chars) require at least 3 character classes.
    has_lower = any(c.islower() for c in password)
    has_upper = any(c.isupper() for c in password)
    has_digit = any(c.isdigit() for c in password)
    has_symbol = any(not c.isalnum() and not c.isspace() for c in password)
    classes = sum((has_lower, has_upper, has_digit, has_symbol))

    if len(password) >= PASSPHRASE_LENGTH:
        if classes < 2 and len(password.split()) < 3:
            raise ValidationAppError(
                "Long passphrases must include multiple words or at least two character types."
            )
    elif classes < 3:
        raise ValidationAppError(
            "Passwords under 20 characters must include at least three of: "
            "lowercase, uppercase, digits, and symbols."
        )


class PasswordService:
    """Argon2id password hashing and constant-time verification service."""

    def __init__(
        self,
        *,
        time_cost: int = 3,
        memory_cost: int = 65536,
        parallelism: int = 4,
    ) -> None:
        self._hasher = PasswordHasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )

    def hash_password(self, password: str) -> str:
        """Hash a validated password with Argon2id."""
        return self._hasher.hash(password)

    def verify_password(self, stored_hash: str, candidate_password: str) -> bool:
        """Verify candidate password in constant time; handle malformed hashes safely."""
        if not stored_hash or not candidate_password:
            return False
        if len(candidate_password) > MAX_PASSWORD_LENGTH:
            return False
        try:
            return bool(self._hasher.verify(stored_hash, candidate_password))
        except (VerifyMismatchError, InvalidHashError, VerificationError):
            return False

    def needs_rehash(self, stored_hash: str) -> bool:
        """Return True when stored hash parameters lag behind current policy."""
        try:
            return bool(self._hasher.check_needs_rehash(stored_hash))
        except InvalidHashError:
            return False

    def dummy_verify(self, candidate_password: str) -> None:
        """Perform a constant-cost Argon2id verification to equalize unknown-user latency."""
        self.verify_password(_DUMMY_HASH, candidate_password[:MAX_PASSWORD_LENGTH] or "x")
