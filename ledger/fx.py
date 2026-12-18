"""ECB rates from Frankfurter. One range request per run, cached on disk."""

from __future__ import annotations

import bisect
import json
import urllib.request
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

API = "https://api.frankfurter.dev/v1"
FOREIGN = ("CHF", "GBP", "PLN")  # EUR is the base; USD/EUR comes with it
# ECB doesn't publish on weekends and TARGET holidays (Easter can close it for 4 days).
LOOKBACK_DAYS = 10


class FxRates:
    """USD per 1 unit of a currency, by ECB publication date."""

    def __init__(self, eur_rates: dict[str, dict[str, float | str]]) -> None:
        # eur_rates: {"2026-04-01": {"USD": 1.1605, "PLN": 4.2793, ...}} as the API returns with base=EUR
        self._days = sorted(eur_rates)
        self._eur = {
            day: {cur: Decimal(str(v)) for cur, v in rates.items()} for day, rates in eur_rates.items()
        }

    def rate_for(self, currency: str, on: date) -> tuple[Decimal, str]:
        """Return (USD per 1 unit, fx_date). Falls back to the latest earlier publication date."""
        if currency == "USD":
            return Decimal(1), on.isoformat()
        index = bisect.bisect_right(self._days, on.isoformat()) - 1
        if index < 0:
            raise LookupError(f"no ECB rate on or before {on}")
        day = self._days[index]
        rates = self._eur[day]
        usd_per_eur = rates["USD"]
        if currency == "EUR":
            return usd_per_eur, day
        # Cross rate from the ECB's EUR quotes, kept at full precision: USD/X = (USD/EUR) / (X/EUR)
        return usd_per_eur / rates[currency], day


def fetch_eur_rates(start: date, end: date, cache: Path | None = None) -> dict:
    """One range request: base EUR, symbols USD + every foreign currency we know."""
    url = f"{API}/{start.isoformat()}..{end.isoformat()}?base=EUR&symbols=USD,{','.join(FOREIGN)}"
    if cache and cache.exists():
        stored = json.loads(cache.read_text())
        if stored.get("url") == url:
            return stored["rates"]
    request = urllib.request.Request(url, headers={"User-Agent": "trade-ledger/0.1", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    rates = body["rates"]
    if cache:
        cache.write_text(json.dumps({"url": url, "rates": rates}, indent=1, sort_keys=True))
    return rates


def load_rates(days: list[date], cache: Path | None = None) -> FxRates:
    start = min(days) - timedelta(days=LOOKBACK_DAYS)
    end = max(days)
    return FxRates(fetch_eur_rates(start, end, cache))
