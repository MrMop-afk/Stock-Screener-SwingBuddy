# SwingBuddy Screening Spec (v1)

US stocks only. Screening and backtesting only, no live or paper trading.
All thresholds are starting guesses to test. TTM = trailing twelve months.
Every check uses only information available on the test date.

## Gate 0: Universe
- [ ] NYSE or Nasdaq common stock (no ETFs, ADRs or OTC)
- [ ] Price at least $5
- [ ] 20-day average dollar volume at least $10M
- [ ] Market cap at least $2B (price on test date x latest filed share count, same split basis)

## Gate 1: Halal and exclusions
- [ ] Core business is permissible
- [ ] Impermissible revenue 5% of total or less (manual review, flag if unknown)
- [ ] Interest-bearing debt / market cap 30% or less
- [ ] Interest-bearing cash and securities / market cap 30% or less
- [ ] Not on the Israeli-connection exclusion list

## Gate 2: Financials
- [ ] Net debt / EBITDA below 3 (net cash passes, negative EBITDA fails)
- [ ] EBIT / interest expense above 4 (no interest expense passes)
- [ ] Current ratio above 1
- [ ] Free cash flow (operating cash flow minus capex) positive for TTM and 2 of the last 3 fiscal years
- [ ] TTM revenue up more than 5% YoY
- [ ] TTM operating income up YoY
- [ ] TTM diluted EPS positive and up YoY (split adjusted)
- Missing data: fail the check and log it as "missing", not "failed"
- Banks, insurers and REITs: excluded in v1 (these ratios do not suit them)
- Record only: forward vs trailing P/E (live screens only, no free history)

## Gate 3: Technical setup (daily bars)
Swing low (high): lowest low (highest high) of 5 bars on each side. Usable only after the 5th later bar.

- [ ] 52-week (252 bar) low was set 15 to 90 trading days ago
- [ ] A later, higher swing low is confirmed
- [ ] First close above the latest confirmed swing high formed since the 52-week low
- [ ] Close above the 50-day simple MA
- [ ] Volume on up closes / volume on down closes, last 10 days, above 1.2
- [ ] Breakout day volume at least 1.5 times the prior 50-day average
- [ ] No earnings in the next 10 trading days
- [ ] SPY above its 200-day MA (test with and without)
- Record only: distance from the 200-day MA

## Ranking (scores, not pass/fail)
Equal-weighted percentiles.
- Sector 3-month return relative to SPY
- Share of sector stocks above their 50-day MA, and its 4-week change
- Against industry peers: return on invested capital, margin stability, FCF / net income, revenue growth, net debt / EBITDA (lower is better)
- A competitor replaces a pick only if it passes gates 0 to 3

## Trade rules (backtest only)
| Rule | A | B (comparison) |
|---|---|---|
| Positions | Max 5, about 20% each | Max 5, sized to risk 1%, capped at 20% |
| Stop | 20% below entry | Just below the higher low |
| Target | After +20%, hold until a close below the 20-day MA | Same |

- Enter at the next day's open
- If a price gaps past the stop, fill at the open
- Assume 0.1% cost per side
- If more signals than open slots, take the highest ranked
- Test with and without a 40 trading day time limit

## Backtest protocol
- Develop on 2012 to 2021. Hold out 2022 onward and run it once.
- Compare against SPY, a halal ETF over the years it exists, and random entries from stocks passing gates 0 to 2
- Compare against a 52-week high breakout version of gate 3
- Report: trade count, win rate, average win and loss, max drawdown, annual return
- Log how many stocks survive each check, and every settings variant tried

## Known limitations
- Free price data misses many delisted stocks, so results will look better than reality
- Historical halal business screening and exclusion list are approximate
- Past earnings dates use actual report dates, which may differ from what was scheduled then
- Today's industry labels are applied to the past
