"""Authentication, bootstrap, session-status, unlock, and password-change endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    SESSION_COOKIE_NAME,
    clear_session_cookie,
    get_authenticated_session,
    get_authenticated_session_allow_locked,
    get_settings,
    set_session_cookie,
)
from app.config import AppSettings
from app.database import get_db_session
from app.schemas.auth import (
    AuthenticatedUserDTO,
    BootstrapAdminRequest,
    BootstrapStatusResponse,
    ChangePasswordRequest,
    LoginRequest,
    SessionStatusResponse,
    UnlockRequest,
)
from app.security import AuthenticatedSession, AuthService, BootstrapService

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_dto(actor_or_sess: AuthenticatedSession) -> AuthenticatedUserDTO:
    actor = actor_or_sess.actor
    return AuthenticatedUserDTO(
        user_id=actor.user_id,
        username=actor.username,
        display_name=actor.display_name,
        role=actor.role,
        must_change_password=actor.must_change_password,
    )


@router.get("/bootstrap-status", response_model=BootstrapStatusResponse)
def read_bootstrap_status(
    db: Session = Depends(get_db_session),
    settings: AppSettings = Depends(get_settings),
) -> BootstrapStatusResponse:
    """Return whether initial Administrator setup is required."""
    svc = BootstrapService(settings)
    return BootstrapStatusResponse(bootstrap_required=svc.is_bootstrap_required(db))


@router.post("/bootstrap", response_model=BootstrapStatusResponse, status_code=201)
def bootstrap_initial_admin(
    payload: BootstrapAdminRequest,
    db: Session = Depends(get_db_session),
    settings: AppSettings = Depends(get_settings),
) -> BootstrapStatusResponse:
    """Create initial Admin once using explicit configured setup token."""
    svc = BootstrapService(settings)
    svc.verify_http_bootstrap_token(payload.setup_token)
    svc.bootstrap_initial_admin(
        db,
        username=payload.username,
        display_name=payload.display_name,
        password=payload.password,
        channel="HTTP_SETUP_TOKEN",
    )
    return BootstrapStatusResponse(bootstrap_required=False)


@router.post("/login", response_model=SessionStatusResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    settings: AppSettings = Depends(get_settings),
) -> SessionStatusResponse:
    """Authenticate local account and set HttpOnly, SameSite=Strict session cookie."""
    auth_svc = AuthService(settings)
    source_key = request.client.host if request.client else "127.0.0.1"
    existing_cookie = request.cookies.get(SESSION_COOKIE_NAME)

    outcome = auth_svc.login(
        db,
        username=payload.username,
        password=payload.password,
        source_key=source_key,
        existing_cookie_token=existing_cookie,
    )
    set_session_cookie(response, settings, outcome.issued_session.raw_token)
    return SessionStatusResponse(
        authenticated=True,
        is_locked=False,
        user=AuthenticatedUserDTO(
            user_id=outcome.actor.user_id,
            username=outcome.actor.username,
            display_name=outcome.actor.display_name,
            role=outcome.actor.role,
            must_change_password=outcome.actor.must_change_password,
        ),
        csrf_token=outcome.issued_session.raw_csrf_token,
        last_activity_at=outcome.issued_session.issued_at,
        expires_at=outcome.issued_session.expires_at,
        inactivity_lock_seconds=settings.session_inactivity_lock_seconds,
    )


@router.get("/session", response_model=SessionStatusResponse)
def get_session_status(
    db: Session = Depends(get_db_session),
    auth_sess: AuthenticatedSession = Depends(get_authenticated_session_allow_locked),
    settings: AppSettings = Depends(get_settings),
) -> SessionStatusResponse:
    """Polling-safe session status check; does NOT extend inactivity timer."""
    from app.security import SessionService

    refreshed_csrf = SessionService(settings).refresh_csrf_token(db, auth_sess.session_id)
    return SessionStatusResponse(
        authenticated=True,
        is_locked=auth_sess.is_locked,
        user=_to_user_dto(auth_sess),
        csrf_token=refreshed_csrf,
        last_activity_at=auth_sess.last_activity_at,
        expires_at=auth_sess.expires_at,
        inactivity_lock_seconds=settings.session_inactivity_lock_seconds,
    )


@router.post("/unlock", response_model=SessionStatusResponse)
def unlock_session(
    payload: UnlockRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    auth_sess: AuthenticatedSession = Depends(get_authenticated_session_allow_locked),
    settings: AppSettings = Depends(get_settings),
) -> SessionStatusResponse:
    """Re-authenticate password to unlock an inactivity-locked session."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME) or ""
    source_key = request.client.host if request.client else "127.0.0.1"
    auth_svc = AuthService(settings)
    outcome = auth_svc.unlock(
        db,
        raw_token=raw_token,
        password=payload.password,
        source_key=source_key,
    )
    set_session_cookie(response, settings, outcome.issued_session.raw_token)
    return SessionStatusResponse(
        authenticated=True,
        is_locked=False,
        user=AuthenticatedUserDTO(
            user_id=outcome.actor.user_id,
            username=outcome.actor.username,
            display_name=outcome.actor.display_name,
            role=outcome.actor.role,
            must_change_password=outcome.actor.must_change_password,
        ),
        csrf_token=outcome.issued_session.raw_csrf_token,
        last_activity_at=outcome.issued_session.issued_at,
        expires_at=outcome.issued_session.expires_at,
        inactivity_lock_seconds=settings.session_inactivity_lock_seconds,
    )


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),
    _auth_sess: AuthenticatedSession = Depends(get_authenticated_session_allow_locked),
    settings: AppSettings = Depends(get_settings),
) -> None:
    """Revoke current server session and clear cookie."""
    raw_token = request.cookies.get(SESSION_COOKIE_NAME) or ""
    AuthService(settings).logout(db, raw_token)
    clear_session_cookie(response, settings)


@router.post("/change-password", response_model=SessionStatusResponse)
def change_own_password(
    payload: ChangePasswordRequest,
    response: Response,
    db: Session = Depends(get_db_session),
    auth_sess: AuthenticatedSession = Depends(get_authenticated_session),
    settings: AppSettings = Depends(get_settings),
) -> SessionStatusResponse:
    """Change current user's password and rotate sessions."""
    auth_svc = AuthService(settings)
    issued = auth_svc.change_own_password(
        db,
        actor=auth_sess.actor,
        current_password=payload.current_password,
        new_password=payload.new_password,
    )
    set_session_cookie(response, settings, issued.raw_token)
    return SessionStatusResponse(
        authenticated=True,
        is_locked=False,
        user=AuthenticatedUserDTO(
            user_id=auth_sess.actor.user_id,
            username=auth_sess.actor.username,
            display_name=auth_sess.actor.display_name,
            role=auth_sess.actor.role,
            must_change_password=False,
        ),
        csrf_token=issued.raw_csrf_token,
        last_activity_at=issued.issued_at,
        expires_at=issued.expires_at,
        inactivity_lock_seconds=settings.session_inactivity_lock_seconds,
    )
