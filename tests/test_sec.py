"""Made-up SEC data in the same shape as the real files. No network needed."""
import json

import pytest

from swingbuddy.sec import annual_report, find_cik, get_json, main


def fact(val, end, filed, start=None, form="10-K"):
    value = {"val": val, "end": end, "filed": filed, "form": form}
    if start:
        value["start"] = start
    return value


def usd(*values):
    return {"units": {"USD": list(values)}}


FACTS = {"facts": {"us-gaap": {
    "Assets": usd(fact(10, "2023-12-31", "2024-02-01"), fact(12, "2024-12-31", "2025-02-01")),
    "Revenues": usd(
        fact(100, "2023-12-31", "2024-02-01", start="2023-01-01"),
        fact(150, "2024-12-31", "2025-02-01", start="2024-01-01"),
        fact(140, "2024-12-31", "2025-06-01", start="2024-01-01", form="10-K/A"),  # correction
        fact(40, "2024-12-31", "2025-02-01", start="2024-10-01"),  # one quarter only
    ),
    "OperatingIncomeLoss": usd(fact(7, "2023-12-31", "2024-02-01", start="2023-01-01")),
}}}


def test_only_filings_made_before_the_date_are_used():
    report = annual_report(FACTS, "2025-02-01")  # same day as filing: not yet usable
    assert report["period_end"] == "2023-12-31"
    assert report["items"]["Revenue"]["val"] == 100


def test_later_correction_applies_only_after_it_is_filed():
    assert annual_report(FACTS, "2025-03-01")["items"]["Revenue"]["val"] == 150
    assert annual_report(FACTS, "2025-07-01")["items"]["Revenue"]["val"] == 140


def test_old_values_are_not_passed_off_as_current():
    report = annual_report(FACTS, "2025-03-01")
    assert report["items"]["Operating income"] is None
    assert report["shares"] is None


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
        get_json("url", tmp_path / "b.json", 12, "me", downloader=lambda u, a: "<html>blocked</html>")
    assert not (tmp_path / "b.json").exists()


def test_main_stops_without_contact_details(tmp_path, monkeypatch):
    from pathlib import Path

    config = Path(__file__).resolve().parents[1] / "config.yaml"
    monkeypatch.chdir(tmp_path)  # an empty folder, so no .env
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(SystemExit, match="env.example"):
        main(["AAPL", "--config", str(config)])
