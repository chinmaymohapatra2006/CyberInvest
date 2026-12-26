"""Security and isolation integration tests for Case Management."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.config import AppEnvironment, AppSettings
from app.main import create_app


def _bootstrap_multi_io_env(
    tmp_path: Path,
) -> tuple[TestClient, TestClient, TestClient, str, str, str]:
    """Create isolated DB with 1 Admin and 2 synthetic IO accounts."""
    db_path = tmp_path / "cases_isolation.sqlite"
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
        bootstrap_token="CaseIsoBootstrapToken_24CharsPlus",
    )
    app = create_app(settings=settings)

    admin_client = TestClient(app)
    assert (
        admin_client.post(
            "/api/v1/auth/bootstrap",
            json={
                "setup_token": "CaseIsoBootstrapToken_24CharsPlus",
                "username": "case_admin",
                "display_name": "Case Admin",
                "password": "AdminStrongPassword!2026",
            },
        ).status_code
        == 201
    )
    admin_login = admin_client.post(
        "/api/v1/auth/login",
        json={"username": "case_admin", "password": "AdminStrongPassword!2026"},
    )
    admin_csrf = admin_login.json()["csrf_token"]

    for uname, dname in (("io_alpha", "Officer Alpha"), ("io_beta", "Officer Beta")):
        r = admin_client.post(
            "/api/v1/admin/accounts",
            json={
                "username": uname,
                "display_name": dname,
                "password": "OfficerStrongPass!2026",
                "role": "IO",
                "require_password_change": False,
            },
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert r.status_code == 201

    io1_client = TestClient(app)
    io1_csrf = io1_client.post(
        "/api/v1/auth/login",
        json={"username": "io_alpha", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]

    io2_client = TestClient(app)
    io2_csrf = io2_client.post(
        "/api/v1/auth/login",
        json={"username": "io_beta", "password": "OfficerStrongPass!2026"},
    ).json()["csrf_token"]

    return admin_client, io1_client, io2_client, admin_csrf, io1_csrf, io2_csrf


def test_case_creation_validation_idempotency_and_duplicate_rules(tmp_path: Path) -> None:
    admin_c, io1_c, io2_c, admin_csrf, io1_csrf, io2_csrf = _bootstrap_multi_io_env(tmp_path)
    with admin_c, io1_c, io2_c:
        # Admin denied case creation.
        admin_attempt = admin_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-001/2026",
                "incident_date": "2026-01-15",
                "police_station": "Cyber PS",
                "district": "Metro",
                "description": "Synthetic phishing report for testing.",
            },
            headers={"X-CSRF-Token": admin_csrf},
        )
        assert admin_attempt.status_code == 403

        # Future incident date rejected.
        future = (date.today() + timedelta(days=5)).isoformat()
        bad_date = io1_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-002/2026",
                "incident_date": future,
                "police_station": "Cyber PS",
                "district": "Metro",
                "description": "Synthetic phishing report for testing.",
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert bad_date.status_code == 422

        # Protected fields in create payload rejected (extra='forbid').
        forged_creator = io1_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-003/2026",
                "incident_date": "2026-01-15",
                "police_station": "Cyber PS",
                "district": "Metro",
                "description": "Synthetic phishing report for testing.",
                "created_by_id": "someone-else",
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert forged_creator.status_code == 422

        # Valid creation with idempotency key.
        payload = {
            "crime_number": " cr-100/2026 ",
            "incident_date": "2026-02-10",
            "police_station": "  Central   Cyber PS ",
            "district": "North District",
            "description": "Synthetic UPI fraud complaint involving mule accounts.",
            "idempotency_key": "idem-case-100-abc",
        }
        created = io1_c.post("/api/v1/cases", json=payload, headers={"X-CSRF-Token": io1_csrf})
        assert created.status_code == 201
        case_data = created.json()
        assert case_data["crime_number"] == "CR-100/2026"
        assert case_data["police_station"] == "Central Cyber PS"
        assert case_data["status"] == "OPEN"
        assert case_data["created_by_username"] == "io_alpha"
        assert len(case_data["history"]) == 1
        assert case_data["history"][0]["event_type"] == "CASE_CREATED"

        # Retry with same idempotency_key returns existing case (200) without duplicating.
        retry = io1_c.post("/api/v1/cases", json=payload, headers={"X-CSRF-Token": io1_csrf})
        assert retry.status_code == 200
        assert retry.json()["id"] == case_data["id"]

        # Duplicate crime number in same station & district rejected (409).
        dup = io1_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-100/2026",
                "incident_date": "2026-02-11",
                "police_station": "Central Cyber PS",
                "district": "North District",
                "description": "Duplicate crime number in same station.",
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert dup.status_code == 409

        # Same crime number in a DIFFERENT district/station is allowed for IO-2.
        other_station = io2_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-100/2026",
                "incident_date": "2026-02-11",
                "police_station": "South Cyber PS",
                "district": "South District",
                "description": "Same crime number in a separate jurisdiction.",
            },
            headers={"X-CSRF-Token": io2_csrf},
        )
        assert other_station.status_code == 201


def test_strict_cross_case_isolation_idor_and_admin_denial(tmp_path: Path) -> None:
    admin_c, io1_c, io2_c, admin_csrf, io1_csrf, io2_csrf = _bootstrap_multi_io_env(tmp_path)
    with admin_c, io1_c, io2_c:
        # Create 2 cases for IO-1 and 1 case for IO-2 with distinct synthetic keywords.
        c1 = io1_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-A1/2026",
                "incident_date": "2026-01-10",
                "police_station": "Alpha PS",
                "district": "East",
                "description": "Alpha unique keyword ZEBRA_CASE_ONE investigation.",
            },
            headers={"X-CSRF-Token": io1_csrf},
        ).json()
        c2 = io1_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-A2/2026",
                "incident_date": "2026-01-20",
                "police_station": "Alpha PS",
                "district": "East",
                "description": "Alpha second synthetic fraud case.",
            },
            headers={"X-CSRF-Token": io1_csrf},
        ).json()
        c3_beta = io2_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-B1/2026",
                "incident_date": "2026-02-05",
                "police_station": "Beta PS",
                "district": "West",
                "description": "Beta confidential keyword FALCON_SECRET_TWO.",
            },
            headers={"X-CSRF-Token": io2_csrf},
        ).json()

        # Dashboard counts are strictly scoped per IO.
        d1 = io1_c.get("/api/v1/cases/dashboard").json()
        d2 = io2_c.get("/api/v1/cases/dashboard").json()
        assert d1["total_cases"] == 2
        assert d2["total_cases"] == 1

        # Search and pagination never leak unauthorized cases or counts.
        list_io1 = io1_c.get("/api/v1/cases?search=FALCON_SECRET_TWO").json()
        assert list_io1["total"] == 0
        assert list_io1["items"] == []

        page_io1 = io1_c.get(
            "/api/v1/cases?page=1&page_size=1&sort_by=crime_number&sort_order=asc"
        ).json()
        assert page_io1["total"] == 2
        assert page_io1["total_pages"] == 2
        assert page_io1["items"][0]["crime_number"] == "CR-A1/2026"

        # IDOR attempts by IO-2 against IO-1's case return uniform 404 (no existence leak).
        idor_get = io2_c.get(f"/api/v1/cases/{c1['id']}")
        missing_get = io2_c.get("/api/v1/cases/00000000-0000-0000-0000-000000000000")
        bad_uuid = io2_c.get("/api/v1/cases/not-a-uuid")
        assert idor_get.status_code == 404
        assert missing_get.status_code == 404
        assert bad_uuid.status_code == 404
        assert idor_get.json()["message"] == missing_get.json()["message"]

        assert (
            io2_c.patch(
                f"/api/v1/cases/{c1['id']}",
                json={"expected_version": 1, "description": "Unauthorized tamper attempt."},
                headers={"X-CSRF-Token": io2_csrf},
            ).status_code
            == 404
        )
        assert (
            io2_c.post(
                f"/api/v1/cases/{c1['id']}/status",
                json={"expected_version": 1, "new_status": "CLOSED"},
                headers={"X-CSRF-Token": io2_csrf},
            ).status_code
            == 404
        )

        # Admin is denied (403) across ALL case endpoints, even with valid case IDs.
        for method, path, body in (
            ("GET", "/api/v1/cases/dashboard", None),
            ("GET", "/api/v1/cases", None),
            ("GET", f"/api/v1/cases/{c1['id']}", None),
            ("GET", f"/api/v1/cases/{c3_beta['id']}", None),
            ("PATCH", f"/api/v1/cases/{c1['id']}", {"expected_version": 1, "district": "X"}),
            (
                "POST",
                f"/api/v1/cases/{c1['id']}/status",
                {"expected_version": 1, "new_status": "CLOSED"},
            ),
            (
                "POST",
                f"/api/v1/cases/{c1['id']}/reopen",
                {"expected_version": 1, "reason": "Admin bypass attempt"},
            ),
        ):
            r = admin_c.request(
                method,
                path,
                json=body,
                headers={"X-CSRF-Token": admin_csrf} if method != "GET" else None,
            )
            assert r.status_code == 403, f"Admin was not denied on {method} {path}"

        # Admin audit logs contain CASE_ACCESS_DENIED & AUTHZ_DENIED, never case descriptions.
        audit = admin_c.get("/api/v1/admin/audit/events").json()
        assert audit["chain_valid"] is True
        assert "ZEBRA_CASE_ONE" not in str(audit)
        assert "FALCON_SECRET_TWO" not in str(audit)
        event_types = {e["event_type"] for e in audit["events"]}
        assert "CASE_ACCESS_DENIED" in event_types
        assert "AUTHZ_DENIED" in event_types
        assert c2["id"]  # keep lint clean


def test_updates_optimistic_concurrency_status_and_reopen_workflow(tmp_path: Path) -> None:
    _, io1_c, _, _, io1_csrf, _ = _bootstrap_multi_io_env(tmp_path)
    with io1_c:
        created = io1_c.post(
            "/api/v1/cases",
            json={
                "crime_number": "CR-500/2026",
                "incident_date": "2026-03-01",
                "police_station": "Central PS",
                "district": "Metro",
                "description": "Initial synthetic ransomware incident summary.",
            },
            headers={"X-CSRF-Token": io1_csrf},
        ).json()
        cid = created["id"]

        # Update permitted field; protected fields rejected.
        bad_patch = io1_c.patch(
            f"/api/v1/cases/{cid}",
            json={"expected_version": 1, "status": "CLOSED"},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert bad_patch.status_code == 422

        updated = io1_c.patch(
            f"/api/v1/cases/{cid}",
            json={
                "expected_version": 1,
                "description": "Updated synthetic ransomware summary with server count.",
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert updated.status_code == 200
        assert updated.json()["version"] == 2

        # Stale expected_version triggers optimistic concurrency conflict (409).
        stale_patch = io1_c.patch(
            f"/api/v1/cases/{cid}",
            json={"expected_version": 1, "district": "Other"},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert stale_patch.status_code == 409
        assert stale_patch.json()["error_code"] == "CASE_VERSION_CONFLICT"

        # Transition OPEN -> UNDER_INVESTIGATION -> CLOSED.
        s1 = io1_c.post(
            f"/api/v1/cases/{cid}/status",
            json={"expected_version": 2, "new_status": "UNDER_INVESTIGATION"},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert s1.status_code == 200
        s2 = io1_c.post(
            f"/api/v1/cases/{cid}/status",
            json={"expected_version": 3, "new_status": "CLOSED", "reason": "Finalized."},
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert s2.status_code == 200
        assert s2.json()["status"] == "CLOSED"

        # Closed case blocks direct edits & direct status transitions.
        assert (
            io1_c.patch(
                f"/api/v1/cases/{cid}",
                json={"expected_version": 4, "district": "Changed"},
                headers={"X-CSRF-Token": io1_csrf},
            ).status_code
            == 409
        )
        assert (
            io1_c.post(
                f"/api/v1/cases/{cid}/status",
                json={"expected_version": 4, "new_status": "OPEN"},
                headers={"X-CSRF-Token": io1_csrf},
            ).status_code
            == 409
        )

        # Reopen without valid reason rejected (422).
        assert (
            io1_c.post(
                f"/api/v1/cases/{cid}/reopen",
                json={"expected_version": 4, "reason": "short"},
                headers={"X-CSRF-Token": io1_csrf},
            ).status_code
            == 422
        )

        # Explicit reopen succeeds and records actor, timestamp, and reason.
        reopened = io1_c.post(
            f"/api/v1/cases/{cid}/reopen",
            json={
                "expected_version": 4,
                "target_status": "UNDER_INVESTIGATION",
                "reason": "Supplemental victim transaction log submitted.",
            },
            headers={"X-CSRF-Token": io1_csrf},
        )
        assert reopened.status_code == 200
        rj = reopened.json()
        assert rj["status"] == "UNDER_INVESTIGATION"
        assert rj["history"][0]["event_type"] == "CASE_REOPENED"
        assert (
            rj["history"][0]["changes"]["reason"]
            == "Supplemental victim transaction log submitted."
        )
