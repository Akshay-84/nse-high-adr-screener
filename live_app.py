"""Private, session-based live scanner panel for the existing NSE dashboard."""
import hmac
import os
from datetime import datetime
import pandas as pd
import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError
import live_engine as le


def secret(name):
    try:
        return str(st.secrets.get(name, os.environ.get(name, ""))).strip()
    except (StreamlitSecretNotFoundError, FileNotFoundError):
        return os.environ.get(name, "").strip()


@st.cache_data(ttl=21600, show_spinner=False)
def public_instruments():
    return le.fetch_master()


def clear_live():
    for key in list(st.session_state):
        if key.startswith("live_") and key != "live_unlock":
            del st.session_state[key]


def render_live(snapshot, breadth):
    st.header("Live NSE scanner")
    st.caption("Upstox read-only data · 60-second quote snapshots · Dhan watchlists")
    token = secret("UPSTOX_ANALYTICS_TOKEN")
    password = secret("LIVE_SCANNER_PASSWORD")
    if not token or len(password) < 16:
        st.info("Live scanner is installed. Add UPSTOX_ANALYTICS_TOKEN and a LIVE_SCANNER_PASSWORD of at least 16 characters in your private app's Secrets, then reboot.")
        st.link_button("Upstox Analytics Token setup", "https://upstox.com/developer/api-documentation/analytics-token/")
        return
    # Even if the source repository is public, accessing private market data requires
    # a separate app password. The app itself must additionally be private.
    supplied = st.text_input("Private scanner password", type="password", key="live_unlock")
    if not hmac.compare_digest(supplied.encode(), password.encode()):
        clear_live()
        if supplied:
            st.warning("Access denied.")
        return
    st.info("Personal research only. Keep this dashboard private; it does not place orders or publish live data to GitHub.")
    now = datetime.now(le.IST)
    date = pd.Timestamp(breadth["date"]).date()
    age = (now.date() - date).days
    can_scan = 1 <= age <= 4
    if not can_scan:
        st.warning(f"Daily reference {date} is not a recent prior session. Run the EOD scanner before the next market session.")
        st.session_state["live_running"] = False
        st.session_state["live_once"] = False
    if st.session_state.get("live_day") != now.date():
        for key in ("live_result", "live_caches", "live_log", "live_seen", "live_error"):
            st.session_state.pop(key, None)
        st.session_state["live_day"] = now.date()
        st.session_state["live_running"] = False
    st.caption(f"Daily setup reference: {date}. New IPOs not yet in the EOD snapshot are not included.")
    universe = le.prepare_universe(snapshot)
    adr = st.number_input("Minimum ADR %", min_value=0., max_value=30., value=3., step=.5, key="live_min_adr")
    detail_limit = st.slider("Intraday candle shortlist size", 5, 25, 20, key="live_detail_count")
    st.caption("Scans the Nifty 500 and recent listings present in the daily snapshot. Candle checks prioritize qualified IPOs and other setups. Price ≥ ₹50, past average volume ≥ 2 lakh, turnover ≥ ₹5 crore.")
    running = st.session_state.get("live_running", False)
    a, b, c, d = st.columns(4)
    if a.button("Start live scanner", type="primary", disabled=running or not can_scan, use_container_width=True):
        st.session_state["live_running"] = True
        st.session_state["live_once"] = True
        st.rerun()
    if b.button("Stop scanner", disabled=not running, use_container_width=True):
        st.session_state["live_running"] = False
        st.session_state["live_once"] = False
        st.rerun()
    if c.button("Run once", disabled=not can_scan, use_container_width=True):
        st.session_state["live_once"] = True
        st.rerun()
    if d.button("Test connection", use_container_width=True):
        try:
            status = le.market_status(token)
            mapping = public_instruments()
            st.success(f"Token accepted. NSE status: {status}. {sum(s in mapping for s in universe.index)}/{len(universe)} symbols mapped.")
        except le.FeedError as exc:
            st.error(str(exc))
        except (KeyError, TypeError, ValueError):
            st.error("Unexpected Upstox response. No market data was displayed.")

    @st.fragment(run_every=60 if running else None)
    def panel():
        once = st.session_state.pop("live_once", False)
        if st.session_state.get("live_running") or once:
            st.session_state.pop("live_error", None)
            try:
                now = datetime.now(le.IST)
                status = le.market_status(token)
                if status != "NORMAL_OPEN" or not le.session_open(now):
                    st.session_state["live_error"] = f"NSE status: {status}. No live scan outside regular 09:15–15:30 IST."
                    st.session_state["live_running"] = False
                    # Full rerun stops the fragment interval and resets the buttons.
                    st.rerun()
                mapping = public_instruments()
                keys = [mapping[s] for s in universe.index if s in mapping]
                if not keys:
                    raise le.FeedError("No NSE EQ symbols could be mapped. Try again later.")
                quotes = le.fetch_quotes(keys, token)
                if not quotes:
                    raise le.FeedError("Upstox returned no quotes.")
                now = datetime.now(le.IST)
                fresh_count = sum(le.quote_row(q, now) is not None for q in quotes.values())
                rows = le.build_rows(universe, mapping, quotes, now, adr)
                selected = le.choose_detail(rows, universe, detail_limit)
                cache = st.session_state.setdefault("live_caches", {})
                details = le.fetch_details(token, selected, cache, now) if now.time() >= le.time(9,30) else {}
                table = []
                unavailable = 0
                for q in rows:
                    candles, rv, err = details.get(q["Instrument"], (None, float("nan"), None))
                    unavailable += int(err is not None)
                    q["RVOL 15m"] = rv
                    q["Candle checked"] = candles is not None and not candles.empty
                    for signal in le.signals_for(q, universe.loc[q["Symbol"]], candles, rv):
                        table.append({**q, **signal})
                # If a slow scan extends past regular trading, don't publish it as live.
                finished = datetime.now(le.IST)
                if not le.session_open(finished):
                    raise le.FeedError("Regular trading ended during this scan.")
                result = pd.DataFrame(table)
                if not result.empty:
                    result["_sort"] = result.State.map({"Closed candle": 4, "Volume confirmed": 3,
                        "Above level": 2, "Price candidate": 1, "Watch": 0})
                    result = result.sort_values(["_sort","Change%","EOD RS","Symbol"], ascending=[False,False,False,True])
                st.session_state["live_result"] = dict(frame=result, timestamp=now, mapped=len(keys),
                    received=len(quotes), fresh=fresh_count, scanned=len(rows), detail=len(details),
                    unavailable=unavailable, universe=len(universe), min_adr=adr)
                seen = st.session_state.setdefault("live_seen", set())
                log = st.session_state.setdefault("live_log", [])
                if not result.empty and fresh_count >= .8 * len(keys):
                    for row in result[result.State.isin(["Closed candle","Volume confirmed"])].itertuples(index=False):
                        event = (row.Symbol, row.Strategy)
                        if event not in seen:
                            seen.add(event)
                            log.append({"Time IST": now.strftime("%H:%M:%S"), "Symbol":row.Symbol,
                                        "Strategy":row.Strategy, "State":row.State})
                del log[:-300]
            except le.FeedError as exc:
                st.session_state["live_error"] = str(exc)
                st.session_state["live_running"] = False
                st.rerun()
            except (KeyError, TypeError, ValueError, IndexError):
                st.session_state["live_error"] = "Unexpected or incomplete data. Scanner stopped; try again later."
                st.session_state["live_running"] = False
                st.rerun()
        err = st.session_state.get("live_error")
        if err:
            st.warning(err)
        result = st.session_state.get("live_result")
        if not result:
            st.caption("Connect your token and start a scan during market hours.")
            return
        age_sec = (datetime.now(le.IST)-result["timestamp"]).total_seconds()
        valid = can_scan and not err and age_sec <= 150 and le.session_open(datetime.now(le.IST))
        coverage = result["fresh"] / max(1, result["mapped"])
        if coverage < .8 or result["mapped"] < .9 * result["universe"]:
            valid = False
            st.warning("Live coverage below threshold. Partial results shown for diagnosis; export disabled.")
        if result["min_adr"] != adr:
            valid = False
            st.warning("Filters changed. Run again for an updated list.")
        st.caption(f"Last quote scan {result['timestamp']:%d %b %Y %H:%M:%S} IST · {'auto refresh on' if st.session_state.get('live_running') else 'scanner stopped'}")
        if not valid:
            st.warning("This scan is stale, incomplete or no longer in market hours. Not a current watchlist.")
        if result["unavailable"]:
            st.warning(f"{result['unavailable']} shortlisted candle checks failed. Quote candidates remain unconfirmed.")
        m = st.columns(4)
        m[0].metric("Universe", result["universe"])
        m[1].metric("Fresh quotes", f"{result['fresh']}/{result['mapped']}")
        m[2].metric("ADR/liquidity matches", result["scanned"])
        m[3].metric("Candle checks attempted", result["detail"])
        f = result["frame"]
        if f.empty:
            st.info("No fresh stocks met the selected filters.")
            return
        options = sorted(f.Strategy.unique().tolist())
        strategies = st.multiselect("Strategy", options, key="live_strategy")
        states = st.multiselect("Signal state", ["Watch","Price candidate","Above level","Volume confirmed","Closed candle"], key="live_states")
        filtered = f
        if strategies:
            filtered = filtered[filtered.Strategy.isin(strategies)]
        if states:
            filtered = filtered[filtered.State.isin(states)]
        columns = ["Symbol","Strategy","State","LTP","Change%","Gap%","ADR20",
                   "RVOL 15m","Volume / avg day","ADR consumed %","Level",
                   "ReferenceLow","EOD RS","Last trade IST","Candle checked"]
        st.dataframe(filtered[columns].round(2), hide_index=True, use_container_width=True)
        st.caption("RVOL 15m = completed intraday volume / matched completed slots over up to 10 previous sessions (minimum 5). Volume / avg day is cumulative volume compared with an entire average day, not intraday RVOL. Blank values mean insufficient data or outside the candle shortlist. Levels are reference observations; a price above a level is not necessarily a new breakout.")
        if valid:
            symbols = list(dict.fromkeys(filtered.Symbol))
            st.markdown("**Copy symbols to Dhan**")
            fmt = st.radio("Format", ["Comma-separated","One per line","NSE: prefixed"], horizontal=True, key="live_format")
            payload = ("\n" if fmt == "One per line" else ",").join(("NSE:" + s if fmt == "NSE: prefixed" else s) for s in symbols)
            if symbols:
                st.code(payload, language=None, wrap_lines=True)
                st.download_button("Download symbols", payload, "live_symbols.txt", mime="text/plain")
                st.link_button("Open Dhan", "https://web.dhan.co/")
        with st.expander("Session signal log", expanded=False):
            log = st.session_state.get("live_log", [])
            if log:
                st.dataframe(pd.DataFrame(log[::-1]), hide_index=True)
            else:
                st.info("No volume-confirmed or closed-candle signals recorded yet.")
        st.caption("Strategy rules are research proxies, not backtested trade signals. EP catalyst and IPO sector/size/true base shape require manual confirmation. No Telegram alerts or background process; keep this private page open for automatic refresh.")
    panel()
