"""Integration tests for evidence intake, scanning, integrity, selection, and isolation."""

from __future__ import annotations

import zipfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.database.evidence_models import EvidenceFileModel
from app.main import create_app


def _setup_evidence_env(
    tmp_path: Path, *, max_depth: int = 16, max_files: int = 10000
) -> tuple[AppSettings, TestClient, TestClient, TestClient, str, str, str, str, str]:
    db_path = tmp_path / "evidence_iso.sqlite"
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
        bootstrap_token="EvBootstrapToken_24CharsMinimum",
        evidence_max_recursion_depth=max_depth,
        evidence_max_files_per_scan=max_files,
    )
    app = create_app(settings=settings)

    admin_c = TestClient(app)
    assert (
        admin_c.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "EvBootstrapToken_24CharsMinimum",
                "username": "ev_admin",
                "display_name": "Evidence Admin",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "ev_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]

    for uname, dname in (("io_one", "IO One"), ("io_two", "IO Two")):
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
        json={"username": "io_one", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    io2_c = TestClient(app)
    io2_csrf = io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_two", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]

    c1_id = io1_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-EV-1/2026",
            "incident_date": "2026-02-01",
            "police_station": "Central Cyber PS",
            "district": "Metro",
            "description": "Synthetic case one for evidence intake testing.",
        },
        headers={"X-CSRF-Token": io1_csrf},
    ).json()["id"]

    c2_id = io2_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-EV-2/2026",
            "incident_date": "2026-02-02",
            "police_station": "West Cyber PS",
            "district": "West",
            "description": "Synthetic case two for cross-case evidence isolation.",
        },
        headers={"X-CSRF-Token": io2_csrf},
    ).json()["id"]

    return settings, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, io2_csrf, c1_id, c2_id


def _create_synthetic_evidence_tree(base: Path) -> Path:
    ev_dir = base / "case_1_evidence"
    ev_dir.mkdir()
    (ev_dir / "cdr_january.csv").write_text(
        "caller,callee\n9000000001,9000000002\n", encoding="utf-8"
    )
    sub = ev_dir / "bank_records"
    sub.mkdir()
    # Duplicate filename across folders must be tracked distinctly by relative_path
    (sub / "cdr_january.csv").write_text("different content in sub", encoding="utf-8")
    (sub / "bank_statement_2026.pdf").write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Font >>\n%%EOF")
    with zipfile.ZipFile(sub / "ledger.xlsx", "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("xl/workbook.xml", "<workbook/>")
    (ev_dir / "empty_folder").mkdir()
    (ev_dir / "bad_spoof.xlsx").write_bytes(b"MZ\x90\x00not_an_excel_file")
    return ev_dir


def test_folder_assignment_reassignment_and_admin_denial(tmp_path: Path) -> None:
    _, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, _, c1_id, _ = _setup_evidence_env(tmp_path)
    with admin_c, io1_c, io2_c:
        ev_dir = _create_synthetic_evidence_tree(tmp_path)
        ev_dir_2 = tmp_path / "case_1_evidence_v2"
        ev_dir_2.mkdir()

        # Missing folder must fail and NEVER auto-create.
        missing = tmp_path / "never_created"
        r_miss = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/folder",
            json={"folder_path": str(missing), "confirm_assignment": True},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert r_miss.status_code == 400
        assert not missing.exists()

        # Unconfirmed assignment rejected.
        r_unconf = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/folder",
            json={"folder_path": str(ev_dir), "confirm_assignment": False},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert r_unconf.status_code == 422

        # Valid assignment succeeds; raw server path not exposed in DTO.
        r_ok = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/folder",
            json={"folder_path": str(ev_dir), "confirm_assignment": True},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert r_ok.status_code == 201
        assert r_ok.json()["folder_name"] == "case_1_evidence"
        assert str(ev_dir) not in r_ok.text

        # Duplicate initial assignment blocked.
        r_dup = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/folder",
            json={"folder_path": str(ev_dir_2), "confirm_assignment": True},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert r_dup.status_code == 409

        # Reassignment requires confirmation and preserves history.
        r_re = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/folder/reassign",
            json={
                "folder_path": str(ev_dir_2),
                "confirm_reassignment": True,
                "reason": "Updated forensic copy mounted on verified drive.",
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert r_re.status_code == 200
        state = io1_c.get(f"/api/v1/cases/{c1_id}/evidence/folder").json()
        assert state["active_assignment"]["folder_name"] == "case_1_evidence_v2"
        assert len(state["history"]) == 2
        assert state["history"][1]["assignment_status"] == "SUPERSEDED"

        # Admin denied (403) and IO-2 denied (404 anti-IDOR).
        assert admin_c.get(f"/api/v1/cases/{c1_id}/evidence/folder").status_code == 403
        assert (
            admin_c.post(
                f"/api/v1/cases/{c1_id}/evidence/scans",
                json={"run_async": False},
                headers={"X-CSRF-Token": admin_csrf},
            ).status_code
            == 403
        )
        assert io2_c.get(f"/api/v1/cases/{c1_id}/evidence/folder").status_code == 404


def test_inventory_integrity_change_detection_classification_and_selection(
    tmp_path: Path,
) -> None:
    _, admin_c, io1_c, io2_c, _, io1_csrf, _, c1_id, _ = _setup_evidence_env(tmp_path)
    with admin_c, io1_c, io2_c:
        ev_dir = _create_synthetic_evidence_tree(tmp_path)
        assert (
            io1_c.post(
                f"/api/v1/cases/{c1_id}/evidence/folder",
                json={"folder_path": str(ev_dir), "confirm_assignment": True},
                headers={"X-CSRF-Token": io1_csrf},
            ).status_code
            == 201
        )

        scan_1 = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/scans",
            json={"run_async": False},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert scan_1.status_code == 202
        s1_json = scan_1.json()
        # bad_spoof.xlsx raises signature mismatch warning -> COMPLETED_WITH_WARNINGS
        assert s1_json["status"] == "COMPLETED_WITH_WARNINGS"
        assert s1_json["processed_count"] == 5

        inv = io1_c.get(f"/api/v1/cases/{c1_id}/evidence/files").json()
        assert inv["total"] == 5
        by_rel = {f["relative_path"]: f for f in inv["items"]}

        cdr_root = by_rel["cdr_january.csv"]
        cdr_sub = by_rel["bank_records/cdr_january.csv"]
        assert cdr_root["id"] != cdr_sub["id"]
        assert cdr_root["baseline_sha256"] != cdr_sub["baseline_sha256"]
        assert cdr_root["classification"] == "CDR"
        assert cdr_root["classification_source"] == "SYSTEM_SUGGESTION"
        assert by_rel["bad_spoof.xlsx"]["signature_status"] == "MISMATCH"
        assert by_rel["bank_records/bank_statement_2026.pdf"]["classification"] == "BANK"

        # Original files must NOT be modified by scan; reverify confirms MATCH.
        ver = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/files/{cdr_root['id']}/verify",
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert ver.status_code == 200
        assert ver.json()["file"]["integrity_status"] == "MATCH"
        assert len(ver.json()["observations"]) == 2

        # Modify cdr_january.csv on disk -> baseline preserved, status becomes CHANGED.
        orig_hash = cdr_root["baseline_sha256"]
        (ev_dir / "cdr_january.csv").write_text("TAMPERED_DATA", encoding="utf-8")
        # Remove ledger.xlsx -> rescan detects MISSING while preserving record.
        (ev_dir / "bank_records" / "ledger.xlsx").unlink()

        scan_2 = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/scans",
            json={"run_async": False},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert scan_2.status_code == 202

        detail_changed = io1_c.get(
            f"/api/v1/cases/{c1_id}/evidence/files/{cdr_root['id']}"
        ).json()
        assert detail_changed["file"]["baseline_sha256"] == orig_hash
        assert detail_changed["file"]["latest_sha256"] != orig_hash
        assert detail_changed["file"]["integrity_status"] == "CHANGED"
        assert detail_changed["file"]["requires_change_acknowledgement"] is True

        inv_2 = io1_c.get(f"/api/v1/cases/{c1_id}/evidence/files").json()
        by_rel_2 = {f["relative_path"]: f for f in inv_2["items"]}
        assert by_rel_2["bank_records/ledger.xlsx"]["integrity_status"] == "MISSING"

        # Cannot select CHANGED file without explicit acknowledgement.
        sel_blocked = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/selections",
            json={"evidence_file_ids": [cdr_root["id"]], "selected": True},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert sel_blocked.status_code == 409

        # Acknowledge change, update classification, then select clean & acknowledged files.
        ack = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/files/{cdr_root['id']}/acknowledge-change",
            json={"reason": "Confirmed updated carrier CDR export replacement."},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert ack.status_code == 200
        assert ack.json()["requires_change_acknowledgement"] is False

        cls_upd = io1_c.patch(
            f"/api/v1/cases/{c1_id}/evidence/files/{cdr_sub['id']}/classification",
            json={"classification": "BANK", "action": "CORRECT"},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert cls_upd.status_code == 200
        assert cls_upd.json()["classification_source"] == "IO_CORRECTED"

        sel_ok = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/selections",
            json={"evidence_file_ids": [cdr_root["id"], cdr_sub["id"]], "selected": True},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert sel_ok.status_code == 200
        assert sel_ok.json()["updated_count"] == 2

        # Cross-case isolation: IO-2 cannot see IO-1's files; audit has no file contents.
        assert (
            io2_c.get(f"/api/v1/cases/{c1_id}/evidence/files/{cdr_root['id']}").status_code
            == 404
        )
        audit = admin_c.get("/api/v1/admin/audit/events").json()
        assert audit["chain_valid"] is True
        assert "TAMPERED_DATA" not in str(audit)
        assert "9000000001" not in str(audit)


def test_scan_cancellation_interruption_recovery_and_db_case_fk_constraint(
    tmp_path: Path,
) -> None:
    settings, _, io1_c, io2_c, _, io1_csrf, io2_csrf, c1_id, c2_id = _setup_evidence_env(
        tmp_path, max_files=3
    )
    with io1_c, io2_c:
        ev1 = tmp_path / "ev1"
        ev1.mkdir()
        for idx in range(5):
            (ev1 / f"file_{idx}.txt").write_text(f"sample {idx}", encoding="utf-8")

        io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/folder",
            json={"folder_path": str(ev1), "confirm_assignment": True},
            headers={"X-CSRF-Token": io1_csrf},
        )
        # Max files per scan limit (3) completes with warning rather than crashing.
        limited = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/scans",
            json={"run_async": False},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert limited.status_code == 202
        assert limited.json()["status"] == "COMPLETED_WITH_WARNINGS"
        assert limited.json()["processed_count"] == 3

        # Simulate interrupted scan recovery + DB composite FK blocking cross-case folder ref.
        ev2 = tmp_path / "ev2"
        ev2.mkdir()
        (ev2 / "x.txt").write_text("x", encoding="utf-8")
        c2_folder = io2_c.post(
            f"/api/v1/cases/{c2_id}/evidence/folder",
            json={"folder_path": str(ev2), "confirm_assignment": True},
            headers={"X-CSRF-Token": io2_csrf},
        ).json()

        db_mgr = DatabaseManager(settings)
        try:
            from app.database.evidence_models import EvidenceScanTaskModel
            from app.evidence import ScanTaskManager

            with db_mgr.session_scope() as s:
                s.add(
                    EvidenceScanTaskModel(
                        id="interrupted-scan-1",
                        case_id=c1_id,
                        folder_assignment_id=io1_c.get(
                            f"/api/v1/cases/{c1_id}/evidence/folder"
                        ).json()["active_assignment"]["id"],
                        initiated_by_id=io1_c.get("/api/v1/auth/session").json()["user"]["user_id"],
                        status="RUNNING",
                    )
                )
            with db_mgr.session_scope() as s:
                recovered = ScanTaskManager.recover_interrupted_scans(s)
                assert recovered == 1

            scans = io1_c.get(f"/api/v1/cases/{c1_id}/evidence/scans").json()
            assert any(
                sc["id"] == "interrupted-scan-1" and sc["status"] == "FAILED" for sc in scans
            )

            # Cross-case EvidenceFileModel pointing to Case 2's folder -> DB FK rejects!
            with pytest.raises(Exception) as exc_info:
                with db_mgr.session_scope() as s:
                    from sqlalchemy import text

                    if s.get_bind().dialect.name == "sqlite":
                        s.execute(text("PRAGMA foreign_keys=ON"))
                    s.add(
                        EvidenceFileModel(
                            id="bad-cross-case-file",
                            case_id=c1_id,
                            folder_assignment_id=c2_folder["id"],
                            relative_path="x.txt",
                            filename="x.txt",
                            file_extension=".txt",
                            detected_category="TEXT",
                        )
                    )
            assert isinstance(exc_info.value.__cause__, IntegrityError) or "FOREIGN KEY" in str(
                exc_info.value
            )
        finally:
            db_mgr.dispose()


def test_empty_folder_scan_and_scan_cancellation(tmp_path: Path) -> None:
    _, _, io1_c, _, _, io1_csrf, _, c1_id, _ = _setup_evidence_env(tmp_path)
    with io1_c:
        empty_dir = tmp_path / "completely_empty"
        empty_dir.mkdir()
        assert (
            io1_c.post(
                f"/api/v1/cases/{c1_id}/evidence/folder",
                json={"folder_path": str(empty_dir), "confirm_assignment": True},
                headers={"X-CSRF-Token": io1_csrf},
            ).status_code
            == 201
        )
        scan = io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/scans",
            json={"run_async": False},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert scan.status_code == 202
        assert scan.json()["status"] == "COMPLETED"
        assert scan.json()["processed_count"] == 0

        # Create a queued scan directly and cancel it via API.
        from app.database.evidence_models import EvidenceScanTaskModel

        db_mgr = DatabaseManager(io1_c.app.state.settings)  # type: ignore[union-attr]
        try:
            folder_id = io1_c.get(f"/api/v1/cases/{c1_id}/evidence/folder").json()[
                "active_assignment"
            ]["id"]
            sess_json = io1_c.get("/api/v1/auth/session").json()
            uid = sess_json["user"]["user_id"]
            csrf_now = sess_json["csrf_token"]
            with db_mgr.session_scope() as s:
                s.add(
                    EvidenceScanTaskModel(
                        id="queued-cancel-1",
                        case_id=c1_id,
                        folder_assignment_id=folder_id,
                        initiated_by_id=uid,
                        status="QUEUED",
                    )
                )
            # Duplicate scan while QUEUED is rejected with 409 SCAN_ALREADY_RUNNING.
            dup_scan = io1_c.post(
                f"/api/v1/cases/{c1_id}/evidence/scans",
                json={"run_async": False},
                headers={"X-CSRF-Token": csrf_now},
            )
            assert dup_scan.status_code == 409

            cancel_resp = io1_c.post(
                f"/api/v1/cases/{c1_id}/evidence/scans/queued-cancel-1/cancel",
                headers={"X-CSRF-Token": csrf_now},
            )
            assert cancel_resp.status_code == 200
            assert cancel_resp.json()["status"] == "CANCELLED"
        finally:
            db_mgr.dispose()
