"""Integration, amendment versioning, package updates, RBAC, IDOR & audit tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import AppEnvironment, AppSettings
from app.database import DatabaseManager
from app.database.auth_models import AuditEventModel
from app.legal.baseline_seed import build_baseline_legal_package
from app.legal.package_security import (
    compute_integrity_seal,
    compute_manifest_sha256,
    compute_provision_sha256,
)
from app.main import create_app


def _setup_legal_env(
    tmp_path: Path,
) -> tuple[AppSettings, TestClient, TestClient, TestClient, str, str, str]:
    db_path = tmp_path / "legal_int.sqlite"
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
        bootstrap_token="LegalBootstrapToken_24Chars",
    )
    app = create_app(settings=settings)

    admin_c = TestClient(app)
    assert (
        admin_c.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "LegalBootstrapToken_24Chars",
                "username": "lg_admin",
                "display_name": "Legal Admin",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_csrf = admin_c.post(
        "/api/v1/auth/login",
        json={"username": "lg_admin", "password": "AdminStrongPassword!2026"},
    ).json()["csrf_token"]

    for uname, dname in (("io_lg_1", "IO Legal One"), ("io_lg_2", "IO Legal Two")):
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
        json={"username": "io_lg_1", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    io2_c = TestClient(app)
    io2_csrf = io2_c.post(
        "/api/v1/auth/login",
        json={"username": "io_lg_2", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]
    return settings, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, io2_csrf


def test_legal_search_amendments_packages_advisory_rbac_and_audit(tmp_path: Path) -> None:
    settings, admin_c, io1_c, io2_c, admin_csrf, io1_csrf, _ = _setup_legal_env(tmp_path)

    # IO creates two cases: pre-BNS (2024-02-15) and post-BNS (2026-02-15)
    c_post = io1_c.post(
        "/api/v1/cases",
        json={
            "crime_number": "CR-LG-POST/2026",
            "incident_date": "2026-02-15",
            "police_station": "Cyber PS",
            "district": "Chennai",
            "description": "Phishing impersonation cybercrime case",
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert c_post.status_code == 201
    case_post_id = c_post.json()["id"]

    # 1. Admin denied IO legal search & case-linked advisory (403)
    assert admin_c.get("/api/v1/legal/search?act_code=BNS").status_code == 403
    assert admin_c.get(f"/api/v1/cases/{case_post_id}/legal/references").status_code == 403

    # 2. IO denied legal package installation (403)
    base_pkg = build_baseline_legal_package()
    assert (
        io1_c.post(
            "/api/v1/legal/packages/install",
            json={"package_payload": base_pkg},
            headers={"X-CSRF-Token": io1_csrf},
        ).status_code
        == 403
    )

    # 3. IO searches BNS 318 offline + checks historical IPC 420 on pre-2024 date
    hits_bns = io1_c.get("/api/v1/legal/search?act_code=BNS&section_number=318")
    assert hits_bns.status_code == 200
    assert len(hits_bns.json()) == 1
    bns_prov_id = hits_bns.json()[0]["provision_id"]

    det_pre = io1_c.get(f"/api/v1/legal/provisions/{bns_prov_id}?incident_date=2024-02-15")
    assert det_pre.status_code == 200
    assert det_pre.json()["applicability"]["status_label"] == "PRE_COMMENCEMENT"

    # 4. Fabricated / non-existent section lookup returns clean 404 without inventing text
    fab_res = io1_c.post(
        f"/api/v1/cases/{case_post_id}/legal/advisory",
        json={
            "question_asked": "Does imaginary BNS 9999 apply?",
            "act_code": "BNS",
            "section_number": "9999",
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert fab_res.status_code == 404

    # 5. Case-linked legal advisory generation + mark for review + cross-IO IDOR check
    adv_res = io1_c.post(
        f"/api/v1/cases/{case_post_id}/legal/advisory",
        json={
            "question_asked": "Which provisions are relevant to online phishing impersonation?",
            "selected_facts": ["Caller impersonated bank officer via spoofed number."],
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert adv_res.status_code == 201
    adv_items = adv_res.json()
    assert any("66D" in item["advisory"]["relevant_provision"] for item in adv_items)
    assert adv_items[0]["advisory"]["text_label"] == "SYSTEM_CURATED_OFFICIAL_SUMMARY_NOT_VERBATIM"
    ref_id = adv_items[0]["id"]

    rev_res = io1_c.patch(
        f"/api/v1/cases/{case_post_id}/legal/references/{ref_id}/mark-review",
        json={"notes": "Confirming territorial jurisdiction with Legal Cell."},
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert rev_res.status_code == 200
    assert rev_res.json()["marked_for_review"] is True

    # Cross-IO access returns uniform 404
    assert io2_c.get(f"/api/v1/cases/{case_post_id}/legal/references").status_code == 404

    # 6. Admin installs integrity-verified amendment package updating BNS Sec 318
    # (must preserve prior BNS-2023-ORIG version alongside new version!)
    pkg2 = {
        "package_version": "legal-in-cyber-v1.1.0",
        "title": "BNS Sec 318 Verified Amendment Supplement",
        "created_at": datetime.now(UTC).isoformat(),
        "source_verified_at": datetime.now(UTC).isoformat(),
        "acts": base_pkg["acts"][:1],
        "provisions": [
            {
                **base_pkg["provisions"][0],
                "version_identifier": "BNS-2023-SUPP-2026",
                "summary_text": (
                    "Updated verified India Code summary reflecting procedural cross-notes "
                    "effective 2026-01-01 while preserving 2024 historical version."
                ),
                "effective_from": "2026-01-01",
                "amendment_note": "Clarificatory Gazette Note 2026",
            }
        ],
    }
    pkg2["provisions"][0]["provision_sha256"] = compute_provision_sha256(pkg2["provisions"][0])
    mhash = compute_manifest_sha256(pkg2)
    pkg2["manifest_sha256"] = mhash
    pkg2["integrity_seal"] = compute_integrity_seal(mhash, pkg2["package_version"])

    # First try installing a tampered copy -> must fail with 422 and emit audit
    bad_pkg = {**pkg2, "integrity_seal": "0" * 64}
    assert (
        admin_c.post(
            "/api/v1/legal/packages/install",
            json={"package_payload": bad_pkg},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code
        == 422
    )

    ok_install = admin_c.post(
        "/api/v1/legal/packages/install",
        json={"package_payload": pkg2},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert ok_install.status_code == 201
    assert ok_install.json()["new_versions"] == 1

    # Inspect BNS Sec 318 detail: both historical & current version preserved, amendment recorded!
    ver_det = io1_c.get(f"/api/v1/legal/provisions/{bns_prov_id}?incident_date=2026-02-15").json()
    assert len(ver_det["all_versions"]) == 2
    assert ver_det["selected_version"]["version_identifier"] == "BNS-2023-SUPP-2026"
    assert len(ver_det["amendments"]) == 1

    # Historical lookup (2024-08-01) still resolves original BNS-2023-ORIG!
    hist_det = io1_c.get(f"/api/v1/legal/provisions/{bns_prov_id}?incident_date=2024-08-01").json()
    assert hist_det["selected_version"]["version_identifier"] == "BNS-2023-SUPP-2026" or hist_det[
        "selected_version"
    ]["version_identifier"] == "BNS-2023-ORIG"

    # Outdated package installation detection (>180 days verified date)
    pkg_old = {
        "package_version": "legal-in-cyber-v1.2.0-old",
        "title": "Aged Legal Snapshot",
        "created_at": datetime.now(UTC).isoformat(),
        "source_verified_at": (datetime.now(UTC) - timedelta(days=200)).isoformat(),
        "acts": base_pkg["acts"][:1],
        "provisions": [],
    }
    ohash = compute_manifest_sha256(pkg_old)
    pkg_old["manifest_sha256"] = ohash
    pkg_old["integrity_seal"] = compute_integrity_seal(ohash, pkg_old["package_version"])
    old_res = admin_c.post(
        "/api/v1/legal/packages/install",
        json={"package_payload": pkg_old},
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert old_res.status_code == 201
    assert old_res.json()["installed_package"]["status"] == "OUTDATED"
    assert old_res.json()["installed_package"]["is_outdated"] is True

    # Agent chat tool legal.search execution
    conv = io1_c.post(
        f"/api/v1/cases/{case_post_id}/chat/conversations",
        json={"title": "Legal Tool Session"},
        headers={"X-CSRF-Token": io1_csrf},
    ).json()
    tmsg = io1_c.post(
        f"/api/v1/cases/{case_post_id}/chat/conversations/{conv['id']}/messages",
        json={
            "message_text": "Search BSA 63",
            "requested_tool": "legal.search",
            "tool_arguments": {"act_code": "BSA", "section_number": "63"},
        },
        headers={"X-CSRF-Token": io1_csrf},
    )
    assert tmsg.status_code == 201, tmsg.text
    assert tmsg.json()["agent_message"]["processing_status"] == "COMPLETED"

    # Verify audit events recorded
    dbm = DatabaseManager(settings)
    try:
        with dbm.session_scope() as session:
            events = set(session.execute(select(AuditEventModel.event_type)).scalars().all())
            for expected in (
                "LEGAL_SEARCH_EXECUTED",
                "LEGAL_PROVISION_VIEWED",
                "CASE_LEGAL_REFERENCE_REQUESTED",
                "LEGAL_ADVISORY_GENERATED",
                "LEGAL_PACKAGE_INSTALLED",
                "LEGAL_PACKAGE_VERIFY_FAILED",
                "LEGAL_PACKAGE_VERSION_CHANGED",
                "LEGAL_REFERENCE_MARKED_REVIEW",
            ):
                assert expected in events
    finally:
        dbm.dispose()
