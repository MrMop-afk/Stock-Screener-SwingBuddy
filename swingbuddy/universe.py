"""Gate 0 price and liquidity checks, plus the gate 1 exclusion list."""
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

PASS, FAIL, MISSING = "pass", "fail", "missing"


@dataclass(frozen=True)
class Check:
    name: str
    status: str
    value: float | None = None


def normalise(ticker):
    return ticker.strip().upper().replace(".", "-")  # Yahoo uses BRK-B


def read_tickers(path):
    """Read one ticker per line. '#' starts a comment. Missing file gives []."""
    path = Path(path)
    if not path.exists():
        return []
    tickers = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        ticker = normalise(line.split("#")[0])
        if ticker and ticker not in tickers:
            tickers.append(ticker)
    return tickers


def check_universe(prices, as_of, settings):
    """Run price and dollar volume checks using only bars dated on or before as_of."""
    as_of = pd.Timestamp(as_of)
    history = prices[prices.index <= as_of]
    stale = history.empty or (as_of - history.index[-1]).days > settings["max_stale_days"]
    if stale:
        return [Check("price", MISSING), Check("dollar_volume", MISSING)]

    price = float(history["raw_close"].iloc[-1])
    checks = [Check("price", PASS if price >= settings["min_price"] else FAIL, price)]

    window = settings["dollar_volume_window"]
    recent = history.tail(window)
    if len(recent) < window:
        checks.append(Check("dollar_volume", MISSING))
    else:
        # Split adjusted close x split adjusted volume: the adjustments cancel out.
        average = float((recent["close"] * recent["volume"]).mean())
        status = PASS if average >= settings["min_avg_dollar_volume"] else FAIL
        checks.append(Check("dollar_volume", status, average))
    return checks
