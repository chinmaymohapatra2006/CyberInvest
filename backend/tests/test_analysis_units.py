"""Unit tests for all deterministic Prompt 9 analysis modules, Decimal safety, & provenance."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.analysis.algorithms import (
    analyze_bank_transactions,
    analyze_cell_towers,
    analyze_contact_frequency,
    analyze_imei_imsi,
    analyze_ipdr,
    analyze_number_profile,
    analyze_time_activity,
    correlate_cdr_and_bank,
    correlate_cross_case_authorized,
    correlate_ipdr_with_case,
)
from app.analysis.contracts import FindingCategory
from app.analysis.data_access import BankRow, CafRow, CdrRow, IpdrRow
from app.analysis.validation import AnalysisValidator
from app.database.case_models import CaseModel
from app.exceptions import ValidationAppError

SHA = "a" * 64


def _cdr(
    rec_id: str,
    calling: str,
    called: str,
    ts: datetime,
    duration: int = 45,
    *,
    imei: str | None = "351234567890123",
    imsi: str | None = "404450123456789",
    cell_id: str | None = "CELL-01",
    tower: str | None = "Chennai Central",
    sha: str = SHA,
    row_no: int | None = 1,
) -> CdrRow:
    return CdrRow(
        id=rec_id,
        case_id="case-1",
        evidence_file_id="ev-cdr-1",
        job_id="pjob-1",
        source_filename="cdr.csv",
        source_relative_path="cdr.csv",
        source_row_number=row_no,
        source_page_number=None,
        source_sha256=sha,
        calling_number_raw=calling,
        calling_number_norm=calling,
        called_number_raw=called,
        called_number_norm=called,
        call_timestamp_utc=ts,
        duration_seconds=duration,
        call_type="OUTGOING",
        imei=imei,
        imsi=imsi,
        cell_id=cell_id,
        tower_location=tower,
    )


def _bank(
    rec_id: str,
    txn_date: date,
    txn_time: str | None,
    *,
    credit: Decimal | None = None,
    debit: Decimal | None = None,
    balance: Decimal | None = None,
    counterparty: str | None = "ACME",
    upi: str | None = "acme@upi",
    utr: str | None = "UTR001",
    ambiguous: bool = False,
    row_no: int = 1,
) -> BankRow:
    return BankRow(
        id=rec_id,
        case_id="case-1",
        evidence_file_id="ev-bank-1",
        job_id="pjob-2",
        source_filename="bank.csv",
        source_relative_path="bank.csv",
        source_row_number=row_no,
        source_page_number=None,
        source_sha256="b" * 64,
        txn_date_norm=txn_date,
        txn_time_raw=txn_time,
        narration="NEFT/UPI",
        debit_amount=debit,
        credit_amount=credit,
        balance_amount=balance,
        currency="INR",
        txn_mode="UPI",
        counterparty_name=counterparty,
        account_reference="ACCT-900",
        upi_id=upi,
        utr_reference=utr,
        dr_cr_ambiguous=ambiguous,
    )


def test_number_profile_and_contact_frequency_preserves_infrequent_contacts() -> None:
    base = datetime(2026, 2, 10, 10, 0, tzinfo=UTC)
    cdrs = [
        _cdr("c1", "+919800000001", "+919800000002", base, 120, row_no=2),
        _cdr("c2", "+919800000002", "+919800000001", base + timedelta(hours=1), 60, row_no=3),
        _cdr("c3", "+919800000001", "+919800000003", base + timedelta(hours=2), 30, row_no=4),
        _cdr("c4", "+919800000001", "+919800000002", base + timedelta(days=1), 90, row_no=5),
    ]
    cafs = [
        CafRow(
            id="caf1",
            case_id="case-1",
            evidence_file_id="ev-caf-1",
            job_id="pjob-3",
            source_filename="caf.pdf",
            source_relative_path="caf.pdf",
            source_row_number=None,
            source_page_number=1,
            source_sha256="c" * 64,
            subscriber_name="Registered Holder",
            mobile_number_raw="9800000001",
            mobile_number_norm="+919800000001",
            sim_number="SIM001",
            iccid="ICCID001",
            imei_at_activation="351234567890123",
            activation_date_norm=date(2025, 1, 1),
            operator_name="CarrierA",
            circle_name="TN",
            is_uncertain=False,
        )
    ]

    prof_findings, _ = analyze_number_profile(
        cdrs, cafs, target_number="+919800000001", case_number="CR-1/2026"
    )
    payload = prof_findings[0].result_payload
    assert payload["total_calls"] == 4
    assert payload["outgoing_calls"] == 3
    assert payload["incoming_calls"] == 1
    assert payload["unique_contacts"] == 2
    assert payload["total_duration_seconds"] == 300
    assert payload["subscriber_info"][0]["subscriber_name"] == "Registered Holder"

    freq_findings, _ = analyze_contact_frequency(
        cdrs, target_number="+919800000001", ranking_by="duration_seconds"
    )
    freq_p = freq_findings[0].result_payload
    assert freq_p["repeated_contacts_count"] == 1
    assert freq_p["single_occurrence_contacts_count"] == 1
    assert len(freq_p["top_contacts"]) == 2


def test_time_activity_imei_imsi_and_cell_tower_neutrality() -> None:
    d1 = datetime(2026, 2, 10, 23, 30, tzinfo=UTC)
    cdrs = [
        _cdr(
            "c1",
            "+919800000001",
            "+919800000002",
            d1,
            imei="111",
            cell_id="C1",
            tower="Tower A",
            row_no=1,
        ),
        _cdr(
            "c2",
            "+919800000001",
            "+919800000002",
            d1 + timedelta(hours=36),
            imei="222",
            cell_id="C2",
            tower=None,
            row_no=2,
        ),
        _cdr(
            "c3",
            "+919800000099",
            "+919800000003",
            d1 + timedelta(hours=37),
            imei="222",
            cell_id=None,
            tower=None,
            row_no=3,
        ),
    ]
    time_findings, _ = analyze_time_activity(cdrs, gap_hours_threshold=24)
    keys = {f.result_key for f in time_findings}
    assert "time_activity_night_window" in keys
    assert "time_activity_spikes_and_gaps" in keys
    night_finding = next(f for f in time_findings if f.result_key == "time_activity_night_window")
    assert night_finding.finding_category == FindingCategory.POTENTIAL_INDICATOR
    assert "without indicating" in night_finding.limitations.lower()

    imei_findings, _ = analyze_imei_imsi(cdrs)
    shared = next(f for f in imei_findings if f.result_key == "imei_imsi_shared_devices")
    assert shared.result_payload["multi_number_imeis"][0]["imei"] == "222"

    cell_findings, cell_warn = analyze_cell_towers(cdrs)
    cell_payload = cell_findings[0].result_payload
    assert cell_payload["records_missing_cell_id"] == 1
    assert cell_payload["records_missing_tower_location"] == 2
    assert len(cell_payload["cell_transitions"]) == 1
    assert "latitude" not in str(cell_payload).lower()
    assert cell_warn


def test_ipdr_and_bank_exact_decimal_arithmetic() -> None:
    ipdrs = [
        IpdrRow(
            id="ip1",
            case_id="case-1",
            evidence_file_id="ev-ip-1",
            job_id="p4",
            source_filename="ipdr.csv",
            source_relative_path="ipdr.csv",
            source_row_number=1,
            source_page_number=None,
            source_sha256="d" * 64,
            source_ip_raw="10.0.0.5",
            source_ip_norm="10.0.0.5",
            source_ip_scope="PRIVATE",
            destination_ip_raw="8.8.8.8",
            destination_ip_norm="8.8.8.8",
            destination_ip_scope="PUBLIC",
            source_port=51234,
            destination_port=443,
            protocol="tcp",
            session_start_utc=datetime(2026, 2, 10, 12, 0, tzinfo=UTC),
            session_end_utc=datetime(2026, 2, 10, 12, 5, tzinfo=UTC),
            session_duration_seconds=300,
            data_volume_bytes=2048,
            public_ip_norm="203.0.113.10",
            private_ip_norm="10.0.0.5",
            nat_info="CGNAT",
            account_reference="ACCT-900",
        )
    ]
    ip_findings, _ = analyze_ipdr(ipdrs)
    assert ip_findings[0].result_payload["total_data_volume_bytes"] == 2048
    assert ip_findings[0].result_payload["nat_relationships"][0]["public_ip"] == "203.0.113.10"

    # Decimal arithmetic precision: 0.10 + 0.20 == 0.30 exact (no 0.30000000000000004)
    txns = [
        _bank("b1", date(2026, 2, 10), "12:00:00", credit=Decimal("0.10"), row_no=2),
        _bank("b2", date(2026, 2, 10), "12:05:00", credit=Decimal("0.20"), row_no=3),
        _bank("b3", date(2026, 2, 10), "13:00:00", credit=Decimal("10000.00"), row_no=4),
        _bank(
            "b4",
            date(2026, 2, 10),
            "13:30:00",
            debit=Decimal("9500.00"),
            ambiguous=True,
            row_no=5,
        ),
    ]
    bank_findings, _ = analyze_bank_transactions(txns, burst_min_count=3)
    summary = next(f for f in bank_findings if f.result_key == "bank_summary")
    assert summary.result_payload["total_credits"] == "10000.30"
    assert summary.result_payload["total_debits"] == "9500.00"
    assert summary.result_payload["net_flow"] == "500.30"
    ind = next(f for f in bank_findings if f.result_key == "bank_potential_indicators")
    rapid_pairs = ind.result_payload["rapid_credit_debit_pairs"]
    assert any(
        p["credit_amount"] == "10000.00" and p["debit_amount"] == "9500.00"
        for p in rapid_pairs
    )
    assert len(ind.result_payload["burst_activity_days"]) == 1
    ambig = next(f for f in bank_findings if f.result_key == "bank_ambiguous_drcr")
    assert ambig.finding_category == FindingCategory.DATA_INCONSISTENCY


def test_correlations_and_missing_provenance_safeguard() -> None:
    cdrs = [
        _cdr(
            "c1",
            "+919800000001",
            "+919800000002",
            datetime(2026, 2, 10, 14, 15, tzinfo=UTC),
            row_no=2,
        ),
        _cdr(
            "c_bad",
            "+919800000001",
            "+919800000002",
            datetime(2026, 2, 10, 14, 20, tzinfo=UTC),
            sha="badsha",
            row_no=None,
        ),
    ]
    txns = [
        _bank("b1", date(2026, 2, 10), "14:00:00", debit=Decimal("5000.00"), row_no=7),
        _bank("b2", date(2026, 2, 10), None, debit=Decimal("2000.00"), row_no=8),
    ]
    corr_findings, warns = correlate_cdr_and_bank(cdrs[:1], txns, window_minutes=30)
    payload = corr_findings[0].result_payload
    assert payload["exact_match_count"] == 1
    assert payload["exact_window_matches"][0]["time_difference_seconds"] == 900
    assert payload["date_only_match_count"] == 1
    assert warns

    # Missing provenance on CDR must downgrade finding to INSUFFICIENT_DATA cleanly.
    bad_prof, _ = analyze_number_profile([cdrs[1]], [], target_number="+919800000001")
    validated = AnalysisValidator.validate_findings(bad_prof)
    assert validated[0].finding_category == FindingCategory.INSUFFICIENT_DATA
    assert validated[0].result_payload.get("provenance_complete") is False

    # IPDR cross-record and authorized cross-case correlation
    ipdrs = [
        IpdrRow(
            id="ip1",
            case_id="case-1",
            evidence_file_id="ev-ip",
            job_id="p4",
            source_filename="ip.csv",
            source_relative_path="ip.csv",
            source_row_number=1,
            source_page_number=None,
            source_sha256="d" * 64,
            source_ip_raw="198.51.100.2",
            source_ip_norm="198.51.100.2",
            source_ip_scope="PUBLIC",
            destination_ip_raw="1.1.1.1",
            destination_ip_norm="1.1.1.1",
            destination_ip_scope="PUBLIC",
            source_port=1234,
            destination_port=443,
            protocol="TCP",
            session_start_utc=datetime(2026, 2, 10, 14, 10, tzinfo=UTC),
            session_end_utc=None,
            session_duration_seconds=60,
            data_volume_bytes=512,
            public_ip_norm="198.51.100.2",
            private_ip_norm=None,
            nat_info=None,
            account_reference="ACCT-900",
        )
    ]
    ip_corr, _ = correlate_ipdr_with_case(ipdrs, cdrs[:1], [], txns, window_minutes=30)
    assert len(ip_corr[0].result_payload["account_matches"]) == 1
    assert len(ip_corr[0].result_payload["temporal_overlaps"]) == 1

    # Cross-case: strictly limited to authorized_cases
    auth_cases = {
        "case-1": CaseModel(id="case-1", crime_number="CR-101/2026"),
        "case-2": CaseModel(id="case-2", crime_number="CR-102/2026"),
    }
    cross_data = {
        "CDR": [
            {
                "id": "r1",
                "case_id": "case-1",
                "evidence_file_id": "f1",
                "source_filename": "c1.csv",
                "source_relative_path": "c1.csv",
                "source_row_number": 1,
                "source_page_number": None,
                "source_sha256": "a" * 64,
                "job_id": "j1",
                "calling_number_raw": "9800000001",
                "calling_number_norm": "+919800000001",
                "called_number_raw": "9800000009",
                "called_number_norm": "+919800000009",
                "imei": "351234567890123",
                "imsi": None,
                "call_timestamp_utc": datetime(2026, 2, 10, 10, 0, tzinfo=UTC),
            },
            {
                "id": "r2",
                "case_id": "case-2",
                "evidence_file_id": "f2",
                "source_filename": "c2.csv",
                "source_relative_path": "c2.csv",
                "source_row_number": 4,
                "source_page_number": None,
                "source_sha256": "b" * 64,
                "job_id": "j2",
                "calling_number_raw": "+91 9800000001",
                "calling_number_norm": "+919800000001",
                "called_number_raw": "9800000088",
                "called_number_norm": "+919800000088",
                "imei": None,
                "imsi": None,
                "call_timestamp_utc": datetime(2026, 2, 11, 10, 0, tzinfo=UTC),
            },
        ],
        "IPDR": [],
        "CAF": [],
        "BANK": [],
    }
    cc_findings, _ = correlate_cross_case_authorized(
        auth_cases, cross_data, anchor_case_id="case-1"
    )
    cc_matches = cc_findings[0].result_payload["matches"]
    assert len(cc_matches) == 1
    assert cc_matches[0]["identifier_type"] == "PHONE"
    assert cc_matches[0]["matched_case_count"] == 2

    with pytest.raises(ValidationAppError):
        AnalysisValidator.validate_date_range(date(2026, 5, 1), date(2026, 4, 1))
