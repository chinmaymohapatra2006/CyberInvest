"""Unit tests for legal source registry, package integrity/tampering, & date applicability."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from app.database.legal_models import LegalActModel, LegalProvisionVersionModel
from app.legal import (
    ApplicabilityAnalyzer,
    LegalPackageVerifier,
    LegalSourceRegistry,
)
from app.legal.baseline_seed import build_baseline_legal_package


def test_official_source_allowlist_and_package_integrity() -> None:
    assert LegalSourceRegistry.is_official_url("https://www.indiacode.nic.in/handle/123456789/20062")
    assert LegalSourceRegistry.is_official_url("https://dot.gov.in")
    assert not LegalSourceRegistry.is_official_url("https://random-legal-blog.example.com/bns")
    assert not LegalSourceRegistry.is_official_url("http://www.indiacode.nic.in")

    pkg = build_baseline_legal_package()
    res = LegalPackageVerifier.verify_package(pkg)
    assert res.valid is True
    assert res.package_version == "legal-in-cyber-v1.0.0"

    # Tampered provision summary fails manifest & provision hash checks
    tampered = {**pkg, "provisions": [dict(p) for p in pkg["provisions"]]}
    tampered["provisions"][0]["summary_text"] = "Modified text"
    res_tampered = LegalPackageVerifier.verify_package(tampered)
    assert res_tampered.valid is False
    assert any("mismatch" in e.lower() for e in res_tampered.errors)

    # Unofficial URL rejected
    unofficial = {**pkg, "acts": [dict(a) for a in pkg["acts"]]}
    unofficial["acts"][0]["official_url"] = "https://unofficial-blog.org/bns"
    assert LegalPackageVerifier.verify_package(unofficial).valid is False

    # Executable payload keys rejected
    malicious = {**pkg, "__code__": "import os; os.system('id')"}
    res_mal = LegalPackageVerifier.verify_package(malicious)
    assert res_mal.valid is False

    # Outdated threshold (>180 days)
    old_dt = datetime.now(UTC) - timedelta(days=200)
    assert LegalPackageVerifier.is_outdated(old_dt) is True
    assert LegalPackageVerifier.is_outdated(datetime.now(UTC)) is False


def test_date_commencement_repeal_and_indeterminate_safeguards() -> None:
    bns_act = LegalActModel(
        id="act-1",
        act_code="BNS",
        act_name="Bharatiya Nyaya Sanhita, 2023",
        short_name="BNS 2023",
        enactment_year=2023,
        commencement_date=date(2024, 7, 1),
        repealed_date=None,
        repeals_act_code="IPC",
        status="IN_FORCE",
        source_authority_id="auth-1",
        official_url="https://www.indiacode.nic.in",
    )
    bns_ver = LegalProvisionVersionModel(
        id="ver-1",
        provision_id="prov-1",
        version_identifier="BNS-2023-ORIG",
        package_id="pkg-1",
        statutory_text=None,
        is_verbatim_text=False,
        summary_text="Summary",
        effective_from=date(2024, 7, 1),
        effective_to=None,
        verification_status="VERIFIED_OFFICIAL_SUMMARY",
        verified_at=datetime.now(UTC),
        official_source_url="https://www.indiacode.nic.in",
        source_authority_id="auth-1",
        provision_sha256="a" * 64,
        is_current=True,
    )

    # Pre-commencement incident date (before 2024-07-01) -> PRE_COMMENCEMENT
    pre = ApplicabilityAnalyzer.evaluate(
        act=bns_act, version=bns_ver, incident_date=date(2024, 5, 1)
    )
    assert pre.applicable_on_incident_date is False
    assert pre.status_label == "PRE_COMMENCEMENT"
    assert pre.requires_legal_cell_review is True

    # Missing incident date -> INDETERMINATE (never guesses)
    indet = ApplicabilityAnalyzer.evaluate(
        act=bns_act, version=bns_ver, incident_date=None
    )
    assert indet.can_determine is False
    assert indet.status_label == "INDETERMINATE"

    # Post-commencement -> TRANSITIONAL (notes legacy replacement)
    post = ApplicabilityAnalyzer.evaluate(
        act=bns_act, version=bns_ver, incident_date=date(2025, 1, 15)
    )
    assert post.applicable_on_incident_date is True
    assert post.status_label == "TRANSITIONAL"
