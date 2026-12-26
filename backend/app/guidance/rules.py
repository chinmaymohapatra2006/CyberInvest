"""Versioned deterministic guidance rule registry."""

from __future__ import annotations

from dataclasses import dataclass

from app.guidance.contracts import GuidancePriority


@dataclass(frozen=True)
class GuidanceRuleSpec:
    """Immutable definition of an approved deterministic guidance rule."""

    rule_id: str
    rule_version: str
    category: str  # EVIDENCE | CDR | IPDR | BANK | OCR | INTEGRITY | CORRELATION
    title: str
    description: str
    default_priority: GuidancePriority


class GuidanceRuleRegistry:
    """Static registry of versioned, explainable guidance rules (no dynamic execution)."""

    def __init__(self) -> None:
        self._rules: dict[str, GuidanceRuleSpec] = {}
        for spec in _BUILTIN_RULES:
            self._rules[spec.rule_id] = spec

    def get(self, rule_id: str) -> GuidanceRuleSpec:
        return self._rules[rule_id]

    def list_rules(self) -> list[GuidanceRuleSpec]:
        return list(self._rules.values())


_BUILTIN_RULES: tuple[GuidanceRuleSpec, ...] = (
    GuidanceRuleSpec(
        rule_id="RULE-INT-001",
        rule_version="1.0.0",
        category="INTEGRITY",
        title="Verify Evidence Integrity Warnings",
        description="Flags files whose current state differs from recorded SHA-256 baseline.",
        default_priority=GuidancePriority.CRITICAL,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-EVD-001",
        rule_version="1.0.0",
        category="EVIDENCE",
        title="Process Unprocessed Evidence Files",
        description="Prompts IO confirmation to parse or OCR remaining inventoried case files.",
        default_priority=GuidancePriority.HIGH,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-EVD-002",
        rule_version="1.0.0",
        category="EVIDENCE",
        title="Review Rejected Rows & Ambiguous Column Mappings",
        description="Prompts review of validation rejections and unconfirmed column mappings.",
        default_priority=GuidancePriority.HIGH,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-OCR-001",
        rule_version="1.0.0",
        category="OCR",
        title="Verify Low-Confidence or Unreviewed OCR Extracts",
        description="Ensures OCR text is reviewed against scanned pages before downstream use.",
        default_priority=GuidancePriority.HIGH,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-CDR-001",
        rule_version="1.0.0",
        category="CDR",
        title="Verify Subscriber Records for Observed CDR Numbers",
        description="Recommends official subscriber verification when CDR lacks matching CAF data.",
        default_priority=GuidancePriority.HIGH,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-CDR-002",
        rule_version="1.0.0",
        category="CDR",
        title="Review Repeated Contact & Time-Window Observations",
        description="Highlights high-frequency counterparties and neutral temporal patterns.",
        default_priority=GuidancePriority.MEDIUM,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-CDR-003",
        rule_version="1.0.0",
        category="CDR",
        title="Verify Multiple IMEI/IMSI & Missing Timestamp Records",
        description="Encourages verification of device transitions and cell sector records.",
        default_priority=GuidancePriority.MEDIUM,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-IPDR-001",
        rule_version="1.0.0",
        category="IPDR",
        title="Verify IPDR NAT & Timestamp Attribution Limits",
        description="Guides verification of missing NAT metadata, timestamps, and CGNAT context.",
        default_priority=GuidancePriority.MEDIUM,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-BANK-001",
        rule_version="1.0.0",
        category="BANK",
        title="Verify Bank Transaction References & Ambiguous DR/CR",
        description=(
            "Prompts check of incomplete UTR/account fields, counterparties, and sequences."
        ),
        default_priority=GuidancePriority.HIGH,
    ),
    GuidanceRuleSpec(
        rule_id="RULE-CORR-001",
        rule_version="1.0.0",
        category="CORRELATION",
        title="Independently Verify Temporal Call/Transaction Associations",
        description="Clarifies that time-window overlaps require independent IO corroboration.",
        default_priority=GuidancePriority.MEDIUM,
    ),
)
