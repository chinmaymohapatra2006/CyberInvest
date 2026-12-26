"""Login and unlock abuse-protection service (rate limiting & progressive lockout).

Purpose:
    Protects against brute-force, credential stuffing, and repeated failed
    attempts without leaking account existence or causing permanent DoS.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import AppSettings
from app.database.auth_models import AuthAttemptBucketModel, UserModel
from app.exceptions import RateLimitAppError


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class LoginAbuseProtectionService:
    """Persistent backend rate-limiting and temporary account lockout."""

    def __init__(self, settings: AppSettings) -> None:
        self._max_failures = settings.login_max_failures
        self._base_lockout_seconds = settings.login_lockout_seconds
        self._window_seconds = settings.login_rate_limit_window_seconds
        self._max_requests = settings.login_rate_limit_max_requests

    def check_and_increment_rate_limit(self, session: Session, source_key: str) -> None:
        """Enforce fixed-window rate limiting per source key (e.g., client IP)."""
        now = datetime.now(UTC)
        bucket_id = f"rate:{source_key[:96]}"
        bucket = session.execute(
            select(AuthAttemptBucketModel).where(AuthAttemptBucketModel.bucket_key == bucket_id)
        ).scalar_one_or_none()

        if bucket is None:
            session.add(
                AuthAttemptBucketModel(
                    bucket_key=bucket_id,
                    attempt_count=1,
                    window_started_at=now,
                    blocked_until=None,
                )
            )
            session.flush()
            return

        if bucket.blocked_until is not None and _as_utc(bucket.blocked_until) > now:
            raise RateLimitAppError()

        window_age = (now - _as_utc(bucket.window_started_at)).total_seconds()
        if window_age > self._window_seconds:
            bucket.attempt_count = 1
            bucket.window_started_at = now
            bucket.blocked_until = None
        else:
            bucket.attempt_count += 1
            if bucket.attempt_count > self._max_requests:
                bucket.blocked_until = now + timedelta(seconds=self._window_seconds)
                session.flush()
                raise RateLimitAppError()
        session.flush()

    def is_account_locked(self, user: UserModel) -> bool:
        """Return True if account is currently inside a temporary lockout window."""
        if user.locked_until is None:
            return False
        return _as_utc(user.locked_until) > datetime.now(UTC)

    def record_failed_attempt(self, session: Session, user: UserModel) -> bool:
        """Increment failure count; apply temporary progressive lockout when threshold hit.

        Returns True if this failure triggered or extended a temporary lockout.
        """
        now = datetime.now(UTC)
        user.failed_login_count += 1
        triggered_lock = False
        if user.failed_login_count >= self._max_failures:
            # Progressive multiplier capped at 4x base lockout (never permanent DoS).
            overage = user.failed_login_count - self._max_failures
            multiplier = min(2**overage, 4)
            user.locked_until = now + timedelta(
                seconds=self._base_lockout_seconds * multiplier
            )
            triggered_lock = True
        session.flush()
        return triggered_lock

    def reset_failures(self, session: Session, user: UserModel) -> None:
        """Clear failure counters on successful authentication or Admin recovery."""
        user.failed_login_count = 0
        user.locked_until = None
        session.flush()
