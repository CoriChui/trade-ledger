"""Field-level cleanup shared by all brokers. Every function raises RowError with a spec reason."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .models import RowError

KNOWN_CURRENCIES = {"USD", "EUR", "PLN", "CHF", "GBP"}

_SIDES = {
    "BUY": "BUY",
    "B": "BUY",
    "SELL": "SELL",
    "S": "SELL",
}

# plain, no-break and narrow no-break spaces, plus apostrophes used as thousands separators
_GROUPING = re.compile(r"[\s  ']")
_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)")
# US thousands grouping: 1,179.46 or 12,345 (groups of exactly three digits)
_US_GROUPED = re.compile(r"[+-]?\d{1,3}(,\d{3})+(\.\d*)?")


def clean(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip().lstrip("﻿").strip()


def parse_side(value: object) -> str:
    side = _SIDES.get(clean(value).upper())
    if side is None:
        raise RowError("bad_side", repr(value))
    return side


def parse_ticker(value: object) -> str:
    """Upper case, exchange suffix dropped: ' sap.de ' -> 'SAP', 'AAPL.US' -> 'AAPL'."""
    ticker = clean(value).upper().split(".", 1)[0].strip()
    if not ticker:
        raise RowError("missing_ticker")
    return ticker


def parse_currency(value: object) -> str:
    currency = clean(value).upper()
    if currency not in KNOWN_CURRENCIES:
        raise RowError("unknown_currency", repr(value))
    return currency


def parse_number(value: object, *, decimal_comma: bool = False, default: Decimal | None = None) -> Decimal:
    """Parse '1 179,46' (decimal_comma) or '231.29'. Empty -> default, or unparseable if no default."""
    if isinstance(value, bool):
        raise RowError("unparseable_number", repr(value))
    if isinstance(value, (int, float)):
        number = Decimal(str(value))
        if not number.is_finite():  # json.loads accepts NaN and Infinity
            raise RowError("unparseable_number", repr(value))
        return number
    text = _GROUPING.sub("", clean(value))
    if not text:
        if default is not None:
            return default
        raise RowError("unparseable_number", "empty")
    if decimal_comma and "," in text:
        # EU style: 1.179,46 -> 1179.46. A lone dot (84.60) is read as a decimal point.
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        # Only a real US thousands separator (1,179.46). "104,98" is ambiguous here: reject it.
        if not _US_GROUPED.fullmatch(text):
            raise RowError("unparseable_number", repr(value))
        text = text.replace(",", "")
    if not _NUMBER.fullmatch(text):
        raise RowError("unparseable_number", repr(value))
    try:
        return Decimal(text)
    except InvalidOperation as exc:  # pragma: no cover - regex should catch it first
        raise RowError("unparseable_number", repr(value)) from exc


def parse_date(value: object, fmt: str) -> datetime:
    """Date-only trades are at 00:00:00 UTC."""
    try:
        day = datetime.strptime(clean(value), fmt)
    except ValueError as exc:
        raise RowError("bad_date", repr(value)) from exc
    return day.replace(tzinfo=timezone.utc)


def parse_timestamp(value: object) -> datetime:
    """ISO 8601 with Z or an offset, converted to UTC. No offset is read as UTC."""
    text = clean(value)
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError as exc:
        raise RowError("bad_date", repr(value)) from exc
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def check_positive(quantity: Decimal, price: Decimal) -> None:
    if quantity <= 0:
        raise RowError("non_positive_quantity", str(quantity))
    if price <= 0:
        raise RowError("non_positive_price", str(price))
