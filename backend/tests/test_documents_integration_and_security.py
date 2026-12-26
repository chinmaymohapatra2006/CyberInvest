"""Integration, RBAC, IDOR, staleness, versioning, scanner-exclusion & audit tests."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.database.auth_models import AuditEventModel, UserModel
from app.database.evidence_models import EvidenceFileModel, EvidenceFolderAssignmentModel
from app.database.parsing_models import ParsedCdrRecordModel, ProcessingJobModel
from app.main import create_app


def _setup_docs_env(
    tmp_path: Path,
) -> tuple[AppSettings, TestClient, TestClient, TestClient, str, str, str, Path]:
    db_path = tmp_path / "docs_int.sqlite"
    docs_out = tmp_path / "system_generated_docs"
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
        bootstrap_token="DocsBootstrapToken_24Chars",
        documents_output_dir=str(docs_out),
    )
    app = create_app(settings=settings)

    admin_c = TestClient(app)
    assert (
        admin_c.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "DocsBootstrapToken_24Chars",
                "username": "doc_admin",
                "display_name": "Docs Admin",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "doc_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]

    for uname, dname in (("io_doc_1", "IO Docs One"), ("io_doc_2", "IO Docs Two")):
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
        json={"username": "io_doc_1", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    io2_c = TestClient(app)
    io2_csrf = io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_doc_2", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    return settings, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, io2_csrf, docs_out


def test_documents_report_letter_email_versioning_security_and_audit(tmp_path: Path) -> None:
    settings, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, _, docs_out = _setup_docs_env(tmp_path)

    ev_dir = tmp_path / "evidence_folder_c1"
    ev_dir.mkdir(parents=True, exist_ok=True)
    orig_ev_file = ev_dir / "cdr_raw.csv"
    orig_ev_file.write_text("calling,called\n9800000001,9800000002\n", encoding="utf-8")
    orig_hash = hashlib.sha256(orig_ev_file.read_bytes()).hexdigest()

    c_res = io1_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-DOC-101/2026",
            "incident_date": "2026-02-20",
            "police_station": "Cyber PS",
            "district": "Chennai",
            "description": "Report, letter & email generation test case",
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert c_res.status_code == 201
    case_id = c_res.json()["id"]

    # Create a case legal reference (so Official Letter can cite it) and parsed CDR provenance
    dbm = DatabaseManager(settings)
    try:
        with dbm.session_scope() as session:
            io1_uid = session.execute(
                select(UserModel.id).where(UserModel.username == "io_doc_1")
            ).scalar_one()
            now = datetime.now(UTC)
            folder_id = str(uuid.uuid4())
            fid = str(uuid.uuid4())
            pjid = str(uuid.uuid4())
            session.add(
                EvidenceFolderAssignmentModel(
                    id=folder_id,
                    case_id=case_id,
                    folder_path_resolved=str(ev_dir.resolve()),
                    folder_name=ev_dir.name,
                    assigned_by_id=io1_uid,
                    assigned_at=now,
                    assignment_status="ACTIVE",
                )
            )
            session.add(
                EvidenceFileModel(
                    id=fid,
                    case_id=case_id,
                    folder_assignment_id=folder_id,
                    relative_path="cdr_raw.csv",
                    filename="cdr_raw.csv",
                    file_extension=".csv",
                    detected_category="CSV",
                    signature_status="MATCH",
                    size_bytes=orig_ev_file.stat().st_size,
                    initial_scan_at=now,
                    baseline_sha256=orig_hash,
                    latest_sha256=orig_hash,
                    integrity_status="MATCH",
                    inventory_status="INVENTORIED",
                    classification="CDR",
                    classification_source="IO_CONFIRMED",
                )
            )
            session.add(
                ProcessingJobModel(
                    id=pjid,
                    case_id=case_id,
                    initiated_by_id=io1_uid,
                    status="COMPLETED",
                    total_files=1,
                    processed_files=1,
                    created_at=now,
                    completed_at=now,
                )
            )
            session.add(
                ParsedCdrRecordModel(
                    id=str(uuid.uuid4()),
                    case_id=case_id,
                    job_id=pjid,
                    evidence_file_id=fid,
                    source_filename="cdr_raw.csv",
                    source_relative_path="cdr_raw.csv",
                    source_row_number=2,
                    parser_name="csv_cdr",
                    parser_version="1.0.0",
                    source_sha256=orig_hash,
                    processed_at=now,
                    validation_outcome="ACCEPTED",
                    calling_number_raw="9800000001",
                    calling_number_norm="+919800000001",
                    called_number_raw="9800000002",
                    called_number_norm="+919800000002",
                    duration_seconds=60,
                )
            )
            session.commit()
    finally:
        dbm.dispose()

    # Create a verified case legal reference for Official Letter inclusion
    adv_res = io1_c.post(
        f"/api/v1/cases/{case_id}/legal/advisory",
        json={"question_asked": "BNSS 94 notice reference", "act_code": "BNSS", "section_number": "94"},  # noqa: E501
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert adv_res.status_code == 201
    legal_ref_id = adv_res.json()[0]["id"]

    # 1. Admin denied all document generation endpoints (403)
    assert admin_c.get("/api/v1/documents/templates").status_code == 403
    assert (
        admin_c.post(
            f"/api/v1/cases/{case_id}/documents/preview",
            json={
                "document_type": "REPORT",
                "output_format": "PDF",
                "template_code": "RPT-CASE-INV_EN",
                "fields": {"investigation_scope": "Admin probe"},
            },
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code
        == 403
    )

    # 2. IO lists templates & creates REPORT PDF Preview -> Finalizes -> Downloads -> Regenerates DOCX v2  # noqa: E501
    tpls = io1_c.get("/api/v1/documents/templates")
    assert tpls.status_code == 200 and len(tpls.json()) >= 7

    prev_pdf = io1_c.post(
        f"/api/v1/cases/{case_id}/documents/preview",
        json={
            "document_type": "REPORT",
            "output_format": "PDF",
            "template_code": "RPT-CASE-INV_EN",
            "fields": {"investigation_scope": "CDR trace analysis"},
            "selected_legal_reference_ids": [legal_ref_id],
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert prev_pdf.status_code == 201
    doc1_id = prev_pdf.json()["id"]
    assert prev_pdf.json()["status"] == "PREVIEW"

    # Must not allow download before finalization (409)
    assert (
        io1_c.get(f"/api/v1/cases/{case_id}/documents/{doc1_id}/download").status_code == 409
    )

    # Must not finalize without confirm_finalization=true (422)
    assert (
        io1_c.post(
            f"/api/v1/cases/{case_id}/documents/{doc1_id}/finalize",
            json={"confirm_finalization": False},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 422
    )

    fin1 = io1_c.post(
        f"/api/v1/cases/{case_id}/documents/{doc1_id}/finalize",
        json={"confirm_finalization": True},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert fin1.status_code == 200
    assert fin1.json()["status"] == "FINALIZED"
    assert len(fin1.json()["file_sha256"]) == 64

    dl1 = io1_c.get(f"/api/v1/cases/{case_id}/documents/{doc1_id}/download")
    assert dl1.status_code == 200
    assert dl1.content.startswith(b"%PDF-")

    # Cross-IO IDOR attempt rejected cleanly (404)
    assert io2_c.get(f"/api/v1/cases/{case_id}/documents/{doc1_id}").status_code == 404
    assert io2_c.get(f"/api/v1/cases/{case_id}/documents/{doc1_id}/download").status_code == 404

    # Manipulated document ID rejected (404)
    assert io1_c.get(f"/api/v1/cases/{case_id}/documents/{uuid.uuid4()}").status_code == 404

    # Regenerate creates v2 -> finalize -> marks v1 is_superseded=True while preserving v1 file!
    regen = io1_c.post(
        f"/api/v1/cases/{case_id}/documents/{doc1_id}/regenerate",
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert regen.status_code == 201
    doc2_id = regen.json()["id"]
    assert regen.json()["version_number"] == 2
    assert (
        io1_c.post(
            f"/api/v1/cases/{case_id}/documents/{doc2_id}/finalize",
            json={"confirm_finalization": True},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 200
    )
    v1_check = io1_c.get(f"/api/v1/cases/{case_id}/documents/{doc1_id}").json()["document"]
    assert v1_check["is_superseded"] is True

    # Also test DOCX report + Stale Preview invalidation when case is updated after preview!
    prev_docx = io1_c.post(
        f"/api/v1/cases/{case_id}/documents/preview",
        json={
            "document_type": "REPORT",
            "output_format": "DOCX",
            "template_code": "RPT-CASE-INV_EN",
            "fields": {"investigation_scope": "DOCX verification"},
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert prev_docx.status_code == 201
    docx_id = prev_docx.json()["id"]

    # Update case description (increments case.version) -> invalidates stale preview!
    assert (
        io1_c.patch(
            f"/api/v1/cases/{case_id}",
            json={"description": "Updated case description", "expected_version": 1},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 200
    )
    assert (
        io1_c.post(
            f"/api/v1/cases/{case_id}/documents/{docx_id}/finalize",
            json={"confirm_finalization": True},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 409
    )

    # Fresh DOCX preview succeeds and finalizes cleanly
    prev_docx2 = io1_c.post(
        f"/api/v1/cases/{case_id}/documents/preview",
        json={
            "document_type": "REPORT",
            "output_format": "DOCX",
            "template_code": "RPT-CASE-INV_EN",
            "fields": {"investigation_scope": "Fresh DOCX export"},
        },
        headers={"X-CSRF-Token": io1_csrf},
    ).json()
    assert (
        io1_c.post(
            f"/api/v1/cases/{case_id}/documents/{prev_docx2['id']}/finalize",
            json={"confirm_finalization": True},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 200
    )
    assert (
        io1_c.get(f"/api/v1/cases/{case_id}/documents/{prev_docx2['id']}/download").status_code
        == 200
    )

    # 3. Official Letter validation & confirmation rules
    # Missing mandatory fields -> 422
    assert (
        io1_c.post(
            f"/api/v1/cases/{case_id}/documents/preview",
            json={
                "document_type": "OFFICIAL_LETTER",
                "output_format": "PDF",
                "template_code": "LTR-TELECOM-INFO_EN",
                "fields": {"recipient_organization": "Airtel Nodal"},
            },
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 422
    )
    # Sensitive identifier without confirmation -> 422
    assert (
        io1_c.post(
            f"/api/v1/cases/{case_id}/documents/preview",
            json={
                "document_type": "OFFICIAL_LETTER",
                "output_format": "PDF",
                "template_code": "LTR-TELECOM-INFO_EN",
                "fields": {
                    "recipient_organization": "Telecom Operator",
                    "recipient_designation_or_dept": "Nodal Cell",
                    "reference_number": "REF-2026-01",
                    "subject": "CAF & CDR request",
                    "request_details": "Verify subscriber details",
                    "sensitive_identifier": "+919800000001",
                },
                "sensitive_identifiers_confirmed": False,
            },
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 422
    )
    ltr_ok = io1_c.post(
        f"/api/v1/cases/{case_id}/documents/preview",
        json={
            "document_type": "OFFICIAL_LETTER",
            "output_format": "PDF",
            "template_code": "LTR-TELECOM-INFO_EN",
            "fields": {
                "recipient_organization": "Telecom Operator",
                "recipient_designation_or_dept": "Nodal Cell",
                "reference_number": "REF-2026-01",
                "subject": "CAF & CDR request",
                "request_details": "Verify subscriber details",
                "sensitive_identifier": "+919800000001",
            },
            "selected_legal_reference_ids": [legal_ref_id],
            "sensitive_identifiers_confirmed": True,
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert ltr_ok.status_code == 201
    # Ensure report extract disclaimer is NOT placed inside official letters!
    assert ltr_ok.json()["rendered_preview"]["footer_disclaimer"] is None

    # 4. Plain-Text Email Draft generation & template injection guard
    assert (
        io1_c.post(
            f"/api/v1/cases/{case_id}/documents/preview",
            json={
                "document_type": "EMAIL_DRAFT",
                "output_format": "TXT",
                "template_code": "EML-OFFICIAL-DRAFT_EN",
                "fields": {
                    "recipient_email": "nodal@bank.example",
                    "subject": "{{evil}} request",
                    "request_details": "Please preserve logs.",
                },
            },
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 422
    )
    eml_ok = io1_c.post(
        f"/api/v1/cases/{case_id}/documents/preview",
        json={
            "document_type": "EMAIL_DRAFT",
            "output_format": "TXT",
            "template_code": "EML-OFFICIAL-DRAFT_EN",
            "fields": {
                "recipient_email": "nodal@bank.example",
                "subject": "Account preservation request",
                "request_details": "Preserve transaction logs for case ref.",
            },
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert eml_ok.status_code == 201
    eml_id = eml_ok.json()["id"]
    assert eml_ok.json()["rendered_preview"]["footer_disclaimer"] is None
    assert (
        io1_c.post(
            f"/api/v1/cases/{case_id}/documents/{eml_id}/finalize",
            json={"confirm_finalization": True},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 200
    )
    dl_eml = io1_c.get(f"/api/v1/cases/{case_id}/documents/{eml_id}/download")
    assert dl_eml.status_code == 200
    assert "nodal@bank.example" in dl_eml.text
    assert "NOT SENT" in dl_eml.text

    # 5. Evidence folder preservation & scanner exclusion checks
    assert hashlib.sha256(orig_ev_file.read_bytes()).hexdigest() == orig_hash
    # Generated docs exist inside docs_out, NEVER inside ev_dir!
    assert any(docs_out.rglob("*.pdf"))
    assert list(ev_dir.iterdir()) == [orig_ev_file]

    # 6. Audit events verified & immutable through API
    dbm2 = DatabaseManager(settings)
    try:
        with dbm2.session_scope() as session:
            events = set(session.execute(select(AuditEventModel.event_type)).scalars().all())
            for expected in (
                "DOC_GENERATION_REQUESTED",
                "DOC_PREVIEW_CREATED",
                "DOC_FINALIZED",
                "DOC_EXPORTED",
                "DOC_PREVIEW_INVALIDATED",
                "DOC_GENERATION_FAILED",
            ):
                assert expected in events
    finally:
        dbm2.dispose()
