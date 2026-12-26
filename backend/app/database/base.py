"""SQLAlchemy declarative base for CyberInvest AI.

Note:
    Business tables (users, cases, evidence, tasks, audit_logs) belong to later
    phases and are intentionally excluded from this foundation stage.
"""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class for all future SQLAlchemy ORM models."""
