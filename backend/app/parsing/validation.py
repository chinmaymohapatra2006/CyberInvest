"""Independent record validation rules for CDR, IPDR, CAF, and Bank transactions.

Purpose:
    Evaluates extracted field dictionaries and assigns explicit outcomes
    (ACCEPTED, ACCEPTED_WITH_WARNINGS, REJECTED, NEEDS_REVIEW) with rule names
    and reasons so no malformed record is ever silently dropped.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.parsing.contracts import ValidationOutcome


@dataclass(frozen=True)
class ValidationVerdict:
    outcome: ValidationOutcome
    rule: str
    reason: str | None = None


def validate_cdr_fields(fields: dict[str, Any], warnings: list[str]) -> ValidationVerdict:
    """Validate extracted CDR record fields."""
    if not fields.get("calling_number_raw") and not fields.get("called_number_raw"):
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="CDR_PARTIES_REQUIRED",
            reason="Both calling and called numbers are missing.",
        )
    if fields.get("call_timestamp_utc") is None and not fields.get("call_timestamp_raw"):
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="CDR_TIMESTAMP_REQUIRED",
            reason="Call date/timestamp is missing.",
        )
    if fields.get("call_timestamp_raw") and fields.get("call_timestamp_utc") is None:
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="CDR_TIMESTAMP_INVALID",
            reason="Call timestamp could not be parsed unambiguously.",
        )
    duration = fields.get("duration_seconds")
    if duration is not None and duration < 0:
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="CDR_DURATION_NON_NEGATIVE",
            reason="Call duration cannot be negative.",
        )
    if warnings:
        return ValidationVerdict(
            outcome=ValidationOutcome.ACCEPTED_WITH_WARNINGS,
            rule="CDR_WARNINGS",
            reason="; ".join(warnings),
        )
    return ValidationVerdict(outcome=ValidationOutcome.ACCEPTED, rule="CDR_VALID")


def validate_ipdr_fields(fields: dict[str, Any], warnings: list[str]) -> ValidationVerdict:
    """Validate extracted IPDR record fields."""
    if not fields.get("source_ip_raw") and not fields.get("public_ip_raw"):
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="IPDR_IP_REQUIRED",
            reason="Source or public IP address is missing.",
        )
    if any("Invalid IP address" in w for w in warnings):
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="IPDR_IP_VALID",
            reason="; ".join(warnings),
        )
    for port_key in ("source_port", "destination_port"):
        port_val = fields.get(port_key)
        if port_val is not None and (port_val < 0 or port_val > 65535):
            return ValidationVerdict(
                outcome=ValidationOutcome.REJECTED,
                rule="IPDR_PORT_RANGE",
                reason=f"{port_key} ({port_val}) is outside valid TCP/UDP range 0..65535.",
            )
    start_dt = fields.get("session_start_utc")
    end_dt = fields.get("session_end_utc")
    if start_dt and end_dt and end_dt < start_dt:
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="IPDR_SESSION_ORDER",
            reason="Session end timestamp precedes session start timestamp.",
        )
    vol = fields.get("data_volume_bytes")
    if vol is not None and vol < 0:
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="IPDR_VOLUME_NON_NEGATIVE",
            reason="Data volume cannot be negative.",
        )
    if warnings:
        return ValidationVerdict(
            outcome=ValidationOutcome.ACCEPTED_WITH_WARNINGS,
            rule="IPDR_WARNINGS",
            reason="; ".join(warnings),
        )
    return ValidationVerdict(outcome=ValidationOutcome.ACCEPTED, rule="IPDR_VALID")


def validate_caf_fields(fields: dict[str, Any], warnings: list[str]) -> ValidationVerdict:
    """Validate extracted CAF subscriber record without inventing missing values."""
    if not fields.get("mobile_number_raw") and not fields.get("subscriber_name"):
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="CAF_CORE_IDENTITY_REQUIRED",
            reason="Both subscriber name and mobile number are missing.",
        )
    if fields.get("is_uncertain"):
        return ValidationVerdict(
            outcome=ValidationOutcome.NEEDS_REVIEW,
            rule="CAF_UNCERTAIN_EXTRACTION",
            reason="; ".join(warnings) if warnings else "Partial or uncertain CAF extraction.",
        )
    if warnings:
        return ValidationVerdict(
            outcome=ValidationOutcome.ACCEPTED_WITH_WARNINGS,
            rule="CAF_WARNINGS",
            reason="; ".join(warnings),
        )
    return ValidationVerdict(outcome=ValidationOutcome.ACCEPTED, rule="CAF_VALID")


def validate_bank_fields(fields: dict[str, Any], warnings: list[str]) -> ValidationVerdict:
    """Validate bank statement transaction using decimal-safe checks."""
    if not fields.get("txn_date_raw"):
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="BANK_DATE_REQUIRED",
            reason="Transaction date is missing.",
        )
    if fields.get("txn_date_norm") is None:
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="BANK_DATE_INVALID",
            reason="; ".join(warnings) if warnings else "Transaction date is invalid or ambiguous.",
        )
    debit: Decimal | None = fields.get("debit_amount")
    credit: Decimal | None = fields.get("credit_amount")
    if debit is None and credit is None and not fields.get("dr_cr_ambiguous"):
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="BANK_AMOUNT_REQUIRED",
            reason="Both debit and credit amounts are missing or invalid.",
        )
    if (debit is not None and debit < Decimal("0")) or (
        credit is not None and credit < Decimal("0")
    ):
        return ValidationVerdict(
            outcome=ValidationOutcome.REJECTED,
            rule="BANK_AMOUNT_NON_NEGATIVE",
            reason="Debit/Credit column amount cannot be negative.",
        )
    if fields.get("dr_cr_ambiguous"):
        return ValidationVerdict(
            outcome=ValidationOutcome.NEEDS_REVIEW,
            rule="BANK_DR_CR_AMBIGUOUS",
            reason="Transaction debit/credit direction is ambiguous and requires IO review.",
        )
    if warnings:
        return ValidationVerdict(
            outcome=ValidationOutcome.ACCEPTED_WITH_WARNINGS,
            rule="BANK_WARNINGS",
            reason="; ".join(warnings),
        )
    return ValidationVerdict(outcome=ValidationOutcome.ACCEPTED, rule="BANK_VALID")
