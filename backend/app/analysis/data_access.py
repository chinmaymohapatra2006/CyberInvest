"""Case-scoped and authorized-IO database retrieval for deterministic analysis."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.analysis.contracts import AnalysisSourceRef, as_utc, normalize_phone_identifier
from app.analysis.provenance import build_source_ref
from app.database.case_models import CaseAssignmentModel, CaseModel
from app.database.evidence_models import EvidenceFileModel
from app.database.parsing_models import (
    ParsedBankTransactionModel,
    ParsedCafRecordModel,
    ParsedCdrRecordModel,
    ParsedIpdrRecordModel,
)
from app.security import ActorContext


@dataclass(frozen=True, slots=True)
class CdrRow:
    """Lightweight read-only projection of a parsed CDR record."""

    id: str
    case_id: str
    evidence_file_id: str
    job_id: str
    source_filename: str
    source_relative_path: str
    source_row_number: int | None
    source_page_number: int | None
    source_sha256: str
    calling_number_raw: str | None
    calling_number_norm: str | None
    called_number_raw: str | None
    called_number_norm: str | None
    call_timestamp_utc: datetime | None
    duration_seconds: int | None
    call_type: str | None
    imei: str | None
    imsi: str | None
    cell_id: str | None
    tower_location: str | None

    def to_source_ref(self, case_number: str | None = None) -> AnalysisSourceRef:
        ts = as_utc(self.call_timestamp_utc)
        return build_source_ref(
            record_id=self.id,
            record_type="CDR",
            case_id=self.case_id,
            case_number=case_number,
            evidence_file_id=self.evidence_file_id,
            source_filename=self.source_filename,
            source_relative_path=self.source_relative_path,
            row_number=self.source_row_number,
            page_number=self.source_page_number,
            source_sha256=self.source_sha256,
            processing_job_id=self.job_id,
            timestamp_iso=ts.isoformat() if ts else None,
        )


@dataclass(frozen=True)
class IpdrRow:
    """Lightweight read-only projection of a parsed IPDR record."""

    id: str
    case_id: str
    evidence_file_id: str
    job_id: str
    source_filename: str
    source_relative_path: str
    source_row_number: int | None
    source_page_number: int | None
    source_sha256: str
    source_ip_raw: str | None
    source_ip_norm: str | None
    source_ip_scope: str | None
    destination_ip_raw: str | None
    destination_ip_norm: str | None
    destination_ip_scope: str | None
    source_port: int | None
    destination_port: int | None
    protocol: str | None
    session_start_utc: datetime | None
    session_end_utc: datetime | None
    session_duration_seconds: int | None
    data_volume_bytes: int | None
    public_ip_norm: str | None
    private_ip_norm: str | None
    nat_info: str | None
    account_reference: str | None

    def to_source_ref(self, case_number: str | None = None) -> AnalysisSourceRef:
        ts = as_utc(self.session_start_utc)
        return build_source_ref(
            record_id=self.id,
            record_type="IPDR",
            case_id=self.case_id,
            case_number=case_number,
            evidence_file_id=self.evidence_file_id,
            source_filename=self.source_filename,
            source_relative_path=self.source_relative_path,
            row_number=self.source_row_number,
            page_number=self.source_page_number,
            source_sha256=self.source_sha256,
            processing_job_id=self.job_id,
            timestamp_iso=ts.isoformat() if ts else None,
        )


@dataclass(frozen=True)
class CafRow:
    """Lightweight read-only projection of a parsed CAF subscriber record."""

    id: str
    case_id: str
    evidence_file_id: str
    job_id: str
    source_filename: str
    source_relative_path: str
    source_row_number: int | None
    source_page_number: int | None
    source_sha256: str
    subscriber_name: str | None
    mobile_number_raw: str | None
    mobile_number_norm: str | None
    sim_number: str | None
    iccid: str | None
    imei_at_activation: str | None
    activation_date_norm: date | None
    operator_name: str | None
    circle_name: str | None
    is_uncertain: bool

    def to_source_ref(self, case_number: str | None = None) -> AnalysisSourceRef:
        return build_source_ref(
            record_id=self.id,
            record_type="CAF",
            case_id=self.case_id,
            case_number=case_number,
            evidence_file_id=self.evidence_file_id,
            source_filename=self.source_filename,
            source_relative_path=self.source_relative_path,
            row_number=self.source_row_number,
            page_number=self.source_page_number,
            source_sha256=self.source_sha256,
            processing_job_id=self.job_id,
            timestamp_iso=self.activation_date_norm.isoformat()
            if self.activation_date_norm
            else None,
        )


@dataclass(frozen=True)
class BankRow:
    """Lightweight read-only projection of a parsed bank transaction."""

    id: str
    case_id: str
    evidence_file_id: str
    job_id: str
    source_filename: str
    source_relative_path: str
    source_row_number: int | None
    source_page_number: int | None
    source_sha256: str
    txn_date_norm: date | None
    txn_time_raw: str | None
    narration: str | None
    debit_amount: Decimal | None
    credit_amount: Decimal | None
    balance_amount: Decimal | None
    currency: str | None
    txn_mode: str | None
    counterparty_name: str | None
    account_reference: str | None
    upi_id: str | None
    utr_reference: str | None
    dr_cr_ambiguous: bool

    def to_source_ref(self, case_number: str | None = None) -> AnalysisSourceRef:
        ts = self.txn_date_norm.isoformat() if self.txn_date_norm else None
        if ts and self.txn_time_raw:
            ts = f"{ts} {self.txn_time_raw.strip()}"
        return build_source_ref(
            record_id=self.id,
            record_type="BANK",
            case_id=self.case_id,
            case_number=case_number,
            evidence_file_id=self.evidence_file_id,
            source_filename=self.source_filename,
            source_relative_path=self.source_relative_path,
            row_number=self.source_row_number,
            page_number=self.source_page_number,
            source_sha256=self.source_sha256,
            processing_job_id=self.job_id,
            timestamp_iso=ts,
        )


def _date_to_utc_bounds(
    date_from: date | None,
    date_to: date | None,
) -> tuple[datetime | None, datetime | None]:
    start_dt = (
        datetime(date_from.year, date_from.month, date_from.day, 0, 0, 0, tzinfo=UTC)
        if date_from
        else None
    )
    end_dt = (
        datetime(date_to.year, date_to.month, date_to.day, 23, 59, 59, 999999, tzinfo=UTC)
        if date_to
        else None
    )
    return start_dt, end_dt


class AnalysisDataRetriever:
    """Strictly case-scoped parameterized query layer for deterministic analysis."""

    @staticmethod
    def count_changed_evidence_files(session: Session, case_id: str) -> int:
        """Count inventoried case files whose hash baseline has flagged CHANGED."""
        stmt = (
            select(func.count())
            .select_from(EvidenceFileModel)
            .where(
                EvidenceFileModel.case_id == case_id,
                EvidenceFileModel.integrity_status == "CHANGED",
            )
        )
        return int(session.execute(stmt).scalar_one() or 0)

    @staticmethod
    def count_rejected_records_for_case(session: Session, case_id: str) -> dict[str, int]:
        """Count rejected rows omitted from numeric calculations so reports stay honest."""
        counts: dict[str, int] = {}
        for label, model in (
            ("CDR", ParsedCdrRecordModel),
            ("IPDR", ParsedIpdrRecordModel),
            ("CAF", ParsedCafRecordModel),
            ("BANK", ParsedBankTransactionModel),
        ):
            c = session.execute(
                select(func.count())
                .select_from(model)
                .where(model.case_id == case_id, model.validation_outcome == "REJECTED")
            ).scalar_one()
            if c:
                counts[label] = int(c)
        return counts

    @staticmethod
    def fetch_cdr_rows(
        session: Session,
        case_id: str,
        *,
        target_number: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        max_rows: int = 150_000,
    ) -> list[CdrRow]:
        """Retrieve bounded accepted/flagged CDR rows for one case using tuple projection."""
        stmt = select(
            ParsedCdrRecordModel.id,
            ParsedCdrRecordModel.case_id,
            ParsedCdrRecordModel.evidence_file_id,
            ParsedCdrRecordModel.job_id,
            ParsedCdrRecordModel.source_filename,
            ParsedCdrRecordModel.source_relative_path,
            ParsedCdrRecordModel.source_row_number,
            ParsedCdrRecordModel.source_page_number,
            ParsedCdrRecordModel.source_sha256,
            ParsedCdrRecordModel.calling_number_raw,
            ParsedCdrRecordModel.calling_number_norm,
            ParsedCdrRecordModel.called_number_raw,
            ParsedCdrRecordModel.called_number_norm,
            ParsedCdrRecordModel.call_timestamp_utc,
            ParsedCdrRecordModel.duration_seconds,
            ParsedCdrRecordModel.call_type,
            ParsedCdrRecordModel.imei,
            ParsedCdrRecordModel.imsi,
            ParsedCdrRecordModel.cell_id,
            ParsedCdrRecordModel.tower_location,
        ).where(
            ParsedCdrRecordModel.case_id == case_id,
            ParsedCdrRecordModel.validation_outcome != "REJECTED",
        )

        if target_number:
            norm_target = normalize_phone_identifier(target_number)
            raw_clean = target_number.strip()
            candidates = {c for c in (norm_target, raw_clean) if c}
            if len(raw_clean) >= 10 and not raw_clean.startswith("+"):
                candidates.add(raw_clean[-10:])
            stmt = stmt.where(
                or_(
                    ParsedCdrRecordModel.calling_number_norm.in_(candidates),
                    ParsedCdrRecordModel.called_number_norm.in_(candidates),
                    ParsedCdrRecordModel.calling_number_raw.in_(candidates),
                    ParsedCdrRecordModel.called_number_raw.in_(candidates),
                )
            )

        start_dt, end_dt = _date_to_utc_bounds(date_from, date_to)
        if start_dt is not None:
            stmt = stmt.where(ParsedCdrRecordModel.call_timestamp_utc >= start_dt)
        if end_dt is not None:
            stmt = stmt.where(ParsedCdrRecordModel.call_timestamp_utc <= end_dt)

        stmt = stmt.order_by(
            ParsedCdrRecordModel.call_timestamp_utc.asc(),
            ParsedCdrRecordModel.id.asc(),
        ).limit(max_rows)

        rows = session.execute(stmt).all()
        return [CdrRow(*row) for row in rows]

    @staticmethod
    def fetch_ipdr_rows(
        session: Session,
        case_id: str,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        max_rows: int = 100_000,
    ) -> list[IpdrRow]:
        """Retrieve bounded accepted/flagged IPDR rows for one case."""
        stmt = select(
            ParsedIpdrRecordModel.id,
            ParsedIpdrRecordModel.case_id,
            ParsedIpdrRecordModel.evidence_file_id,
            ParsedIpdrRecordModel.job_id,
            ParsedIpdrRecordModel.source_filename,
            ParsedIpdrRecordModel.source_relative_path,
            ParsedIpdrRecordModel.source_row_number,
            ParsedIpdrRecordModel.source_page_number,
            ParsedIpdrRecordModel.source_sha256,
            ParsedIpdrRecordModel.source_ip_raw,
            ParsedIpdrRecordModel.source_ip_norm,
            ParsedIpdrRecordModel.source_ip_scope,
            ParsedIpdrRecordModel.destination_ip_raw,
            ParsedIpdrRecordModel.destination_ip_norm,
            ParsedIpdrRecordModel.destination_ip_scope,
            ParsedIpdrRecordModel.source_port,
            ParsedIpdrRecordModel.destination_port,
            ParsedIpdrRecordModel.protocol,
            ParsedIpdrRecordModel.session_start_utc,
            ParsedIpdrRecordModel.session_end_utc,
            ParsedIpdrRecordModel.session_duration_seconds,
            ParsedIpdrRecordModel.data_volume_bytes,
            ParsedIpdrRecordModel.public_ip_norm,
            ParsedIpdrRecordModel.private_ip_norm,
            ParsedIpdrRecordModel.nat_info,
            ParsedIpdrRecordModel.account_reference,
        ).where(
            ParsedIpdrRecordModel.case_id == case_id,
            ParsedIpdrRecordModel.validation_outcome != "REJECTED",
        )
        start_dt, end_dt = _date_to_utc_bounds(date_from, date_to)
        if start_dt is not None:
            stmt = stmt.where(ParsedIpdrRecordModel.session_start_utc >= start_dt)
        if end_dt is not None:
            stmt = stmt.where(ParsedIpdrRecordModel.session_start_utc <= end_dt)

        stmt = stmt.order_by(
            ParsedIpdrRecordModel.session_start_utc.asc(),
            ParsedIpdrRecordModel.id.asc(),
        ).limit(max_rows)
        return [IpdrRow(*row) for row in session.execute(stmt).all()]

    @staticmethod
    def fetch_caf_rows(
        session: Session,
        case_id: str,
        *,
        target_number: str | None = None,
        max_rows: int = 25_000,
    ) -> list[CafRow]:
        """Retrieve bounded accepted/flagged CAF subscriber records for one case."""
        stmt = select(
            ParsedCafRecordModel.id,
            ParsedCafRecordModel.case_id,
            ParsedCafRecordModel.evidence_file_id,
            ParsedCafRecordModel.job_id,
            ParsedCafRecordModel.source_filename,
            ParsedCafRecordModel.source_relative_path,
            ParsedCafRecordModel.source_row_number,
            ParsedCafRecordModel.source_page_number,
            ParsedCafRecordModel.source_sha256,
            ParsedCafRecordModel.subscriber_name,
            ParsedCafRecordModel.mobile_number_raw,
            ParsedCafRecordModel.mobile_number_norm,
            ParsedCafRecordModel.sim_number,
            ParsedCafRecordModel.iccid,
            ParsedCafRecordModel.imei_at_activation,
            ParsedCafRecordModel.activation_date_norm,
            ParsedCafRecordModel.operator_name,
            ParsedCafRecordModel.circle_name,
            ParsedCafRecordModel.is_uncertain,
        ).where(
            ParsedCafRecordModel.case_id == case_id,
            ParsedCafRecordModel.validation_outcome != "REJECTED",
        )
        if target_number:
            norm_target = normalize_phone_identifier(target_number)
            raw_clean = target_number.strip()
            candidates = {c for c in (norm_target, raw_clean) if c}
            if len(raw_clean) >= 10 and not raw_clean.startswith("+"):
                candidates.add(raw_clean[-10:])
            stmt = stmt.where(
                or_(
                    ParsedCafRecordModel.mobile_number_norm.in_(candidates),
                    ParsedCafRecordModel.mobile_number_raw.in_(candidates),
                )
            )
        stmt = stmt.order_by(ParsedCafRecordModel.id.asc()).limit(max_rows)
        return [CafRow(*row) for row in session.execute(stmt).all()]

    @staticmethod
    def fetch_bank_rows(
        session: Session,
        case_id: str,
        *,
        account_reference: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        max_rows: int = 100_000,
    ) -> list[BankRow]:
        """Retrieve bounded accepted/flagged bank transactions using decimal-safe columns."""
        stmt = select(
            ParsedBankTransactionModel.id,
            ParsedBankTransactionModel.case_id,
            ParsedBankTransactionModel.evidence_file_id,
            ParsedBankTransactionModel.job_id,
            ParsedBankTransactionModel.source_filename,
            ParsedBankTransactionModel.source_relative_path,
            ParsedBankTransactionModel.source_row_number,
            ParsedBankTransactionModel.source_page_number,
            ParsedBankTransactionModel.source_sha256,
            ParsedBankTransactionModel.txn_date_norm,
            ParsedBankTransactionModel.txn_time_raw,
            ParsedBankTransactionModel.narration,
            ParsedBankTransactionModel.debit_amount,
            ParsedBankTransactionModel.credit_amount,
            ParsedBankTransactionModel.balance_amount,
            ParsedBankTransactionModel.currency,
            ParsedBankTransactionModel.txn_mode,
            ParsedBankTransactionModel.counterparty_name,
            ParsedBankTransactionModel.account_reference,
            ParsedBankTransactionModel.upi_id,
            ParsedBankTransactionModel.utr_reference,
            ParsedBankTransactionModel.dr_cr_ambiguous,
        ).where(
            ParsedBankTransactionModel.case_id == case_id,
            ParsedBankTransactionModel.validation_outcome != "REJECTED",
        )
        if account_reference and account_reference.strip():
            stmt = stmt.where(
                ParsedBankTransactionModel.account_reference == account_reference.strip()
            )
        if date_from is not None:
            stmt = stmt.where(ParsedBankTransactionModel.txn_date_norm >= date_from)
        if date_to is not None:
            stmt = stmt.where(ParsedBankTransactionModel.txn_date_norm <= date_to)

        stmt = stmt.order_by(
            ParsedBankTransactionModel.txn_date_norm.asc(),
            ParsedBankTransactionModel.id.asc(),
        ).limit(max_rows)
        return [BankRow(*row) for row in session.execute(stmt).all()]

    @staticmethod
    def list_authorized_cases_for_io(
        session: Session,
        actor: ActorContext,
    ) -> dict[str, CaseModel]:
        """Return strictly {case_id: CaseModel} where actor holds an active assignment."""
        stmt = (
            select(CaseModel)
            .join(CaseAssignmentModel, CaseAssignmentModel.case_id == CaseModel.id)
            .where(
                CaseAssignmentModel.user_id == actor.user_id,
                CaseAssignmentModel.is_active.is_(True),
            )
            .order_by(CaseModel.crime_number.asc())
        )
        cases = session.execute(stmt).scalars().all()
        return {c.id: c for c in cases}

    @staticmethod
    def fetch_cross_case_identifiers(
        session: Session,
        authorized_cases: dict[str, CaseModel],
        *,
        max_rows_per_table: int = 50_000,
    ) -> dict[str, list[dict[str, Any]]]:
        """Query only authorized_cases.keys() across parsed tables for normalized identifier index.

        Never touches or reveals cases outside authorized_cases.
        """
        case_ids = list(authorized_cases.keys())
        if not case_ids:
            return {"CDR": [], "IPDR": [], "CAF": [], "BANK": []}

        cdr_rows = session.execute(
            select(
                ParsedCdrRecordModel.id,
                ParsedCdrRecordModel.case_id,
                ParsedCdrRecordModel.evidence_file_id,
                ParsedCdrRecordModel.job_id,
                ParsedCdrRecordModel.source_filename,
                ParsedCdrRecordModel.source_relative_path,
                ParsedCdrRecordModel.source_row_number,
                ParsedCdrRecordModel.source_page_number,
                ParsedCdrRecordModel.source_sha256,
                ParsedCdrRecordModel.calling_number_raw,
                ParsedCdrRecordModel.calling_number_norm,
                ParsedCdrRecordModel.called_number_raw,
                ParsedCdrRecordModel.called_number_norm,
                ParsedCdrRecordModel.imei,
                ParsedCdrRecordModel.imsi,
                ParsedCdrRecordModel.call_timestamp_utc,
            )
            .where(
                ParsedCdrRecordModel.case_id.in_(case_ids),
                ParsedCdrRecordModel.validation_outcome != "REJECTED",
            )
            .limit(max_rows_per_table)
        ).all()

        ipdr_rows = session.execute(
            select(
                ParsedIpdrRecordModel.id,
                ParsedIpdrRecordModel.case_id,
                ParsedIpdrRecordModel.evidence_file_id,
                ParsedIpdrRecordModel.job_id,
                ParsedIpdrRecordModel.source_filename,
                ParsedIpdrRecordModel.source_relative_path,
                ParsedIpdrRecordModel.source_row_number,
                ParsedIpdrRecordModel.source_page_number,
                ParsedIpdrRecordModel.source_sha256,
                ParsedIpdrRecordModel.source_ip_raw,
                ParsedIpdrRecordModel.source_ip_norm,
                ParsedIpdrRecordModel.source_ip_scope,
                ParsedIpdrRecordModel.destination_ip_raw,
                ParsedIpdrRecordModel.destination_ip_norm,
                ParsedIpdrRecordModel.destination_ip_scope,
                ParsedIpdrRecordModel.public_ip_norm,
                ParsedIpdrRecordModel.account_reference,
                ParsedIpdrRecordModel.session_start_utc,
            )
            .where(
                ParsedIpdrRecordModel.case_id.in_(case_ids),
                ParsedIpdrRecordModel.validation_outcome != "REJECTED",
            )
            .limit(max_rows_per_table)
        ).all()

        caf_rows = session.execute(
            select(
                ParsedCafRecordModel.id,
                ParsedCafRecordModel.case_id,
                ParsedCafRecordModel.evidence_file_id,
                ParsedCafRecordModel.job_id,
                ParsedCafRecordModel.source_filename,
                ParsedCafRecordModel.source_relative_path,
                ParsedCafRecordModel.source_row_number,
                ParsedCafRecordModel.source_page_number,
                ParsedCafRecordModel.source_sha256,
                ParsedCafRecordModel.mobile_number_raw,
                ParsedCafRecordModel.mobile_number_norm,
                ParsedCafRecordModel.imei_at_activation,
                ParsedCafRecordModel.imsi if hasattr(ParsedCafRecordModel, "imsi") else ParsedCafRecordModel.sim_number,  # noqa: E501
                ParsedCafRecordModel.subscriber_name,
            )
            .where(
                ParsedCafRecordModel.case_id.in_(case_ids),
                ParsedCafRecordModel.validation_outcome != "REJECTED",
            )
            .limit(max_rows_per_table)
        ).all()

        bank_rows = session.execute(
            select(
                ParsedBankTransactionModel.id,
                ParsedBankTransactionModel.case_id,
                ParsedBankTransactionModel.evidence_file_id,
                ParsedBankTransactionModel.job_id,
                ParsedBankTransactionModel.source_filename,
                ParsedBankTransactionModel.source_relative_path,
                ParsedBankTransactionModel.source_row_number,
                ParsedBankTransactionModel.source_page_number,
                ParsedBankTransactionModel.source_sha256,
                ParsedBankTransactionModel.account_reference,
                ParsedBankTransactionModel.upi_id,
                ParsedBankTransactionModel.counterparty_name,
                ParsedBankTransactionModel.txn_date_norm,
            )
            .where(
                ParsedBankTransactionModel.case_id.in_(case_ids),
                ParsedBankTransactionModel.validation_outcome != "REJECTED",
            )
            .limit(max_rows_per_table)
        ).all()

        return {
            "CDR": [dict(r._mapping) for r in cdr_rows],
            "IPDR": [dict(r._mapping) for r in ipdr_rows],
            "CAF": [dict(r._mapping) for r in caf_rows],
            "BANK": [dict(r._mapping) for r in bank_rows],
        }
