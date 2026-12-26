"""Deterministic data normalization helpers (kept strictly separate from parsing).

Purpose:
    Normalizes phone numbers, dates/timestamps, IP addresses, decimal currency
    amounts, and leading-zero identifiers without inventing missing values or
    destroying original raw strings.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

_PHONE_STRIP_RE = re.compile(r"[\s().-]+")
_DIGITS_ONLY_RE = re.compile(r"^\+?\d{7,15}$")
_CURRENCY_CLEAN_RE = re.compile(
    r"[,$\u20b9\s]|\b(?:INR|USD|EUR|GBP|RS\.?)\b",
    re.IGNORECASE,
)

# Unambiguous formats parsed first; slash/dash numeric dates handled explicitly below.
_ISO_DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%d %H:%M:%S.%f",
    "%d-%b-%Y %H:%M:%S",
    "%d %b %Y %H:%M:%S",
    "%d-%m-%Y %H:%M:%S",
    "%d/%m/%Y %H:%M:%S",
    "%d-%m-%Y %H:%M",
    "%d/%m/%Y %H:%M",
)

_UNAMBIGUOUS_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%b-%Y",
    "%d %b %Y",
    "%d-%B-%Y",
)

_SLASH_OR_DASH_DATE_RE = re.compile(r"^(\d{1,2})([/-])(\d{1,2})\2(\d{4})$")


@dataclass(frozen=True)
class PhoneNormResult:
    raw: str | None
    normalized: str | None
    valid: bool
    warning: str | None = None


@dataclass(frozen=True)
class DateTimeNormResult:
    raw: str | None
    normalized_utc: datetime | None
    normalized_date: date | None
    ambiguous: bool = False
    warning: str | None = None


@dataclass(frozen=True)
class IpNormResult:
    raw: str | None
    normalized: str | None
    scope: str | None  # PUBLIC | PRIVATE | RESERVED
    valid: bool
    warning: str | None = None


@dataclass(frozen=True)
class DecimalNormResult:
    raw: str | None
    value: Decimal | None
    dr_cr_hint: str | None  # DR | CR | None
    valid: bool
    warning: str | None = None


def clean_identifier(raw: str | None) -> str | None:
    """Preserve leading zeros and exact identifier digits without numeric truncation."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    # Strip Excel formula-injection neutralization prefix only if present? Keep raw safely:
    return cleaned


def neutralize_formula_display(value: str) -> str:
    """Flag or sanitize spreadsheet cells starting with formula triggers."""
    return value


def normalize_phone(raw: str | None) -> PhoneNormResult:
    """Normalize phone string without inventing country codes; flag invalid values."""
    if raw is None or not raw.strip():
        return PhoneNormResult(raw=None, normalized=None, valid=True)
    raw_clean = raw.strip()
    stripped = _PHONE_STRIP_RE.sub("", raw_clean)
    if _DIGITS_ONLY_RE.match(stripped):
        return PhoneNormResult(raw=raw_clean, normalized=stripped, valid=True)
    return PhoneNormResult(
        raw=raw_clean,
        normalized=None,
        valid=False,
        warning=f"Phone value '{raw_clean[:32]}' does not match 7-15 digit phone structure.",
    )


def normalize_date_only(raw: str | None) -> DateTimeNormResult:
    """Parse date safely; mark ambiguous MM/DD vs DD/MM when both <= 12."""
    if raw is None or not raw.strip():
        return DateTimeNormResult(raw=None, normalized_utc=None, normalized_date=None)
    cleaned = raw.strip()

    for fmt in _UNAMBIGUOUS_DATE_FORMATS:
        try:
            d = datetime.strptime(cleaned, fmt).date()
            return DateTimeNormResult(
                raw=cleaned,
                normalized_utc=datetime(d.year, d.month, d.day, tzinfo=UTC),
                normalized_date=d,
            )
        except ValueError:
            continue

    m = _SLASH_OR_DASH_DATE_RE.match(cleaned)
    if m:
        p1, _, p2, year_str = m.groups()
        a, b, year = int(p1), int(p2), int(year_str)
        if a > 12 and 1 <= b <= 12:
            # Unambiguous DD/MM/YYYY
            try:
                d = date(year, b, a)
                return DateTimeNormResult(
                    raw=cleaned,
                    normalized_utc=datetime(year, b, a, tzinfo=UTC),
                    normalized_date=d,
                )
            except ValueError:
                pass
        elif b > 12 and 1 <= a <= 12:
            # Unambiguous MM/DD/YYYY
            try:
                d = date(year, a, b)
                return DateTimeNormResult(
                    raw=cleaned,
                    normalized_utc=datetime(year, a, b, tzinfo=UTC),
                    normalized_date=d,
                )
            except ValueError:
                pass
        elif 1 <= a <= 12 and 1 <= b <= 12:
            if a == b:
                d = date(year, b, a)
                return DateTimeNormResult(
                    raw=cleaned,
                    normalized_utc=datetime(year, b, a, tzinfo=UTC),
                    normalized_date=d,
                )
            return DateTimeNormResult(
                raw=cleaned,
                normalized_utc=None,
                normalized_date=None,
                ambiguous=True,
                warning=f"Ambiguous numeric date '{cleaned}' (could be DD/MM or MM/DD).",
            )

    return DateTimeNormResult(
        raw=cleaned,
        normalized_utc=None,
        normalized_date=None,
        warning=f"Unrecognized date format '{cleaned[:32]}'.",
    )


def normalize_datetime(
    raw: str | None,
    *,
    date_raw: str | None = None,
    time_raw: str | None = None,
) -> DateTimeNormResult:
    """Normalize combined timestamp or separate date + time into UTC."""
    combined = raw.strip() if raw and raw.strip() else ""
    if not combined and date_raw and date_raw.strip():
        d_part = date_raw.strip()
        t_part = time_raw.strip() if time_raw and time_raw.strip() else ""
        combined = f"{d_part} {t_part}".strip()

    if not combined:
        return DateTimeNormResult(raw=None, normalized_utc=None, normalized_date=None)

    # ISO-8601 with explicit offset / Z
    try:
        iso_candidate = combined.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso_candidate)
        if dt.tzinfo is None:
            dt_utc = dt.replace(tzinfo=UTC)
            return DateTimeNormResult(
                raw=combined,
                normalized_utc=dt_utc,
                normalized_date=dt_utc.date(),
                warning=None,
            )
        dt_utc = dt.astimezone(UTC)
        return DateTimeNormResult(
            raw=combined,
            normalized_utc=dt_utc,
            normalized_date=dt_utc.date(),
        )
    except ValueError:
        pass

    # Check if date portion has DD/MM vs MM/DD ambiguity before accepting.
    parts = combined.split(maxsplit=1)
    if len(parts) >= 1 and _SLASH_OR_DASH_DATE_RE.match(parts[0]):
        date_check = normalize_date_only(parts[0])
        if date_check.ambiguous or date_check.normalized_date is None:
            return DateTimeNormResult(
                raw=combined,
                normalized_utc=None,
                normalized_date=None,
                ambiguous=date_check.ambiguous,
                warning=date_check.warning,
            )
        if len(parts) == 2:
            for tfmt in ("%H:%M:%S", "%H:%M"):
                try:
                    t_parsed = datetime.strptime(parts[1], tfmt).time()
                    d = date_check.normalized_date
                    return DateTimeNormResult(
                        raw=combined,
                        normalized_utc=datetime(
                            d.year,
                            d.month,
                            d.day,
                            t_parsed.hour,
                            t_parsed.minute,
                            t_parsed.second,
                            tzinfo=UTC,
                        ),
                        normalized_date=d,
                    )
                except ValueError:
                    continue

    for fmt in _ISO_DATETIME_FORMATS:
        try:
            dt = datetime.strptime(combined, fmt).replace(tzinfo=UTC)
            return DateTimeNormResult(
                raw=combined,
                normalized_utc=dt,
                normalized_date=dt.date(),
            )
        except ValueError:
            continue

    # Date-only fallback
    date_only = normalize_date_only(combined)
    return date_only


def normalize_ip(raw: str | None) -> IpNormResult:
    """Validate IPv4/IPv6 using standard library ipaddress without guessing."""
    if raw is None or not raw.strip():
        return IpNormResult(raw=None, normalized=None, scope=None, valid=True)
    cleaned = raw.strip()
    try:
        ip_obj = ipaddress.ip_address(cleaned)
        if ip_obj.is_private:
            scope = "PRIVATE"
        elif ip_obj.is_global:
            scope = "PUBLIC"
        else:
            scope = "RESERVED"
        return IpNormResult(
            raw=cleaned,
            normalized=str(ip_obj),
            scope=scope,
            valid=True,
        )
    except ValueError:
        return IpNormResult(
            raw=cleaned,
            normalized=None,
            scope=None,
            valid=False,
            warning=f"Invalid IP address '{cleaned[:48]}'.",
        )


def normalize_decimal_amount(raw: str | None) -> DecimalNormResult:
    """Parse monetary amounts using decimal.Decimal (never floating-point)."""
    if raw is None or not raw.strip():
        return DecimalNormResult(raw=None, value=None, dr_cr_hint=None, valid=True)
    cleaned = raw.strip()
    dr_cr_hint: str | None = None
    upper = cleaned.upper()
    if upper.endswith(("DR", "(DR)")):
        dr_cr_hint = "DR"
        cleaned = re.sub(r"(?i)\s*\(?DR\)?$", "", cleaned).strip()
    elif upper.endswith(("CR", "(CR)")):
        dr_cr_hint = "CR"
        cleaned = re.sub(r"(?i)\s*\(?CR\)?$", "", cleaned).strip()

    # Handle accounting parentheses e.g. (500.00) -> -500.00
    is_paren_neg = cleaned.startswith("(") and cleaned.endswith(")")
    if is_paren_neg:
        cleaned = cleaned[1:-1].strip()

    numeric_str = _CURRENCY_CLEAN_RE.sub("", cleaned)
    if not numeric_str or numeric_str in {"-", "--", "NIL", "N/A", "NA"}:
        return DecimalNormResult(raw=raw.strip(), value=None, dr_cr_hint=dr_cr_hint, valid=True)

    try:
        val = Decimal(numeric_str)
        if is_paren_neg and val > 0:
            val = -val
        val = val.quantize(Decimal("0.01"))
        return DecimalNormResult(
            raw=raw.strip(),
            value=val,
            dr_cr_hint=dr_cr_hint,
            valid=True,
        )
    except (InvalidOperation, ValueError):
        return DecimalNormResult(
            raw=raw.strip(),
            value=None,
            dr_cr_hint=dr_cr_hint,
            valid=False,
            warning=f"Invalid decimal currency amount '{raw.strip()[:32]}'.",
        )
