"""Daily price loading with a CSV cache. Replace this file to change data source.

Yahoo adjusts old prices and volume for later splits. We add `raw_close`, the
price actually quoted on that day, so a $5 minimum is not judged on a price
that only exists because of a future split.
"""
import json
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

NEW_YORK = ZoneInfo("America/New_York")
COLUMNS = ["open", "high", "low", "close", "volume", "split", "raw_close"]


def download_yahoo(ticker, start):
    import yfinance as yf  # imported here so tests run without network access
    from yfinance.exceptions import YFPricesMissingError

    # By default yfinance hides failures and returns an empty table.
    # Turn that off so a broken download is not mistaken for missing data.
    yf.config.debug.hide_exceptions = False
    try:
        # No end date: every split up to today is needed to rebuild raw prices.
        return yf.Ticker(ticker).history(start=start, auto_adjust=False, actions=True)
    except YFPricesMissingError:  # Yahoo has no prices for this ticker
        return None


def clean(frame, now=None):
    """Normalise a Yahoo style frame, drop unfinished bars and add raw_close."""
    if frame is None or frame.empty:
        return pd.DataFrame(columns=COLUMNS, index=pd.DatetimeIndex([], name="date"))
    out = frame.rename(columns=lambda name: str(name).lower().replace("stock splits", "split"))
    if "split" not in out:
        raise ValueError("price data has no split column")
    out = out[["open", "high", "low", "close", "volume", "split"]].copy()
    index = pd.DatetimeIndex(out.index)
    if index.tz is not None:
        index = index.tz_localize(None)
    out.index = index.normalize()
    out.index.name = "date"
    out = out[~out.index.duplicated(keep="last")].sort_index()

    # Today's bar is incomplete until after the close (18:00 leaves a margin).
    now = now or datetime.now(NEW_YORK)
    today = pd.Timestamp(now.date())
    out = out[out.index <= today] if now.hour >= 18 else out[out.index < today]

    # A split on day D changes prices before D, not on D itself.
    ratios = out["split"].fillna(0).replace(0, 1.0)
    later_splits = ratios[::-1].cumprod()[::-1] / ratios
    # Computed before dropping bad rows so a split on such a row is not lost.
    out["raw_close"] = out["close"] * later_splits
    return out.dropna(subset=["close", "volume"])[COLUMNS]


def load_prices(ticker, config, refresh=False, downloader=download_yahoo):
    """Return cleaned daily bars. Empty frame means no data was available."""
    settings = config["data"]
    cache_dir = Path(settings["cache_dir"])
    path = cache_dir / f"{ticker}.csv"
    meta_path = cache_dir / f"{ticker}.json"

    if not refresh and path.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text())
        age_hours = (time.time() - meta["fetched_at"]) / 3600
        if meta["start"] == settings["start"] and age_hours <= settings["cache_max_age_hours"]:
            return pd.read_csv(path, index_col="date", parse_dates=["date"])

    prices = clean(downloader(ticker, settings["start"]))
    if not prices.empty:  # never cache a failed download
        cache_dir.mkdir(parents=True, exist_ok=True)
        prices.to_csv(path, index_label="date")
        meta_path.write_text(json.dumps({"fetched_at": time.time(), "start": settings["start"]}))
    return prices
