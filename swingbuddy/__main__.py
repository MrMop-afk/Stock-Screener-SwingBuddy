"""Run the checks built so far: python -m swingbuddy"""
import argparse
import json
import subprocess
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from .config import load_config
from .data import NEW_YORK, load_prices
from .universe import FAIL, MISSING, PASS, check_universe, normalise, read_tickers

ERROR = "error"  # something broke, which is different from data not existing

WARNING = (
    "PARTIAL SCREEN: not Shariah screened; market cap, listing type, financials "
    "and technical setup are not checked yet."
)


def screen(tickers, excluded, as_of, config, loader=load_prices, refresh=False):
    rows = []
    for ticker in tickers:
        row = {"ticker": ticker, "result": FAIL, "note": "", "bar_date": None}
        if ticker in excluded:
            row["note"] = "on exclusion list"
        else:
            try:
                prices = loader(ticker, config, refresh=refresh)
                checks = check_universe(prices, as_of, config["universe"])
                history = prices[prices.index <= pd.Timestamp(as_of)]
            except Exception as error:  # one bad ticker must not stop the run
                row.update(result=ERROR, note=str(error))
            else:
                if not history.empty:
                    row["bar_date"] = str(history.index[-1].date())  # day whose price was used
                for check in checks:
                    row[check.name] = check.status
                    row[f"{check.name}_value"] = check.value
                statuses = {check.status for check in checks}
                row["result"] = FAIL if FAIL in statuses else MISSING if MISSING in statuses else PASS
        rows.append(row)
    return pd.DataFrame(rows)


def code_version():
    """Short Git commit id, with '-dirty' if there are uncommitted changes."""
    try:
        folder = Path(__file__).resolve().parent
        command = ["git", "describe", "--always", "--dirty"]
        return subprocess.check_output(command, cwd=folder, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def nothing_loaded(results, excluded):
    """True if we tried to load stocks and not one of them returned price data."""
    tried = results[~results["ticker"].isin(excluded)]
    return not tried.empty and tried["bar_date"].isna().all()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="swingbuddy")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--tickers-file", default="tickers.txt")
    parser.add_argument("--tickers", nargs="+", help="override the tickers file")
    parser.add_argument("--exclusions", default="exclusions.txt")
    parser.add_argument("--as-of", type=date.fromisoformat, default=datetime.now(NEW_YORK).date())
    parser.add_argument("--refresh", action="store_true", help="ignore cached prices")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    tickers = [normalise(t) for t in args.tickers] if args.tickers else read_tickers(args.tickers_file)
    if not tickers:
        parser.error("no tickers to screen")
    excluded = set(read_tickers(args.exclusions))

    results = screen(tickers, excluded, args.as_of, config, refresh=args.refresh)

    print(WARNING)
    if not excluded:
        print("Exclusion list is empty: nothing was excluded.")
    print(f"As of {args.as_of}\n")
    print(results.to_string(index=False))
    print("\nCounts:", results["result"].value_counts().to_dict())

    out_dir = Path("data/results")
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / f"{args.as_of}_{datetime.now():%Y%m%d%H%M%S}"
    results.to_csv(f"{stem}.csv", index=False)
    record = {"warning": WARNING, "as_of": str(args.as_of), "config": config,
              "excluded": sorted(excluded), "tickers": tickers, "code_version": code_version()}
    Path(f"{stem}.json").write_text(json.dumps(record, indent=2))
    print(f"Saved {stem}.csv and settings to {stem}.json")

    if nothing_loaded(results, excluded):
        raise SystemExit("FAILED: no price data was loaded for any ticker.")


if __name__ == "__main__":
    main()
