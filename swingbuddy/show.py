"""Fetch and print data, no filtering: python -m swingbuddy.show AAPL MSFT"""
import argparse

from .config import load_config
from .data import load_prices
from .fundamentals import fetch_snapshot
from .universe import normalise


def pretty(value):
    if value is None:
        return "missing"
    if isinstance(value, str):
        return value
    for size, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(value) >= size:
            return f"{value / size:,.2f}{suffix}"
    return f"{value:,.2f}"


def show(symbol, config, days=5, refresh=False, price_loader=load_prices, snapshot=fetch_snapshot):
    print(f"\n===== {symbol} =====")

    print(f"\nLast {days} completed daily bars (split adjusted)")
    try:
        prices = price_loader(symbol, config, refresh=refresh)
        if prices.empty:
            print("  missing")
        else:
            print(prices[["open", "high", "low", "close", "volume"]].tail(days).round(2).to_string())
    except Exception as error:  # still try the other data
        print(f"  error: {error}")

    try:
        data = snapshot(symbol)
    except Exception as error:
        print(f"\nCompany data error: {error}")
        return

    print("\nCompany (today's snapshot)")
    for label, value in data["profile"].items():
        print(f"  {label:<50}{pretty(value)}")
    for name, statement in data["statements"].items():
        print(f"\n{name}, latest annual, period ending {statement['period_end'] or 'missing'}")
        for label, value in statement["values"].items():
            print(f"  {label:<50}{pretty(value)}")
    for error in data["errors"]:
        print(f"\nError in {error}")


def positive_int(text):
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(prog="swingbuddy.show")
    parser.add_argument("tickers", nargs="+")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--days", type=positive_int, default=5)
    parser.add_argument("--refresh", action="store_true", help="ignore cached prices")
    args = parser.parse_args(argv)

    config = load_config(args.config)
    for symbol in args.tickers:
        show(normalise(symbol), config, days=args.days, refresh=args.refresh)


if __name__ == "__main__":
    main()
