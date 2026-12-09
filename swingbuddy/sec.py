"""Print annual figures from SEC EDGAR: python -m swingbuddy.sec AAPL

Read it in this order:
  1. main()          the starting point
  2. get_json()      downloads a file, or reuses the saved copy
  3. find_cik()      turns a ticker into the SEC's company number (CIK)
  4. annual_report() picks the values that were public on a given date
"""
import argparse
import json
import os
import time
import urllib.request
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

from .config import load_config
from .universe import normalise

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"  # 10 digits

# What we want -> (unit, names companies use for it, preferred name first)
ITEMS = {
    "Revenue": ("USD", ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                        "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"]),
    "Operating income": ("USD", ["OperatingIncomeLoss"]),
    "Diluted EPS": ("USD/shares", ["EarningsPerShareDiluted"]),
    "Interest expense": ("USD", ["InterestExpense", "InterestExpenseNonoperating"]),
    "Current assets": ("USD", ["AssetsCurrent"]),
    "Current liabilities": ("USD", ["LiabilitiesCurrent"]),
    "Cash and equivalents": ("USD", ["CashAndCashEquivalentsAtCarryingValue"]),
    "Long-term debt (noncurrent only)": ("USD", ["LongTermDebtNoncurrent"]),
    "Operating cash flow": ("USD", ["NetCashProvidedByUsedInOperatingActivities"]),
    "Capital expenditure": ("USD", ["PaymentsToAcquirePropertyPlantAndEquipment",
                                    "PaymentsToAcquireProductiveAssets"]),
}


def download(url, user_agent):
    time.sleep(0.2)  # stay well under the SEC limit of 10 requests per second
    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def get_json(url, path, max_age_hours, user_agent, downloader=download):
    """Return the saved copy if it is fresh enough, otherwise download it."""
    path = Path(path)
    if path.exists() and (time.time() - path.stat().st_mtime) / 3600 <= max_age_hours:
        return json.loads(path.read_text(encoding="utf-8"))
    text = downloader(url, user_agent)
    data = json.loads(text)  # fails here, before saving, if the reply is not JSON
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return data


def find_cik(ticker, ticker_list):
    for company in ticker_list.values():
        if company["ticker"] == ticker:
            return company["cik_str"]
    return None


def facts_before(facts, section, name, unit, as_of):
    """All values of one item that were filed BEFORE as_of (no peeking ahead)."""
    values = facts.get("facts", {}).get(section, {}).get(name, {}).get("units", {}).get(unit, [])
    return [v for v in values if v["filed"] < str(as_of)]


def is_annual(value):
    """True for a value from a 10-K covering a full year, or a year-end balance."""
    if value["form"] not in ("10-K", "10-K/A"):
        return False
    if "start" not in value:  # balance sheet values are for one day
        return True
    days = (date.fromisoformat(value["end"]) - date.fromisoformat(value["start"])).days
    return 350 <= days <= 380


def annual_report(facts, as_of):
    """Latest fiscal year known on as_of: its end date and each item (or None)."""
    # Total assets is on every balance sheet, so use it to find the latest year end.
    assets = [v for v in facts_before(facts, "us-gaap", "Assets", "USD", as_of) if is_annual(v)]
    period_end = max((v["end"] for v in assets), default=None)

    items = {}
    for label, (unit, names) in ITEMS.items():
        items[label] = None  # stays None (missing) unless we find it. Never 0.
        for name in names:
            matches = [v for v in facts_before(facts, "us-gaap", name, unit, as_of)
                       if is_annual(v) and v["end"] == period_end]
            if matches:
                items[label] = max(matches, key=lambda v: v["filed"])  # newest correction
                break

    shares = facts_before(facts, "dei", "EntityCommonStockSharesOutstanding", "shares", as_of)
    latest_shares = max(shares, key=lambda v: (v["end"], v["filed"]), default=None)
    return {"period_end": period_end, "items": items, "shares": latest_shares}


def print_report(ticker, report, as_of):
    print(f"\n===== {ticker}: SEC filings made before {as_of} =====")
    print(f"Latest fiscal year end: {report['period_end'] or 'missing'}")
    rows = dict(report["items"])
    rows["Shares outstanding"] = report["shares"]
    for label, value in rows.items():
        if value is None:
            print(f"  {label:<36}missing")
        else:
            print(f"  {label:<36}{value['val']:>20,}   as of {value['end']}, filed {value['filed']}")


def main(argv=None):
    # 1. Read what was typed after "python -m swingbuddy.sec"
    parser = argparse.ArgumentParser(prog="swingbuddy.sec")
    parser.add_argument("tickers", nargs="+")  # one or more words
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args(argv)

    # 2. Load settings, and the contact details from .env
    settings = load_config(args.config)["data"]
    load_dotenv(".env")
    user_agent = os.getenv("SEC_USER_AGENT", "")
    if "@" not in user_agent or "example.com" in user_agent:
        raise SystemExit("Copy .env.example to .env and put your name and email in it.")

    folder = Path(settings["sec_cache_dir"])
    max_age = settings["cache_max_age_hours"]
    try:
        ticker_list = get_json(TICKERS_URL, folder / "tickers.json", max_age, user_agent)
    except Exception as error:
        raise SystemExit(f"FAILED: could not get the SEC ticker list: {error}")

    # 3. Do the same steps for each ticker
    failed = 0
    for word in args.tickers:
        ticker = normalise(word)
        cik = find_cik(ticker, ticker_list)
        if cik is None:
            print(f"\n{ticker}: not found in the SEC ticker list")
            failed += 1
            continue
        try:
            facts = get_json(FACTS_URL.format(cik=cik), folder / f"{cik}.json", max_age, user_agent)
            print_report(ticker, annual_report(facts, args.as_of), args.as_of)
        except Exception as error:  # carry on with the other tickers
            print(f"\n{ticker}: error: {error}")
            failed += 1

    if failed == len(args.tickers):
        raise SystemExit("FAILED: no SEC data was loaded.")


if __name__ == "__main__":  # true only when run directly, not when imported
    main()
