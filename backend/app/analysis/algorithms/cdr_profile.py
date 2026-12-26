"""Deterministic CDR profile, contact frequency, time-activity, IMEI/IMSI & cell tower analysis."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime
from typing import Any

from app.analysis.contracts import (
    AnalysisFinding,
    AnalysisSourceRef,
    FindingCategory,
    as_utc,
    normalize_phone_identifier,
)
from app.analysis.data_access import CafRow, CdrRow
from app.analysis.provenance import deduplicate_source_refs


def _matches_phone(candidate_norm: str | None, candidate_raw: str | None, target: str) -> bool:
    norm_t = normalize_phone_identifier(target) or target
    for val in (candidate_norm, candidate_raw):
        if not val:
            continue
        cleaned = val.strip()
        if cleaned == target or cleaned == norm_t:
            return True
        if len(cleaned) >= 10 and len(norm_t) >= 10 and cleaned[-10:] == norm_t[-10:]:
            return True
    return False


def _direction_for_target(row: CdrRow, target: str) -> tuple[str, str | None]:
    """Return ('OUTGOING'|'INCOMING'|'SELF'|'OTHER', counterparty_number)."""
    calling = row.calling_number_norm or row.calling_number_raw
    called = row.called_number_norm or row.called_number_raw
    is_caller = _matches_phone(row.calling_number_norm, row.calling_number_raw, target)
    is_callee = _matches_phone(row.called_number_norm, row.called_number_raw, target)
    if is_caller and is_callee:
        return "SELF", called
    if is_caller:
        return "OUTGOING", called
    if is_callee:
        return "INCOMING", calling
    return "OTHER", calling or called


def _classify_call_direction_general(row: CdrRow) -> str:
    ct = (row.call_type or "").upper()
    if "IN" in ct or "MT" in ct:
        return "INCOMING"
    if "OUT" in ct or "MO" in ct:
        return "OUTGOING"
    return "UNKNOWN"


def analyze_number_profile(
    cdr_rows: list[CdrRow],
    caf_rows: list[CafRow],
    *,
    target_number: str,
    case_number: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    top_n: int = 15,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Generate comprehensive deterministic profile for a target phone number."""
    norm_target = normalize_phone_identifier(target_number) or target_number.strip()
    params: dict[str, Any] = {
        "target_number": norm_target,
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "top_n": top_n,
    }
    warnings: list[str] = []

    if not cdr_rows and not caf_rows:
        return (
            [
                AnalysisFinding(
                    result_key="number_profile_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title=f"No parsed CDR or CAF records found for {norm_target}",
                    description=(
                        f"Zero parsed CDR or CAF records matched phone identifier '{norm_target}' "
                        "within the authorized case and selected date window."
                    ),
                    method_description=(
                        "Case-scoped normalized phone number lookup across CDR & CAF."
                    ),
                    parameters=params,
                    result_payload={
                        "target_number": norm_target,
                        "total_calls": 0,
                        "incoming_calls": 0,
                        "outgoing_calls": 0,
                        "unique_contacts": 0,
                        "total_duration_seconds": 0,
                    },
                    limitations=(
                        "Absence of parsed records does not prove absence of communication."
                    ),
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            warnings,
        )

    incoming = 0
    outgoing = 0
    other_dir = 0
    total_duration = 0
    missing_duration = 0
    contacts: dict[str, dict[str, Any]] = {}
    calls_by_date: Counter[str] = Counter()
    calls_by_hour: Counter[int] = Counter()
    imeis: Counter[str] = Counter()
    imsis: Counter[str] = Counter()
    cell_ids: Counter[str] = Counter()
    towers: Counter[str] = Counter()
    first_ts: datetime | None = None
    last_ts: datetime | None = None
    refs: list[AnalysisSourceRef] = []
    input_ids: list[str] = []

    for row in cdr_rows:
        input_ids.append(row.id)
        if len(refs) < 250:
            refs.append(row.to_source_ref(case_number))

        direction, counterparty = _direction_for_target(row, norm_target)
        if direction == "INCOMING":
            incoming += 1
        elif direction == "OUTGOING":
            outgoing += 1
        else:
            other_dir += 1

        if row.duration_seconds is not None and row.duration_seconds >= 0:
            total_duration += row.duration_seconds
        else:
            missing_duration += 1

        ts = as_utc(row.call_timestamp_utc)
        if ts is not None:
            if first_ts is None or ts < first_ts:
                first_ts = ts
            if last_ts is None or ts > last_ts:
                last_ts = ts
            calls_by_date[ts.date().isoformat()] += 1
            calls_by_hour[ts.hour] += 1

        if counterparty:
            cp_entry = contacts.setdefault(
                counterparty,
                {
                    "contact_number": counterparty,
                    "total_calls": 0,
                    "incoming_calls": 0,
                    "outgoing_calls": 0,
                    "total_duration_seconds": 0,
                },
            )
            cp_entry["total_calls"] += 1
            if direction == "INCOMING":
                cp_entry["incoming_calls"] += 1
            elif direction == "OUTGOING":
                cp_entry["outgoing_calls"] += 1
            if row.duration_seconds and row.duration_seconds >= 0:
                cp_entry["total_duration_seconds"] += row.duration_seconds

        if row.imei:
            imeis[row.imei.strip()] += 1
        if row.imsi:
            imsis[row.imsi.strip()] += 1
        if row.cell_id:
            cell_ids[row.cell_id.strip()] += 1
        if row.tower_location:
            towers[row.tower_location.strip()] += 1

    sorted_contacts = sorted(
        contacts.values(),
        key=lambda c: (-c["total_calls"], -c["total_duration_seconds"], c["contact_number"]),
    )[:top_n]

    subscriber_records: list[dict[str, Any]] = []
    for caf in caf_rows:
        input_ids.append(caf.id)
        if len(refs) < 250:
            refs.append(caf.to_source_ref(case_number))
        subscriber_records.append(
            {
                "subscriber_name": caf.subscriber_name,
                "operator_name": caf.operator_name,
                "circle_name": caf.circle_name,
                "sim_number": caf.sim_number,
                "iccid": caf.iccid,
                "imei_at_activation": caf.imei_at_activation,
                "activation_date": caf.activation_date_norm.isoformat()
                if caf.activation_date_norm
                else None,
                "is_uncertain_extraction": caf.is_uncertain,
            }
        )

    if missing_duration:
        warnings.append(f"{missing_duration} CDR row(s) had null or negative duration.")

    hourly_series = [{"hour": h, "count": calls_by_hour.get(h, 0)} for h in range(24)]
    daily_series = [
        {"date": d, "count": c} for d, c in sorted(calls_by_date.items(), key=lambda x: x[0])
    ]

    summary_payload: dict[str, Any] = {
        "target_number": norm_target,
        "total_calls": len(cdr_rows),
        "incoming_calls": incoming,
        "outgoing_calls": outgoing,
        "other_or_self_calls": other_dir,
        "unique_contacts": len(contacts),
        "most_frequent_contacts": sorted_contacts,
        "first_activity_utc": first_ts.isoformat() if first_ts else None,
        "last_activity_utc": last_ts.isoformat() if last_ts else None,
        "total_duration_seconds": total_duration,
        "calls_by_date": daily_series,
        "calls_by_hour": hourly_series,
        "subscriber_info": subscriber_records,
        "related_imeis": [{"imei": k, "count": v} for k, v in imeis.most_common(25)],
        "related_imsis": [{"imsi": k, "count": v} for k, v in imsis.most_common(25)],
        "related_cell_ids": [{"cell_id": k, "count": v} for k, v in cell_ids.most_common(25)],
        "related_tower_locations": [
            {"tower_location": k, "count": v} for k, v in towers.most_common(25)
        ],
    }

    deduped_refs = deduplicate_source_refs(refs)
    findings = [
        AnalysisFinding(
            result_key="number_profile_summary",
            finding_category=FindingCategory.CALCULATED_STATISTIC,
            title=f"Deterministic Number Profile for {norm_target}",
            description=(
                f"Observed {len(cdr_rows)} CDR event(s) for {norm_target} across "
                f"{len(contacts)} unique counterparty number(s), totaling "
                f"{total_duration}s recorded call duration."
            ),
            method_description=(
                "Exact row-wise aggregation over case-scoped parsed CDR & CAF records "
                "using normalized counterparty numbers, UTC timestamps, and integer durations."
            ),
            parameters=params,
            result_payload=summary_payload,
            limitations=(
                "Subscriber details from CAF identify the registered subscriber only and do not "
                "establish who physically possessed or operated the handset."
            ),
            data_quality_note=(
                f"{missing_duration} row(s) lacked valid duration values."
                if missing_duration
                else None
            ),
            source_references=deduped_refs,
            input_record_ids=input_ids[:2000],
        )
    ]

    if len(imeis) > 1 or len(imsis) > 1:
        findings.append(
            AnalysisFinding(
                result_key="number_profile_multiple_identifiers",
                finding_category=FindingCategory.POTENTIAL_INDICATOR,
                title=f"Multiple IMEI/IMSI values observed for {norm_target}",
                description=(
                    f"Target number {norm_target} appeared alongside {len(imeis)} distinct IMEI(s) "
                    f"and {len(imsis)} distinct IMSI(s) in case CDR records."
                ),
                method_description="Distinct non-null IMEI/IMSI set cardinality for target number.",
                parameters=params,
                result_payload={
                    "distinct_imei_count": len(imeis),
                    "distinct_imsi_count": len(imsis),
                    "imeis": [k for k, _ in imeis.most_common(25)],
                    "imsis": [k for k, _ in imsis.most_common(25)],
                },
                limitations=(
                    "Multiple IMEIs or IMSIs can result from handset upgrades, dual-SIM devices, "
                    "SIM replacements, or network reporting artifacts; not proof of illicit action."
                ),
                source_references=deduped_refs,
                input_record_ids=input_ids[:500],
            )
        )

    return findings, warnings


def analyze_contact_frequency(
    cdr_rows: list[CdrRow],
    *,
    target_number: str | None = None,
    case_number: str | None = None,
    ranking_by: str = "call_count",
    date_from: date | None = None,
    date_to: date | None = None,
    top_n: int = 25,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Compute full counterparty contact frequency and incoming/outgoing split."""
    norm_target = normalize_phone_identifier(target_number) if target_number else None
    params = {
        "target_number": norm_target,
        "ranking_by": ranking_by,
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "top_n": top_n,
    }
    if not cdr_rows:
        return (
            [
                AnalysisFinding(
                    result_key="contact_frequency_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="No CDR rows available for contact frequency analysis",
                    description="Zero parsed CDR records matched the requested filters.",
                    method_description=(
                        "Counterparty contact aggregation across parsed CDR records."
                    ),
                    parameters=params,
                    result_payload={"contacts": [], "total_unique_contacts": 0},
                    limitations="No CDR rows present in active filter window.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    buckets: dict[str, dict[str, Any]] = {}
    refs: list[AnalysisSourceRef] = []
    input_ids: list[str] = []

    for row in cdr_rows:
        input_ids.append(row.id)
        if len(refs) < 250:
            refs.append(row.to_source_ref(case_number))

        if norm_target:
            direction, cp = _direction_for_target(row, norm_target)
            key = cp or "(unknown)"
        else:
            calling = row.calling_number_norm or row.calling_number_raw or "(unknown)"
            called = row.called_number_norm or row.called_number_raw or "(unknown)"
            key = f"{calling} -> {called}"
            direction = _classify_call_direction_general(row)

        ts = as_utc(row.call_timestamp_utc)
        entry = buckets.setdefault(
            key,
            {
                "contact_key": key,
                "total_calls": 0,
                "incoming_calls": 0,
                "outgoing_calls": 0,
                "total_duration_seconds": 0,
                "first_communication_utc": None,
                "last_communication_utc": None,
                "dates_active": set(),
            },
        )
        entry["total_calls"] += 1
        if direction == "INCOMING":
            entry["incoming_calls"] += 1
        elif direction == "OUTGOING":
            entry["outgoing_calls"] += 1
        if row.duration_seconds and row.duration_seconds >= 0:
            entry["total_duration_seconds"] += row.duration_seconds
        if ts is not None:
            if (
                entry["first_communication_utc"] is None
                or ts < entry["first_communication_utc"]
            ):
                entry["first_communication_utc"] = ts
            if (
                entry["last_communication_utc"] is None
                or ts > entry["last_communication_utc"]
            ):
                entry["last_communication_utc"] = ts
            entry["dates_active"].add(ts.date().isoformat())

    all_contacts = []
    for entry in buckets.values():
        all_contacts.append(
            {
                "contact_key": entry["contact_key"],
                "total_calls": entry["total_calls"],
                "incoming_calls": entry["incoming_calls"],
                "outgoing_calls": entry["outgoing_calls"],
                "total_duration_seconds": entry["total_duration_seconds"],
                "active_days_count": len(entry["dates_active"]),
                "first_communication_utc": entry["first_communication_utc"].isoformat()
                if entry["first_communication_utc"]
                else None,
                "last_communication_utc": entry["last_communication_utc"].isoformat()
                if entry["last_communication_utc"]
                else None,
            }
        )

    if ranking_by == "duration_seconds":
        all_contacts.sort(
            key=lambda c: (-c["total_duration_seconds"], -c["total_calls"], c["contact_key"])
        )
    else:
        all_contacts.sort(
            key=lambda c: (-c["total_calls"], -c["total_duration_seconds"], c["contact_key"])
        )

    repeated_count = sum(1 for c in all_contacts if c["total_calls"] > 1)
    single_call_count = sum(1 for c in all_contacts if c["total_calls"] == 1)

    return (
        [
            AnalysisFinding(
                result_key="contact_frequency_summary",
                finding_category=FindingCategory.CALCULATED_STATISTIC,
                title=f"Contact Frequency Ranking ({len(all_contacts)} unique contacts)",
                description=(
                    f"Ranked {len(all_contacts)} unique contacts ({repeated_count} repeated, "
                    f"{single_call_count} single-occurrence preserved in totals) by {ranking_by}."
                ),
                method_description=(
                    "Full grouping over all matching CDR rows; preserves infrequent "
                    "single-call contacts alongside high-frequency entries."
                ),
                parameters=params,
                result_payload={
                    "total_calls_analyzed": len(cdr_rows),
                    "total_unique_contacts": len(all_contacts),
                    "repeated_contacts_count": repeated_count,
                    "single_occurrence_contacts_count": single_call_count,
                    "top_contacts": all_contacts[:top_n],
                },
                limitations=(
                    "Missed or zero-duration call attempts may inflate call counts without "
                    "voice conversation taking place."
                ),
                source_references=deduplicate_source_refs(refs),
                input_record_ids=input_ids[:2000],
            )
        ],
        [],
    )


def analyze_time_activity(
    cdr_rows: list[CdrRow],
    *,
    case_number: str | None = None,
    night_start_hour: int = 22,
    night_end_hour: int = 5,
    spike_multiplier: float = 2.0,
    gap_hours_threshold: int = 24,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Analyze busiest days/hours, daily first/last calls, night window, spikes, and gaps."""
    params = {
        "night_start_hour": night_start_hour,
        "night_end_hour": night_end_hour,
        "spike_multiplier": spike_multiplier,
        "gap_hours_threshold": gap_hours_threshold,
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
    }
    timed_rows = [
        (as_utc(r.call_timestamp_utc), r)
        for r in cdr_rows
        if r.call_timestamp_utc is not None
    ]
    if not timed_rows:
        return (
            [
                AnalysisFinding(
                    result_key="time_activity_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="No timestamped CDR rows available for temporal analysis",
                    description="Zero parsed CDR rows contained valid UTC timestamps.",
                    method_description="Temporal distribution over parsed call_timestamp_utc.",
                    parameters=params,
                    result_payload={"timestamped_calls": 0},
                    limitations="Temporal metrics require valid call timestamps.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    timed_rows.sort(key=lambda pair: (pair[0], pair[1].id))
    by_day: dict[str, list[datetime]] = defaultdict(list)
    by_hour: Counter[int] = Counter()
    night_refs: list[AnalysisSourceRef] = []
    night_ids: list[str] = []
    all_refs: list[AnalysisSourceRef] = []
    all_ids: list[str] = []

    def _is_night(hour: int) -> bool:
        if night_start_hour > night_end_hour:
            return hour >= night_start_hour or hour < night_end_hour
        return night_start_hour <= hour < night_end_hour

    for ts, row in timed_rows:
        assert ts is not None
        all_ids.append(row.id)
        if len(all_refs) < 250:
            all_refs.append(row.to_source_ref(case_number))
        by_day[ts.date().isoformat()].append(ts)
        by_hour[ts.hour] += 1
        if _is_night(ts.hour):
            night_ids.append(row.id)
            if len(night_refs) < 100:
                night_refs.append(row.to_source_ref(case_number))

    busiest_days = sorted(
        ({"date": d, "call_count": len(times)} for d, times in by_day.items()),
        key=lambda x: (-x["call_count"], x["date"]),
    )
    busiest_hours = sorted(
        ({"hour": h, "call_count": by_hour.get(h, 0)} for h in range(24)),
        key=lambda x: (-x["call_count"], x["hour"]),
    )
    first_last_per_day = [
        {
            "date": d,
            "call_count": len(times),
            "first_call_utc": times[0].isoformat(),
            "last_call_utc": times[-1].isoformat(),
        }
        for d, times in sorted(by_day.items())
    ]

    daily_counts = [len(v) for v in by_day.values()]
    avg_per_day = sum(daily_counts) / len(daily_counts)
    spike_days = [
        {
            "date": d,
            "call_count": len(times),
            "daily_mean": round(avg_per_day, 2),
            "ratio_to_mean": round(len(times) / avg_per_day, 2) if avg_per_day > 0 else 0.0,
        }
        for d, times in sorted(by_day.items())
        if len(times) >= max(5, avg_per_day * spike_multiplier)
    ]

    gaps: list[dict[str, Any]] = []
    gap_threshold_sec = gap_hours_threshold * 3600
    for idx in range(1, len(timed_rows)):
        prev_ts = timed_rows[idx - 1][0]
        curr_ts = timed_rows[idx][0]
        assert prev_ts is not None and curr_ts is not None
        diff_sec = int((curr_ts - prev_ts).total_seconds())
        if diff_sec >= gap_threshold_sec:
            gaps.append(
                {
                    "gap_start_utc": prev_ts.isoformat(),
                    "gap_end_utc": curr_ts.isoformat(),
                    "gap_hours": round(diff_sec / 3600.0, 2),
                }
            )
    gaps.sort(key=lambda g: -g["gap_hours"])

    deduped_all = deduplicate_source_refs(all_refs)
    findings = [
        AnalysisFinding(
            result_key="time_activity_summary",
            finding_category=FindingCategory.CALCULATED_STATISTIC,
            title=f"Temporal Distribution Across {len(by_day)} Active Day(s)",
            description=(
                f"Analyzed {len(timed_rows)} timestamped CDR events over {len(by_day)} day(s). "
                f"Mean daily volume: {avg_per_day:.2f} calls/day."
            ),
            method_description=(
                "Deterministic UTC hourly/daily bucketing, daily boundary extraction, "
                "mean-multiplier spike scan, and chronological inter-call delta computation."
            ),
            parameters=params,
            result_payload={
                "timestamped_calls": len(timed_rows),
                "active_days_count": len(by_day),
                "mean_calls_per_active_day": round(avg_per_day, 2),
                "busiest_days": busiest_days[:15],
                "busiest_hours": busiest_hours,
                "first_last_per_day": first_last_per_day[:31],
            },
            limitations=(
                "Calculated UTC timestamps depend on carrier timezone accuracy recorded at ingest. "
                "Statistical distribution does not imply investigator interpretation."
            ),
            source_references=deduped_all,
            input_record_ids=all_ids[:2000],
        )
    ]

    if night_ids:
        findings.append(
            AnalysisFinding(
                result_key="time_activity_night_window",
                finding_category=FindingCategory.POTENTIAL_INDICATOR,
                title=f"Night-Window Activity ({len(night_ids)} call(s))",
                description=(
                    f"Observed {len(night_ids)} call(s) falling in configurable UTC night window "
                    f"({night_start_hour:02d}:00–{night_end_hour:02d}:00)."
                ),
                method_description="Hour-of-day UTC window filter over parsed CDR timestamps.",
                parameters=params,
                result_payload={
                    "night_call_count": len(night_ids),
                    "percentage_of_calls": round((len(night_ids) / len(timed_rows)) * 100.0, 2),
                },
                limitations=(
                    "Night-time call activity is a neutral statistical count only; shift work, "
                    "international timezones, or personal schedules explain night calls without "
                    "indicating unlawful conduct."
                ),
                source_references=deduplicate_source_refs(night_refs),
                input_record_ids=night_ids[:500],
            )
        )

    if spike_days or gaps:
        findings.append(
            AnalysisFinding(
                result_key="time_activity_spikes_and_gaps",
                finding_category=FindingCategory.POTENTIAL_INDICATOR,
                title=(
                    f"Temporal Variance: {len(spike_days)} Volume Spike(s), "
                    f"{len(gaps)} Inactivity Gap(s)"
                ),
                description=(
                    f"Detected {len(spike_days)} day(s) >= {spike_multiplier}x daily average "
                    f"and {len(gaps)} chronological gap(s) >= {gap_hours_threshold}h."
                ),
                method_description=(
                    "Daily count threshold comparison & sorted adjacent timestamp deltas."
                ),
                parameters=params,
                result_payload={
                    "spike_days": spike_days[:25],
                    "activity_gaps": gaps[:25],
                },
                limitations=(
                    "Inactivity gaps may reflect missing CDR date ranges, travel, or handset "
                    "power-off rather than deliberate evasion."
                ),
                source_references=deduped_all,
                input_record_ids=all_ids[:500],
            )
        )

    return findings, []


def analyze_imei_imsi(
    cdr_rows: list[CdrRow],
    caf_rows: list[CafRow] | None = None,
    *,
    case_number: str | None = None,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Map phone <-> IMEI / IMSI relationships, transitions, and multi-SIM/handset indicators."""
    params = {"cdr_count": len(cdr_rows), "caf_count": len(caf_rows or [])}
    if not cdr_rows and not caf_rows:
        return (
            [
                AnalysisFinding(
                    result_key="imei_imsi_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="No CDR or CAF records available for IMEI/IMSI analysis",
                    description="Zero records supplied for device/SIM identifier correlation.",
                    method_description="Identifier cross-mapping over parsed CDR and CAF records.",
                    parameters=params,
                    result_payload={"phone_to_imeis": {}, "imei_to_phones": {}},
                    limitations="Requires CDR or CAF rows containing IMEI/IMSI fields.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    phone_imeis: dict[str, set[str]] = defaultdict(set)
    phone_imsis: dict[str, set[str]] = defaultdict(set)
    imei_phones: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"phones": set(), "first_utc": None, "last_utc": None, "count": 0}
    )
    imsi_phones: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"phones": set(), "first_utc": None, "last_utc": None, "count": 0}
    )
    phone_timeline: dict[str, list[tuple[datetime, str | None, str | None]]] = defaultdict(list)
    refs: list[AnalysisSourceRef] = []
    input_ids: list[str] = []

    for row in cdr_rows:
        input_ids.append(row.id)
        if len(refs) < 250:
            refs.append(row.to_source_ref(case_number))
        phone = row.calling_number_norm or row.calling_number_raw
        imei = row.imei.strip() if row.imei and row.imei.strip() else None
        imsi = row.imsi.strip() if row.imsi and row.imsi.strip() else None
        ts = as_utc(row.call_timestamp_utc)
        if phone and imei:
            phone_imeis[phone].add(imei)
            entry = imei_phones[imei]
            entry["phones"].add(phone)
            entry["count"] += 1
            if ts:
                if entry["first_utc"] is None or ts < entry["first_utc"]:
                    entry["first_utc"] = ts
                if entry["last_utc"] is None or ts > entry["last_utc"]:
                    entry["last_utc"] = ts
        if phone and imsi:
            phone_imsis[phone].add(imsi)
            entry2 = imsi_phones[imsi]
            entry2["phones"].add(phone)
            entry2["count"] += 1
            if ts:
                if entry2["first_utc"] is None or ts < entry2["first_utc"]:
                    entry2["first_utc"] = ts
                if entry2["last_utc"] is None or ts > entry2["last_utc"]:
                    entry2["last_utc"] = ts
        if phone and ts and (imei or imsi):
            phone_timeline[phone].append((ts, imei, imsi))

    identifier_changes: list[dict[str, Any]] = []
    for phone, events in sorted(phone_timeline.items()):
        events.sort(key=lambda e: e[0])
        prev_imei: str | None = None
        for ts, imei, _imsi in events:
            if imei and prev_imei and imei != prev_imei:
                identifier_changes.append(
                    {
                        "phone_number": phone,
                        "previous_imei": prev_imei,
                        "new_imei": imei,
                        "observed_change_utc": ts.isoformat(),
                    }
                )
            if imei:
                prev_imei = imei

    multi_phone_imeis = [
        {
            "imei": imei,
            "phone_numbers": sorted(data["phones"]),
            "record_count": data["count"],
            "first_observed_utc": data["first_utc"].isoformat() if data["first_utc"] else None,
            "last_observed_utc": data["last_utc"].isoformat() if data["last_utc"] else None,
        }
        for imei, data in sorted(imei_phones.items())
        if len(data["phones"]) > 1
    ]
    multi_phone_imsis = [
        {
            "imsi": imsi,
            "phone_numbers": sorted(data["phones"]),
            "record_count": data["count"],
            "first_observed_utc": data["first_utc"].isoformat() if data["first_utc"] else None,
            "last_observed_utc": data["last_utc"].isoformat() if data["last_utc"] else None,
        }
        for imsi, data in sorted(imsi_phones.items())
        if len(data["phones"]) > 1
    ]

    caf_mismatches: list[dict[str, Any]] = []
    for caf in caf_rows or []:
        input_ids.append(caf.id)
        if len(refs) < 250:
            refs.append(caf.to_source_ref(case_number))
        m_phone = caf.mobile_number_norm or caf.mobile_number_raw
        if m_phone and caf.imei_at_activation and m_phone in phone_imeis:
            observed = phone_imeis[m_phone]
            if caf.imei_at_activation.strip() not in observed:
                caf_mismatches.append(
                    {
                        "phone_number": m_phone,
                        "caf_imei_at_activation": caf.imei_at_activation.strip(),
                        "cdr_observed_imeis": sorted(observed),
                    }
                )

    deduped_refs = deduplicate_source_refs(refs)
    findings = [
        AnalysisFinding(
            result_key="imei_imsi_summary",
            finding_category=FindingCategory.OBSERVED_FACT,
            title=f"IMEI/IMSI Mappings ({len(imei_phones)} IMEI, {len(imsi_phones)} IMSI)",
            description=(
                f"Observed {len(phone_imeis)} phone number(s) mapped across {len(imei_phones)} "
                f"IMEI(s) and {len(imsi_phones)} IMSI(s)."
            ),
            method_description=(
                "Exact set aggregation across non-null calling-side IMEI/IMSI columns."
            ),
            parameters=params,
            result_payload={
                "phone_to_imeis": {k: sorted(v) for k, v in sorted(phone_imeis.items())[:100]},
                "phone_to_imsis": {k: sorted(v) for k, v in sorted(phone_imsis.items())[:100]},
                "multi_number_imeis": multi_phone_imeis[:50],
                "multi_number_imsis": multi_phone_imsis[:50],
                "chronological_imei_changes": identifier_changes[:50],
            },
            limitations=(
                "Sharing an IMEI across numbers does not independently prove theft or cloning; "
                "handsets are commonly resold, repaired, or used in dual-SIM configurations."
            ),
            source_references=deduped_refs,
            input_record_ids=input_ids[:2000],
        )
    ]

    if multi_phone_imeis or multi_phone_imsis:
        findings.append(
            AnalysisFinding(
                result_key="imei_imsi_shared_devices",
                finding_category=FindingCategory.POTENTIAL_INDICATOR,
                title=(
                    f"Shared Handset/SIM Identifiers ({len(multi_phone_imeis)} IMEI, "
                    f"{len(multi_phone_imsis)} IMSI)"
                ),
                description=(
                    f"Detected {len(multi_phone_imeis)} IMEI(s) and {len(multi_phone_imsis)} "
                    "IMSI(s) observed with more than one phone number."
                ),
                method_description="Distinct phone set cardinality check per IMEI/IMSI.",
                parameters=params,
                result_payload={
                    "multi_number_imeis": multi_phone_imeis[:50],
                    "multi_number_imsis": multi_phone_imsis[:50],
                },
                limitations=(
                    "Multi-number associations require corroboration with CAF activation and "
                    "physical custody evidence before drawing attribution conclusions."
                ),
                source_references=deduped_refs,
                input_record_ids=input_ids[:500],
            )
        )

    if caf_mismatches:
        findings.append(
            AnalysisFinding(
                result_key="imei_caf_mismatch",
                finding_category=FindingCategory.DATA_INCONSISTENCY,
                title=f"CAF Activation IMEI Differs From CDR IMEI ({len(caf_mismatches)} case(s))",
                description=(
                    "Observed phone numbers whose CAF activation IMEI was not present among "
                    "IMEI values observed in CDR records."
                ),
                method_description="Set comparison between CAF imei_at_activation and CDR imei.",
                parameters=params,
                result_payload={"mismatches": caf_mismatches[:50]},
                limitations=(
                    "Subscriber may have legitimately changed handsets after SIM activation."
                ),
                source_references=deduped_refs,
                input_record_ids=input_ids[:500],
            )
        )

    return findings, []


def analyze_cell_towers(
    cdr_rows: list[CdrRow],
    *,
    case_number: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Aggregate cell IDs, tower labels, chronological shifts, and missing tower metadata."""
    params = {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
    }
    if not cdr_rows:
        return (
            [
                AnalysisFinding(
                    result_key="cell_tower_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="No CDR rows available for cell tower analysis",
                    description="Zero parsed CDR rows matched the selected parameters.",
                    method_description=(
                        "Frequency and sequence grouping over cell_id and tower_location."
                    ),
                    parameters=params,
                    result_payload={"cell_frequencies": [], "tower_frequencies": []},
                    limitations="No CDR data available.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    cell_counts: Counter[str] = Counter()
    tower_counts: Counter[str] = Counter()
    missing_cell = 0
    missing_tower = 0
    timed_transitions: list[dict[str, Any]] = []
    refs: list[AnalysisSourceRef] = []
    input_ids: list[str] = []

    sorted_rows = sorted(
        cdr_rows,
        key=lambda r: (
            as_utc(r.call_timestamp_utc) or datetime.min.replace(tzinfo=as_utc(datetime.now()).tzinfo),  # noqa: E501
            r.id,
        ),
    )

    last_cell: str | None = None
    for row in sorted_rows:
        input_ids.append(row.id)
        if len(refs) < 250:
            refs.append(row.to_source_ref(case_number))

        cid = row.cell_id.strip() if row.cell_id and row.cell_id.strip() else None
        tloc = (
            row.tower_location.strip()
            if row.tower_location and row.tower_location.strip()
            else None
        )
        if cid:
            cell_counts[cid] += 1
            if last_cell is not None and cid != last_cell and row.call_timestamp_utc is not None:
                ts = as_utc(row.call_timestamp_utc)
                assert ts is not None
                timed_transitions.append(
                    {
                        "timestamp_utc": ts.isoformat(),
                        "from_cell_id": last_cell,
                        "to_cell_id": cid,
                        "to_tower_location": tloc,
                    }
                )
            last_cell = cid
        else:
            missing_cell += 1

        if tloc:
            tower_counts[tloc] += 1
        else:
            missing_tower += 1

    deduped = deduplicate_source_refs(refs)
    warnings: list[str] = []
    if missing_cell or missing_tower:
        warnings.append(
            f"Metadata completeness: {missing_cell} row(s) missing cell_id, "
            f"{missing_tower} row(s) missing tower_location."
        )

    return (
        [
            AnalysisFinding(
                result_key="cell_tower_summary",
                finding_category=FindingCategory.OBSERVED_FACT,
                title=f"Cell Tower & Sector Summary ({len(cell_counts)} distinct Cell IDs)",
                description=(
                    f"Recorded {len(cell_counts)} distinct Cell IDs and {len(tower_counts)} "
                    f"tower description(s) across {len(cdr_rows)} CDR row(s)."
                ),
                method_description=(
                    "Deterministic aggregation of carrier-reported cell_id and tower_location "
                    "without fabricating coordinates or physical street addresses."
                ),
                parameters=params,
                result_payload={
                    "total_records": len(cdr_rows),
                    "records_missing_cell_id": missing_cell,
                    "records_missing_tower_location": missing_tower,
                    "cell_id_frequencies": [
                        {"cell_id": k, "count": v} for k, v in cell_counts.most_common(50)
                    ],
                    "tower_location_frequencies": [
                        {"tower_location": k, "count": v} for k, v in tower_counts.most_common(50)
                    ],
                    "cell_transitions": timed_transitions[:100],
                },
                limitations=(
                    "Cell tower records indicate radio sector attachment only; overlapping "
                    "sectors, load balancing, and missing descriptions preclude exact physical "
                    "location determination without RF propagation records."
                ),
                data_quality_note=warnings[0] if warnings else None,
                source_references=deduped,
                input_record_ids=input_ids[:2000],
            )
        ],
        warnings,
    )
