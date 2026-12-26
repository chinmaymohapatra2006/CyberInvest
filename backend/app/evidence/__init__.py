"""Evidence Folder Assignment, Inventory, Integrity & Selection subsystem."""

from app.evidence.change_detection import FileChangeAssessment, assess_file_change
from app.evidence.classification import FileClassificationService, suggest_classification
from app.evidence.file_type_detector import FileTypeDetectionResult, detect_file_type
from app.evidence.filesystem_guard import (
    PathSecurityError,
    validate_evidence_root_folder,
    validate_relative_entry_within_root,
)
from app.evidence.folder_assignment import FolderAssignmentService
from app.evidence.hashing import (
    HashCancelledError,
    HashComputationResult,
    HashSizeLimitError,
    compute_sha256_streaming,
)
from app.evidence.integrity import IntegrityVerificationService
from app.evidence.inventory import FileInventoryService
from app.evidence.repository import EvidenceFilterParams, EvidenceRepository
from app.evidence.safe_file_access import SafeFileAccessService
from app.evidence.scan_manager import ScanTaskManager
from app.evidence.selection import EvidenceSelectionService

__all__ = [
    "EvidenceFilterParams",
    "EvidenceRepository",
    "EvidenceSelectionService",
    "FileChangeAssessment",
    "FileClassificationService",
    "FileInventoryService",
    "FileTypeDetectionResult",
    "FolderAssignmentService",
    "HashCancelledError",
    "HashComputationResult",
    "HashSizeLimitError",
    "IntegrityVerificationService",
    "PathSecurityError",
    "SafeFileAccessService",
    "ScanTaskManager",
    "assess_file_change",
    "compute_sha256_streaming",
    "detect_file_type",
    "suggest_classification",
    "validate_evidence_root_folder",
    "validate_relative_entry_within_root",
]
