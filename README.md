This is a swing trading stock screener which I am making for fun. Use at your own risk.
I will be updating this repo and README as I progress and tweak the algorithm behind the screener. 
I plan on adding a bot later on after i am satisfied with the test outcomes for the screener. 


## Current status

Early build. It checks price, 20-day dollar volume and an exclusion list only.
It is **not Shariah screened**, and market cap, listing type, financials,
technical setup, ranking and backtesting are not built yet. The plan is in `SPEC.md`.

## Run it

Needs Python 3.10 or newer.

```
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest
python -m swingbuddy
```

Settings are in `config.yaml`, tickers in `tickers.txt`. To exclude stocks,
copy `exclusions.example.txt` to `exclusions.txt`.

## Look at data

```
python -m swingbuddy.show AAPL MSFT
```

Prints recent prices, company details and latest annual statement values. No filtering.
Company data is today's snapshot and must not be used in backtests.

## SEC EDGAR filings

Copy `.env.example` to `.env`, put your name and email in it, then:

```
python -m swingbuddy.sec AAPL
```

Add `--as-of 2020-08-28` to see only what had been filed before that day.
If a value shows `missing`, add `--find Interest` (or another word) to see which
names that company uses.

EPS and share counts are adjusted for splits using Yahoo's split history. Yahoo
may record some spin-offs as splits, so check these around corporate events.

## Known limitations

- Prices come from Yahoo through `yfinance`, which is unofficial and can break.
- Delisted stocks are often missing, so this is not yet suitable for judging returns.
