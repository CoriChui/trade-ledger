"""python -m ledger --input data/ --out output/"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from .core import drop_duplicates, fifo_pnl, ledger_order
from .fx import load_rates
from .output import write_anomalies, write_ledger, write_pnl
from .parsers import parse_folder


def run(input_dir: Path, out_dir: Path, fx_cache: Path | None) -> int:
    trades, anomalies = parse_folder(input_dir)
    kept, duplicates = drop_duplicates(trades)
    anomalies += duplicates
    ledger = ledger_order(kept)

    rates = load_rates([t.executed_at.date() for t in ledger], fx_cache)
    for trade in ledger:
        trade.fx_rate, trade.fx_date = rates.rate_for(trade.currency, trade.executed_at.date())

    books, oversold = fifo_pnl(ledger)
    anomalies += oversold

    out_dir.mkdir(parents=True, exist_ok=True)
    write_ledger(out_dir / "ledger.csv", ledger)
    write_pnl(out_dir / "pnl.csv", books)
    write_anomalies(out_dir / "anomalies.csv", anomalies)

    counts = ", ".join(f"{reason} {n}" for reason, n in sorted(Counter(a.reason for a in anomalies).items()))
    print(f"ledger: {len(ledger)} trades, {len(books)} tickers -> {out_dir}/")
    print(f"anomalies: {len(anomalies)} ({counts})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ledger", description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="folder with broker_a.csv, broker_b.csv, broker_c.json")
    parser.add_argument("--out", required=True, type=Path, help="folder for ledger.csv, pnl.csv, anomalies.csv")
    parser.add_argument("--fx-cache", type=Path, default=Path(".fx_cache.json"),
                        help="where to cache the FX response (default .fx_cache.json)")
    parser.add_argument("--no-fx-cache", action="store_true", help="always call the FX API")
    args = parser.parse_args(argv)
    try:
        return run(args.input, args.out, None if args.no_fx_cache else args.fx_cache)
    except (FileNotFoundError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
