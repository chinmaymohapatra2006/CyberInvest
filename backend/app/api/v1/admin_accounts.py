"""Admin-only account-management API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.accounts import AccountManagementService, AccountSummaryView
from app.api.v1.dependencies import get_settings, require_permission
from app.config import AppSettings
from app.database import get_db_session
from app.schemas.auth import (
    AccountDetailResponse,
    AccountSummaryDTO,
    AdminReauthRequest,
    AdminResetPasswordRequest,
    AuditEventDTO,
    ChangeRoleRequest,
    CreateAccountRequest,
)
from app.security import ActorContext, Permission, Role

router = APIRouter(prefix="/admin/accounts", tags=["admin-accounts"])


def _to_dto(item: AccountSummaryView) -> AccountSummaryDTO:
    return AccountSummaryDTO(
        id=item.id,
        username=item.username,
        display_name=item.display_name,
        role=item.role,
        is_active=item.is_active,
        must_change_password=item.must_change_password,
        failed_login_count=item.failed_login_count,
        locked_until=item.locked_until,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.get("", response_model=list[AccountSummaryDTO])
def list_accounts(
    search: str | None = Query(default=None, max_length=64),
    role: Role | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.ACCOUNT_MANAGE)),
    settings: AppSettings = Depends(get_settings),
) -> list[AccountSummaryDTO]:
    svc = AccountManagementService(settings)
    items = svc.list_accounts(db, actor, search=search, role=role, is_active=is_active)
    return [_to_dto(item) for item in items]


@router.post("", response_model=AccountSummaryDTO, status_code=201)
def create_account(
    payload: CreateAccountRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.ACCOUNT_MANAGE)),
    settings: AppSettings = Depends(get_settings),
) -> AccountSummaryDTO:
    svc = AccountManagementService(settings)
    created = svc.create_account(
        db,
        actor,
        username=payload.username,
        display_name=payload.display_name,
        password=payload.password,
        role=payload.role,
        require_password_change=payload.require_password_change,
    )
    return _to_dto(created)


@router.get("/{user_id}", response_model=AccountDetailResponse)
def get_account_detail(
    user_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.ACCOUNT_MANAGE)),
    settings: AppSettings = Depends(get_settings),
) -> AccountDetailResponse:
    svc = AccountManagementService(settings)
    detail = svc.get_account_detail(db, actor, target_user_id=user_id)
    return AccountDetailResponse(
        account=_to_dto(detail.account),
        history=[
            AuditEventDTO(
                sequence_no=ev.sequence_no,
                occurred_at=ev.occurred_at,
                actor_id=ev.actor_id,
                actor_role=ev.actor_role,
                attempted_username=ev.attempted_username,
                event_type=ev.event_type,
                result=ev.result,
                target_user_id=ev.target_user_id,
                metadata=ev.metadata,
                prev_hash=ev.prev_hash,
                entry_hash=ev.entry_hash,
            )
            for ev in detail.history
        ],
    )


@router.post("/{user_id}/deactivate", response_model=AccountSummaryDTO)
def deactivate_account(
    user_id: str,
    payload: AdminReauthRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.ACCOUNT_MANAGE)),
    settings: AppSettings = Depends(get_settings),
) -> AccountSummaryDTO:
    svc = AccountManagementService(settings)
    updated = svc.deactivate_account(
        db,
        actor,
        target_user_id=user_id,
        reauth_password=payload.reauth_password,
    )
    return _to_dto(updated)


@router.post("/{user_id}/reactivate", response_model=AccountSummaryDTO)
def reactivate_account(
    user_id: str,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.ACCOUNT_MANAGE)),
    settings: AppSettings = Depends(get_settings),
) -> AccountSummaryDTO:
    svc = AccountManagementService(settings)
    return _to_dto(svc.reactivate_account(db, actor, target_user_id=user_id))


@router.post("/{user_id}/role", response_model=AccountSummaryDTO)
def change_account_role(
    user_id: str,
    payload: ChangeRoleRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.ACCOUNT_MANAGE)),
    settings: AppSettings = Depends(get_settings),
) -> AccountSummaryDTO:
    svc = AccountManagementService(settings)
    updated = svc.change_role(
        db,
        actor,
        target_user_id=user_id,
        new_role=payload.new_role,
        reauth_password=payload.reauth_password,
    )
    return _to_dto(updated)


@router.post("/{user_id}/reset-password", response_model=AccountSummaryDTO)
def reset_account_password(
    user_id: str,
    payload: AdminResetPasswordRequest,
    db: Session = Depends(get_db_session),
    actor: ActorContext = Depends(require_permission(Permission.ACCOUNT_MANAGE)),
    settings: AppSettings = Depends(get_settings),
) -> AccountSummaryDTO:
    svc = AccountManagementService(settings)
    updated = svc.reset_password(
        db,
        actor,
        target_user_id=user_id,
        temporary_password=payload.temporary_password,
        reauth_password=payload.reauth_password,
    )
    return _to_dto(updated)
