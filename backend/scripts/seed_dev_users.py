"""TEMPORARY LOCAL DEVELOPMENT SEED SCRIPT.

Creates fixed local test accounts (`admin_demo` and `io_demo`) in the configured
development database using the real BootstrapService and AccountManagementService
so all UI and backend workflows can be checked manually.

To remove these test credentials later:
1. Delete `backend/cyberinvest_dev.sqlite`, `.env`, and this script.
2. Run `alembic upgrade head` and `python -m app.cli bootstrap-admin ...` fresh.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import select

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.accounts import AccountManagementService  # noqa: E402
from app.config import AppEnvironment, load_settings  # noqa: E402
from app.database import DatabaseManager  # noqa: E402
from app.database.auth_models import UserModel  # noqa: E402
from app.security import ActorContext, BootstrapService, Role  # noqa: E402

DEV_ADMIN_USERNAME = "admin_demo"
DEV_ADMIN_PASSWORD = "DevAdmin!2026"  # noqa: S105
DEV_IO_USERNAME = "io_demo"
DEV_IO_PASSWORD = "DevOfficer!2026"  # noqa: S105


def main() -> int:
    settings = load_settings()
    if settings.env == AppEnvironment.PRODUCTION:
        print("Refusing to seed dev test credentials in production mode.", file=sys.stderr)
        return 1

    db_manager = DatabaseManager(settings)
    if not db_manager.is_configured:
        print("Database is not configured. Check .env first.", file=sys.stderr)
        return 1

    try:
        with db_manager.session_scope() as session:
            admin_user = session.execute(
                select(UserModel).where(UserModel.username == DEV_ADMIN_USERNAME)
            ).scalar_one_or_none()

            if admin_user is None and BootstrapService(settings).is_bootstrap_required(session):
                res = BootstrapService(settings).bootstrap_initial_admin(
                    session,
                    username=DEV_ADMIN_USERNAME,
                    display_name="Demo Administrator (DEV ONLY)",
                    password=DEV_ADMIN_PASSWORD,
                    channel="CLI_DEV_SEED",
                )
                admin_user = session.execute(
                    select(UserModel).where(UserModel.id == res.admin_user_id)
                ).scalar_one()

            io_user = session.execute(
                select(UserModel).where(UserModel.username == DEV_IO_USERNAME)
            ).scalar_one_or_none()
            if io_user is None and admin_user is not None:
                actor = ActorContext(
                    user_id=admin_user.id,
                    username=admin_user.username,
                    display_name=admin_user.display_name,
                    role=Role.ADMIN,
                    session_id="dev-seed-session",
                    must_change_password=False,
                )
                AccountManagementService(settings).create_account(
                    session,
                    actor,
                    username=DEV_IO_USERNAME,
                    display_name="Demo Investigating Officer (DEV ONLY)",
                    password=DEV_IO_PASSWORD,
                    role=Role.IO,
                    require_password_change=False,
                )
        print("Local dev accounts ready:")
        print(f"  IO   : {DEV_IO_USERNAME} / {DEV_IO_PASSWORD}")
        print(f"  ADMIN: {DEV_ADMIN_USERNAME} / {DEV_ADMIN_PASSWORD}")
        return 0
    finally:
        db_manager.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
