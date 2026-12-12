"""Made-up SEC data in the same shape as the real files. No network needed."""
import json
from pathlib import Path

import pytest

from swingbuddy.sec import (build_report, find_cik, get_json, main, split_factor,
                            total_debt, BALANCE_ITEMS)


def fact(val, end, filed, start=None, form="10-K"):
    value = {"val": val, "end": end, "filed": filed, "form": form}
    if start:
        value["start"] = start
    return value


def unit(name, *values):
    return {"units": {name: list(values)}}


def year(val, y, form="10-K", filed=None):
    return fact(val, f"{y}-12-31", filed or f"{y + 1}-02-01", f"{y}-01-01", form)


def half(val, y):  # six months of year y, reported in a 10-Q
    return fact(val, f"{y}-06-30", f"{y}-08-01", f"{y}-01-01", "10-Q")


FACTS = {"facts": {
    "us-gaap": {
        "Assets": unit("USD", fact(10, "2023-12-31", "2024-02-01"),
                       fact(12, "2024-12-31", "2025-02-01"),
                       fact(13, "2025-06-30", "2025-08-01", form="10-Q")),
        "Revenues": unit("USD", year(100, 2023), year(150, 2024),
                         year(140, 2024, form="10-K/A", filed="2025-06-01"),
                         half(60, 2024), half(90, 2025),
                         fact(50, "2025-06-30", "2025-08-01", "2025-04-01", "10-Q")),  # 3 months
        "OperatingIncomeLoss": unit("USD", year(7, 2023), year(8, 2024)),
        "EarningsPerShareDiluted": unit("USD/shares", year(4.0, 2024), half(2.0, 2024), half(1.5, 2025)),
        "NetCashProvidedByUsedInOperatingActivities": unit("USD", year(30, 2024)),
        "PaymentsToAcquirePropertyPlantAndEquipment": unit("USD", year(10, 2024)),
    },
    "dei": {"EntityCommonStockSharesOutstanding": unit(
        "shares", fact(1000, "2025-01-15", "2025-02-01"))},
}}
SPLIT = [("2025-03-01", 2.0)]  # 2 for 1, after the annual report


def test_only_filings_made_before_the_date_are_used():
    report = build_report(FACTS, "2025-02-01", [])  # same day as filing: not usable yet
    assert report["fiscal_end"] == "2023-12-31"
    assert report["flows"]["Revenue"] == (100, 100)


def test_ttm_adds_this_year_and_removes_last_years_same_months():
    report = build_report(FACTS, "2025-09-01", [])
    assert report["flows"]["Revenue"] == (140, 140 + 90 - 60)  # corrected year
    assert report["flows"]["Free cash flow"] == (20, None)  # no quarterly cash flow


def test_missing_quarter_means_missing_ttm_not_last_years_number():
    report = build_report(FACTS, "2025-09-01", [])
    assert report["flows"]["Operating income"] == (8, None)


def test_before_the_10q_ttm_equals_the_year():
    assert build_report(FACTS, "2025-03-01", [])["flows"]["Revenue"] == (150, 150)


def test_split_adjusts_old_filings_only():
    report = build_report(FACTS, "2025-09-01", SPLIT)
    # Year and last year's half were filed before the split, so they are halved.
    # This year's half was filed after it, so it already reflects the split.
    assert report["flows"]["Diluted EPS"] == (2.0, 2.0 + 1.5 - 1.0)
    assert report["shares"]["val"] == 2000
    assert report["shares"]["stale"]


def test_future_split_is_ignored():
    report = build_report(FACTS, "2025-02-15", SPLIT)
    assert report["flows"]["Diluted EPS"][0] == 4.0
    assert report["shares"]["val"] == 1000
    assert split_factor(SPLIT, "2025-01-01", "2025-03-01") == 2.0  # split day counts


def test_without_split_history_per_share_values_are_missing():
    report = build_report(FACTS, "2025-09-01", None)
    assert report["flows"]["Diluted EPS"] == (None, None)
    assert report["shares"] is None
    assert report["flows"]["Revenue"][0] == 140


def balance(**values):
    names = {"noncurrent": "Long-term debt, noncurrent", "all_current": "Debt due within a year (all)",
             "current_part": "Long-term debt, current part", "short": "Short-term borrowings",
             "paper": "Commercial paper"}
    result = dict.fromkeys(BALANCE_ITEMS)
    result.update({names[key]: value for key, value in values.items()})
    return result


def test_total_debt_does_not_double_count_or_invent_zero():
    assert total_debt(balance(noncurrent=100, all_current=30, current_part=20, paper=10))[0] == 130
    assert total_debt(balance(noncurrent=100, current_part=20, short=10, paper=10))[0] == 130
    assert total_debt(balance(noncurrent=100, paper=10))[0] == 110
    assert total_debt(balance(noncurrent=100))[0] is None
    assert total_debt(balance(current_part=20))[0] is None


def test_find_cik():
    ticker_list = {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}
    assert find_cik("AAPL", ticker_list) == 320193
    assert find_cik("NOPE", ticker_list) is None


def test_saved_copy_is_reused_and_bad_replies_are_not_saved(tmp_path):
    calls = []

    def fake(url, user_agent):
        calls.append(url)
        return json.dumps({"ok": 1})

    path = tmp_path / "a.json"
    get_json("url", path, 12, "me", downloader=fake)
    assert get_json("url", path, 12, "me", downloader=fake) == {"ok": 1}
    assert len(calls) == 1
    with pytest.raises(json.JSONDecodeError):
        get_json("url", tmp_path / "b.json", 12, "me", downloader=lambda u, a: "<html>no</html>")
    assert not (tmp_path / "b.json").exists()


def test_main_stops_without_contact_details(tmp_path, monkeypatch):
    config = Path(__file__).resolve().parents[1] / "config.yaml"
    monkeypatch.chdir(tmp_path)  # an empty folder, so no .env
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(SystemExit, match="env.example"):
        main(["AAPL", "--config", str(config)])
