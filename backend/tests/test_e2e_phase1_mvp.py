"""Prompt 13 End-to-End Integration, Security Isolation & 100k-Row Pipeline Benchmark."""

from __future__ import annotations

import hashlib
import io
import shutil
import time
import tracemalloc
from pathlib import Path

import fitz
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.config import AppEnvironment, AppSettings
from app.main import create_app


def _make_png(lines: list[str], *, size: tuple[int, int] = (920, 220)) -> bytes:
    img = Image.new("RGB", size, color="white")
    draw = ImageDraw.Draw(img)
    font_path = Path(r"C:\Windows\Fonts\Nirmala.ttc")
    font = (
        ImageFont.truetype(str(font_path), 32)
        if font_path.is_file()
        else ImageFont.load_default()
    )
    y = 24
    for ln in lines:
        draw.text((24, y), ln, fill="black", font=font)
        y += 48
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf(pages: list[list[str]], dest: Path) -> None:
    doc = fitz.open()
    for lines in pages:
        png = _make_png(lines, size=(920, 240))
        page = doc.new_page(width=600, height=220)
        page.insert_image(fitz.Rect(20, 20, 580, 200), stream=png)
    doc.save(str(dest))
    doc.close()


def _setup_mvp_app(tmp_path: Path, name: str) -> tuple[AppSettings, object]:
    db_path = tmp_path / f"{name}.sqlite"
    docs_out = tmp_path / f"{name}_generated_docs"
    ocr_tmp = tmp_path / f"{name}_ocr_tmp"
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
        bootstrap_token="MvpE2EBootstrapToken_24Char",
        documents_output_dir=str(docs_out),
        ocr_temp_dir=str(ocr_tmp),
        ocr_low_confidence_threshold=65.0,
    )
    return settings, create_app(settings=settings)


def test_full_phase1_22_step_investigation_workflow(tmp_path: Path) -> None:
    """Validate complete 22-step synthetic IO workflow, RBAC isolation, & integrity."""
    settings, app = _setup_mvp_app(tmp_path, "mvp_22_step")
    admin_c = TestClient(app)
    io_c = TestClient(app)
    other_io_c = TestClient(app)

    # Admin bootstrap and IO account provisioning
    assert (
        admin_c.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "MvpE2EBootstrapToken_24Char",
                "username": "mvp_admin",
                "display_name": "MVP Administrator",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "mvp_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]

    for uname, dname in (("io_mvp_primary", "Primary IO"), ("io_mvp_other", "Other IO")):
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

    # Step 1: IO logs in
    io_csrf = io_c.post(
        "/api/v1/auth/login",
        json={"username": "io_mvp_primary", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    other_io_c.post(
        "/api/v1/auth/login",
        json={"username": "io_mvp_other", "password": "OfficerStrongPass!2026"},
    )

    # Stage isolated copy of synthetic dataset + scanned PDF + malformed row + unsupported binary
    ev_dir = tmp_path / "case_evidence_folder"
    ev_dir.mkdir()
    repo_root = Path(__file__).resolve().parents[2]
    synth_dir = repo_root / "demo" / "synthetic_dataset"
    for fname in ("bank_synthetic.csv", "caf_synthetic.csv"):
        shutil.copy2(synth_dir / fname, ev_dir / fname)

    # Add CDR with 1 deliberate invalid row to verify rejected-row tracking alongside demo rows
    cdr_text = (synth_dir / "cdr_synthetic.csv").read_text(encoding="utf-8")
    cdr_with_bad = (
        cdr_text
        + "NOT_A_NUMBER,9000000002,BAD_TIMESTAMP,-15,OUTGOING,"
        + "350000000000001,404000000000001,CELL-ERR,Err\n"
    )
    (ev_dir / "cdr_synthetic.csv").write_text(cdr_with_bad, encoding="utf-8")
    _make_scanned_pdf([["SYNTHETIC SUBSCRIBER NOTICE 9000000001"]], ev_dir / "notice_scan.pdf")
    (ev_dir / "unknown_blob.bin").write_bytes(b"\x00\x01\x02BINARY_EVIDENCE")

    # Record initial raw SHA-256 of every source file to prove zero original mutation
    baseline_hashes: dict[str, bytes] = {
        p.name: p.read_bytes() for p in sorted(ev_dir.iterdir()) if p.is_file()
    }

    # Step 2: IO creates case
    case_resp = io_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-MVP-E2E/2026",
            "incident_date": "2026-01-10",
            "police_station": "Chennai Cyber PS",
            "district": "Chennai",
            "description": "Synthetic end-to-end verification case.",
        },
        headers={"X-CSRF-Token": io_csrf},
    )
    assert case_resp.status_code == 201
    case_id = case_resp.json()["id"]

    # Backend RBAC / IDOR guard checks on case
    assert admin_c.get(f"/api/v1/cases/{case_id}").status_code == 403
    assert other_io_c.get(f"/api/v1/cases/{case_id}").status_code == 404

    # Step 3: IO assigns existing evidence folder manually
    assign_resp = io_c.post(
        f"/api/v1/cases/{case_id}/evidence/folder",
        json={"folder_path": str(ev_dir), "confirm_assignment": True},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert assign_resp.status_code == 201

    # Steps 4-5: Scan folder & verify inventory (supported + unsupported files + hashes)
    scan_resp = io_c.post(
        f"/api/v1/cases/{case_id}/evidence/scans",
        json={"run_async": False},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert scan_resp.status_code == 202
    assert scan_resp.json()["status"] in {"COMPLETED", "COMPLETED_WITH_WARNINGS"}

    inv_resp = io_c.get(f"/api/v1/cases/{case_id}/evidence/files?page_size=50")
    assert inv_resp.status_code == 200
    files_by_name = {item["filename"]: item for item in inv_resp.json()["items"]}
    assert set(files_by_name.keys()) == set(baseline_hashes.keys())
    assert files_by_name["unknown_blob.bin"]["detected_category"] == "UNSUPPORTED"
    for fname, item in files_by_name.items():
        expected_sha = hashlib.sha256(baseline_hashes[fname]).hexdigest()
        assert item["baseline_sha256"] == expected_sha

    # Steps 6-7: Select CDR, Bank, CAF, PDF; re-verify integrity
    target_names = [
        "cdr_synthetic.csv",
        "bank_synthetic.csv",
        "caf_synthetic.csv",
        "notice_scan.pdf",
    ]
    target_ids = [files_by_name[n]["id"] for n in target_names]
    assert (
        io_c.post(
            f"/api/v1/cases/{case_id}/evidence/selections",
            json={"evidence_file_ids": target_ids, "selected": True},
            headers={"X-CSRF-Token": io_csrf},
        ).status_code
        == 200
    )
    for fid in target_ids:
        v_resp = io_c.post(
            f"/api/v1/cases/{case_id}/evidence/files/{fid}/verify",
            headers={"X-CSRF-Token": io_csrf},
        )
        assert v_resp.status_code == 200
        assert v_resp.json()["file"]["integrity_status"] == "MATCH"

    # Steps 8-9: Classify, preview/save mappings, confirm parsing & check rejected row
    cls_map = {
        "cdr_synthetic.csv": "CDR",
        "bank_synthetic.csv": "BANK",
        "caf_synthetic.csv": "CAF",
    }
    csv_ids: list[str] = []
    for fname, cls_name in cls_map.items():
        fid = files_by_name[fname]["id"]
        csv_ids.append(fid)
        assert (
            io_c.patch(
                f"/api/v1/cases/{case_id}/evidence/files/{fid}/classification",
                json={"classification": cls_name, "action": "CONFIRM"},
                headers={"X-CSRF-Token": io_csrf},
            ).status_code
            == 200
        )
        prev = io_c.post(
            f"/api/v1/cases/{case_id}/processing/files/{fid}/mapping-preview",
            headers={"X-CSRF-Token": io_csrf},
        )
        assert prev.status_code == 200
        prev_body = prev.json()
        assert (
            io_c.put(
                f"/api/v1/cases/{case_id}/processing/files/{fid}/mapping",
                json={
                    "header_row_index": prev_body["header_row_index"],
                    "mappings": prev_body["suggested_mappings"],
                },
                headers={"X-CSRF-Token": io_csrf},
            ).status_code
            == 200
        )

    proc_resp = io_c.post(
        f"/api/v1/cases/{case_id}/processing/jobs",
        json={"evidence_file_ids": csv_ids, "confirm_processing": True, "run_async": False},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert proc_resp.status_code == 202
    assert proc_resp.json()["status"] in {"COMPLETED", "COMPLETED_WITH_WARNINGS"}
    rejected = io_c.get(f"/api/v1/cases/{case_id}/processing/rejected").json()
    assert rejected["total"] >= 1

    # Steps 10-11: Local OCR when Tesseract eng pack is installed; review page
    caps = io_c.get("/api/v1/ocr/capabilities").json()
    if caps["engine_available"] and "eng" in caps["installed_packs"]:
        ocr_job = io_c.post(
            f"/api/v1/cases/{case_id}/ocr/jobs",
            json={
                "evidence_file_ids": [files_by_name["notice_scan.pdf"]["id"]],
                "languages": "eng",
                "confirm_ocr": True,
                "run_async": False,
            },
            headers={"X-CSRF-Token": io_csrf},
        )
        assert ocr_job.status_code == 202
        pages = io_c.get(f"/api/v1/cases/{case_id}/ocr/pages").json()["items"]
        assert len(pages) == 1
        assert pages[0]["output_label"] == "PROCESSED EXTRACT (OCR)"
        rev = io_c.post(
            f"/api/v1/cases/{case_id}/ocr/pages/{pages[0]['id']}/review",
            json={"decision": "ACCEPTED", "review_notes": "Reviewed in E2E"},
            headers={"X-CSRF-Token": io_csrf},
        )
        assert rev.status_code == 200

    # Steps 12-14: Investigation chat, unconfigured model status, deterministic tool
    assert io_c.get("/api/v1/models/status").json()["status"] == "UNAVAILABLE"
    tools = io_c.get("/api/v1/agent/tools").json()
    assert len(tools) >= 20

    conv = io_c.post(
        f"/api/v1/cases/{case_id}/chat/conversations",
        json={"title": "E2E Investigation Thread"},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert conv.status_code == 201
    conv_id = conv.json()["id"]

    det_msg = io_c.post(
        f"/api/v1/cases/{case_id}/chat/conversations/{conv_id}/messages",
        json={"message_text": "case summary", "requested_tool": "case.summary"},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert det_msg.status_code == 201
    assert det_msg.json()["agent_message"]["processing_status"] == "COMPLETED"
    assert det_msg.json()["agent_message"]["response_type"] == "DETERMINISTIC_RESULT"

    unsup_msg = io_c.post(
        f"/api/v1/cases/{case_id}/chat/conversations/{conv_id}/messages",
        json={"message_text": "Please explain the suspect motive in Tamil and English."},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert unsup_msg.status_code == 201
    assert unsup_msg.json()["agent_message"]["processing_status"] == "MODEL_UNAVAILABLE"

    # Admin blocked from chat
    assert (
        admin_c.get(f"/api/v1/cases/{case_id}/chat/conversations").status_code == 403
    )

    # Step 15: Deterministic Analysis Engine
    num_job = io_c.post(
        f"/api/v1/cases/{case_id}/analysis/jobs",
        json={"analysis_type": "NUMBER_PROFILE", "parameters": {"target_number": "9000000001"}},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert num_job.status_code == 201
    num_findings = num_job.json()["findings"]
    assert len(num_findings) >= 1
    assert len(num_findings[0]["source_references"]) >= 1

    corr_job = io_c.post(
        f"/api/v1/cases/{case_id}/analysis/jobs",
        json={"analysis_type": "CDR_BANK_CORRELATION", "parameters": {"window_minutes": 30}},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert corr_job.status_code == 201

    # Step 16: Investigation Guidance identifies gaps (9000000003/9000000004 missing CAF)
    guide = io_c.post(
        f"/api/v1/cases/{case_id}/guidance/assess",
        json={},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert guide.status_code == 201
    g_body = guide.json()
    assert g_body["completeness"]["cdr_count"] >= 6
    assert len(g_body["recommendations"]) >= 1
    first_rec_id = g_body["recommendations"][0]["id"]
    rec_up = io_c.patch(
        f"/api/v1/cases/{case_id}/guidance/recommendations/{first_rec_id}/status",
        json={"status": "ACCEPTED", "explanation": "Accepted for telecom KYC follow-up"},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert rec_up.status_code == 200

    # Step 17: Legal reference only retrieved on explicit request
    legal_hits = io_c.get("/api/v1/legal/search?act_code=IT_ACT&section_number=66D")
    assert legal_hits.status_code == 200
    assert len(legal_hits.json()) >= 1
    adv = io_c.post(
        f"/api/v1/cases/{case_id}/legal/advisory",
        json={
            "question_asked": "Check IT Act Section 66D applicability for impersonation.",
            "selected_facts": ["Observed calls & UPI credits in synthetic evidence."],
            "act_code": "IT_ACT",
            "section_number": "66D",
        },
        headers={"X-CSRF-Token": io_csrf},
    )
    assert adv.status_code == 201
    legal_ref_id = adv.json()[0]["id"]

    # Steps 18-21: Generate & finalize PDF Investigation Report + TXT Email Draft + v2 version
    prev_rpt = io_c.post(
        f"/api/v1/cases/{case_id}/documents/preview",
        json={
            "document_type": "REPORT",
            "output_format": "PDF",
            "template_code": "RPT-CASE-INV_EN",
            "fields": {"investigation_scope": "E2E deterministic Phase 1 MVP verification."},
            "selected_analysis_job_ids": [
                num_job.json()["job"]["id"],
                corr_job.json()["job"]["id"],
            ],
            "selected_legal_reference_ids": [legal_ref_id],
            "selected_evidence_file_ids": target_ids,
        },
        headers={"X-CSRF-Token": io_csrf},
    )
    assert prev_rpt.status_code == 201
    doc_id = prev_rpt.json()["id"]

    fin_rpt = io_c.post(
        f"/api/v1/cases/{case_id}/documents/{doc_id}/finalize",
        json={"confirm_finalization": True},
        headers={"X-CSRF-Token": io_csrf},
    )
    assert fin_rpt.status_code == 200
    doc_sha = fin_rpt.json()["file_sha256"]
    assert doc_sha is not None

    dl = io_c.get(f"/api/v1/cases/{case_id}/documents/{doc_id}/download")
    assert dl.status_code == 200
    assert hashlib.sha256(dl.content).hexdigest() == doc_sha
    pdf_doc = fitz.open(stream=dl.content, filetype="pdf")
    pdf_text = "\n".join(page.get_text() for page in pdf_doc).replace("\xa0", " ")
    pdf_doc.close()
    disclaimer = "This document is a processed extract. Original files are preserved unaltered."
    assert disclaimer in pdf_text

    # Official Email Draft preview & finalize
    prev_eml = io_c.post(
        f"/api/v1/cases/{case_id}/documents/preview",
        json={
            "document_type": "EMAIL_DRAFT",
            "output_format": "TXT",
            "template_code": "EML-OFFICIAL-DRAFT_EN",
            "fields": {
                "recipient_email": "nodal.officer@example.invalid",
                "subject": "CAF KYC Request - CR-MVP-E2E/2026",
                "request_details": "Request subscriber details for synthetic numbers.",
            },
            "sensitive_identifiers_confirmed": True,
        },
        headers={"X-CSRF-Token": io_csrf},
    )
    assert prev_eml.status_code == 201
    assert (
        io_c.post(
            f"/api/v1/cases/{case_id}/documents/{prev_eml.json()['id']}/finalize",
            json={"confirm_finalization": True},
            headers={"X-CSRF-Token": io_csrf},
        ).status_code
        == 200
    )

    # Regenerate report -> v2 preserves v1 and marks v1 superseded
    regen = io_c.post(
        f"/api/v1/cases/{case_id}/documents/{doc_id}/regenerate",
        headers={"X-CSRF-Token": io_csrf},
    )
    assert regen.status_code == 201
    assert regen.json()["version_number"] == 2

    # Admin and other IO blocked from documents
    assert admin_c.get(f"/api/v1/cases/{case_id}/documents/{doc_id}/download").status_code == 403
    assert other_io_c.get(f"/api/v1/cases/{case_id}/documents/{doc_id}/download").status_code == 404

    # Step 22: Retrieve case & history, verify Admin audit hash chain, verify original files intact
    reopen_case = io_c.get(f"/api/v1/cases/{case_id}")
    assert reopen_case.status_code == 200
    history_msgs = io_c.get(
        f"/api/v1/cases/{case_id}/chat/conversations/{conv_id}/messages"
    ).json()
    assert len(history_msgs) >= 4

    audit_resp = admin_c.get("/api/v1/admin/audit/events?limit=200")
    assert audit_resp.status_code == 200
    assert audit_resp.json()["chain_valid"] is True

    # Generated docs stored strictly outside evidence folder; original bytes untouched
    assert len(list(Path(settings.documents_output_dir).glob("**/*"))) >= 2
    current_files = {p.name: p.read_bytes() for p in sorted(ev_dir.iterdir()) if p.is_file()}
    assert current_files == baseline_hashes


def test_e2e_100k_cdr_pipeline_benchmark(tmp_path: Path) -> None:
    """Measure end-to-end 100k-row CDR CSV scan -> parse+DB insert -> NumberProfile query."""
    _, app = _setup_mvp_app(tmp_path, "mvp_100k_bench")
    admin_c = TestClient(app)
    io_c = TestClient(app)

    admin_c.post(
        "/api/v1/auth/bootstrap",
        json={
            "setup_token": "MvpE2EBootstrapToken_24Char",
            "username": "bench_admin",
            "display_name": "Bench Admin",
            "password": "AdminStrongPassword!2026",
        },
    )
    a_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "bench_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]
    admin_c.post(
        "/api/v1/admin/accounts",
        json={
            "username": "io_bench",
            "display_name": "Bench IO",
            "password": "OfficerStrongPass!2026",
            "role": "IO",
            "require_password_change": False,
        },
        headers={"X-CSRF-Token": a_csrf},
    )
    io_csrf = io_c.post(
        "/api/v1/auth/login",
        json={"username": "io_bench", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]

    ev_dir = tmp_path / "bench_ev"
    ev_dir.mkdir()
    csv_path = ev_dir / "cdr_100k.csv"
    header = (
        "calling_number,called_number,call_timestamp,duration_seconds,"
        "call_type,imei,imsi,cell_id,tower_location\n"
    )
    rows = [
        (
            f"90000{i % 50:05d},91111{i % 200:05d},2026-01-{(i % 28) + 1:02d}T"
            f"{i % 24:02d}:{i % 60:02d}:00Z,{(i % 300) + 10},OUTGOING,"
            f"35000000000{i % 10:04d},40400000000{i % 10:04d},CELL-{i % 25:03d},Sector {i % 10}\n"
        )
        for i in range(100_000)
    ]
    csv_path.write_text(header + "".join(rows), encoding="utf-8")

    case_id = io_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-BENCH-100K/2026",
            "incident_date": "2026-01-15",
            "police_station": "Benchmark PS",
            "district": "Chennai",
            "description": "100k CDR pipeline benchmark.",
        },
        headers={"X-CSRF-Token": io_csrf},
    ).json()["id"]

    io_c.post(
        f"/api/v1/cases/{case_id}/evidence/folder",
        json={"folder_path": str(ev_dir), "confirm_assignment": True},
        headers={"X-CSRF-Token": io_csrf},
    )

    tracemalloc.start()
    t0 = time.perf_counter()
    assert (
        io_c.post(
            f"/api/v1/cases/{case_id}/evidence/scans",
            json={"run_async": False},
            headers={"X-CSRF-Token": io_csrf},
        ).status_code
        == 202
    )
    t_scan = time.perf_counter() - t0

    file_id = io_c.get(f"/api/v1/cases/{case_id}/evidence/files").json()["items"][0]["id"]
    io_c.post(
        f"/api/v1/cases/{case_id}/evidence/selections",
        json={"evidence_file_ids": [file_id], "selected": True},
        headers={"X-CSRF-Token": io_csrf},
    )
    io_c.patch(
        f"/api/v1/cases/{case_id}/evidence/files/{file_id}/classification",
        json={"classification": "CDR", "action": "CONFIRM"},
        headers={"X-CSRF-Token": io_csrf},
    )
    prev = io_c.post(
        f"/api/v1/cases/{case_id}/processing/files/{file_id}/mapping-preview",
        headers={"X-CSRF-Token": io_csrf},
    ).json()
    io_c.put(
        f"/api/v1/cases/{case_id}/processing/files/{file_id}/mapping",
        json={"header_row_index": prev["header_row_index"], "mappings": prev["suggested_mappings"]},
        headers={"X-CSRF-Token": io_csrf},
    )

    t1 = time.perf_counter()
    job = io_c.post(
        f"/api/v1/cases/{case_id}/processing/jobs",
        json={"evidence_file_ids": [file_id], "confirm_processing": True, "run_async": False},
        headers={"X-CSRF-Token": io_csrf},
    )
    t_parse = time.perf_counter() - t1
    assert job.status_code == 202
    assert job.json()["accepted_rows"] == 100_000

    t2 = time.perf_counter()
    np_resp = io_c.post(
        f"/api/v1/cases/{case_id}/analysis/jobs",
        json={"analysis_type": "NUMBER_PROFILE", "parameters": {"target_number": "9000000000"}},
        headers={"X-CSRF-Token": io_csrf},
    )
    t_analysis = time.perf_counter() - t2
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    assert np_resp.status_code == 201
    assert np_resp.json()["findings"][0]["result_payload"]["total_calls"] == 2000
    print(
        f"\n[100k E2E Benchmark] scan={t_scan:.3f}s, parse_100k={t_parse:.3f}s, "
        f"analysis_profile={t_analysis:.3f}s, peak_mem={peak_bytes / (1024 * 1024):.2f} MiB"
    )
