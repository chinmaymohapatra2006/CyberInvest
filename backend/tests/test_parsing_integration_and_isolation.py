"""Integration, isolation, lifecycle, and 100k-row performance tests for Prompt 6."""

from __future__ import annotations

import hashlib
import time
from datetime import UTC, datetime
from pathlib import Path

import openpyxl
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.database.auth_models import AuditEventModel
from app.database.parsing_models import ParsedCdrRecordModel, ProcessingJobModel
from app.main import create_app
from app.parsing.job_manager import ProcessingJobManager


def _setup_parsing_env(
    tmp_path: Path, *, max_rows: int = 250_000, batch_size: int = 2_000
) -> tuple[AppSettings, TestClient, TestClient, TestClient, str, str, Path]:
    db_path = tmp_path / "parsing_iso.sqlite"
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
        bootstrap_token="ParseBootstrapToken_24Chars",
        parsing_max_rows_per_file=max_rows,
        parsing_batch_insert_size=batch_size,
    )
    app = create_app(settings=settings)

    admin_c = TestClient(app)
    assert (
        admin_c.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "ParseBootstrapToken_24Chars",
                "username": "parse_admin",
                "display_name": "Parse Admin",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "parse_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]

    for uname, dname in (("io_alpha", "IO Alpha"), ("io_beta", "IO Beta")):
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
        json={"username": "io_alpha", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    io2_c = TestClient(app)
    io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_beta", "password": "OfficerStrongPass!2026"},
    )

    c1_id = io1_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-PARSE-1/2026",
            "incident_date": "2026-02-10",
            "police_station": "Cyber HQ",
            "district": "Metro",
            "description": "Synthetic case for evidence parsing and validation tests.",
        },
        headers={"X-CSRF-Token": io1_csrf},
    ).json()["id"]

    ev_dir = tmp_path / "case1_evidence"
    ev_dir.mkdir()
    return settings, admin_c, io1_c, io2_c, io1_csrf, c1_id, ev_dir


def _scan_classify(
    io_c: TestClient, csrf: str, case_id: str, ev_dir: Path, classifications: dict[str, str]
) -> dict[str, dict]:
    assert (
        io_c.post(
            f"/api/v1/cases/{case_id}/evidence/folder",
            json={"folder_path": str(ev_dir), "confirm_assignment": True},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 201
    )
    assert (
        io_c.post(
            f"/api/v1/cases/{case_id}/evidence/scans",
            json={"run_async": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 202
    )
    listed = io_c.get(f"/api/v1/cases/{case_id}/evidence/files?page_size=100").json()["items"]
    by_name = {item["filename"]: item for item in listed}
    for fname, cls_name in classifications.items():
        if fname in by_name:
            io_c.patch(
                f"/api/v1/cases/{case_id}/evidence/files/{by_name[fname]['id']}/classification",
                json={"classification": cls_name, "action": "CONFIRM"},
                headers={"X-CSRF-Token": csrf},
            )
    return by_name


def test_end_to_end_parsing_workflow_provenance_integrity_and_audit(tmp_path: Path) -> None:
    settings, admin_c, io1_c, io2_c, io1_csrf, c1_id, ev_dir = _setup_parsing_env(tmp_path)

    # Row 4 omits BOTH calling and called numbers -> explicitly REJECTED via CDR_PARTIES_REQUIRED
    cdr_file = ev_dir / "cdr_report.csv"
    cdr_file.write_text(
        "Telco Export Banner,,\n"
        "A_PARTY,B_PARTY,CALL_DATE,CALL_TIME,DUR,TOWER\n"
        "9876500001,9876500002,2026-02-10,11:00:00,120,Tower-A\n"
        ",,2026-02-10,11:05:00,30,Tower-B\n",
        encoding="utf-8",
    )
    cdr_orig_sha = hashlib.sha256(cdr_file.read_bytes()).hexdigest()

    bank_xlsx = ev_dir / "bank_stmt.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["txn_date", "narration", "debit_amount", "credit_amount", "balance", "utr"])
    ws.append(["2026-02-11", "IMPS/TRANSFER/001", "2500.50", "", "17499.50", "UTR998877"])
    ws.append(["2026-02-12", "NEFT/SALARY", "", "5000.00", "22499.50", "UTR998878"])
    wb.save(bank_xlsx)

    caf_csv = ev_dir / "caf_records.csv"
    caf_csv.write_text(
        "subscriber_name,mobile_number,sim_number,iccid,operator\n"
        "Synthetic Sub,9876500001,0012345678,000999888777,AirTel-Sim\n",
        encoding="utf-8",
    )

    ipdr_csv = ev_dir / "ipdr_sessions.csv"
    ipdr_csv.write_text(
        "source_ip,destination_ip,source_port,destination_port,protocol,session_start,data_volume\n"
        "10.20.30.40,93.184.216.34,51000,443,TCP,2026-02-10 12:00:00,4096\n",
        encoding="utf-8",
    )

    scanned_pdf = ev_dir / "scanned_caf.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with scanned_pdf.open("wb") as handle:
        writer.write(handle)

    by_name = _scan_classify(
        io1_c,
        io1_csrf,
        c1_id,
        ev_dir,
        {
            "cdr_report.csv": "CDR",
            "bank_stmt.xlsx": "BANK",
            "caf_records.csv": "CAF",
            "ipdr_sessions.csv": "IPDR",
            "scanned_caf.pdf": "CAF",
        },
    )

    # Unselected files cannot be processed
    unselected_res = io1_c.post(
        f"/api/v1/cases/{c1_id}/processing/jobs",
        json={
            "evidence_file_ids": [by_name["cdr_report.csv"]["id"]],
            "confirm_processing": True,
            "run_async": False,
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert unselected_res.status_code == 409

    # Select all 5 files explicitly
    all_ids = [
        by_name[name]["id"]
        for name in (
            "cdr_report.csv",
            "bank_stmt.xlsx",
            "caf_records.csv",
            "ipdr_sessions.csv",
            "scanned_caf.pdf",
        )
    ]
    assert (
        io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/selections",
            json={"evidence_file_ids": all_ids, "selected": True},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 200
    )

    # Explicit confirmation required (422)
    assert (
        io1_c.post(
            f"/api/v1/cases/{c1_id}/processing/jobs",
            json={"evidence_file_ids": all_ids, "confirm_processing": False, "run_async": False},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 422
    )

    # Preview and save column mapping for CDR banner CSV
    preview = io1_c.post(
        f"/api/v1/cases/{c1_id}/processing/files/{by_name['cdr_report.csv']['id']}/mapping-preview",
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert preview.status_code == 200
    p_data = preview.json()
    assert p_data["header_row_index"] == 2
    assert (
        io1_c.put(
            f"/api/v1/cases/{c1_id}/processing/files/{by_name['cdr_report.csv']['id']}/mapping",
            json={"header_row_index": 2, "mappings": p_data["suggested_mappings"]},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 200
    )

    # Run synchronous processing job
    job_resp = io1_c.post(
        f"/api/v1/cases/{c1_id}/processing/jobs",
        json={"evidence_file_ids": all_ids, "confirm_processing": True, "run_async": False},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert job_resp.status_code == 202
    job = job_resp.json()
    assert job["status"] == "COMPLETED_WITH_WARNINGS"  # scanned_caf.pdf -> OCR_REQUIRED
    assert job["accepted_rows"] == 5  # 1 CDR + 2 BANK + 1 CAF + 1 IPDR
    assert job["rejected_rows"] == 1
    assert hashlib.sha256(cdr_file.read_bytes()).hexdigest() == cdr_orig_sha

    # Verify CDR record & full source provenance
    cdr_url = f"/api/v1/cases/{c1_id}/processing/records?category=CDR&job_id={job['id']}"
    cdr_list = io1_c.get(cdr_url).json()
    assert cdr_list["total"] == 1
    first_cdr = cdr_list["items"][0]
    assert first_cdr["case_id"] == c1_id
    assert first_cdr["job_id"] == job["id"]
    assert first_cdr["evidence_file_id"] == by_name["cdr_report.csv"]["id"]
    assert first_cdr["source_filename"] == "cdr_report.csv"
    assert first_cdr["source_relative_path"] == "cdr_report.csv"
    assert first_cdr["source_row_number"] == 3
    assert first_cdr["parser_name"] == "csv_cdr_parser"
    assert first_cdr["parser_version"] == "1.0.0"
    assert first_cdr["source_sha256"] == cdr_orig_sha
    assert first_cdr["processed_at"]
    assert first_cdr["extra_fields"] == {"TOWER": "Tower-A"}

    # Rejected record persisted with rule, reason, and full source provenance
    rej_list = io1_c.get(
        f"/api/v1/cases/{c1_id}/processing/rejected?job_id={job['id']}"
    ).json()
    assert rej_list["total"] == 1
    assert rej_list["items"][0]["validation_rule"] == "CDR_PARTIES_REQUIRED"
    assert rej_list["items"][0]["evidence_file_id"] == by_name["cdr_report.csv"]["id"]
    assert rej_list["items"][0]["source_row_number"] == 4
    assert rej_list["items"][0]["source_sha256"] == cdr_orig_sha

    # Verify IPDR, Bank & CAF records retain their respective source references & SHAs
    ipdr_url = f"/api/v1/cases/{c1_id}/processing/records?category=IPDR&job_id={job['id']}"
    ipdr_list = io1_c.get(ipdr_url).json()
    assert ipdr_list["total"] == 1
    assert ipdr_list["items"][0]["evidence_file_id"] == by_name["ipdr_sessions.csv"]["id"]
    assert ipdr_list["items"][0]["source_filename"] == "ipdr_sessions.csv"
    assert ipdr_list["items"][0]["source_row_number"] == 2
    assert len(ipdr_list["items"][0]["source_sha256"]) == 64

    # Verify Bank Decimal values (exact strings, no float drift)
    bank_url = f"/api/v1/cases/{c1_id}/processing/records?category=BANK&job_id={job['id']}"
    bank_list = io1_c.get(bank_url).json()
    assert bank_list["total"] == 2
    assert bank_list["items"][0]["evidence_file_id"] == by_name["bank_stmt.xlsx"]["id"]
    assert bank_list["items"][0]["source_filename"] == "bank_stmt.xlsx"
    assert bank_list["items"][0]["fields"]["debit_amount"] == "2500.50"
    assert bank_list["items"][0]["fields"]["balance_amount"] == "17499.50"

    # Verify CAF leading zeros preserved
    caf_url = f"/api/v1/cases/{c1_id}/processing/records?category=CAF&job_id={job['id']}"
    caf_list = io1_c.get(caf_url).json()
    assert caf_list["items"][0]["evidence_file_id"] == by_name["caf_records.csv"]["id"]
    assert caf_list["items"][0]["source_filename"] == "caf_records.csv"
    assert caf_list["items"][0]["source_row_number"] == 2
    assert caf_list["items"][0]["fields"]["sim_number"] == "0012345678"
    assert caf_list["items"][0]["fields"]["iccid"] == "000999888777"

    # Reprocessing creates a distinct job_id without deleting earlier job records
    reproc_payload = {
        "evidence_file_ids": [by_name["cdr_report.csv"]["id"]],
        "confirm_processing": True,
        "run_async": False,
    }
    job2 = io1_c.post(
        f"/api/v1/cases/{c1_id}/processing/jobs",
        json=reproc_payload,
        headers={"X-CSRF-Token": io1_csrf},
    ).json()
    assert job2["id"] != job["id"]
    assert io1_c.get(f"/api/v1/cases/{c1_id}/processing/jobs/{job['id']}").status_code == 200

    # Tampered evidence file is rejected before parsing
    cdr_file.write_text("tampered,data\n1,2\n", encoding="utf-8")
    tamper_res = io1_c.post(
        f"/api/v1/cases/{c1_id}/processing/jobs",
        json=reproc_payload,
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert tamper_res.status_code == 409
    assert tamper_res.json()["error_code"] == "EVIDENCE_INTEGRITY_MISMATCH"

    # Authorization & isolation: Admin -> 403; foreign IO -> 404
    assert admin_c.get(f"/api/v1/cases/{c1_id}/processing/jobs").status_code == 403
    assert admin_c.get(f"/api/v1/cases/{c1_id}/processing/records?category=CDR").status_code == 403
    assert io2_c.get(f"/api/v1/cases/{c1_id}/processing/jobs").status_code == 404
    assert io2_c.get(f"/api/v1/cases/{c1_id}/processing/records?category=CDR").status_code == 404

    # Audit log verification: events present and no sensitive subscriber/MSISDN leaked
    mgr = DatabaseManager(settings)
    with mgr.session_scope() as session:
        audits = list(session.scalars(select(AuditEventModel)))
        event_types = {a.event_type for a in audits}
        assert "PARSING_JOB_CONFIRMED" in event_types
        assert "PARSING_JOB_COMPLETED" in event_types
        assert "COLUMN_MAPPING_UPDATED" in event_types
        assert "RECORD_REJECTION_SUMMARY" in event_types
        assert "PARSED_RECORDS_REVIEWED" in event_types
        joined_meta = " ".join(str(a.metadata_json or "") for a in audits)
        assert "9876500001" not in joined_meta
        assert "IMPS/TRANSFER/001" not in joined_meta


def test_db_composite_fk_blocks_cross_case_record_and_restart_recovery(tmp_path: Path) -> None:
    settings, _, io1_c, io2_c, io1_csrf, c1_id, ev_dir = _setup_parsing_env(tmp_path)
    io2_csrf = io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_beta", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    c2_id = io2_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-PARSE-2/2026",
            "incident_date": "2026-02-11",
            "police_station": "Cyber North",
            "district": "North",
            "description": "Case two for DB isolation test.",
        },
        headers={"X-CSRF-Token": io2_csrf},
    ).json()["id"]

    cdr_f = ev_dir / "small_cdr.csv"
    cdr_f.write_text(
        "calling_number,called_number,call_timestamp\n"
        "9811111111,9822222222,2026-02-10 10:00:00\n",
        encoding="utf-8",
    )
    by_name = _scan_classify(io1_c, io1_csrf, c1_id, ev_dir, {"small_cdr.csv": "CDR"})
    fid = by_name["small_cdr.csv"]["id"]
    io1_c.post(
        f"/api/v1/cases/{c1_id}/evidence/selections",
        json={"evidence_file_ids": [fid], "selected": True},
        headers={"X-CSRF-Token": io1_csrf},
    )
    job = io1_c.post(
        f"/api/v1/cases/{c1_id}/processing/jobs",
        json={"evidence_file_ids": [fid], "confirm_processing": True, "run_async": False},
        headers={"X-CSRF-Token": io1_csrf},
    ).json()

    mgr = DatabaseManager(settings)
    try:
        with mgr.session_scope() as session:
            session.execute(text("PRAGMA foreign_keys=ON"))
            bad_row = ParsedCdrRecordModel(
                id="bad-fk-1",
                case_id=c2_id,  # Cross-case mismatch against c1's job/file
                job_id=job["id"],
                evidence_file_id=fid,
                source_filename="small_cdr.csv",
                source_relative_path="small_cdr.csv",
                source_row_number=2,
                parser_name="csv_cdr_parser",
                parser_version="1.0.0",
                source_sha256="a" * 64,
                processed_at=datetime.now(UTC),
                validation_outcome="ACCEPTED",
            )
            session.add(bad_row)
            with pytest.raises(IntegrityError):
                session.flush()
            session.rollback()

        # Queued job cancellation via API + Restart recovery on stale RUNNING job
        with mgr.session_scope() as session:
            queued_job = ProcessingJobModel(
                id="queued-parse-cancel-1",
                case_id=c1_id,
                initiated_by_id=job["initiated_by_id"],
                status="QUEUED",
                total_files=1,
            )
            stale = ProcessingJobModel(
                id="stale-running-1",
                case_id=c1_id,
                initiated_by_id=job["initiated_by_id"],
                status="RUNNING",
                total_files=1,
            )
            session.add(queued_job)
            session.add(stale)
            session.flush()
            stale_id = stale.id

        sess_csrf = io1_c.get("/api/v1/auth/session").json()["csrf_token"]
        cancel_res = io1_c.post(
            f"/api/v1/cases/{c1_id}/processing/jobs/queued-parse-cancel-1/cancel",
            headers={"X-CSRF-Token": sess_csrf},
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "CANCELLED"

        with mgr.session_scope() as session:
            recovered = ProcessingJobManager(settings).recover_interrupted_jobs(session)
            assert recovered == 1
            refreshed = session.get(ProcessingJobModel, stale_id)
            assert refreshed is not None and refreshed.status == "FAILED"
    finally:
        mgr.dispose()


def test_benchmark_100k_cdr_rows_processing(tmp_path: Path) -> None:
    """Measure real throughput for 100,000 CDR rows on local hardware (bounded batching)."""
    settings, _, io1_c, _, io1_csrf, c1_id, ev_dir = _setup_parsing_env(
        tmp_path, max_rows=150_000, batch_size=2_000
    )
    large_csv = ev_dir / "cdr_100k.csv"
    with large_csv.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("calling_number,called_number,call_timestamp,duration,cell_id\n")
        for idx in range(100_000):
            handle.write(
                f"9800{idx:06d},9900{idx:06d},2026-02-15 10:15:30,"
                f"{(idx % 300) + 1},CELL-{idx % 50}\n"
            )

    by_name = _scan_classify(io1_c, io1_csrf, c1_id, ev_dir, {"cdr_100k.csv": "CDR"})
    fid = by_name["cdr_100k.csv"]["id"]
    io1_c.post(
        f"/api/v1/cases/{c1_id}/evidence/selections",
        json={"evidence_file_ids": [fid], "selected": True},
        headers={"X-CSRF-Token": io1_csrf},
    )

    t0 = time.perf_counter()
    resp = io1_c.post(
        f"/api/v1/cases/{c1_id}/processing/jobs",
        json={"evidence_file_ids": [fid], "confirm_processing": True, "run_async": False},
        headers={"X-CSRF-Token": io1_csrf},
    )
    elapsed = time.perf_counter() - t0
    assert resp.status_code == 202
    payload = resp.json()
    assert payload["status"] == "COMPLETED"
    assert payload["total_rows_read"] == 100_000
    assert payload["accepted_rows"] == 100_000
    assert payload["rejected_rows"] == 0
    rps = 100_000 / elapsed
    print(f"[BENCHMARK] 100,000 CDR rows processed in {elapsed:.2f}s ({rps:.0f} rows/sec)")
    assert elapsed < 180.0
