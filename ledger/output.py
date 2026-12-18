from __future__ import annotations

import csv
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .core import TickerPnl
from .models import Anomaly, Trade

LEDGER_COLUMNS = [
    "trade_id", "broker", "executed_at_utc", "ticker", "side", "quantity", "price", "currency",
    "fee", "price_usd", "fee_usd", "fx_rate", "fx_date", "source_file", "source_row",
]
PNL_COLUMNS = [
    "ticker", "buys", "sells", "quantity_bought", "quantity_sold",
    "realized_pnl_usd", "fees_usd", "open_quantity",
]
ANOMALY_COLUMNS = ["source_file", "source_row", "reason", "raw"]


def plain(value: Decimal) -> str:
    """No exponent, no thousands separator, no trailing zeros: 80, 1179.46."""
    text = format(value.normalize(), "f")
    return "0" if text in ("-0", "") else text


def fixed(value: Decimal, places: int) -> str:
    text = format(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP), "f")
    return text[1:] if text.startswith("-") and Decimal(text) == 0 else text


def _write(path: Path, columns: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


def write_ledger(path: Path, ledger: list[Trade]) -> None:
    rows = [
        [
            t.trade_id, t.broker, t.executed_at.strftime("%Y-%m-%dT%H:%M:%SZ"), t.ticker, t.side,
            plain(t.quantity), plain(t.price), t.currency, plain(t.fee),
            fixed(t.price_usd, 4), fixed(t.fee_usd, 4), fixed(t.fx_rate, 6), t.fx_date,
            t.source_file, t.source_row,
        ]
        for t in ledger
    ]
    _write(path, LEDGER_COLUMNS, rows)


def write_pnl(path: Path, books: list[TickerPnl]) -> None:
    rows = [
        [
            b.ticker, b.buys, b.sells, plain(b.quantity_bought), plain(b.quantity_sold),
            fixed(b.realized_pnl_usd, 2), fixed(b.fees_usd, 2), plain(b.open_quantity),
        ]
        for b in books
    ]
    _write(path, PNL_COLUMNS, rows)


def write_anomalies(path: Path, anomalies: list[Anomaly]) -> None:
    ordered = sorted(anomalies, key=lambda a: (a.source_file, a.source_row, a.reason))
    _write(path, ANOMALY_COLUMNS, [[a.source_file, a.source_row, a.reason, a.raw] for a in ordered])
