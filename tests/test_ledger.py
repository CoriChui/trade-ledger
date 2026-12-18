from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from ledger.core import drop_duplicates, fifo_pnl, ledger_order
from ledger.fx import FxRates
from ledger.models import Trade

T0 = datetime(2026, 4, 13, 10, 49, 2, tzinfo=timezone.utc)


def trade(row, side, qty, price, *, ticker="X", broker="C", at=T0, fee="0", currency="USD", fx="1"):
    t = Trade(broker, "f", row, f"raw{row}", at, ticker, side, Decimal(qty), Decimal(price), currency, Decimal(fee))
    t.fx_rate, t.fx_date = Decimal(fx), at.date().isoformat()
    return t


def test_ledger_order_uses_plain_string_trade_id_for_ties():
    ordered = ledger_order([trade(9, "BUY", 1, 1, broker="A"), trade(10, "BUY", 1, 1, broker="A")])
    assert [t.trade_id for t in ordered] == ["A-10", "A-9"]


def test_duplicates_within_one_second_of_a_kept_row():
    rows = [
        trade(6, "BUY", 10, "104.98"),
        trade(7, "BUY", 10, "104.98"),  # exact copy
        trade(8, "BUY", 15, "104.98"),  # different quantity: kept
        trade(9, "BUY", 10, "104.98", at=T0 + timedelta(seconds=1)),  # 1 s later: duplicate
        trade(12, "BUY", 10, "104.98", at=T0 + timedelta(seconds=2)),  # 2 s from the kept row: kept
        trade(13, "BUY", 10, "104.98", broker="A"),  # other broker: kept
    ]
    kept, dups = drop_duplicates(rows)
    assert [t.source_row for t in kept] == [13, 6, 8, 12]
    assert [(a.source_row, a.reason) for a in dups] == [(7, "duplicate"), (9, "duplicate")]


def test_fifo_matches_oldest_lots_first_and_subtracts_all_fees():
    day = timedelta(days=1)
    ledger = [
        trade(1, "BUY", 10, 100, at=T0, fee=1),
        trade(2, "BUY", 10, 110, at=T0 + day, fee=1),
        trade(3, "SELL", 15, 120, at=T0 + 2 * day, fee=1),
    ]
    (book,), anomalies = fifo_pnl(ledger)
    # 10 x (120-100) + 5 x (120-110) - 3 fees
    assert book.realized_pnl_usd == Decimal(247)
    assert (book.buys, book.sells, book.open_quantity, book.fees_usd) == (2, 1, 5, 3)
    assert anomalies == []


def test_sell_exceeding_holdings_is_flagged_and_unmatched_part_ignored():
    ledger = [
        trade(12, "BUY", 30, "213.78", at=T0),
        trade(13, "SELL", 50, "216.19", at=T0 + timedelta(days=1)),
        trade(25, "BUY", 20, "235.64", at=T0 + timedelta(days=2)),
    ]
    (book,), anomalies = fifo_pnl(ledger)
    assert book.realized_pnl_usd == Decimal(30) * (Decimal("216.19") - Decimal("213.78"))
    assert book.quantity_sold == 50
    assert book.open_quantity == 20  # the later buy isn't used to cover the earlier oversell
    assert [(a.source_row, a.reason) for a in anomalies] == [(13, "sell_exceeds_holdings")]


def test_fifo_uses_usd_prices_across_brokers():
    ledger = [
        trade(2, "BUY", 10, 100, broker="A"),
        trade(10, "SELL", 10, 100, broker="B", currency="EUR", fx="1.1", at=T0 + timedelta(days=1)),
    ]
    (book,), _ = fifo_pnl(ledger)
    assert book.realized_pnl_usd == Decimal(100)


def test_fx_falls_back_to_latest_earlier_publication_and_crosses_via_eur():
    rates = FxRates({
        "2026-04-02": {"USD": 1.1525, "PLN": 4.2855, "CHF": 0.9213, "GBP": 0.87253},
        "2026-04-07": {"USD": 1.16, "PLN": 4.3, "CHF": 0.92, "GBP": 0.87},
    })
    rate, used = rates.rate_for("PLN", date(2026, 4, 6))  # Easter Monday
    assert used == "2026-04-02"
    assert rate == Decimal("1.1525") / Decimal("4.2855")
    assert rates.rate_for("EUR", date(2026, 4, 7)) == (Decimal("1.16"), "2026-04-07")
    assert rates.rate_for("USD", date(2026, 4, 5)) == (Decimal(1), "2026-04-05")
