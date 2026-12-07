"""Current company details and latest annual statement values from Yahoo.

This is a snapshot of today. Do NOT use it in backtests: it would leak the future.
"""
import pandas as pd

PROFILE = {
    "Name": "longName",
    "Type": "quoteType",
    "Exchange": "exchange",
    "Sector": "sector",
    "Industry": "industry",
    "Currency": "financialCurrency",
    "Market cap": "marketCap",
    "Trailing P/E": "trailingPE",
    "Forward P/E": "forwardPE",
}

# yfinance attribute name -> rows to read from that statement
STATEMENTS = {
    "income_stmt": ["Total Revenue", "Operating Income", "EBITDA", "Interest Expense", "Diluted EPS"],
    "balance_sheet": ["Current Assets", "Current Liabilities", "Total Debt",
                      "Cash Cash Equivalents And Short Term Investments"],
    "cashflow": ["Operating Cash Flow", "Capital Expenditure", "Free Cash Flow"],
}


def yahoo_ticker(symbol):
    import yfinance as yf

    return yf.Ticker(symbol)


def _value(value):
    """Turn blanks and NaN into None. Never replace missing data with 0."""
    return None if value is None or pd.isna(value) else value


def fetch_snapshot(symbol, ticker_factory=yahoo_ticker):
    """Return {'profile', 'statements', 'errors'}. A failed section is reported."""
    ticker = ticker_factory(symbol)
    errors = []

    try:
        info = ticker.info or {}
    except Exception as error:
        info = {}
        errors.append(f"profile: {error}")
    profile = {label: _value(info.get(key)) for label, key in PROFILE.items()}

    statements = {}
    for attribute, rows in STATEMENTS.items():
        try:
            table = getattr(ticker, attribute)
        except Exception as error:
            table = None
            errors.append(f"{attribute}: {error}")
        period, latest = None, {}
        if table is not None and not table.empty:
            newest = max(table.columns)  # do not rely on column order
            period, latest = str(pd.Timestamp(newest).date()), table[newest]
        statements[attribute] = {
            "period_end": period,
            "values": {row: _value(latest.get(row)) for row in rows},
        }
    return {"profile": profile, "statements": statements, "errors": errors}
