# trade-ledger

Merges three broker exports into one USD ledger with FIFO P&L and an anomaly report. Python 3.11+, no runtime deps.

    python -m ledger --input data/ --out output/      # writes ledger.csv, pnl.csv, anomalies.csv
    uv run pytest                                      # tests (or: pip install pytest && pytest)

FX comes from api.frankfurter.dev in one request, cached in `.fx_cache.json` (`--no-fx-cache` to skip it).
Assumptions and what's left: NOTES.md.
