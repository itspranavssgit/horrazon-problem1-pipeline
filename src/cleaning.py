"""Centralized parsing and normalization rules for all source systems."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def money(value) -> Decimal:
    """Parse rupees (including ₹ and comma grouping) without binary floats."""
    if value is None or value == "":
        raise ValueError("money is missing")
    text = str(value).strip().replace("₹", "").replace(",", "").strip()
    try:
        amount = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"invalid money: {value!r}") from exc
    # Integer amounts above this threshold are treated as paise.
    if amount == amount.to_integral_value() and abs(amount) >= Decimal("100000"):
        amount /= Decimal("100")
    return amount.quantize(Decimal("0.01"))


def phone(value) -> str | None:
    if value is None:
        return None
    digits = re.sub(r"\D", "", str(value))
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    return digits if len(digits) == 10 and digits[0] in "6789" else None


def campaign_name(value) -> str:
    return " ".join(str(value or "").strip().split()).casefold()


def parse_timestamp(value) -> datetime:
    text = str(value).strip().replace("Z", "+00:00")
    # Permit date-only and common slash date source formats.
    parsed = None
    for fmt in (None, "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d",
                "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M:%S"):
        try:
            parsed = datetime.fromisoformat(text) if fmt is None else datetime.strptime(text, fmt)
            break
        except ValueError:
            pass
    if parsed is None:
        raise ValueError(f"invalid timestamp: {value!r}")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=IST)
    return parsed.astimezone(timezone.utc)


def email_valid(value) -> bool:
    return bool(value and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", str(value).strip()))


def is_fresh(last_loaded, now, max_age_hours: int) -> bool:
    """Return False for missing or stale source loads; timestamps must be aware."""
    if last_loaded is None:
        return False
    if last_loaded.tzinfo is None:
        last_loaded = last_loaded.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now - last_loaded <= timedelta(hours=max_age_hours)


def status(value) -> str:
    raw = str(value or "").strip().upper()
    return {"CANCELED": "CANCELLED", "REFUNDED": "RETURNED"}.get(raw, raw)


ALLOWED_STATUSES = {"NEW", "CONFIRMED", "PROCESSING", "SHIPPED", "DELIVERED", "CANCELLED", "RETURNED"}

def latest(rows, key):
    """Return one latest version per key; input rows must have updated_at."""
    selected={}
    for row in rows:
        k=row[key]
        if k not in selected or row["updated_at"]>selected[k]["updated_at"]: selected[k]=row
    return list(selected.values())
