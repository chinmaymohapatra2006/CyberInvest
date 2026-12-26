"""Tests for reusable database manager, parameterized checks, and Alembic migrations."""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager


def test_database_connectivity_and_session_scope() -> None:
    settings = AppSettings(
        env=AppEnvironment.TEST,
        db_enabled=True,
        database_url="sqlite+pysqlite:///:memory:",
    )
    manager = DatabaseManager(settings)
    try:
        result = manager.check_connectivity()
        assert result.status == "connected"

        with manager.session_scope() as session:
            val = session.execute(text("SELECT :num AS x"), {"num": 42}).scalar_one()
            assert val == 42
    finally:
        manager.dispose()


def test_database_disabled_reports_disabled() -> None:
    manager = DatabaseManager(AppSettings(env=AppEnvironment.TEST, db_enabled=False))
    result = manager.check_connectivity()
    assert result.status == "disabled"


def test_alembic_baseline_upgrade_and_downgrade(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic_test.sqlite"
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite+pysqlite:///{db_file.as_posix()}")

    command.upgrade(alembic_cfg, "0001_foundation_baseline")

    manager = DatabaseManager(
        AppSettings(
            env=AppEnvironment.TEST,
            db_enabled=True,
            database_url=f"sqlite+pysqlite:///{db_file.as_posix()}",
        )
    )
    try:
        with manager.session_scope() as session:
            inspector = inspect(session.get_bind())
            tables = set(inspector.get_table_names())
            assert "foundation_metadata" in tables
            assert "users" not in tables

        command.upgrade(alembic_cfg, "head")
        with manager.session_scope() as session:
            inspector = inspect(session.get_bind())
            tables = set(inspector.get_table_names())
            assert {
                "users",
                "user_sessions",
                "audit_events",
                "cases",
                "case_assignments",
                "case_history_events",
                "evidence_folder_assignments",
                "evidence_scan_tasks",
                "evidence_files",
                "evidence_hash_observations",
                "evidence_selections",
                "evidence_processing_jobs",
                "evidence_column_mappings",
                "evidence_processing_file_summaries",
                "parsed_cdr_records",
                "parsed_ipdr_records",
                "parsed_caf_records",
                "parsed_bank_transactions",
                "evidence_rejected_records",
                "evidence_processing_warnings",
                "ocr_engine_configs",
                "ocr_language_configs",
                "ocr_jobs",
                "ocr_page_results",
                "ocr_reviewed_versions",
                "ocr_processing_warnings",
                "investigation_conversations",
                "agent_executions",
                "investigation_messages",
                "analysis_jobs",
                "analysis_results",
                "guidance_rule_definitions",
                "guidance_evidence_gaps",
                "guidance_data_quality_issues",
                "guidance_inconsistency_reviews",
                "guidance_recommendations",
                "guidance_recommendation_history",
                "legal_source_authorities",
                "legal_packages",
                "legal_acts",
                "legal_provisions",
                "legal_provision_versions",
                "legal_amendments",
                "legal_verifications",
                "legal_search_logs",
                "case_legal_references",
                "document_templates",
                "document_template_history",
                "generated_documents",
                "generated_document_events",
            }.issubset(tables)
            # All Prompts 1-12 core schema tables are now present cleanly.
    finally:
        manager.dispose()

    command.downgrade(alembic_cfg, "base")
