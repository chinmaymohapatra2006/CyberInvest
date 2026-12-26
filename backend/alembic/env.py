"""Alembic migration environment configured from AppSettings.

Never hardcodes database URLs or credentials; reads validated runtime settings
via load_settings().
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import load_settings
from app.database import Base
from app.database import analysis_models as _analysis_models  # noqa: F401
from app.database import auth_models as _auth_models  # noqa: F401
from app.database import case_models as _case_models  # noqa: F401
from app.database import chat_models as _chat_models  # noqa: F401
from app.database import document_models as _document_models  # noqa: F401
from app.database import evidence_models as _evidence_models  # noqa: F401
from app.database import guidance_models as _guidance_models  # noqa: F401
from app.database import legal_models as _legal_models  # noqa: F401
from app.database import ocr_models as _ocr_models  # noqa: F401
from app.database import parsing_models as _parsing_models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _get_url() -> str:
    override_url = config.get_main_option("sqlalchemy.url")
    if override_url:
        return override_url
    settings = load_settings()
    resolved = settings.resolved_database_url()
    if not resolved:
        raise RuntimeError(
            "Database URL is not configured. Set CYBERINVEST_DB_* or CYBERINVEST_DATABASE_URL."
        )
    return resolved


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = _get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _get_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
