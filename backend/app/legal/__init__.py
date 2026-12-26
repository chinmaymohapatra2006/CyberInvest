"""Controlled Offline Indian Legal Reference & Advisory Subsystem."""

from app.legal.acts_repo import LegalActRepository
from app.legal.amendments import AmendmentManager
from app.legal.applicability import ApplicabilityAnalyzer
from app.legal.case_advisory import CaseLegalReferenceService
from app.legal.contracts import (
    LEGAL_CELL_WARNING,
    LEGAL_DISCLAIMER,
    ApplicabilityResult,
    PackageVerificationResult,
    ProvisionSearchResult,
)
from app.legal.package_security import (
    LegalPackageVerifier,
    compute_integrity_seal,
    compute_manifest_sha256,
    compute_provision_sha256,
)
from app.legal.provisions_repo import LegalProvisionRepository
from app.legal.search import LegalSearchService
from app.legal.service import LegalReferenceService
from app.legal.sources import LegalSourceRegistry
from app.legal.update_manager import LegalUpdateManager
from app.legal.versions import VersionManager

__all__ = [
    "LEGAL_CELL_WARNING",
    "LEGAL_DISCLAIMER",
    "AmendmentManager",
    "ApplicabilityAnalyzer",
    "ApplicabilityResult",
    "CaseLegalReferenceService",
    "LegalActRepository",
    "LegalPackageVerifier",
    "LegalProvisionRepository",
    "LegalReferenceService",
    "LegalSearchService",
    "LegalSourceRegistry",
    "LegalUpdateManager",
    "PackageVerificationResult",
    "ProvisionSearchResult",
    "VersionManager",
    "compute_integrity_seal",
    "compute_manifest_sha256",
    "compute_provision_sha256",
]
