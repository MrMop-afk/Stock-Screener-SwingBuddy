"""All prices here are made up. No network access is needed."""
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
import yaml

from swingbuddy.__main__ import nothing_loaded, screen
from swingbuddy.config import ConfigError, load_config
from swingbuddy.data import NEW_YORK, clean, load_prices
from swingbuddy.universe import check_universe, read_tickers

ROOT = Path(__file__).resolve().parents[1]
CONFIG = load_config(ROOT / "config.yaml")
UNIVERSE = CONFIG["universe"]
LATER = datetime(2030, 1, 1, 20, tzinfo=NEW_YORK)


def yahoo_frame(closes, volume=1_000_000, splits=None, start="2024-01-02"):
    index = pd.bdate_range(start, periods=len(closes), tz="America/New_York")
    return pd.DataFrame(
        {"Open": closes, "High": closes, "Low": closes, "Close": closes,
         "Volume": [volume] * len(closes), "Stock Splits": splits or [0.0] * len(closes)},
        index=index,
    )


def statuses(prices, as_of=None):
    as_of = as_of or prices.index[-1]
    return {c.name: c.status for c in check_universe(prices, as_of, UNIVERSE)}


def test_exact_thresholds_pass():
    prices = clean(yahoo_frame([5.0] * 20, volume=2_000_000), now=LATER)
    assert statuses(prices) == {"price": "pass", "dollar_volume": "pass"}


def test_below_thresholds_fail():
    prices = clean(yahoo_frame([4.99] * 20, volume=2_000_000), now=LATER)
    assert statuses(prices) == {"price": "fail", "dollar_volume": "fail"}


def test_short_history_is_missing_not_failed():
    prices = clean(yahoo_frame([50.0] * 19), now=LATER)
    assert statuses(prices)["dollar_volume"] == "missing"


def test_stale_data_is_missing():
    prices = clean(yahoo_frame([50.0] * 20), now=LATER)
    as_of = prices.index[-1] + pd.Timedelta(days=30)
    assert set(statuses(prices, as_of).values()) == {"missing"}


def test_future_bars_do_not_change_the_result():
    prices = clean(yahoo_frame([4.0] * 20 + [100.0] * 20), now=LATER)
    as_of = prices.index[19]
    assert check_universe(prices, as_of, UNIVERSE) == check_universe(prices.iloc[:20], as_of, UNIVERSE)


def test_raw_close_undoes_later_splits():
    # $20 stock, 10 for 1 split on day 3. Yahoo shows earlier days as $2.
    prices = clean(yahoo_frame([2.0, 2.0, 2.0, 2.0], splits=[0, 0, 10.0, 0]), now=LATER)
    assert prices["raw_close"].tolist() == [20.0, 20.0, 2.0, 2.0]


def test_unfinished_bar_is_dropped():
    frame = yahoo_frame([10.0] * 3)  # 2, 3 and 4 January 2024
    midday = datetime(2024, 1, 4, 12, tzinfo=NEW_YORK)
    evening = datetime(2024, 1, 4, 19, tzinfo=NEW_YORK)
    assert len(clean(frame, now=midday)) == 2
    assert len(clean(frame, now=evening)) == 3


def make_config(tmp_path):
    return {**CONFIG, "data": {**CONFIG["data"], "cache_dir": str(tmp_path)}}


def test_cache_is_reused_and_refresh_downloads_again(tmp_path):
    calls = []

    def fake(ticker, start):
        calls.append(ticker)
        return yahoo_frame([10.0] * 25)

    config = make_config(tmp_path)
    first = load_prices("TEST", config, downloader=fake)
    second = load_prices("TEST", config, downloader=fake)
    assert len(calls) == 1
    pd.testing.assert_frame_equal(first, second, check_dtype=False, check_freq=False, check_index_type=False)
    load_prices("TEST", config, refresh=True, downloader=fake)
    assert len(calls) == 2


def test_failed_download_is_not_cached(tmp_path):
    result = load_prices("NONE", make_config(tmp_path), downloader=lambda t, s: pd.DataFrame())
    assert result.empty
    assert not list(tmp_path.iterdir())
    assert set(statuses(result, "2024-01-05").values()) == {"missing"}


def test_exclusions_and_errors_do_not_stop_the_run():
    def loader(ticker, config, refresh=False):
        if ticker == "BAD":
            raise RuntimeError("download failed")
        return clean(yahoo_frame([50.0] * 20), now=LATER)

    results = screen(["BAD", "SKIP", "GOOD"], {"SKIP"}, "2024-01-29", CONFIG, loader=loader)
    assert results["result"].tolist() == ["error", "fail", "pass"]


def test_read_tickers(tmp_path):
    path = tmp_path / "list.txt"
    path.write_text("# comment\n aapl \nBRK.B # class B\nAAPL\n\n")
    assert read_tickers(path) == ["AAPL", "BRK-B"]
    assert read_tickers(tmp_path / "nope.txt") == []


@pytest.mark.parametrize("change", [
    lambda c: c["universe"].pop("min_price"),
    lambda c: c["universe"].update(min_prise=5),
    lambda c: c["universe"].update(min_price="5"),
    lambda c: c["shariah"].update(enabled=True),
])
def test_bad_config_is_rejected(tmp_path, change):
    config = yaml.safe_load((ROOT / "config.yaml").read_text())
    change(config)
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(config))
    with pytest.raises(ConfigError):
        load_config(path)


def test_bar_date_shows_which_day_was_used():
    def loader(ticker, config, refresh=False):
        return clean(yahoo_frame([50.0] * 20), now=LATER)

    results = screen(["GOOD"], set(), "2024-01-31", CONFIG, loader=loader)
    assert results["bar_date"].tolist() == ["2024-01-29"]


def test_run_with_no_data_at_all_is_a_failure():
    def loader(ticker, config, refresh=False):
        return clean(pd.DataFrame())

    results = screen(["A", "SKIP"], {"SKIP"}, "2024-01-29", CONFIG, loader=loader)
    assert nothing_loaded(results, {"SKIP"})
    assert not nothing_loaded(results[results["ticker"] == "SKIP"], {"SKIP"})
