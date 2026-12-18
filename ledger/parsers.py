"""One reader per broker. Each returns (trades, anomalies) with source rows as the spec defines them."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from . import normalize as n
from .models import Anomaly, RowError, Trade

ZERO = Decimal(0)


def read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _csv_rows(path: Path, delimiter: str):
    """Yield (physical_line_no, raw_line, {header: value}) for every non-blank data line.

    Line numbers count the header as 1 and include blank lines.
    """
    lines = read_text(path).splitlines()
    if not lines:
        return
    header = [n.clean(h).lower() for h in next(csv.reader([lines[0]], delimiter=delimiter))]
    for index, line in enumerate(lines[1:], start=2):
        if not line.strip().strip(delimiter).strip():
            continue
        values = next(csv.reader([line], delimiter=delimiter))
        values += [""] * (len(header) - len(values))
        yield index, line, dict(zip(header, values))


def _collect(rows, build) -> tuple[list[Trade], list[Anomaly]]:
    trades: list[Trade] = []
    anomalies: list[Anomaly] = []
    for source_file, row_no, raw, record in rows:
        try:
            trades.append(build(source_file, row_no, raw, record))
        except RowError as err:
            anomalies.append(Anomaly(source_file, row_no, err.reason, raw))
    return trades, anomalies


def parse_broker_a(path: Path) -> tuple[list[Trade], list[Anomaly]]:
    """US style: MM/DD/YYYY, USD, plain tickers, commission column."""

    def build(source_file: str, row_no: int, raw: str, r: dict) -> Trade:
        executed_at = n.parse_date(r.get("date"), "%m/%d/%Y")
        ticker = n.parse_ticker(r.get("symbol"))
        side = n.parse_side(r.get("side"))
        quantity = n.parse_number(r.get("quantity"))
        price = n.parse_number(r.get("price"))
        fee = n.parse_number(r.get("commission"), default=ZERO)
        n.check_positive(quantity, price)
        return Trade("A", source_file, row_no, raw, executed_at, ticker, side, quantity, price, "USD", fee)

    rows = ((path.name, i, raw, r) for i, raw, r in _csv_rows(path, ","))
    return _collect(rows, build)


def parse_broker_b(path: Path) -> tuple[list[Trade], list[Anomaly]]:
    """EU style: ';' separated, DD.MM.YYYY, decimal comma, suffixed tickers, fee column."""

    def build(source_file: str, row_no: int, raw: str, r: dict) -> Trade:
        executed_at = n.parse_date(r.get("trade date"), "%d.%m.%Y")
        ticker = n.parse_ticker(r.get("instrument"))
        side = n.parse_side(r.get("direction"))
        currency = n.parse_currency(r.get("currency"))
        quantity = n.parse_number(r.get("quantity"), decimal_comma=True)
        price = n.parse_number(r.get("price"), decimal_comma=True)
        fee = n.parse_number(r.get("fee"), decimal_comma=True, default=ZERO)
        n.check_positive(quantity, price)
        return Trade("B", source_file, row_no, raw, executed_at, ticker, side, quantity, price, currency, fee)

    rows = ((path.name, i, raw, r) for i, raw, r in _csv_rows(path, ";"))
    return _collect(rows, build)


def parse_broker_c(path: Path) -> tuple[list[Trade], list[Anomaly]]:
    """Orders with fills. source_row = fill number from 1 across all orders, in document order.

    Order-level fields (symbol, side, currency) apply to every fill of that order.
    """
    document = json.loads(read_text(path))
    orders = document.get("orders", []) if isinstance(document, dict) else document

    def build(source_file: str, row_no: int, raw: str, item: tuple[object, object]) -> Trade:
        order, fill = item
        if not isinstance(order, dict) or not isinstance(fill, dict):
            # Malformed fill or order. The nearest reason code: its numbers can't be read.
            raise RowError("unparseable_number", "fill or order is not an object")
        executed_at = n.parse_timestamp(fill.get("executed_at"))
        ticker = n.parse_ticker(order.get("symbol"))
        side = n.parse_side(order.get("side"))
        currency = n.parse_currency(order.get("currency"))
        quantity = n.parse_number(fill.get("quantity"))
        price = n.parse_number(fill.get("price"))
        fee = n.parse_number(fill.get("fee"), default=ZERO)
        n.check_positive(quantity, price)
        return Trade("C", source_file, row_no, raw, executed_at, ticker, side, quantity, price, currency, fee)

    def rows():
        fill_no = 0
        for order in orders if isinstance(orders, list) else []:
            fills = order.get("fills") if isinstance(order, dict) else None
            if not isinstance(fills, list):
                continue  # an order without a fill list has no trades and no fill number to report
            for fill in fills:
                fill_no += 1
                raw = json.dumps(fill, ensure_ascii=False)
                yield path.name, fill_no, raw, (order, fill)

    return _collect(rows(), build)


PARSERS = {
    "broker_a.csv": parse_broker_a,
    "broker_b.csv": parse_broker_b,
    "broker_c.json": parse_broker_c,
}


def parse_folder(folder: Path) -> tuple[list[Trade], list[Anomaly]]:
    trades: list[Trade] = []
    anomalies: list[Anomaly] = []
    for name, parser in PARSERS.items():
        path = folder / name
        if not path.exists():
            raise FileNotFoundError(f"missing input file: {path}")
        t, a = parser(path)
        trades += t
        anomalies += a
    return trades, anomalies
