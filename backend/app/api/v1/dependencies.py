"""Centralized FastAPI dependencies for cookie session extraction, CSRF, and RBAC."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Request, Response
from sqlalchemy.orm import Session

from app.config import AppSettings
from app.database import get_db_session
from app.security import (
    ActorContext,
    AuthenticatedSession,
    AuthorizationService,
    Permission,
    SessionService,
)

SESSION_COOKIE_NAME = "cyberinvest_session"


def get_settings(request: Request) -> AppSettings:
    """Return validated application settings from app state."""
    return request.app.state.settings


def set_session_cookie(response: Response, settings: AppSettings, raw_token: str) -> None:
    """Set HttpOnly, SameSite=Strict session cookie with restricted path."""
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=raw_token,
        max_age=settings.session_absolute_lifetime_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api",
    )


def clear_session_cookie(response: Response, settings: AppSettings) -> None:
    """Expire the session cookie on logout or invalidation."""
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/api",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )


def get_session_service(settings: AppSettings = Depends(get_settings)) -> SessionService:
    """Construct SessionService bound to current settings."""
    return SessionService(settings)


def get_authz_service() -> AuthorizationService:
    """Construct centralized AuthorizationService."""
    return AuthorizationService()


def get_authenticated_session(
    request: Request,
    db: Session = Depends(get_db_session),
    session_svc: SessionService = Depends(get_session_service),
) -> AuthenticatedSession:
    """Authenticate cookie session as qualifying user activity (blocks locked sessions)."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    auth_sess = session_svc.authenticate_token(
        db, raw_token, is_qualifying_activity=True, allow_locked=False
    )
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        session_svc.validate_csrf(auth_sess, request.headers.get("X-CSRF-Token"))
    return auth_sess


def get_authenticated_session_allow_locked(
    request: Request,
    db: Session = Depends(get_db_session),
    session_svc: SessionService = Depends(get_session_service),
) -> AuthenticatedSession:
    """Authenticate cookie session without advancing inactivity timer (polling/unlock/logout)."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    auth_sess = session_svc.authenticate_token(
        db, raw_token, is_qualifying_activity=False, allow_locked=True
    )
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        session_svc.validate_csrf(auth_sess, request.headers.get("X-CSRF-Token"))
    return auth_sess


def require_permission(permission: Permission) -> Callable[..., ActorContext]:
    """Return a FastAPI dependency enforcing deny-by-default RBAC for `permission`."""

    def _dependency(
        db: Session = Depends(get_db_session),
        auth_sess: AuthenticatedSession = Depends(get_authenticated_session),
        authz: AuthorizationService = Depends(get_authz_service),
    ) -> ActorContext:
        return authz.authorize(db, auth_sess.actor, permission)

    return _dependency
