# Nifty 500 High ADR Screener V3

Python/Streamlit screener using NSE UDiFF Common Bhavcopy, without broker or market-data API keys.

## Screening
Nifty 500, minimum ADR20 3%, ₹50 minimum price, 200,000 minimum prior 20-session average volume and ₹5 crore average turnover. Includes ADR 5/10/20/60, expansion, relative volume, end-of-day ADR consumed, ATR%, 52-week high/low distance, EMA20/50/200, delivery statistics when available, NR4/NR7, inside day, simple VCP proxy and trend.

## Daily GitHub Actions
The workflow runs at **18:00, 20:00 and 22:00 IST Monday–Friday** (12:30, 14:30 and 16:30 UTC). It also runs when core code changes are pushed and supports manual dispatch. Initial run attempts two calendar years of historical NSE daily archives (approximately 500 trading sessions). Later runs skip completed sessions.

Open Actions > NSE High ADR daily downloader > latest run > download **adr-results**. This contains `market.sqlite`, `universe.csv`, `results.csv` and `watchlist.csv` where the download succeeded. Actions cache/artifact storage is temporary; back up SQLite periodically.

## Local dashboard
```bash
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s tests -v
python3 engine.py
python3 -m streamlit run app.py
```

The local Streamlit dashboard reads the downloaded results inside the `data/` folder.

## Known limitations
Initial full backfill may fail or be slow due to NSE anti-automation restrictions, date-specific missing archives, or GitHub runner IP blocking. Scheduled runs may be delayed. Raw prices are **not** corporate-action-adjusted; potential discontinuities are flagged, not fixed. The current Nifty 500 list introduces survivorship bias in historical comparisons. This is an **end-of-day** screener, not real-time market data. Full VCP, benchmark relative strength, ORB and anchored VWAP are not implemented. Follow NSE data-use terms.

## V4 momentum scanner
The daily workflow now runs momentum.py after the V3 refresh. It produces momentum_all.csv, momentum_watchlist.csv (up to 15 qualifying names), momentum_breadth.json in the adr-results artifact. Run locally with python momentum.py then streamlit run momentum_app.py. It uses 8 heuristic setups, cross-sectional return ranks, ADR20 >=3%, price >=50, prior average volume >=200000 and turnover >=5 crore; candidate risk must not exceed ADR20. EP catalysts require manual verification. IPO inclusion relies on NSE security master dates. No order execution; unadjusted prices, incomplete history and corporate actions can distort results. No strategy backtest has been completed. The V3 dashboard remains available.

## On-demand scanner in Streamlit Cloud
Keep the app private. Create an expiring fine-grained GitHub personal access token scoped only to this repository with Actions read/write and Contents read permissions (Metadata read is automatic). In Streamlit app settings > Secrets, set GITHUB_TOKEN = "your-token". Never commit this secret or paste it into chat. Run Scanner dispatches the existing daily workflow (or monitors an already-active one), checks its status every 10 seconds while the browser session is open, and reloads a consistent published snapshot on success. Refresh latest list only reloads the existing results. Without a secret, use the GitHub workflow link and Run workflow. The scanner uses finalized EOD Bhavcopy, not live prices; before the configured 18:00 IST cutoff it looks through the previous calendar day, and holidays/unpublished files may leave the data date unchanged. A failed run keeps the previous list. Token expiry or GitHub policy may prevent dispatch.

## IPO base guide (ALDH / BLDH)
The dedicated IPO tab replaces the former generic IPO-base filter. Uses the official NSE equity master listing date and actual listing-day high; rejects missing listing-day data. Screens EQ-series recent listings up to 90 calendar days old with at least five sessions, including stocks outside Nifty 500. These are recent-listing candidates; confirm actual IPO status as opposed to relisting/migration. Three-session right-side base must remain on one side of LDH, be tight, close near its high and show contraction or an inside bar, with rising lows or inside bar. ADR excludes listing and latest day and uses up to 20 available sessions; min ADR 3%, volume 200k, turnover 5 crore, price 50. IPO qualification also requires non-expanding base volume, non-erratic recent bars, no corporate-action warning and pivot-to-low risk within ADR. Mother candle high (inside day) or recent base high is the daily pivot reference; baby candle high is shown separately. BLDH distance to LDH in R is informational. Numerical thresholds are operational interpretations, not stated by the PDF. Daily data cannot confirm hourly/15-minute cheat entries, actual IPO status, market cap or sunrise sectors. Review charts and fundamentals manually. The dedicated IPO tab is independent of the generic Top 15 ranking; it includes near misses when Qualified only is unchecked and supports Dhan copy/export. Guide profit-taking/trailing is not automated; no order execution or position management.
