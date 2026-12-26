"""Integration, RBAC, case isolation, job lifecycle, agent tool, and 100k-CDR benchmark tests."""

from __future__ import annotations

import time
import tracemalloc
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from app.analysis import AnalysisJobManager
from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.database.analysis_models import AnalysisJobModel, AnalysisResultModel
from app.database.auth_models import AuditEventModel, UserModel
from app.database.evidence_models import EvidenceFileModel, EvidenceFolderAssignmentModel
from app.database.parsing_models import (
    ParsedBankTransactionModel,
    ParsedCdrRecordModel,
    ProcessingJobModel,
)
from app.main import create_app


def _setup_analysis_env(
    tmp_path: Path,
) -> tuple[AppSettings, TestClient, TestClient, TestClient, str, str, str, str]:
    db_path = tmp_path / "analysis_int.sqlite"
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
        bootstrap_token="AnalysisBootstrapToken_24Chars",
    )
    app = create_app(settings=settings)

    admin_c = TestClient(app)
    assert (
        admin_c.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "AnalysisBootstrapToken_24Chars",
                "username": "an_admin",
                "display_name": "Analysis Admin",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "an_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]

    for uname, dname in (("io_an_1", "IO Analysis One"), ("io_an_2", "IO Analysis Two")):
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
        json={"username": "io_an_1", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    io2_c = TestClient(app)
    io2_csrf = io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_an_2", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]

    return settings, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, io2_csrf, str(db_path)


def _create_case(client: TestClient, csrf: str, crime_no: str) -> str:
    resp = client.post(
        "/api/v1/cases",
        json={
            "crime_number": crime_no,
            "incident_date": "2026-02-10",
            "police_station": "Cyber PS",
            "district": "Chennai",
            "description": f"Deterministic analysis test {crime_no}",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 201
    return str(resp.json()["id"])


def _seed_parent_evidence_and_job(
    session, case_id: str, io_user_id: str, folder_name: str
) -> tuple[str, str]:
    now = datetime.now(UTC)
    folder_id = str(uuid.uuid4())
    file_id = str(uuid.uuid4())
    pjob_id = str(uuid.uuid4())
    sha = "e" * 64

    session.add(
        EvidenceFolderAssignmentModel(
            id=folder_id,
            case_id=case_id,
            folder_path_resolved=f"C:/evidence/{folder_name}",
            folder_name=folder_name,
            assigned_by_id=io_user_id,
            assigned_at=now,
            assignment_status="ACTIVE",
        )
    )
    session.add(
        EvidenceFileModel(
            id=file_id,
            case_id=case_id,
            folder_assignment_id=folder_id,
            relative_path="cdr_sample.csv",
            filename="cdr_sample.csv",
            file_extension=".csv",
            detected_category="CSV",
            signature_status="MATCH",
            size_bytes=4096,
            initial_scan_at=now,
            baseline_sha256=sha,
            latest_sha256=sha,
            integrity_status="MATCH",
            inventory_status="INVENTORIED",
            classification="CDR",
            classification_source="IO_CONFIRMED",
        )
    )
    session.add(
        ProcessingJobModel(
            id=pjob_id,
            case_id=case_id,
            initiated_by_id=io_user_id,
            status="COMPLETED",
            total_files=1,
            processed_files=1,
            created_at=now,
            completed_at=now,
        )
    )
    session.flush()
    return file_id, pjob_id


def test_analysis_rbac_isolation_cross_case_lifecycle_and_agent_tools(tmp_path: Path) -> None:
    settings, admin_c, io1_c, io2_c, _admin_csrf, io1_csrf, io2_csrf, _ = _setup_analysis_env(
        tmp_path
    )
    c1_id = _create_case(io1_c, io1_csrf, "CR-AN-101/2026")
    c2_id = _create_case(io1_c, io1_csrf, "CR-AN-102/2026")
    c3_id = _create_case(io2_c, io2_csrf, "CR-AN-SECRET-103/2026")

    dbm = DatabaseManager(settings)
    try:
        with dbm.session_scope() as session:
            io1_uid = session.execute(
                select(UserModel.id).where(UserModel.username == "io_an_1")
            ).scalar_one()
            io2_uid = session.execute(
                select(UserModel.id).where(UserModel.username == "io_an_2")
            ).scalar_one()

            f1, j1 = _seed_parent_evidence_and_job(session, c1_id, io1_uid, "f1")
            f2, j2 = _seed_parent_evidence_and_job(session, c2_id, io1_uid, "f2")
            f3, j3 = _seed_parent_evidence_and_job(session, c3_id, io2_uid, "f3")
            now = datetime.now(UTC)
            sha = "e" * 64

            # Shared phone +919999988888 across C1 (IO1), C2 (IO1), and secret C3 (IO2)
            for idx, (cid, fid, pjid, row_no) in enumerate(
                [(c1_id, f1, j1, 2), (c2_id, f2, j2, 4), (c3_id, f3, j3, 9)]
            ):
                session.add(
                    ParsedCdrRecordModel(
                        id=str(uuid.uuid4()),
                        case_id=cid,
                        job_id=pjid,
                        evidence_file_id=fid,
                        source_filename="cdr_sample.csv",
                        source_relative_path="cdr_sample.csv",
                        source_row_number=row_no,
                        parser_name="csv_cdr",
                        parser_version="1.0.0",
                        source_sha256=sha,
                        processed_at=now,
                        validation_outcome="ACCEPTED",
                        calling_number_raw="9999988888",
                        calling_number_norm="+919999988888",
                        called_number_raw=f"980000000{idx}",
                        called_number_norm=f"+91980000000{idx}",
                        call_timestamp_utc=datetime(2026, 2, 10, 14, 15, tzinfo=UTC),
                        duration_seconds=45,
                        call_type="OUTGOING",
                        imei="351111111111111",
                    )
                )

            session.add(
                ParsedBankTransactionModel(
                    id=str(uuid.uuid4()),
                    case_id=c1_id,
                    job_id=j1,
                    evidence_file_id=f1,
                    source_filename="cdr_sample.csv",
                    source_relative_path="cdr_sample.csv",
                    source_row_number=10,
                    parser_name="csv_bank",
                    parser_version="1.0.0",
                    source_sha256=sha,
                    processed_at=now,
                    validation_outcome="ACCEPTED",
                    txn_date_norm=date(2026, 2, 10),
                    txn_time_raw="14:00:00",
                    narration="UPI TRANSFER",
                    debit_amount=Decimal("2500.50"),
                    account_reference="ACCT-AN-1",
                    utr_reference="UTR12345",
                    dr_cr_ambiguous=False,
                )
            )
            session.commit()

        # 1. Admin denied all analysis APIs (403)
        assert (
            admin_c.post(
                f"/api/v1/cases/{c1_id}/analysis/jobs",
                json={
                    "analysis_type": "NUMBER_PROFILE",
                    "parameters": {"target_number": "9999988888"},
                },
                headers={"X-CSRF-Token": _admin_csrf},
            ).status_code
            == 403
        )
        assert (
            admin_c.post(
                "/api/v1/analysis/cross-case",
                json={"anchor_case_id": c1_id},
                headers={"X-CSRF-Token": _admin_csrf},
            ).status_code
            == 403
        )

        # 2. IO2 IDOR access to IO1 case rejected with uniform 404
        assert (
            io2_c.get(f"/api/v1/cases/{c1_id}/analysis/jobs").status_code == 404
        )

        # 3. IO1 runs CDR-Bank correlation
        corr_res = io1_c.post(
            f"/api/v1/cases/{c1_id}/analysis/jobs",
            json={
                "analysis_type": "CDR_BANK_CORRELATION",
                "parameters": {"window_minutes": 30},
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert corr_res.status_code == 201
        corr_json = corr_res.json()
        assert corr_json["job"]["status"] == "COMPLETED"
        assert corr_json["findings"][0]["result_payload"]["exact_match_count"] == 1
        job_id = corr_json["job"]["id"]

        # 4. Retry on COMPLETED job returns idempotently with zero duplicate findings
        retry_res = io1_c.post(
            f"/api/v1/cases/{c1_id}/analysis/jobs/{job_id}/retry",
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert retry_res.status_code == 200
        assert len(retry_res.json()["findings"]) == len(corr_json["findings"])

        # 5. Cross-case discovery returns ONLY IO1's authorized C1 & C2, NEVER C3!
        cc_res = io1_c.post(
            "/api/v1/analysis/cross-case",
            json={"anchor_case_id": c1_id, "target_identifier": "9999988888"},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert cc_res.status_code == 201
        cc_body = cc_res.json()
        cc_text = str(cc_body)
        assert "CR-AN-SECRET-103" not in cc_text
        assert c3_id not in cc_text
        matches = cc_body["findings"][0]["result_payload"]["matches"]
        assert matches[0]["matched_case_count"] == 2
        matched_ids = {c["case_id"] for c in matches[0]["authorized_cases"]}
        assert matched_ids == {c1_id, c2_id}

        # 6. Queued/Cancelled retry + Startup Interrupted-Job Recovery
        with dbm.session_scope() as session:
            io1_uid = session.execute(
                select(UserModel.id).where(UserModel.username == "io_an_1")
            ).scalar_one()
            q_job_id = str(uuid.uuid4())
            r_job_id = str(uuid.uuid4())
            session.add(
                AnalysisJobModel(
                    id=q_job_id,
                    case_id=c1_id,
                    initiated_by_id=io1_uid,
                    analysis_type="BANK_ANALYSIS",
                    algorithm_version="1.0.0",
                    status="QUEUED",
                    parameters_json='{"top_n":10}',
                    parameters_hash="a" * 64,
                )
            )
            session.add(
                AnalysisJobModel(
                    id=r_job_id,
                    case_id=c1_id,
                    initiated_by_id=io1_uid,
                    analysis_type="BANK_ANALYSIS",
                    algorithm_version="1.0.0",
                    status="RUNNING",
                    parameters_json='{"top_n":10}',
                    parameters_hash="a" * 64,
                )
            )
            session.commit()

        cancel_res = io1_c.post(
            f"/api/v1/cases/{c1_id}/analysis/jobs/{q_job_id}/cancel",
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "CANCELLED"

        # Retry cancelled job executes cleanly
        retried_q = io1_c.post(
            f"/api/v1/cases/{c1_id}/analysis/jobs/{q_job_id}/retry",
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert retried_q.status_code == 200
        assert retried_q.json()["job"]["status"] == "COMPLETED"
        assert retried_q.json()["findings"][0]["result_payload"]["total_debits"] == "2500.50"

        # Restart recovery clears leftover RUNNING job
        with dbm.session_scope() as session:
            recovered = AnalysisJobManager.recover_interrupted_jobs(session)
            assert recovered == 1
            rec_job = session.get(AnalysisJobModel, r_job_id)
            assert rec_job is not None and rec_job.status == "FAILED"

        # 7. Prompt 8 Chat Tool Integration: analysis.number_profile & audit log check
        conv = io1_c.post(
            f"/api/v1/cases/{c1_id}/chat/conversations",
            json={"title": "Analysis via Agent"},
            headers={"X-CSRF-Token": io1_csrf},
        ).json()
        tool_msg = io1_c.post(
            f"/api/v1/cases/{c1_id}/chat/conversations/{conv['id']}/messages",
            json={
                "message_text": "Profile number 9999988888",
                "requested_tool": "analysis.number_profile",
                "tool_arguments": {"target_number": "9999988888"},
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert tool_msg.status_code == 201
        agent_msg = tool_msg.json()["agent_message"]
        assert agent_msg["processing_status"] == "COMPLETED"
        assert len(agent_msg["evidence_citations"]) >= 1

        with dbm.session_scope() as session:
            events = (
                session.execute(
                    select(AuditEventModel.event_type).where(
                        AuditEventModel.event_type.in_(
                            ["ANALYSIS_JOB_COMPLETED", "CROSS_CASE_CORRELATION_EXECUTED"]
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert "ANALYSIS_JOB_COMPLETED" in events
            assert "CROSS_CASE_CORRELATION_EXECUTED" in events
            # Confirm no duplicate AnalysisResultModel rows exist for retried jobs
            res_count = len(
                session.execute(
                    select(AnalysisResultModel.id).where(AnalysisResultModel.job_id == job_id)
                )
                .scalars()
                .all()
            )
            assert res_count == len(corr_json["findings"])
    finally:
        dbm.dispose()


def test_analysis_100k_cdr_benchmark(tmp_path: Path) -> None:
    """Measure latency and peak memory for deterministic analysis across 100,000 CDR rows."""
    settings, _, io1_c, _, _, io1_csrf, _, _ = _setup_analysis_env(tmp_path)
    case_id = _create_case(io1_c, io1_csrf, "CR-BENCH-100K/2026")

    dbm = DatabaseManager(settings)
    try:
        with dbm.session_scope() as session:
            io1_uid = session.execute(
                select(UserModel.id).where(UserModel.username == "io_an_1")
            ).scalar_one()
            fid, pjid = _seed_parent_evidence_and_job(session, case_id, io1_uid, "bench100k")
            now = datetime.now(UTC)
            sha = "f" * 64
            base_ts = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)

            total_rows = 100_000
            batch_size = 10_000
            for start in range(0, total_rows, batch_size):
                mappings = []
                for idx in range(start, start + batch_size):
                    mappings.append(
                        {
                            "id": str(uuid.uuid4()),
                            "case_id": case_id,
                            "job_id": pjid,
                            "evidence_file_id": fid,
                            "source_filename": "cdr_sample.csv",
                            "source_relative_path": "cdr_sample.csv",
                            "source_row_number": idx + 2,
                            "source_page_number": None,
                            "parser_name": "csv_cdr",
                            "parser_version": "1.0.0",
                            "source_sha256": sha,
                            "processed_at": now,
                            "validation_outcome": "ACCEPTED",
                            "extra_fields_json": "{}",
                            "calling_number_raw": (
                                "9876543210"
                                if idx % 10 == 0
                                else f"987000{idx % 500:04d}"
                            ),
                            "calling_number_norm": "+919876543210"
                            if idx % 10 == 0
                            else f"+91987000{idx % 500:04d}",
                            "called_number_raw": f"912000{idx % 200:04d}",
                            "called_number_norm": f"+91912000{idx % 200:04d}",
                            "call_timestamp_utc": base_ts + timedelta(seconds=idx * 15),
                            "duration_seconds": (idx % 180) + 1,
                            "call_type": "OUTGOING",
                            "imei": f"35000000000{idx % 4:04d}",
                            "imsi": f"40400000000{idx % 2:04d}",
                            "cell_id": f"CELL-{idx % 25:03d}",
                            "tower_location": f"Sector-{idx % 25:03d}",
                        }
                    )
                session.execute(insert(ParsedCdrRecordModel), mappings)
            session.commit()

        tracemalloc.start()
        t0 = time.perf_counter()

        prof = io1_c.post(
            f"/api/v1/cases/{case_id}/analysis/jobs",
            json={
                "analysis_type": "NUMBER_PROFILE",
                "parameters": {"target_number": "+919876543210"},
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        time_act = io1_c.post(
            f"/api/v1/cases/{case_id}/analysis/jobs",
            json={"analysis_type": "TIME_ACTIVITY", "parameters": {}},
            headers={"X-CSRF-Token": io1_csrf},
        )
        freq = io1_c.post(
            f"/api/v1/cases/{case_id}/analysis/jobs",
            json={"analysis_type": "CONTACT_FREQUENCY", "parameters": {}},
            headers={"X-CSRF-Token": io1_csrf},
        )

        elapsed = time.perf_counter() - t0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        assert prof.status_code == 201
        assert prof.json()["findings"][0]["result_payload"]["total_calls"] == 10_000
        assert time_act.status_code == 201
        assert time_act.json()["job"]["total_input_records"] == 100_000
        assert freq.status_code == 201
        assert freq.json()["job"]["total_input_records"] == 100_000

        peak_mib = peak_bytes / (1024 * 1024)
        print(
            f"\n[ANALYSIS_BENCHMARK] 100,000 CDR rows (NumberProfile + 2x Full 100k Scans) "
            f"completed in {elapsed:.2f}s (Python peak {peak_mib:.2f} MiB)"
        )
        assert elapsed < 30.0
    finally:
        dbm.dispose()
