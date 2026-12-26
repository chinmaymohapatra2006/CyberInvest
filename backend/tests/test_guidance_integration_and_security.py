"""Integration, contradictions, status history, RBAC, IDOR & audit tests for Guidance."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.database.analysis_models import AnalysisJobModel, AnalysisResultModel
from app.database.auth_models import AuditEventModel, UserModel
from app.database.evidence_models import EvidenceFileModel, EvidenceFolderAssignmentModel
from app.database.ocr_models import OcrJobModel, OcrPageResultModel
from app.database.parsing_models import (
    ColumnMappingModel,
    ParsedBankTransactionModel,
    ParsedCafRecordModel,
    ParsedCdrRecordModel,
    ParsedIpdrRecordModel,
    ProcessingJobModel,
    RejectedRecordModel,
)
from app.main import create_app


def _setup_guidance_env(
    tmp_path: Path,
) -> tuple[AppSettings, TestClient, TestClient, TestClient, str, str, str]:
    db_path = tmp_path / "guidance_int.sqlite"
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    alembic_cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(alembic_cfg, "head")

    settings = AppSettings(
        env=AppEnvironment.TEST,
        db_enabled=True,
        database_url=url,
        bootstrap_token="GuidanceBootstrapToken_24Chars",
    )
    app = create_app(settings=settings)

    admin_c = TestClient(app)
    assert (
        admin_c.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "GuidanceBootstrapToken_24Chars",
                "username": "gd_admin",
                "display_name": "Guidance Admin",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "gd_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]

    for uname, dname in (("io_gd_1", "IO Guidance One"), ("io_gd_2", "IO Guidance Two")):
        assert (
            admin_c.post(
                "/api/v1/admin/accounts",
                json={
                    "username": uname,
                    "display_name": dname,
                    "password": "OfficerStrongPass!2026",
                    "role": "IO",
                    "require_password_change": False,
                },
                headers={"X-CSRF-Token": admin_csrf},
            ).status_code
            == 201
        )

    io1_c = TestClient(app)
    io1_csrf = io1_c.post(
        "/api/v1/auth/login",
        json={"username": "io_gd_1", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    io2_c = TestClient(app)
    io2_csrf = io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_gd_2", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    return settings, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, io2_csrf


def _seed_synthetic_guidance_case(settings: AppSettings, io1_c: TestClient, io1_csrf: str) -> str:
    c_res = io1_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-GD-201/2026",
            "incident_date": "2026-02-12",
            "police_station": "Cyber PS",
            "district": "Chennai",
            "description": "Synthetic guidance verification case",
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert c_res.status_code == 201
    case_id = str(c_res.json()["id"])

    dbm = DatabaseManager(settings)
    try:
        with dbm.session_scope() as session:
            io1_uid = session.execute(
                select(UserModel.id).where(UserModel.username == "io_gd_1")
            ).scalar_one()
            now = datetime.now(UTC)
            sha = "a" * 64
            folder_id = str(uuid.uuid4())
            f_cdr_id = str(uuid.uuid4())
            f_changed_id = str(uuid.uuid4())
            pjob_id = str(uuid.uuid4())
            ojob_id = str(uuid.uuid4())
            ajob_id = str(uuid.uuid4())

            session.add(
                EvidenceFolderAssignmentModel(
                    id=folder_id,
                    case_id=case_id,
                    folder_path_resolved="C:/evidence/gd_case",
                    folder_name="gd_case",
                    assigned_by_id=io1_uid,
                    assigned_at=now,
                    assignment_status="ACTIVE",
                )
            )
            session.add(
                EvidenceFileModel(
                    id=f_cdr_id,
                    case_id=case_id,
                    folder_assignment_id=folder_id,
                    relative_path="cdr.csv",
                    filename="cdr.csv",
                    file_extension=".csv",
                    detected_category="CSV",
                    signature_status="MATCH",
                    size_bytes=2048,
                    initial_scan_at=now,
                    baseline_sha256=sha,
                    latest_sha256=sha,
                    integrity_status="MATCH",
                    inventory_status="INVENTORIED",
                    classification="CDR",
                    classification_source="IO_CONFIRMED",
                )
            )
            # Integrity-changed unparsed file
            session.add(
                EvidenceFileModel(
                    id=f_changed_id,
                    case_id=case_id,
                    folder_assignment_id=folder_id,
                    relative_path="bank_modified.csv",
                    filename="bank_modified.csv",
                    file_extension=".csv",
                    detected_category="CSV",
                    signature_status="MATCH",
                    size_bytes=1024,
                    initial_scan_at=now,
                    baseline_sha256="b" * 64,
                    latest_sha256="c" * 64,
                    integrity_status="CHANGED",
                    inventory_status="WARNING",
                    classification="BANK",
                    classification_source="SYSTEM_SUGGESTION",
                    requires_change_acknowledgement=True,
                )
            )
            session.add(
                ProcessingJobModel(
                    id=pjob_id,
                    case_id=case_id,
                    initiated_by_id=io1_uid,
                    status="COMPLETED_WITH_WARNINGS",
                    total_files=1,
                    processed_files=1,
                    created_at=now,
                    completed_at=now,
                )
            )
            session.add(
                ColumnMappingModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    evidence_file_id=f_cdr_id,
                    category="CDR",
                    mapping_version=1,
                    header_row_index=1,
                    is_confirmed=False,
                    ambiguous_fields_json='["duration"]',
                    created_at=now,
                )
            )
            # Duplicate-looking CDR pair + missing timestamp row + unmatched phone
            ts = datetime(2026, 2, 12, 10, 0, tzinfo=UTC)
            for row_no, call_ts in ((2, ts), (3, ts), (4, None)):
                session.add(
                    ParsedCdrRecordModel(
                        id=str(uuid.uuid4()),
                        case_id=case_id,
                        job_id=pjob_id,
                        evidence_file_id=f_cdr_id,
                        source_filename="cdr.csv",
                        source_relative_path="cdr.csv",
                        source_row_number=row_no,
                        parser_name="csv_cdr",
                        parser_version="1.0.0",
                        source_sha256=sha,
                        processed_at=now,
                        validation_outcome="ACCEPTED",
                        calling_number_raw="9800000001",
                        calling_number_norm="+919800000001",
                        called_number_raw="9800000099",
                        called_number_norm="+919800000099",
                        call_timestamp_utc=call_ts,
                        duration_seconds=30,
                        imei="351111111111999",
                    )
                )
            # Conflicting CAF subscriber names for +919800000001 & different activation IMEI
            for row_no, sub_name in ((1, "Subscriber Alpha"), (2, "Subscriber Beta")):
                session.add(
                    ParsedCafRecordModel(
                        id=str(uuid.uuid4()),
                        case_id=case_id,
                        job_id=pjob_id,
                        evidence_file_id=f_cdr_id,
                        source_filename="caf.pdf",
                        source_relative_path="caf.pdf",
                        source_page_number=row_no,
                        parser_name="pdf_caf",
                        parser_version="1.0.0",
                        source_sha256=sha,
                        processed_at=now,
                        validation_outcome="ACCEPTED",
                        subscriber_name=sub_name,
                        mobile_number_raw="9800000001",
                        mobile_number_norm="+919800000001",
                        imei_at_activation="350000000000001",
                    )
                )
            # IPDR missing timestamp & NAT
            session.add(
                ParsedIpdrRecordModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    job_id=pjob_id,
                    evidence_file_id=f_cdr_id,
                    source_filename="ipdr.csv",
                    source_relative_path="ipdr.csv",
                    source_row_number=1,
                    parser_name="csv_ipdr",
                    parser_version="1.0.0",
                    source_sha256=sha,
                    processed_at=now,
                    validation_outcome="ACCEPTED",
                    source_ip_raw="203.0.113.5",
                    source_ip_norm="203.0.113.5",
                    source_ip_scope="PUBLIC",
                    session_start_utc=None,
                    nat_info=None,
                )
            )
            # Ambiguous Bank row + missing UTR/clock time
            session.add(
                ParsedBankTransactionModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    job_id=pjob_id,
                    evidence_file_id=f_cdr_id,
                    source_filename="bank.csv",
                    source_relative_path="bank.csv",
                    source_row_number=5,
                    parser_name="csv_bank",
                    parser_version="1.0.0",
                    source_sha256=sha,
                    processed_at=now,
                    validation_outcome="ACCEPTED",
                    txn_date_norm=date(2026, 2, 12),
                    txn_time_raw=None,
                    debit_amount=Decimal("5000.00"),
                    utr_reference=None,
                    account_reference=None,
                    dr_cr_ambiguous=True,
                )
            )
            # Rejected row
            session.add(
                RejectedRecordModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    job_id=pjob_id,
                    evidence_file_id=f_cdr_id,
                    source_filename="cdr.csv",
                    source_relative_path="cdr.csv",
                    source_row_number=99,
                    parser_name="csv_cdr",
                    parser_version="1.0.0",
                    source_sha256=sha,
                    processed_at=now,
                    outcome="REJECTED",
                    validation_rule="INVALID_DATE",
                    reason="Malformed call date",
                )
            )
            # Low-confidence unreviewed OCR page
            session.add(
                OcrJobModel(
                    id=ojob_id,
                    case_id=case_id,
                    initiated_by_id=io1_uid,
                    status="COMPLETED_WITH_WARNINGS",
                    ocr_engine_name="tesseract",
                    ocr_engine_version="5.5.3",
                    requested_languages="eng",
                    total_files=1,
                    processed_files=1,
                    total_pages=1,
                    processed_pages=1,
                    low_confidence_pages=1,
                    created_at=now,
                    completed_at=now,
                )
            )
            session.add(
                OcrPageResultModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    job_id=ojob_id,
                    evidence_file_id=f_cdr_id,
                    source_filename="scan.pdf",
                    source_relative_path="scan.pdf",
                    source_sha256=sha,
                    page_number=1,
                    ocr_engine_name="tesseract",
                    ocr_engine_version="5.5.3",
                    language_config="eng",
                    extracted_text="OCR text",
                    confidence_score=41.0,
                    is_low_confidence=True,
                    processing_status="COMPLETED",
                    review_status="PENDING_REVIEW",
                )
            )
            # Prompt 9 correlation analysis result
            session.add(
                AnalysisJobModel(
                    id=ajob_id,
                    case_id=case_id,
                    initiated_by_id=io1_uid,
                    analysis_type="CDR_BANK_CORRELATION",
                    algorithm_version="1.0.0",
                    status="COMPLETED",
                    parameters_json="{}",
                    parameters_hash="a" * 64,
                    created_at=now,
                    completed_at=now,
                )
            )
            session.add(
                AnalysisResultModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    job_id=ajob_id,
                    analysis_type="CDR_BANK_CORRELATION",
                    result_key="cdr_bank_correlation_summary",
                    algorithm_version="1.0.0",
                    finding_category="POTENTIAL_INDICATOR",
                    title="Temporal Overlaps",
                    description="Temporal overlap detected",
                    method_description="Delta check",
                    parameters_json="{}",
                    result_payload_json="{}",
                    limitations="Temporal only.",
                    executed_by_id=io1_uid,
                    executed_at=now,
                )
            )
            session.commit()
    finally:
        dbm.dispose()

    return case_id


def test_guidance_end_to_end_contradictions_history_security_and_chat_tools(
    tmp_path: Path,
) -> None:
    settings, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, _ = _setup_guidance_env(tmp_path)
    case_id = _seed_synthetic_guidance_case(settings, io1_c, io1_csrf)

    # 1. Admin denied all guidance endpoints (403)
    assert (
        admin_c.post(
            f"/api/v1/cases/{case_id}/guidance/assess",
            json={},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code
        == 403
    )
    assert admin_c.get(f"/api/v1/cases/{case_id}/guidance/overview").status_code == 403

    # 2. IO2 IDOR access rejected with uniform 404
    assert io2_c.get(f"/api/v1/cases/{case_id}/guidance/overview").status_code == 404

    # 3. IO1 runs deterministic guidance assessment
    assess = io1_c.post(
        f"/api/v1/cases/{case_id}/guidance/assess",
        json={"focus_question": "MISSING_INFORMATION"},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert assess.status_code == 201
    ov = assess.json()

    # Completeness checks
    comp = ov["completeness"]
    assert set(comp["available_categories"]) == {"CDR", "IPDR", "CAF", "BANK", "SCANNED_OCR"}
    assert comp["integrity_warnings_count"] == 1
    assert comp["ocr_low_confidence_pages"] == 1
    assert comp["ocr_unreviewed_pages"] == 1

    # Gap checks
    gap_codes = {g["gap_code"] for g in ov["gaps"]}
    assert {
        "GAP-002",
        "GAP-003",
        "GAP-004",
        "GAP-005",
        "GAP-006",
        "GAP-007",
        "GAP-008",
        "GAP-009",
    }.issubset(gap_codes)

    # Contradictions & Data Quality checks (preserves conflicting sources untouched)
    dq_types = {d["issue_type"]: d for d in ov["data_quality_issues"]}
    assert "CONFLICTING_SUBSCRIBER_INFO" in dq_types
    assert len(dq_types["CONFLICTING_SUBSCRIBER_INFO"]["conflicting_sources"]) == 2
    assert "INCONSISTENT_IMEI_VALUES" in dq_types
    assert "DUPLICATE_LOOKING_RECORDS" in dq_types
    assert "AMBIGUOUS_BANK_DIRECTION" in dq_types

    # Review one inconsistency and verify source conflict list stays intact
    conflict_id = dq_types["CONFLICTING_SUBSCRIBER_INFO"]["id"]
    rev_dq = io1_c.patch(
        f"/api/v1/cases/{case_id}/guidance/inconsistencies/{conflict_id}/review",
        json={"decision": "VERIFIED", "notes": "Verified historical SIM reissue."},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert rev_dq.status_code == 200
    assert rev_dq.json()["is_reviewed"] is True
    assert len(rev_dq.json()["conflicting_sources"]) == 2

    # Recommendation status & priority history + preservation on re-assessment
    recs = ov["recommendations"]
    assert len(recs) >= 6
    target_rec = recs[0]
    rec_id = target_rec["id"]

    # Priority override without valid explanation (>=3 chars) rejected
    assert (
        io1_c.patch(
            f"/api/v1/cases/{case_id}/guidance/recommendations/{rec_id}/priority",
            json={"priority": "LOW", "explanation": "ok"},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 422
    )

    acc = io1_c.patch(
        f"/api/v1/cases/{case_id}/guidance/recommendations/{rec_id}/status",
        json={"status": "ACCEPTED", "explanation": "Proceeding to check backup hash."},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert acc.status_code == 200
    assert acc.json()["recommendation"]["status"] == "ACCEPTED"

    prio = io1_c.patch(
        f"/api/v1/cases/{case_id}/guidance/recommendations/{rec_id}/priority",
        json={"priority": "MEDIUM", "explanation": "Backup hash verified offline first."},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert prio.status_code == 200
    assert prio.json()["recommendation"]["priority"] == "MEDIUM"

    # Re-assess must preserve IO's ACCEPTED status and manual MEDIUM priority
    re_ov = io1_c.post(
        f"/api/v1/cases/{case_id}/guidance/assess",
        json={},
        headers={"X-CSRF-Token": io1_csrf},
    ).json()
    reloaded = next(r for r in re_ov["recommendations"] if r["id"] == rec_id)
    assert reloaded["status"] == "ACCEPTED"
    assert reloaded["priority"] == "MEDIUM"

    hist = io1_c.get(
        f"/api/v1/cases/{case_id}/guidance/recommendations/{rec_id}",
    )
    assert hist.status_code == 200
    assert len(hist.json()["history"]) >= 3

    # Structured Q&A + Unsupported Query
    q_ok = io1_c.post(
        f"/api/v1/cases/{case_id}/guidance/questions",
        json={"question_type": "RECORD_INCONSISTENCIES"},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert q_ok.status_code == 200 and q_ok.json()["supported"] is True

    q_bad = io1_c.post(
        f"/api/v1/cases/{case_id}/guidance/questions",
        json={"question_text": "Is the subscriber guilty of theft?"},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert q_bad.status_code == 200 and q_bad.json()["supported"] is False

    # Agent Chat Tool execution for guidance
    conv = io1_c.post(
        f"/api/v1/cases/{case_id}/chat/conversations",
        json={"title": "Guidance Tool Session"},
        headers={"X-CSRF-Token": io1_csrf},
    ).json()
    tool_msg = io1_c.post(
        f"/api/v1/cases/{case_id}/chat/conversations/{conv['id']}/messages",
        json={
            "message_text": "Check guidance recommendations",
            "requested_tool": "guidance.recommendations",
            "tool_arguments": {},
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert tool_msg.status_code == 201
    assert tool_msg.json()["agent_message"]["processing_status"] == "COMPLETED"

    # Audit events check
    dbm = DatabaseManager(settings)
    try:
        with dbm.session_scope() as session:
            ev_types = set(
                session.execute(select(AuditEventModel.event_type)).scalars().all()
            )
            for expected in (
                "GUIDANCE_ASSESSMENT_STARTED",
                "GUIDANCE_ASSESSMENT_COMPLETED",
                "GUIDANCE_RECOMMENDATION_GENERATED",
                "GUIDANCE_RECOMMENDATION_VIEWED",
                "GUIDANCE_RECOMMENDATION_ACCEPTED",
                "GUIDANCE_PRIORITY_CHANGED",
                "GUIDANCE_INCONSISTENCY_REVIEWED",
                "GUIDANCE_EXPLANATION_ADDED",
            ):
                assert expected in ev_types
    finally:
        dbm.dispose()
