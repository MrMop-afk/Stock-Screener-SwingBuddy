"""Fake company data. No network access is needed."""
import pandas as pd

from swingbuddy.fundamentals import fetch_snapshot
from swingbuddy.show import pretty, show


class FakeTicker:
    info = {"longName": "Fake Co", "marketCap": 5_000_000_000}
    # oldest column first on purpose
    income_stmt = pd.DataFrame(
        {pd.Timestamp("2024-12-31"): [100.0, 1.0], pd.Timestamp("2025-12-31"): [200.0, float("nan")]},
        index=["Total Revenue", "Diluted EPS"],
    )
    balance_sheet = pd.DataFrame()

    @property
    def cashflow(self):
        raise RuntimeError("blocked")


def test_snapshot_uses_newest_period_and_keeps_missing_as_none():
    data = fetch_snapshot("FAKE", ticker_factory=lambda s: FakeTicker())
    income = data["statements"]["income_stmt"]
    assert income["period_end"] == "2025-12-31"
    assert income["values"]["Total Revenue"] == 200.0
    assert income["values"]["Diluted EPS"] is None  # NaN, not 0
    assert data["statements"]["balance_sheet"]["period_end"] is None
    assert data["profile"]["Sector"] is None
    assert data["errors"] == ["cashflow: blocked"]


def test_pretty():
    assert pretty(None) == "missing"
    assert pretty(0.0) == "0.00"
    assert pretty(-2_500_000) == "-2.50M"
    assert pretty(5_000_000_000) == "5.00B"


def test_price_failure_still_prints_company_data(capsys):
    def broken(symbol, config, refresh=False):
        raise RuntimeError("no network")

    show("FAKE", {}, price_loader=broken,
         snapshot=lambda s: fetch_snapshot(s, ticker_factory=lambda x: FakeTicker()))
    output = capsys.readouterr().out
    assert "no network" in output
    assert "Fake Co" in output
