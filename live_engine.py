"""Personal, read-only Upstox snapshot scanner. No order endpoints or storage."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from urllib.request import Request, urlopen
from urllib.parse import urlencode, quote
from urllib.error import HTTPError, URLError
import gzip
import json
import math
import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
API = "https://api.upstox.com"
MASTER = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
OPEN = time(9, 15)
CLOSE = time(15, 30)


class FeedError(Exception):
    """A safe, displayable error with no credentials or provider response body."""


def get_json(url, token=None):
    headers = {"Accept": "application/json", "User-Agent": "PersonalNSEScanner/1.0"}
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with urlopen(Request(url, headers=headers), timeout=15) as response:
            data = response.read()
        if data.startswith(b"\x1f\x8b"):
            data = gzip.decompress(data)
        obj = json.loads(data)
    except HTTPError as exc:
        message = {401: "Upstox token rejected. Check the Analytics Token in Secrets.",
                   403: "Upstox denied access. Check the token and account.",
                   429: "Upstox rate limit reached. Wait before retrying."}.get(exc.code, f"Data service returned HTTP {exc.code}.")
        raise FeedError(message) from None
    except (URLError, TimeoutError, OSError, ValueError) as exc:
        raise FeedError("Market data could not be retrieved. Check the network and retry.") from None
    if isinstance(obj, dict) and obj.get("status") != "success":
        raise FeedError("Upstox returned an unsuccessful response.")
    return obj


def instrument_map(raw):
    matches = {}
    ambiguous = set()
    for item in raw:
        if item.get("segment") != "NSE_EQ" or item.get("instrument_type") != "EQ":
            continue
        s = str(item.get("trading_symbol", "")).strip().upper()
        key = str(item.get("instrument_key", ""))
        if not s or not key.startswith("NSE_EQ|"):
            continue
        if s in matches and matches[s] != key:
            ambiguous.add(s)
        matches[s] = key
    return {s: k for s, k in matches.items() if s not in ambiguous}


def fetch_master():
    return instrument_map(get_json(MASTER))


def session_open(now):
    return OPEN <= now.time() < CLOSE


def market_status(token):
    return get_json(API + "/v2/market/status/NSE", token)["data"]["status"]


def fetch_quotes(keys, token):
    out = {}
    keys = list(dict.fromkeys(keys))
    for i in range(0, len(keys), 150):
        params = urlencode({"instrument_key": ",".join(keys[i:i + 150])})
        data = get_json(API + "/v3/market-quote/quotes?" + params, token)["data"]
        for item in data.values():
            k = item.get("instrument_token")
            if k in keys:
                out[k] = item
    return out


def num(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else math.nan
    except (ValueError, TypeError):
        return math.nan


def flag(value):
    return str(value).strip().lower() in ("true", "1", "1.0")


def quote_row(item, now):
    """Reject stale/future trades and non-sensical prices, including prior-day data."""
    try:
        traded = datetime.fromtimestamp(float(item["last_trade_time"]) / 1000, IST)
        age = (now - traded).total_seconds()
        ohlc = item["ohlc"]
        price, prev, op, high, low, volume = map(num, [
            item["last_price"], item["prev_close_price"], ohlc["open"],
            ohlc["high"], ohlc["low"], item["volume"]])
    except (KeyError, ValueError, OverflowError, TypeError, OSError):
        return None
    if not (traded.date() == now.date() and -5 <= age <= 180 and
            low > 0 and high >= max(price, op, low) and min(price, op) >= low
            and prev > 0 and volume >= 0):
        return None
    return {"LTP": price, "PrevClose": prev, "Open": op, "High": high, "Low": low,
            "Volume": volume, "YearHigh": num(item.get("year_high")), "Change%": 100 * (price / prev - 1),
            "Gap%": 100 * (op / prev - 1), "Last trade IST": traded.strftime("%H:%M:%S")}


def prepare_universe(snapshot):
    a = snapshot.copy()
    a["Symbol"] = a["Symbol"].astype(str).str.strip().str.upper()
    keep = a["Nifty500"].map(flag) | a["IPO"].map(flag) | a["IPOQualified"].map(flag)
    return a.loc[keep].drop_duplicates("Symbol").set_index("Symbol", drop=False)


def build_rows(snapshot, mapping, quotes, now, min_adr=3):
    rows = []
    for symbol, r in snapshot.iterrows():
        raw = quotes.get(mapping.get(symbol))
        q = quote_row(raw, now) if raw else None
        if not q:
            continue
        ipo = flag(r.get("IPOQualified"))
        adr = num(r.get("IPOADR") if ipo else r.get("ADR20"))
        avg = num(r.get("IPOAvgVolume") if ipo else r.get("AvgVolume"))
        turnover = num(r.get("IPOTurnoverCr") if ipo else r.get("TurnoverCr"))
        reference = num(r.get("IPOPrice") if ipo else r.get("Price"))
        matched = reference > 0 and abs(q["PrevClose"] / reference - 1) <= .02
        if not (matched and adr >= min_adr and avg >= 200000 and turnover >= 5
                and q["LTP"] >= 50 and (ipo or not flag(r.get("ActionWarning")))):
            continue
        q.update(Symbol=symbol, Instrument=mapping[symbol], ADR20=adr,
                 **{"Volume / avg day": q["Volume"] / avg,
                    "ADR consumed %": 100 * (100 * (q["High"] / q["Low"] - 1)) / adr,
                    "EOD RS": num(r.get("RS")), "EOD score": num(r.get("Score")),
                    "IPO": str(r.get("IPOType")) if ipo else "",
                    "RVOL 15m": math.nan, "Candle checked": False})
        rows.append(q)
    return rows


def candle_frame(records):
    rows = [r[:6] for r in records if len(r) >= 6]
    out = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    out["ts"] = pd.to_datetime(out["ts"], utc=True, errors="coerce").dt.tz_convert(IST)
    for col in ["open", "high", "low", "close", "volume"]:
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out.dropna().sort_values("ts").drop_duplicates("ts")
    return out[(out.low > 0) & (out.high >= out[["open", "close", "low"]].max(axis=1))
               & (out.low <= out[["open", "close"]].min(axis=1)) & (out.volume >= 0)].reset_index(drop=True)


def intraday(token, key):
    path = "/v3/historical-candle/intraday/" + quote(key, safe="") + "/minutes/15"
    return candle_frame(get_json(API + path, token)["data"]["candles"])


def history(token, key, today):
    end = today - timedelta(days=1)
    start = today - timedelta(days=22)
    path = "/v3/historical-candle/" + quote(key, safe="") + f"/minutes/15/{end}/{start}"
    return candle_frame(get_json(API + path, token)["data"]["candles"])


def completed(candles, now):
    return candles[(candles.ts.dt.date == now.date()) &
                   (candles.ts.dt.time >= OPEN) &
                   (candles.ts.dt.time < CLOSE) &
                   (candles.ts + pd.Timedelta(minutes=15) <= now - timedelta(seconds=5))].copy()


def same_time_rvol(today, hist):
    """Use only identical completed 15-minute slots; require five comparable days."""
    if today.empty or hist.empty:
        return math.nan
    slots = set(today.ts.dt.strftime("%H:%M"))
    # Missing opening/other bars would bias the denominator; require contiguous slots.
    expected = pd.date_range(today.ts.iloc[0], today.ts.iloc[-1], freq="15min")
    if today.ts.iloc[0].time() != OPEN or len(expected) != len(today):
        return math.nan
    old = hist.assign(day=hist.ts.dt.date, slot=hist.ts.dt.strftime("%H:%M"))
    old = old[old.slot.isin(slots)]
    daily = [float(g.volume.sum()) for _, g in old.groupby("day")
             if set(g.slot) == slots and len(g) == len(slots)]
    daily = daily[-10:]
    if len(daily) < 5 or sum(daily) <= 0:
        return math.nan
    return float(today.volume.sum()) / (sum(daily) / len(daily))


def hourly(candles):
    """Four complete 15m bars per 9:15-aligned hour; exclude incomplete hours."""
    if candles.empty:
        return candles
    a = candles.copy()
    a["group"] = ((a.ts.dt.hour * 60 + a.ts.dt.minute - 555) // 60)
    rows = []
    for _, g in a.groupby("group"):
        if len(g) != 4 or g.ts.iloc[-1] - g.ts.iloc[0] != pd.Timedelta(minutes=45):
            continue
        if (g.ts.iloc[0].hour * 60 + g.ts.iloc[0].minute - 555) % 60 != 0:
            continue
        rows.append(dict(ts=g.ts.iloc[0], open=g.open.iloc[0], close=g.close.iloc[-1],
                         high=g.high.max(), low=g.low.min(), volume=g.volume.sum()))
    return pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])


def ipo_cheat(candles, ipo_kind, ldh, adr):
    """Proxy only: three-bar tight base, mother/inside or contraction; closed breakout."""
    if len(candles) < 4 or not ldh > 0:
        return None
    base, last = candles.iloc[-4:-1], candles.iloc[-1]
    deltas = base.ts.diff().dropna()
    expected = pd.Timedelta(minutes=15) if deltas.iloc[0] == pd.Timedelta(minutes=15) else pd.Timedelta(hours=1)
    if not deltas.eq(expected).all() or last.ts - base.ts.iloc[-1] != expected:
        return None
    pivot, low = float(base.high.max()), float(base.low.min())
    if not (0 < 100 * (pivot - low) / pivot <= adr and
            100 * (pivot / low - 1) <= min(5, adr)):
        return None
    if (ipo_kind == "ALDH" and low < ldh) or (ipo_kind == "BLDH" and pivot >= ldh):
        return None
    inside = base.high.iloc[-1] <= base.high.iloc[-2] and base.low.iloc[-1] >= base.low.iloc[-2]
    ranges = base.high / base.low - 1
    contraction = ranges.iloc[-1] <= .8 * ranges.iloc[0]
    if not (inside or (contraction and base.low.iloc[-1] >= base.low.iloc[-2])):
        return None
    if last.close > pivot and last.volume > base.volume.mean():
        return pivot, low
    return None


def choose_detail(rows, universe, limit=20):
    # Give every qualified IPO priority, then prior setups and strongest price changes.
    def key(q):
        r = universe.loc[q["Symbol"]]
        return (bool(q["IPO"]), flag(r.get("Qualified")),
                q["Change%"] >= 4 or q["Gap%"] >= 5, q["Change%"])
    return sorted(rows, key=key, reverse=True)[:limit]


def signals_for(q, r, candles=None, rv=math.nan):
    """Quote observations separate from closed-candle/volume confirmations."""
    signals = []
    price = q["LTP"]
    def add(name, state, level=math.nan, stop=math.nan):
        signals.append(dict(Strategy=name, State=state, Level=level, ReferenceLow=stop))
    add("High ADR", "Watch")
    if q["Change%"] >= 4:
        add("Momentum burst", "Volume confirmed" if rv >= 1.5 else "Price candidate")
    if q["Gap%"] >= 5 and price > q["Open"]:
        add("EP — verify catalyst", "Volume confirmed" if rv >= 3 else "Price candidate")
    if rv >= 2:
        add("Volume expansion", "Volume confirmed")
    if flag(r.get("VCP")) and flag(r.get("Trend")):
        level = num(r.get("BaseHigh5"))
        if level > 0 and price > level:
            add("VCP proxy breakout", "Above level", level, num(r.get("BaseLow5")))
    level = num(r.get("DayHigh"))
    if level > 0 and price > level:
        add("Prior day high", "Above level", level, num(r.get("DayLow")))
    year_high = num(q.get("YearHigh"))
    if year_high > 0 and price >= .995 * year_high:
        add("Near 52-week high", "Watch", year_high)
    for setup in ("Five-star proxy", "Low-volume pullback", "Trend reversal", "Support bounce"):
        if setup in str(r.get("Setups", "")):
            level = num(r.get("BaseHigh5"))
            add(setup, "Above level" if level > 0 and price > level else "Watch",
                level, num(r.get("BaseLow5")))
    if q["IPO"]:
        level = num(r.get("IPOPivot"))
        add("IPO base — " + q["IPO"], "Above level" if price > level else "Watch", level, num(r.get("IPOStop")))
    if candles is not None and not candles.empty:
        first, last = candles.iloc[0], candles.iloc[-1]
        if (len(candles) >= 2 and first.ts.time() == OPEN and
                last.close > first.high and candles.close.iloc[-2] <= first.high and price > first.high):
            add("15m opening range breakout", "Closed candle", float(first.high), float(first.low))
        if q["IPO"]:
            for label, frame in (("15m", candles), ("1h", hourly(candles))):
                hit = ipo_cheat(frame, q["IPO"], num(r.get("IPOLDH")), q["ADR20"])
                if hit and price > hit[0]:
                    add(f"IPO {label} cheat proxy", "Closed candle", *hit)
    return signals


def fetch_details(token, selected, cache, now):
    """Per-session cache. Each symbol at most once per completed 15m slot."""
    today = now.date()
    slot = (now.hour * 60 + now.minute - 555 - (1 if now.second < 5 else 0)) // 15
    def one(q):
        key = q["Instrument"]
        prior = cache.get(key, {})
        daily = prior.get("historical") if prior.get("date") == today else None
        current = prior.get("intraday") if prior.get("date") == today and prior.get("slot") == slot else None
        try:
            if daily is None:
                daily = history(token, key, today)
            if current is None:
                current = intraday(token, key)
            c = completed(current, now)
            return key, dict(date=today, slot=slot, historical=daily, intraday=current), c, same_time_rvol(c, daily), None
        except (FeedError, KeyError, TypeError, ValueError):
            return key, None, None, math.nan, "Candle data unavailable"
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, selected))
    detail = {}
    for key, entry, candles, rv, err in results:
        if entry is not None:
            cache[key] = entry
        detail[key] = (candles, rv, err)
    # Bound memory if the rotating shortlist changes throughout the session.
    while len(cache) > 100:
        cache.pop(next(iter(cache)))
    return detail
