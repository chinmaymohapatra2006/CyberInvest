"""Integration, provenance, low-conf review, isolation, retry & benchmark tests for Prompt 7."""

from __future__ import annotations

import hashlib
import io
import time
import tracemalloc
from pathlib import Path

import fitz
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.database.auth_models import AuditEventModel
from app.database.ocr_models import OcrJobModel, OcrPageResultModel
from app.main import create_app
from app.ocr.contracts import (
    OCR_OUTPUT_LABEL,
    OcrCapabilitySnapshot,
    OcrExecutionError,
    OcrLanguageStatus,
    OcrPageExtraction,
)
from app.ocr.service import OcrJobManager


def _make_png(lines: list[str], *, size: tuple[int, int] = (900, 220)) -> bytes:
    img = Image.new("RGB", size, color="white")
    draw = ImageDraw.Draw(img)
    font_path = Path(r"C:\Windows\Fonts\Nirmala.ttc")
    font = (
        ImageFont.truetype(str(font_path), 34)
        if font_path.is_file()
        else ImageFont.load_default()
    )
    y = 25
    for ln in lines:
        draw.text((25, y), ln, fill="black", font=font)
        y += 50
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf(pages: list[list[str]], dest: Path) -> None:
    doc = fitz.open()
    for lines in pages:
        png = _make_png(lines, size=(950, 260))
        page = doc.new_page(width=600, height=220)
        page.insert_image(fitz.Rect(20, 20, 580, 200), stream=png)
    doc.save(str(dest))
    doc.close()


def _setup_ocr_env(
    tmp_path: Path, *, threshold: float = 65.0
) -> tuple[AppSettings, TestClient, TestClient, TestClient, str, str, Path]:
    db_path = tmp_path / "ocr_iso.sqlite"
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    url = f"sqlite+pysqlite:///{db_path.as_posix()}"
    alembic_cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(alembic_cfg, "head")

    ocr_tmp = tmp_path / "ocr_work_tmp"
    settings = AppSettings(
        env=AppEnvironment.TEST,
        db_enabled=True,
        database_url=url,
        bootstrap_token="OcrBootstrapToken_24Chars",
        ocr_low_confidence_threshold=threshold,
        ocr_temp_dir=str(ocr_tmp),
    )
    app = create_app(settings=settings)

    admin_c = TestClient(app)
    assert (
        admin_c.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "OcrBootstrapToken_24Chars",
                "username": "ocr_admin",
                "display_name": "OCR Admin",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "ocr_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]

    for uname, dname in (("io_ocr_1", "IO OCR One"), ("io_ocr_2", "IO OCR Two")):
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
        json={"username": "io_ocr_1", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    io2_c = TestClient(app)
    io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_ocr_2", "password": "OfficerStrongPass!2026"},
    )

    c1_id = io1_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-OCR-1/2026",
            "incident_date": "2026-02-20",
            "police_station": "Cyber Crime PS",
            "district": "Chennai",
            "description": "Synthetic local OCR testing case.",
        },
        headers={"X-CSRF-Token": io1_csrf},
    ).json()["id"]

    ev_dir = tmp_path / "case_evidence"
    ev_dir.mkdir()
    return settings, admin_c, io1_c, io2_c, io1_csrf, c1_id, ev_dir


def test_end_to_end_local_ocr_workflow_provenance_isolation_and_audit(tmp_path: Path) -> None:
    settings, admin_c, io1_c, io2_c, io1_csrf, c1_id, ev_dir = _setup_ocr_env(
        tmp_path, threshold=65.0
    )

    # Create real synthetic scanned PDF (2 pages), PNG, and JPG inside evidence dir
    pdf_path = ev_dir / "caf_scanned.pdf"
    _make_scanned_pdf(
        [["SUBSCRIBER RECORD 9001"], ["VERIFIED BANK RECEIPT 8822"]],
        pdf_path,
    )
    png_path = ev_dir / "id_card.png"
    png_path.write_bytes(_make_png(["EVIDENCE PHOTO 7744"]))

    pdf_sha = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    png_sha = hashlib.sha256(png_path.read_bytes()).hexdigest()

    # Assign & scan folder
    assert (
        io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/folder",
            json={"folder_path": str(ev_dir), "confirm_assignment": True},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 201
    )
    assert (
        io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/scans",
            json={"run_async": False},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 202
    )

    # Admin is denied OCR endpoints (403)
    assert admin_c.get("/api/v1/ocr/capabilities").status_code == 403
    assert admin_c.get(f"/api/v1/cases/{c1_id}/ocr/candidates").status_code == 403
    assert admin_c.get(f"/api/v1/cases/{c1_id}/ocr/jobs").status_code == 403

    # Foreign IO denied case-scoped OCR endpoints (404 anti-IDOR)
    assert io2_c.get(f"/api/v1/cases/{c1_id}/ocr/candidates").status_code == 404
    assert io2_c.get(f"/api/v1/cases/{c1_id}/ocr/pages").status_code == 404

    # Verify capabilities & candidates
    cap = io1_c.get("/api/v1/ocr/capabilities")
    assert cap.status_code == 200
    assert cap.json()["engine_available"] is True
    cands = io1_c.get(f"/api/v1/cases/{c1_id}/ocr/candidates").json()
    by_name = {c["filename"]: c for c in cands}
    assert by_name["id_card.png"]["ocr_status_hint"] == "NEEDS_OCR"
    fids = [
        by_name["caf_scanned.pdf"]["evidence_file_id"],
        by_name["id_card.png"]["evidence_file_id"],
    ]

    # Unselected files cannot run OCR (409)
    assert (
        io1_c.post(
            f"/api/v1/cases/{c1_id}/ocr/jobs",
            json={
                "evidence_file_ids": fids,
                "languages": "eng",
                "confirm_ocr": True,
                "run_async": False,
            },
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 409
    )

    # Select files explicitly
    assert (
        io1_c.post(
            f"/api/v1/cases/{c1_id}/evidence/selections",
            json={"evidence_file_ids": fids, "selected": True},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 200
    )

    # confirm_ocr=false rejected (422)
    assert (
        io1_c.post(
            f"/api/v1/cases/{c1_id}/ocr/jobs",
            json={
                "evidence_file_ids": fids,
                "languages": "eng",
                "confirm_ocr": False,
                "run_async": False,
            },
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 422
    )

    # Execute real local offline Tesseract OCR
    job_res = io1_c.post(
        f"/api/v1/cases/{c1_id}/ocr/jobs",
        json={
            "evidence_file_ids": fids,
            "languages": "eng",
            "preprocessing": {"grayscale": True, "auto_contrast": True},
            "confirm_ocr": True,
            "run_async": False,
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert job_res.status_code == 202
    job = job_res.json()
    assert job["status"] in {"COMPLETED", "COMPLETED_WITH_WARNINGS"}
    assert job["total_pages"] == 3
    assert job["processed_pages"] == 3

    # Original files never modified & temp directory cleanly purged
    assert hashlib.sha256(pdf_path.read_bytes()).hexdigest() == pdf_sha
    assert hashlib.sha256(png_path.read_bytes()).hexdigest() == png_sha
    tmp_dir = Path(settings.ocr_temp_dir or "")
    assert not list(tmp_dir.glob("cyberinvest_ocr_*"))

    # Check page provenance & OCR output label
    pages_res = io1_c.get(f"/api/v1/cases/{c1_id}/ocr/pages?job_id={job['id']}")
    assert pages_res.status_code == 200
    pages = pages_res.json()["items"]
    assert len(pages) == 3
    assert all(p["output_label"] == OCR_OUTPUT_LABEL for p in pages)
    pdf_pages = {p["page_number"]: p for p in pages if p["source_filename"] == "caf_scanned.pdf"}
    assert set(pdf_pages.keys()) == {1, 2}
    assert "9001" in pdf_pages[1]["extracted_text"]
    assert "8822" in pdf_pages[2]["extracted_text"]
    assert pdf_pages[1]["source_sha256"] == pdf_sha

    # Audit trail has initiation, confirmation, start, completion, and ZERO extracted OCR text
    mgr = DatabaseManager(settings)
    try:
        with mgr.session_scope() as session:
            events = list(session.scalars(select(AuditEventModel)))
            ev_types = {e.event_type for e in events}
            expected_events = {
                "OCR_INITIATED",
                "OCR_CONFIRMED",
                "OCR_JOB_STARTED",
                "OCR_JOB_COMPLETED",
            }
            assert expected_events.issubset(ev_types)
            joined_meta = " ".join(str(e.metadata_json or "") for e in events)
            assert "SUBSCRIBER RECORD 9001" not in joined_meta
            assert "EVIDENCE PHOTO 7744" not in joined_meta
    finally:
        mgr.dispose()

    # Reprocessing creates a distinct job without deleting earlier job results
    job2_res = io1_c.post(
        f"/api/v1/cases/{c1_id}/ocr/jobs",
        json={
            "evidence_file_ids": [by_name["id_card.png"]["evidence_file_id"]],
            "languages": "eng",
            "confirm_ocr": True,
            "run_async": False,
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert job2_res.status_code == 202
    assert job2_res.json()["id"] != job["id"]
    assert len(io1_c.get(f"/api/v1/cases/{c1_id}/ocr/jobs").json()) == 2

    # Tamper original file -> pre-OCR SHA-256 verification blocks OCR (409)
    png_path.write_bytes(b"tampered-image-bytes")
    tamper_res = io1_c.post(
        f"/api/v1/cases/{c1_id}/ocr/jobs",
        json={
            "evidence_file_ids": [by_name["id_card.png"]["evidence_file_id"]],
            "languages": "eng",
            "confirm_ocr": True,
            "run_async": False,
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert tamper_res.status_code == 409
    assert tamper_res.json()["error_code"] == "EVIDENCE_INTEGRITY_MISMATCH"


class _SyntheticMultilangPageFailEngine:
    """Test engine simulating mixed Tamil-English output, low-conf page 1, and page 2 failure."""

    engine_name = "tesseract"
    license_name = "Apache-2.0"

    def __init__(self) -> None:
        self.calls = 0
        self.fail_page_two = True

    def probe_capabilities(self, *, low_confidence_threshold: float) -> OcrCapabilitySnapshot:
        return OcrCapabilitySnapshot(
            engine_name="tesseract",
            engine_available=True,
            engine_version="5.5.3-test",
            license_name="Apache-2.0",
            installed_packs=("eng", "tam"),
            languages=(
                OcrLanguageStatus("eng", "English", True, (), "OK"),
                OcrLanguageStatus("tam", "Tamil", True, (), "OK"),
                OcrLanguageStatus("eng+tam", "Mixed", True, (), "OK"),
                OcrLanguageStatus("tam+eng", "Mixed", True, (), "OK"),
            ),
            low_confidence_threshold=low_confidence_threshold,
            install_guidance=None,
        )

    def validate_language_pack(self, language_spec: str) -> None:
        return None

    def extract_page(
        self, image: object, *, language_spec: str, timeout_seconds: int
    ) -> OcrPageExtraction:
        self.calls += 1
        if self.calls == 2 and self.fail_page_two:
            raise OcrExecutionError("Simulated page 2 failure")
        if self.calls == 1:
            return OcrPageExtraction(
                extracted_text="தமிழ் மற்றும் English low-conf draft",
                confidence_score=41.5,
                duration_ms=12,
                engine_name=self.engine_name,
                engine_version="5.5.3-test",
                language_config=language_spec,
            )
        return OcrPageExtraction(
            extracted_text="Recovered Page 2 வணக்கம்",
            confidence_score=88.0,
            duration_ms=11,
            engine_name=self.engine_name,
            engine_version="5.5.3-test",
            language_config=language_spec,
        )


def test_low_conf_review_retry_recovery_cancel_and_db_isolation(tmp_path: Path) -> None:
    settings, _, io1_c, io2_c, io1_csrf, c1_id, ev_dir = _setup_ocr_env(tmp_path, threshold=70.0)
    io2_csrf = io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_ocr_2", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    c2_id = io2_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-OCR-2/2026",
            "incident_date": "2026-02-21",
            "police_station": "Cyber South",
            "district": "Madurai",
            "description": "Case two for OCR DB isolation test.",
        },
        headers={"X-CSRF-Token": io2_csrf},
    ).json()["id"]

    pdf_path = ev_dir / "mixed_tamil_2pg.pdf"
    _make_scanned_pdf([["P1"], ["P2"]], pdf_path)

    io1_c.post(
        f"/api/v1/cases/{c1_id}/evidence/folder",
        json={"folder_path": str(ev_dir), "confirm_assignment": True},
        headers={"X-CSRF-Token": io1_csrf},
    )
    io1_c.post(
        f"/api/v1/cases/{c1_id}/evidence/scans",
        json={"run_async": False},
        headers={"X-CSRF-Token": io1_csrf},
    )
    fid = io1_c.get(f"/api/v1/cases/{c1_id}/evidence/files").json()["items"][0]["id"]
    io1_c.post(
        f"/api/v1/cases/{c1_id}/evidence/selections",
        json={"evidence_file_ids": [fid], "selected": True},
        headers={"X-CSRF-Token": io1_csrf},
    )

    from app.api.v1.dependencies import get_settings as _unused  # noqa: F401
    from app.ocr import OcrRepository
    from app.schemas.ocr import OcrJobStartRequest, OcrPageReviewRequest
    from app.security import ActorContext, Role

    fake_engine = _SyntheticMultilangPageFailEngine()
    mgr_service = OcrJobManager(settings, engine=fake_engine)
    db_mgr = DatabaseManager(settings)
    try:
        sess_info = io1_c.get("/api/v1/auth/session").json()["user"]
        actor = ActorContext(
            user_id=sess_info["user_id"],
            username=sess_info["username"],
            display_name=sess_info["display_name"],
            role=Role.IO,
            session_id="sess-test",
            must_change_password=False,
        )

        with db_mgr.session_scope() as session:
            job = mgr_service.start_ocr_job(
                session,
                actor,
                case_id=c1_id,
                payload=OcrJobStartRequest(
                    evidence_file_ids=[fid],
                    languages="eng+tam",
                    confirm_ocr=True,
                    run_async=False,
                ),
                db_manager=db_mgr,
            )
            assert job.status == "COMPLETED_WITH_WARNINGS"
            assert job.low_confidence_pages == 1
            assert job.failed_pages == 1

            # Verify unreviewed low-confidence page is NOT exposed in verified_extracts!
            verified_before = OcrRepository().list_verified_extracts(
                session, case_id=c1_id, job_id=job.id
            )
            assert verified_before == []

            # Retry job with page 2 now succeeding -> completes cleanly without duplicate page 1!
            fake_engine.fail_page_two = False
            retried = mgr_service.retry_ocr_job(
                session, actor, case_id=c1_id, job_id=job.id, db_manager=db_mgr, run_async=False
            )
            assert retried.failed_pages == 0
            pages = OcrRepository().list_pages(session, case_id=c1_id, job_id=job.id).items
            assert sorted(p.page_number for p in pages) == [1, 2]

            # IO reviews & corrects low-confidence Page 1 -> original text & confidence stay intact!
            p1 = next(p for p in pages if p.page_number == 1)
            assert p1.is_low_confidence is True
            assert p1.review_status == "PENDING_REVIEW"

            updated_p1 = mgr_service.review_page(
                session,
                actor,
                case_id=c1_id,
                page_id=p1.id,
                payload=OcrPageReviewRequest(
                    decision="CORRECTED",
                    reviewed_text="தமிழ் மற்றும் English Verified Correction",
                    review_notes="Verified against scan",
                ),
            )
            assert updated_p1.extracted_text == "தமிழ் மற்றும் English low-conf draft"
            assert updated_p1.confidence_score == 41.5
            assert updated_p1.review_status == "ACCEPTED"
            assert updated_p1.latest_reviewed_text == "தமிழ் மற்றும் English Verified Correction"
            assert updated_p1.reviewed_version_count == 1

            # Now Prompt 6 verified-extracts exposes both Page 1 (reviewed version) and Page 2!
            verified_after = OcrRepository().list_verified_extracts(
                session, case_id=c1_id, job_id=job.id
            )
            assert len(verified_after) == 2
            assert verified_after[0].text_source == "REVIEWED_VERSION"
            assert verified_after[0].output_label == OCR_OUTPUT_LABEL

            # Composite FK isolation blocks OcrPageResultModel referencing another case's job
            session.execute(text("PRAGMA foreign_keys=ON"))
            session.add(
                OcrPageResultModel(
                    id="cross-case-ocr-page",
                    case_id=c2_id,
                    job_id=job.id,
                    evidence_file_id=fid,
                    source_filename="mixed_tamil_2pg.pdf",
                    source_relative_path="mixed_tamil_2pg.pdf",
                    source_sha256="a" * 64,
                    page_number=99,
                    ocr_engine_name="tesseract",
                    ocr_engine_version="5.5.3",
                    language_config="eng",
                    output_label=OCR_OUTPUT_LABEL,
                    extracted_text="",
                    processing_status="COMPLETED",
                    review_status="UNREVIEWED",
                )
            )
            with pytest.raises(IntegrityError):
                session.flush()
            session.rollback()

            # Queued job cancellation + restart recovery of RUNNING job
            queued = OcrJobModel(
                id="queued-ocr-cancel",
                case_id=c1_id,
                initiated_by_id=actor.user_id,
                status="QUEUED",
                ocr_engine_name="tesseract",
                ocr_engine_version="5.5.3",
                requested_languages="eng",
                low_confidence_threshold=65.0,
            )
            running = OcrJobModel(
                id="running-ocr-stale",
                case_id=c1_id,
                initiated_by_id=actor.user_id,
                status="RUNNING",
                ocr_engine_name="tesseract",
                ocr_engine_version="5.5.3",
                requested_languages="eng",
                low_confidence_threshold=65.0,
            )
            session.add_all([queued, running])
            session.commit()

            cancelled = mgr_service.cancel_job(
                session, actor, case_id=c1_id, job_id="queued-ocr-cancel"
            )
            assert cancelled.status == "CANCELLED"
            recovered = OcrJobManager.recover_interrupted_jobs(session)
            assert recovered == 1
            assert session.get(OcrJobModel, "running-ocr-stale").status == "FAILED"  # type: ignore[union-attr]
    finally:
        db_mgr.dispose()


def test_benchmark_multipage_scanned_pdf_cpu_and_memory(tmp_path: Path) -> None:
    """Measure real offline CPU speed and Python heap peak across a 5-page scanned PDF."""
    settings, _, io1_c, _, io1_csrf, c1_id, ev_dir = _setup_ocr_env(tmp_path)
    pdf_path = ev_dir / "bench_5pg.pdf"
    _make_scanned_pdf(
        [[f"CYBERINVEST CASE BENCHMARK PAGE {idx}", f"TXN REF 9900{idx}"] for idx in range(1, 6)],
        pdf_path,
    )

    io1_c.post(
        f"/api/v1/cases/{c1_id}/evidence/folder",
        json={"folder_path": str(ev_dir), "confirm_assignment": True},
        headers={"X-CSRF-Token": io1_csrf},
    )
    io1_c.post(
        f"/api/v1/cases/{c1_id}/evidence/scans",
        json={"run_async": False},
        headers={"X-CSRF-Token": io1_csrf},
    )
    fid = io1_c.get(f"/api/v1/cases/{c1_id}/evidence/files").json()["items"][0]["id"]
    io1_c.post(
        f"/api/v1/cases/{c1_id}/evidence/selections",
        json={"evidence_file_ids": [fid], "selected": True},
        headers={"X-CSRF-Token": io1_csrf},
    )

    tracemalloc.start()
    t0 = time.perf_counter()
    res = io1_c.post(
        f"/api/v1/cases/{c1_id}/ocr/jobs",
        json={
            "evidence_file_ids": [fid],
            "languages": "eng",
            "confirm_ocr": True,
            "run_async": False,
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    elapsed = time.perf_counter() - t0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert res.status_code == 202
    job = res.json()
    assert job["total_pages"] == 5 and job["processed_pages"] == 5
    peak_mb = peak_bytes / (1024 * 1024)
    print(
        f"[OCR_BENCHMARK] 5 scanned PDF pages processed in {elapsed:.2f}s "
        f"(Python peak {peak_mb:.2f} MiB)"
    )
    assert elapsed < 60.0
