"""Local administrative CLI for CyberInvest AI (secure initial Admin bootstrap)."""

from __future__ import annotations

import argparse
import getpass
import sys

from app.config import load_settings
from app.database import DatabaseManager
from app.security import BootstrapService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cyberinvest-cli")
    sub = parser.add_subparsers(dest="command", required=True)

    boot = sub.add_parser("bootstrap-admin", help="Create the initial Administrator account")
    boot.add_argument("--username", required=True, help="Normalized username (3-64 chars)")
    boot.add_argument("--display-name", required=True, help="Administrator display name")

    args = parser.parse_args(argv)
    if args.command == "bootstrap-admin":
        settings = load_settings()
        db_manager = DatabaseManager(settings)
        if not db_manager.is_configured:
            print("Database is not configured. Check .env settings.", file=sys.stderr)
            return 1
        password = getpass.getpass("Enter initial Administrator password: ")
        confirm = getpass.getpass("Confirm initial Administrator password: ")
        if password != confirm:
            print("Passwords do not match.", file=sys.stderr)
            return 1
        try:
            with db_manager.session_scope() as session:
                result = BootstrapService(settings).bootstrap_initial_admin(
                    session,
                    username=args.username,
                    display_name=args.display_name,
                    password=password,
                    channel="CLI",
                )
            print(
                f"Initial Administrator '{result.username}' created successfully "
                f"(id={result.admin_user_id}). Bootstrap is now locked."
            )
            return 0
        finally:
            db_manager.dispose()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
