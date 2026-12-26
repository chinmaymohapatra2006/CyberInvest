"""Deterministic IPDR session frequency, port/protocol, scope & NAT analysis."""

from __future__ import annotations

import ipaddress
from collections import Counter, defaultdict
from datetime import date
from typing import Any

from app.analysis.contracts import AnalysisFinding, AnalysisSourceRef, FindingCategory, as_utc
from app.analysis.data_access import IpdrRow
from app.analysis.provenance import deduplicate_source_refs


def _classify_ip_live(ip_str: str | None) -> tuple[str | None, bool]:
    """Validate IP address with Python ipaddress module and classify scope cleanly."""
    if not ip_str or not ip_str.strip():
        return None, False
    try:
        addr = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return "INVALID", False
    if addr.is_private:
        return "PRIVATE", True
    if addr.is_global:
        return "PUBLIC", True
    return "RESERVED", True


def analyze_ipdr(
    ipdr_rows: list[IpdrRow],
    *,
    case_number: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    top_n: int = 25,
) -> tuple[list[AnalysisFinding], list[str]]:
    """Aggregate IPDR session counts, data volumes, scopes, ports, and NAT observations."""
    params = {
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "top_n": top_n,
    }
    if not ipdr_rows:
        return (
            [
                AnalysisFinding(
                    result_key="ipdr_summary",
                    finding_category=FindingCategory.INSUFFICIENT_DATA,
                    title="No parsed IPDR records available",
                    description="Zero parsed IPDR records matched the authorized case and filters.",
                    method_description="Case-scoped aggregation over parsed IPDR records.",
                    parameters=params,
                    result_payload={"session_count": 0},
                    limitations="No IPDR data present in filter window.",
                    source_references=[],
                    input_record_ids=[],
                )
            ],
            [],
        )

    src_ip_freq: Counter[str] = Counter()
    dst_ip_freq: Counter[str] = Counter()
    src_port_freq: Counter[int] = Counter()
    dst_port_freq: Counter[int] = Counter()
    protocol_freq: Counter[str] = Counter()
    scope_freq: Counter[str] = Counter()
    by_date: Counter[str] = Counter()
    by_hour: Counter[int] = Counter()
    nat_pairs: dict[tuple[str, str], dict[str, Any]] = defaultdict(
        lambda: {"count": 0, "accounts": set()}
    )
    invalid_ip_rows: list[dict[str, Any]] = []
    total_duration = 0
    total_bytes = 0
    refs: list[AnalysisSourceRef] = []
    input_ids: list[str] = []

    for row in ipdr_rows:
        input_ids.append(row.id)
        if len(refs) < 250:
            refs.append(row.to_source_ref(case_number))

        src_ip = row.source_ip_norm or row.source_ip_raw
        dst_ip = row.destination_ip_norm or row.destination_ip_raw

        if src_ip:
            scope, valid = _classify_ip_live(src_ip)
            if valid and scope:
                src_ip_freq[src_ip] += 1
                scope_freq[scope] += 1
            else:
                invalid_ip_rows.append({"row_id": row.id, "field": "source_ip", "value": src_ip})

        if dst_ip:
            scope, valid = _classify_ip_live(dst_ip)
            if valid and scope:
                dst_ip_freq[dst_ip] += 1
            else:
                invalid_ip_rows.append(
                    {"row_id": row.id, "field": "destination_ip", "value": dst_ip}
                )

        if row.source_port is not None:
            src_port_freq[row.source_port] += 1
        if row.destination_port is not None:
            dst_port_freq[row.destination_port] += 1
        if row.protocol:
            protocol_freq[row.protocol.strip().upper()] += 1
        if row.session_duration_seconds and row.session_duration_seconds >= 0:
            total_duration += row.session_duration_seconds
        if row.data_volume_bytes and row.data_volume_bytes >= 0:
            total_bytes += row.data_volume_bytes

        ts = as_utc(row.session_start_utc)
        if ts is not None:
            by_date[ts.date().isoformat()] += 1
            by_hour[ts.hour] += 1

        if row.private_ip_norm and row.public_ip_norm:
            nat_entry = nat_pairs[(row.private_ip_norm, row.public_ip_norm)]
            nat_entry["count"] += 1
            if row.account_reference:
                nat_entry["accounts"].add(row.account_reference)

    nat_summary = [
        {
            "private_ip": priv,
            "public_ip": pub,
            "session_count": info["count"],
            "account_references": sorted(info["accounts"]),
        }
        for (priv, pub), info in sorted(
            nat_pairs.items(), key=lambda x: (-x[1]["count"], x[0][0])
        )[:top_n]
    ]

    deduped = deduplicate_source_refs(refs)
    warnings: list[str] = []
    findings = [
        AnalysisFinding(
            result_key="ipdr_summary",
            finding_category=FindingCategory.CALCULATED_STATISTIC,
            title=f"IPDR Session Analysis ({len(ipdr_rows)} session(s))",
            description=(
                f"Analyzed {len(ipdr_rows)} IPDR session(s) across {len(src_ip_freq)} unique "
                f"source IPs and {len(dst_ip_freq)} destination IPs; cumulative volume "
                f"{total_bytes} bytes, cumulative duration {total_duration}s."
            ),
            method_description=(
                "Deterministic IP validation via ipaddress, integer volume/duration summation, "
                "port/protocol counting, and explicit private-to-public NAT pairing."
            ),
            parameters=params,
            result_payload={
                "session_count": len(ipdr_rows),
                "total_session_duration_seconds": total_duration,
                "total_data_volume_bytes": total_bytes,
                "source_ip_scope_counts": dict(scope_freq),
                "top_source_ips": [
                    {"ip": ip, "count": cnt, "scope": _classify_ip_live(ip)[0]}
                    for ip, cnt in src_ip_freq.most_common(top_n)
                ],
                "top_destination_ips": [
                    {"ip": ip, "count": cnt, "scope": _classify_ip_live(ip)[0]}
                    for ip, cnt in dst_ip_freq.most_common(top_n)
                ],
                "top_source_ports": [
                    {"port": p, "count": cnt} for p, cnt in src_port_freq.most_common(top_n)
                ],
                "top_destination_ports": [
                    {"port": p, "count": cnt} for p, cnt in dst_port_freq.most_common(top_n)
                ],
                "protocols": [{"protocol": p, "count": c} for p, c in protocol_freq.most_common()],
                "sessions_by_date": [
                    {"date": d, "count": c} for d, c in sorted(by_date.items())
                ],
                "sessions_by_hour": [{"hour": h, "count": by_hour.get(h, 0)} for h in range(24)],
                "nat_relationships": nat_summary,
            },
            limitations=(
                "Public IPv4 addresses are frequently shared via carrier-grade NAT (CGNAT) and "
                "dynamic ISP leasing; an IP address alone never identifies an individual."
            ),
            source_references=deduped,
            input_record_ids=input_ids[:2000],
        )
    ]

    if invalid_ip_rows:
        warnings.append(f"{len(invalid_ip_rows)} malformed IP address value(s) detected.")
        findings.append(
            AnalysisFinding(
                result_key="ipdr_invalid_ips",
                finding_category=FindingCategory.DATA_INCONSISTENCY,
                title=f"Malformed IP Values Detected ({len(invalid_ip_rows)})",
                description=(
                    "Some IPDR rows contained non-standard IP strings rejected by ipaddress."
                ),
                method_description="RFC IPv4/IPv6 parse verification via ipaddress.ip_address.",
                parameters=params,
                result_payload={"invalid_entries": invalid_ip_rows[:50]},
                limitations="Malformed IP strings were omitted from IP scope frequency tables.",
                source_references=deduped,
                input_record_ids=input_ids[:500],
            )
        )

    return findings, warnings
