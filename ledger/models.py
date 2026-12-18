from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

REASONS = (
    "duplicate",
    "bad_date",
    "missing_ticker",
    "non_positive_quantity",
    "non_positive_price",
    "unknown_currency",
    "bad_side",
    "unparseable_number",
    "sell_exceeds_holdings",
)


@dataclass
class Trade:
    broker: str
    source_file: str
    source_row: int
    raw: str
    executed_at: datetime  # timezone-aware, UTC
    ticker: str
    side: str  # BUY or SELL
    quantity: Decimal
    price: Decimal
    currency: str
    fee: Decimal
    # filled in by the FX step
    fx_rate: Decimal | None = None
    fx_date: str | None = None

    @property
    def trade_id(self) -> str:
        return f"{self.broker}-{self.source_row}"

    @property
    def sort_key(self) -> tuple[datetime, str]:
        return (self.executed_at, self.trade_id)

    @property
    def price_usd(self) -> Decimal:
        assert self.fx_rate is not None
        return self.price * self.fx_rate

    @property
    def fee_usd(self) -> Decimal:
        assert self.fx_rate is not None
        return self.fee * self.fx_rate


@dataclass
class Anomaly:
    source_file: str
    source_row: int
    reason: str
    raw: str

    def __post_init__(self) -> None:
        if self.reason not in REASONS:
            raise ValueError(f"unknown anomaly reason: {self.reason}")


class RowError(Exception):
    """A row that can't go into the ledger. `reason` is one of REASONS."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
