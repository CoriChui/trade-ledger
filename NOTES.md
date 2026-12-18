# Notes

## Assumptions the data forced

- Blank lines are skipped and not reported (there's no reason code for them), but they still count for `source_row`.
- Broker A has a BOM on the header. Files are read as UTF-8 with BOM stripping, falling back to cp1252.
- Ticker = text before the first `.`, trimmed and upper-cased (`" sap.de "` -> `SAP`, `AAPL.US` -> `AAPL`). This would break a ticker like `BRK.B`; none in the data.
- Broker B numbers: spaces (incl. no-break spaces) are thousands separators, comma is the decimal. If a B value has no comma, a dot is read as the decimal point.
- Broker C: symbol, side and currency live on the order and apply to all its fills. `B`/`S`/`buy`/`Sell` map to BUY/SELL; anything else (`hold`) is `bad_side`. A timestamp without an offset would be read as UTC (none in the data).
- One reason per row. Checks run in this order: date, ticker, side, currency, numbers, quantity, price. So a row with two problems shows only the first.
- Brokers A and C: a comma in a number is accepted only as a US thousands separator (`1,179.46`). Something like `104,98` is ambiguous there, so it's `unparseable_number` rather than a silent 10498. `NaN`/`Infinity` (which Python's JSON reader accepts) are `unparseable_number` too.
- Broker C structure: a fill that isn't an object still gets a fill number and is logged as `unparseable_number` (closest reason code). An order without a fill list is skipped; it has no fills to number.
- `1O` (letter O) in C fill 19 is `unparseable_number`. I didn't guess it means 10.
- Duplicates are found in ledger order, so "the first" kept row is the earliest one (ties by trade_id). A row is compared only with kept rows, and "within 1 s" includes exactly 1 s. That's why C fills 9 and 10 (12:49:03) are duplicates of fill 6 (12:49:02), while fill 8 (different quantity) stays. `fill_id` is ignored because it's unreliable (C-1003-1 appears four times).
- Duplicates are dropped before FIFO, so they don't touch P&L.
- FX: one range request with base EUR, start date 10 days before the first trade (covers Easter, when the ECB was closed 3-6 April). USD per unit of X is computed as (USD/EUR) / (X/EUR) from the ECB quotes at full precision, instead of using Frankfurter's pre-rounded cross rates. Results can differ from a `base=X&symbols=USD` request in the 5th-6th decimal.
- C fill 34 (2026-05-05T00:40+02:00) is 2026-05-04 in UTC, so it uses the 4 May rate.
- Oversold SELL (TSLA, C fill 13: sells 50 with 30 held): the row stays in the ledger and is logged. The extra 20 are not matched against later buys, so they're simply out of P&L, and open_quantity counts only what's really left from buys.
- Quantities and prices are written without trailing zeros (`84.6`, fee `1`). Rounding is ROUND_HALF_UP and only happens when writing; the math uses Decimal throughout.
- Anomalies are sorted by file, row, reason.

## Tests

Unit tests for parsing, duplicates, FX fallback and FIFO, plus a golden-file test (`tests/test_golden.py`) that runs the CLI on `data/` offline, with a saved FX response, and compares the result with `output/`. After a deliberate output change, rerun the CLI and refresh the fixture (`cp .fx_cache.json tests/fixtures/fx_frankfurter.json`).

## What I'd do next

- Report all problems in a row, not just the first (would need the spec to allow it).
- Retry/backoff on the FX call, and a clear error when a currency is missing on a date.
- Short sells: the spec treats them as errors; a real ledger might need them.
- In a team repo: pre-commit hooks with ruff and pytest. Here CI on every push covers it.
- Per-broker config (column names, formats) instead of three hand-written readers.

## Time spent

About 25 minutes: data downloaded at 14:36, first push at 15:00 (2026-12-18, UTC+5). Built with an AI coding assistant (Claude Code). I checked the edge cases against the raw files, cross-checked the outputs against an independent re-implementation of the spec, and covered the FIFO math in tests. The fixes listed above (comma and NaN handling, broken fills, clean errors) and CI came after that check, in the same session.
