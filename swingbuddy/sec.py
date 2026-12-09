"""Print figures from SEC EDGAR: python -m swingbuddy.sec AAPL

Read it in this order:
  1. main()          the starting point
  2. get_json()      downloads a file, or reuses the saved copy
  3. find_cik()      turns a ticker into the SEC's company number (CIK)
  4. build_report()  picks the values that were public on a given date
  5. print_report()  shows them

TTM (trailing twelve months) = last full year
                               + this year so far
                               - the same stretch of last year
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
from .data import load_prices
from .universe import normalise

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"  # 10 digits

ANNUAL_FORMS = ("10-K", "10-K/A")
ALL_FORMS = ("10-K", "10-K/A", "10-Q", "10-Q/A")
STALE_SHARES_DAYS = 200

# Items that build up over a period (income and cash flow).
# label -> (unit, names companies use for it, preferred name first)
FLOW_ITEMS = {
    "Revenue": ("USD", ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                        "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"]),
    "Operating income": ("USD", ["OperatingIncomeLoss"]),
    "Net income": ("USD", ["NetIncomeLoss"]),
    "Diluted EPS": ("USD/shares", ["EarningsPerShareDiluted"]),
    "Interest expense": ("USD", ["InterestExpense", "InterestExpenseNonoperating",
                                 "InterestExpenseDebt"]),
    "Operating cash flow": ("USD", ["NetCashProvidedByUsedInOperatingActivities",
                                    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]),
    "Capital expenditure": ("USD", ["PaymentsToAcquirePropertyPlantAndEquipment",
                                    "PaymentsToAcquireProductiveAssets"]),
}

# Items measured on one day (balance sheet). All are in US dollars.
BALANCE_ITEMS = {
    "Current assets": "AssetsCurrent",
    "Current liabilities": "LiabilitiesCurrent",
    "Cash and equivalents": "CashAndCashEquivalentsAtCarryingValue",
    "Long-term debt, noncurrent": "LongTermDebtNoncurrent",
    "Debt due within a year (all)": "DebtCurrent",
    "Long-term debt, current part": "LongTermDebtCurrent",
    "Short-term borrowings": "ShortTermBorrowings",
    "Commercial paper": "CommercialPaper",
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


def days_between(first, second):
    return (date.fromisoformat(second) - date.fromisoformat(first)).days


def newest_filed(values):
    """If a number was filed more than once, use the latest correction."""
    return max(values, key=lambda v: v["filed"], default=None)


def split_factor(splits, after, up_to):
    """Combined ratio of splits dated later than `after`, up to and including `up_to`.

    splits is a list of (date text, ratio), for example [("2020-08-31", 4.0)].
    """
    factor = 1.0
    for day, ratio in splits:
        if str(after) < day <= str(up_to):
            factor *= ratio
    return factor


def period_ends(facts, as_of):
    """(latest fiscal year end, latest balance sheet date) known on as_of."""
    # Total assets is on every balance sheet, so use it to find the dates.
    assets = facts_before(facts, "us-gaap", "Assets", "USD", as_of)
    fiscal_end = max((v["end"] for v in assets if v["form"] in ANNUAL_FORMS), default=None)
    latest_end = max((v["end"] for v in assets if v["form"] in ALL_FORMS), default=None)
    return fiscal_end, latest_end


def year_and_ttm(values, fiscal_end, latest_end):
    """Return (full year, TTM) as numbers. None means missing. Never guess."""
    values = [v for v in values if v["form"] in ALL_FORMS and "start" in v]

    year = newest_filed([v for v in values
                         if v["form"] in ANNUAL_FORMS and v["end"] == fiscal_end
                         and 350 <= days_between(v["start"], v["end"]) <= 380])
    if year is None:
        return None, None
    if latest_end == fiscal_end:  # no quarter filed since the annual report
        return year["val"], year["val"]

    # This year so far: starts right after the fiscal year, ends at the latest quarter
    current = newest_filed([v for v in values
                            if v["end"] == latest_end
                            and 0 <= days_between(fiscal_end, v["start"]) <= 7])
    if current is None:
        return year["val"], None

    # The same stretch one year earlier: same length, ending about a year before
    length = days_between(current["start"], current["end"])
    earlier = newest_filed([v for v in values
                            if 350 <= days_between(v["end"], latest_end) <= 380
                            and abs(days_between(v["start"], v["end"]) - length) <= 10])
    if earlier is None:
        return year["val"], None
    return year["val"], year["val"] + current["val"] - earlier["val"]


def flow_item(facts, unit, names, ends, splits, as_of):
    """Try each name in turn. Prefer one that gives both the year and TTM."""
    best = (None, None)
    for name in names:
        values = facts_before(facts, "us-gaap", name, unit, as_of)
        if unit == "USD/shares":
            if splits is None:  # cannot adjust safely, so report missing
                return None, None
            # Restate every value for splits that happened after it was filed
            values = [{**v, "val": v["val"] / split_factor(splits, v["filed"], as_of)}
                      for v in values]
        year, ttm = year_and_ttm(values, *ends)
        if ttm is not None:
            return year, ttm
        if year is not None and best[0] is None:
            best = (year, None)
    return best


def total_debt(balance):
    """Return (total, names of the parts added). Leases are not included."""
    long_term = "Long-term debt, noncurrent"
    if balance[long_term] is None:
        return None, []
    if balance["Debt due within a year (all)"] is not None:
        parts = [long_term, "Debt due within a year (all)"]  # already includes the rest
    else:
        # Short-term borrowings usually includes commercial paper, so never add both
        short = ("Short-term borrowings" if balance["Short-term borrowings"] is not None
                 else "Commercial paper")
        current = [n for n in ("Long-term debt, current part", short) if balance[n] is not None]
        if not current:  # unknown is not the same as zero
            return None, []
        parts = [long_term] + current
    return sum(balance[name] for name in parts), parts


def subtract(first, second):
    return None if first is None or second is None else first - second


def share_count(facts, splits, as_of):
    values = facts_before(facts, "dei", "EntityCommonStockSharesOutstanding", "shares", as_of)
    latest = max(values, key=lambda v: (v["end"], v["filed"]), default=None)
    if latest is None or splits is None:
        return None
    return {
        "val": latest["val"] * split_factor(splits, latest["end"], as_of),
        "end": latest["end"],
        "stale": days_between(latest["end"], str(as_of)) > STALE_SHARES_DAYS,
    }


def build_report(facts, as_of, splits):
    """splits=None means the split history could not be loaded."""
    ends = period_ends(facts, as_of)
    fiscal_end, latest_end = ends

    flows = {label: flow_item(facts, unit, names, ends, splits, as_of)
             for label, (unit, names) in FLOW_ITEMS.items()}
    cash_flow = flows["Operating cash flow"]
    capex = flows["Capital expenditure"]  # a positive number in SEC data
    flows["Free cash flow"] = (subtract(cash_flow[0], capex[0]), subtract(cash_flow[1], capex[1]))

    balance = {}
    for label, name in BALANCE_ITEMS.items():
        found = newest_filed([v for v in facts_before(facts, "us-gaap", name, "USD", as_of)
                              if v["form"] in ALL_FORMS and v["end"] == latest_end])
        balance[label] = None if found is None else found["val"]

    debt, debt_parts = total_debt(balance)
    return {"fiscal_end": fiscal_end, "latest_end": latest_end, "flows": flows,
            "balance": balance, "debt": debt, "debt_parts": debt_parts,
            "shares": share_count(facts, splits, as_of)}


def number(value):
    if value is None:
        return "missing"
    return f"{value:,.2f}" if abs(value) < 1000 else f"{value:,.0f}"


def print_report(ticker, report, as_of):
    print(f"\n===== {ticker}: SEC filings made before {as_of} =====")
    print(f"Fiscal year end: {report['fiscal_end'] or 'missing'}   "
          f"TTM and balance sheet date: {report['latest_end'] or 'missing'}")

    print(f"\n  {'':<34}{'Fiscal year':>20}{'TTM':>20}")
    for label, (year, ttm) in report["flows"].items():
        print(f"  {label:<34}{number(year):>20}{number(ttm):>20}")

    print("\n  Balance sheet")
    for label, value in report["balance"].items():
        print(f"  {label:<34}{number(value):>20}")
    print(f"  {'Total debt (no leases)':<34}{number(report['debt']):>20}")
    if report["debt_parts"]:
        print(f"    added up from: {'; '.join(report['debt_parts'])}")

    shares = report["shares"]
    if shares is None:
        print(f"\n  {'Shares outstanding':<34}{'missing':>20}")
    else:
        warning = "  WARNING: old figure, do not rely on it" if shares["stale"] else ""
        print(f"\n  {'Shares outstanding':<34}{number(shares['val']):>20}   as of {shares['end']}{warning}")


def print_names(facts, word):
    """Help for 'missing' values: list the names this company uses that contain word."""
    for name, details in sorted(facts.get("facts", {}).get("us-gaap", {}).items()):
        if word.lower() in name.lower():
            last = max(v["end"] for values in details["units"].values() for v in values)
            print(f"  {name}   (last used for {last})")


def load_splits(ticker, config):
    """Split history from Yahoo, or None if it could not be loaded."""
    try:
        prices = load_prices(ticker, config)
    except Exception as error:
        print(f"\n{ticker}: no split history ({error}). Per-share values will show missing.")
        return None
    if prices.empty:
        print(f"\n{ticker}: no split history. Per-share values will show missing.")
        return None
    splits = prices.loc[prices["split"] > 0, "split"]
    return [(str(day.date()), float(ratio)) for day, ratio in splits.items()]


def main(argv=None):
    # 1. Read what was typed after "python -m swingbuddy.sec"
    parser = argparse.ArgumentParser(prog="swingbuddy.sec")
    parser.add_argument("tickers", nargs="+")  # one or more words
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--find", help="list SEC item names containing this word")
    args = parser.parse_args(argv)

    # 2. Load settings, and the contact details from .env
    config = load_config(args.config)
    settings = config["data"]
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
            if args.find:
                print(f"\n{ticker}:")
                print_names(facts, args.find)
            else:
                splits = load_splits(ticker, config)
                print_report(ticker, build_report(facts, args.as_of, splits), args.as_of)
        except Exception as error:  # carry on with the other tickers
            print(f"\n{ticker}: error: {error}")
            failed += 1

    if failed == len(args.tickers):
        raise SystemExit("FAILED: no SEC data was loaded.")


if __name__ == "__main__":  # true only when run directly, not when imported
    main()
