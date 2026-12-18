from datetime import datetime, timezone
from decimal import Decimal

import pytest

from ledger import normalize as n
from ledger.models import RowError
from ledger.parsers import parse_broker_a, parse_broker_b, parse_broker_c


@pytest.mark.parametrize(
    "raw, comma, expected",
    [
        ("1 179,46", True, "1179.46"),
        ("1.179,46", True, "1179.46"),
        ("82,80", True, "82.80"),
        ("84.60", True, "84.60"),
        (" 231.29 ", False, "231.29"),
        ("1,179.46", False, "1179.46"),
        (104.98, False, "104.98"),
        ("-5", True, "-5"),
    ],
)
def test_parse_number(raw, comma, expected):
    assert n.parse_number(raw, decimal_comma=comma) == Decimal(expected)


@pytest.mark.parametrize("raw", ["1O", "abc", "", "1,2,3x", True])
def test_parse_number_rejects(raw):
    with pytest.raises(RowError) as err:
        n.parse_number(raw)
    assert err.value.reason == "unparseable_number"


def test_missing_fee_defaults_to_zero():
    assert n.parse_number("", default=Decimal(0)) == 0
    assert n.parse_number(None, default=Decimal(0)) == 0


@pytest.mark.parametrize("raw, side", [("BUY", "BUY"), ("buy", "BUY"), ("B", "BUY"), (" Buy ", "BUY"),
                                       ("SELL", "SELL"), ("s", "SELL"), ("Sell", "SELL")])
def test_sides(raw, side):
    assert n.parse_side(raw) == side


def test_bad_side():
    with pytest.raises(RowError) as err:
        n.parse_side("hold")
    assert err.value.reason == "bad_side"


@pytest.mark.parametrize("raw, ticker", [("AAPL", "AAPL"), (" sap.de ", "SAP"), ("ASML.NL", "ASML"), ("aapl.us", "AAPL")])
def test_tickers(raw, ticker):
    assert n.parse_ticker(raw) == ticker


def test_timestamp_with_offset_moves_to_previous_utc_day():
    assert n.parse_timestamp("2026-05-05T00:40:00+02:00") == datetime(2026, 5, 4, 22, 40, tzinfo=timezone.utc)


def test_bad_date():
    with pytest.raises(RowError) as err:
        n.parse_date("13/45/2026", "%m/%d/%Y")
    assert err.value.reason == "bad_date"


def test_broker_a_rows_count_header_and_blank_lines(tmp_path):
    path = tmp_path / "broker_a.csv"
    path.write_bytes(
        "﻿Date,Symbol,Side,Quantity,Price,Commission\n"
        "04/01/2026,AAPL,BUY,80,231.29,1.00\n"
        "\n"
        "13/45/2026,NVDA,BUY,12,148.24,1.00\n"
        "05/12/2026,AAPL,BUY,0,249.38,\n"
        "05/12/2026,AAPL,BUY,5,249.38,\n".encode("utf-8")
    )
    trades, anomalies = parse_broker_a(path)
    assert [t.source_row for t in trades] == [2, 6]
    assert trades[1].fee == 0
    assert [(a.source_row, a.reason) for a in anomalies] == [(4, "bad_date"), (5, "non_positive_quantity")]
    assert anomalies[0].raw == "13/45/2026,NVDA,BUY,12,148.24,1.00"


def test_broker_b_eu_format(tmp_path):
    path = tmp_path / "broker_b.csv"
    path.write_text(
        "Trade Date;Instrument;Direction;Quantity;Price;Currency;Fee\n"
        "01.04.2026;ASML.NL;Buy;78;1 179,46;EUR;82,80\n"
        "11.05.2026;SAP.DE;Buy;7;277,83;XYZ;2,50\n"
        "12.05.2026;;Sell;10;279,58;EUR;2,50\n"
        "16.04.2026;ASML.NL;Buy;3;-5;EUR;2,50\n",
        encoding="utf-8",
    )
    trades, anomalies = parse_broker_b(path)
    (t,) = trades
    assert (t.ticker, t.side, t.price, t.fee, t.currency) == ("ASML", "BUY", Decimal("1179.46"), Decimal("82.80"), "EUR")
    assert t.executed_at == datetime(2026, 4, 1, tzinfo=timezone.utc)
    assert [a.reason for a in anomalies] == ["unknown_currency", "missing_ticker", "non_positive_price"]


def test_broker_c_fill_numbers_run_across_orders(tmp_path):
    path = tmp_path / "broker_c.json"
    path.write_text(
        """{"orders": [
          {"symbol": "MSFT", "side": "buy", "currency": "USD", "fills": [
            {"executed_at": "2026-04-02T11:16:04Z", "quantity": "34", "price": 411.57, "fee": 5.6},
            {"executed_at": "2026-04-22T09:53:36Z", "quantity": "1O", "price": 395.61}]},
          {"symbol": "AZN", "side": "hold", "currency": "GBP", "fills": [
            {"executed_at": "2026-04-24T08:59:33Z", "quantity": "18", "price": 100.12}]},
          {"symbol": "TSLA", "side": "S", "currency": "USD", "fills": [
            {"executed_at": "2026-04-16T19:57:03+02:00", "quantity": "5", "price": 216.19}]}
        ]}""",
        encoding="utf-8",
    )
    trades, anomalies = parse_broker_c(path)
    assert [(t.trade_id, t.side) for t in trades] == [("C-1", "BUY"), ("C-4", "SELL")]
    assert trades[1].fee == 0
    assert trades[1].executed_at.hour == 17
    assert [(a.source_row, a.reason) for a in anomalies] == [(2, "unparseable_number"), (3, "bad_side")]


@pytest.mark.parametrize("raw", ["104,98", "1,17946", "12,34.5"])
def test_comma_without_decimal_comma_must_be_real_thousands(raw):
    with pytest.raises(RowError) as err:
        n.parse_number(raw)
    assert err.value.reason == "unparseable_number"


@pytest.mark.parametrize("raw, expected", [("12,345", "12345"), ("1,234,567.5", "1234567.5")])
def test_us_thousands_separators(raw, expected):
    assert n.parse_number(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", [float("nan"), float("inf"), float("-inf"), "NaN", "Infinity"])
def test_non_finite_numbers_are_rejected(raw):
    with pytest.raises(RowError) as err:
        n.parse_number(raw)
    assert err.value.reason == "unparseable_number"


def test_broker_c_bad_values_and_broken_fills_are_logged_not_fatal(tmp_path):
    path = tmp_path / "broker_c.json"
    path.write_text(
        """{"orders": [
          {"symbol": "AZN", "side": "B", "currency": "GBP", "fills": [
            {"executed_at": "2026-04-13T10:00:00Z", "quantity": "10", "price": NaN},
            {"executed_at": "2026-04-13T10:00:00Z", "quantity": "10", "price": "104,98"},
            "not a fill",
            {"executed_at": "2026-04-13T10:00:00Z", "quantity": "10", "price": 104.98}]},
          {"symbol": "AZN", "side": "B", "currency": "GBP"},
          "not an order",
          {"symbol": "AZN", "side": "B", "currency": "GBP", "fills": [
            {"executed_at": "2026-04-14T10:00:00Z", "quantity": "5", "price": 100}]}
        ]}""",
        encoding="utf-8",
    )
    trades, anomalies = parse_broker_c(path)
    assert [t.source_row for t in trades] == [4, 5]
    assert [(a.source_row, a.reason) for a in anomalies] == [
        (1, "unparseable_number"),
        (2, "unparseable_number"),
        (3, "unparseable_number"),
    ]
    assert anomalies[2].raw == '"not a fill"'
