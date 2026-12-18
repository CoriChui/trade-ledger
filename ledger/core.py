"""Ledger order, duplicates and FIFO P&L."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from .models import Anomaly, Trade

DUPLICATE_WINDOW = timedelta(seconds=1)
ZERO = Decimal(0)


def ledger_order(trades: list[Trade]) -> list[Trade]:
    """executed_at_utc, then trade_id as a plain string."""
    return sorted(trades, key=lambda t: t.sort_key)


def drop_duplicates(trades: list[Trade]) -> tuple[list[Trade], list[Anomaly]]:
    """Same broker, ticker, side, quantity and price as a kept row, within 1 s of it -> duplicate.

    Walks in ledger order, so "the first" is the earliest trade (ties broken by trade_id).
    Rows are compared with kept rows only, so a chain of rows 1 s apart doesn't drift.
    """
    kept: list[Trade] = []
    anomalies: list[Anomaly] = []
    last_kept: dict[tuple, list[Trade]] = {}
    for trade in ledger_order(trades):
        key = (trade.broker, trade.ticker, trade.side, trade.quantity, trade.price)
        candidates = last_kept.setdefault(key, [])
        if any(abs(trade.executed_at - k.executed_at) <= DUPLICATE_WINDOW for k in candidates):
            anomalies.append(Anomaly(trade.source_file, trade.source_row, "duplicate", trade.raw))
            continue
        candidates.append(trade)
        kept.append(trade)
    return kept, anomalies


@dataclass
class TickerPnl:
    ticker: str
    buys: int = 0
    sells: int = 0
    quantity_bought: Decimal = ZERO
    quantity_sold: Decimal = ZERO
    matched_sold: Decimal = ZERO
    gross_pnl_usd: Decimal = ZERO
    fees_usd: Decimal = ZERO
    lots: deque = field(default_factory=deque)  # [remaining_qty, price_usd]

    @property
    def realized_pnl_usd(self) -> Decimal:
        return self.gross_pnl_usd - self.fees_usd

    @property
    def open_quantity(self) -> Decimal:
        return self.quantity_bought - self.matched_sold


def fifo_pnl(ledger: list[Trade]) -> tuple[list[TickerPnl], list[Anomaly]]:
    """FIFO per ticker across all brokers, in ledger order. Needs fx_rate set on every trade."""
    books: dict[str, TickerPnl] = {}
    anomalies: list[Anomaly] = []
    for trade in ledger:
        book = books.setdefault(trade.ticker, TickerPnl(trade.ticker))
        book.fees_usd += trade.fee_usd
        if trade.side == "BUY":
            book.buys += 1
            book.quantity_bought += trade.quantity
            book.lots.append([trade.quantity, trade.price_usd])
            continue
        book.sells += 1
        book.quantity_sold += trade.quantity
        remaining = trade.quantity
        sell_usd = trade.price_usd
        while remaining > 0 and book.lots:
            lot = book.lots[0]
            matched = min(remaining, lot[0])
            book.gross_pnl_usd += matched * (sell_usd - lot[1])
            book.matched_sold += matched
            lot[0] -= matched
            remaining -= matched
            if lot[0] == 0:
                book.lots.popleft()
        if remaining > 0:
            # The unmatched part is left out of P&L; the trade itself stays in the ledger.
            anomalies.append(Anomaly(trade.source_file, trade.source_row, "sell_exceeds_holdings", trade.raw))
    return [books[t] for t in sorted(books)], anomalies
