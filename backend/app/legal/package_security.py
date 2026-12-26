"""Integrity verification, safe schema checks, & staleness checks for legal packages."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from app.legal.contracts import PACKAGE_STALENESS_DAYS, PackageVerificationResult
from app.legal.sources import LegalSourceRegistry

_FORBIDDEN_KEYS = frozenset({"__code__", "exec", "eval", "script", "python", "__import__", "cmd"})


def compute_provision_sha256(prov: dict[str, Any]) -> str:
    """Compute canonical SHA-256 hash over immutable provision content & source."""
    canonical_obj = {
        "act_code": str(prov.get("act_code", "")).strip().upper(),
        "section_number": str(prov.get("section_number", "")).strip(),
        "heading": str(prov.get("heading", "")).strip(),
        "version_identifier": str(prov.get("version_identifier", "")).strip(),
        "statutory_text": prov.get("statutory_text"),
        "is_verbatim_text": bool(prov.get("is_verbatim_text", False)),
        "summary_text": str(prov.get("summary_text", "")).strip(),
        "official_source_url": str(prov.get("official_source_url", "")).strip(),
    }
    encoded = json.dumps(canonical_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_manifest_sha256(package_payload: dict[str, Any]) -> str:
    """Compute canonical SHA-256 over package metadata, acts, and ordered provisions."""
    manifest_body = {
        "package_version": package_payload.get("package_version"),
        "title": package_payload.get("title"),
        "created_at": package_payload.get("created_at"),
        "source_verified_at": package_payload.get("source_verified_at"),
        "acts": package_payload.get("acts", []),
        "provisions": package_payload.get("provisions", []),
    }
    encoded = json.dumps(manifest_body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def compute_integrity_seal(manifest_sha256: str, package_version: str) -> str:
    """Deterministic SHA-256 integrity seal bound to manifest digest and version."""
    return hashlib.sha256(f"{manifest_sha256}:{package_version}".encode()).hexdigest()


def _scan_forbidden_keys(obj: Any) -> list[str]:
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in _FORBIDDEN_KEYS:
                found.append(str(k))
            found.extend(_scan_forbidden_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_scan_forbidden_keys(item))
    return found


class LegalPackageVerifier:
    """Validates legal reference update packages strictly before DB installation."""

    @staticmethod
    def verify_package(payload: dict[str, Any]) -> PackageVerificationResult:
        errors: list[str] = []
        forbidden = _scan_forbidden_keys(payload)
        if forbidden:
            errors.append(f"Forbidden executable/script keys detected: {', '.join(forbidden)}.")
            return PackageVerificationResult(
                valid=False,
                package_version=None,
                computed_manifest_sha256=None,
                errors=errors,
            )

        pkg_ver = str(payload.get("package_version") or "").strip()
        if not pkg_ver:
            errors.append("Missing required package_version.")
        for req_key in ("title", "created_at", "source_verified_at", "manifest_sha256"):
            if not payload.get(req_key):
                errors.append(f"Missing required manifest field '{req_key}'.")

        acts = payload.get("acts")
        provs = payload.get("provisions")
        if not isinstance(acts, list) or not isinstance(provs, list):
            errors.append("Package 'acts' and 'provisions' must be lists.")
            return PackageVerificationResult(
                valid=False,
                package_version=pkg_ver or None,
                computed_manifest_sha256=None,
                errors=errors,
            )

        for act in acts:
            url = str(act.get("official_url") or "")
            if not LegalSourceRegistry.is_official_url(url):
                errors.append(
                    f"Act '{act.get('act_code')}' official_url is not in authoritative domain "
                    f"allowlist: {url}"
                )

        seen_pairs: set[tuple[str, str]] = set()
        for prov in provs:
            url = str(prov.get("official_source_url") or "")
            if not LegalSourceRegistry.is_official_url(url):
                errors.append(
                    f"Provision {prov.get('act_code')} {prov.get('section_number')} uses "
                    f"non-authoritative source URL: {url}"
                )
            pair = (
                str(prov.get("act_code", "")).strip().upper(),
                str(prov.get("section_number", "")).strip(),
            )
            if pair in seen_pairs:
                errors.append(f"Duplicate provision in package: {pair[0]} Sec {pair[1]}.")
            seen_pairs.add(pair)

            expected_p_hash = str(prov.get("provision_sha256") or "").strip().lower()
            actual_p_hash = compute_provision_sha256(prov)
            if expected_p_hash and expected_p_hash != actual_p_hash:
                errors.append(
                    f"Provision SHA-256 mismatch for {pair[0]} Sec {pair[1]}."
                )

        computed_manifest = compute_manifest_sha256(payload)
        declared_manifest = str(payload.get("manifest_sha256") or "").strip().lower()
        if declared_manifest != computed_manifest:
            errors.append("Package manifest_sha256 verification failed.")

        seal = str(payload.get("integrity_seal") or "").strip().lower()
        expected_seal = compute_integrity_seal(computed_manifest, pkg_ver)
        if seal != expected_seal:
            errors.append("Package integrity_seal verification failed.")

        return PackageVerificationResult(
            valid=len(errors) == 0,
            package_version=pkg_ver or None,
            computed_manifest_sha256=computed_manifest,
            errors=errors,
        )

    @staticmethod
    def is_outdated(source_verified_at: datetime, *, reference_now: datetime | None = None) -> bool:
        now = reference_now or datetime.now(UTC)
        verified_utc = (
            source_verified_at.replace(tzinfo=UTC)
            if source_verified_at.tzinfo is None
            else source_verified_at.astimezone(UTC)
        )
        return (now - verified_utc) > timedelta(days=PACKAGE_STALENESS_DAYS)
