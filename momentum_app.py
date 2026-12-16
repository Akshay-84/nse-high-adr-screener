import json
import pandas as pd
import streamlit as st
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
st.set_page_config(page_title="NSE V4 Momentum",layout="wide")
st.title("NSE V4 Multi-Strategy Momentum")
root=Path(__file__).resolve().parent
# Cloud reads the latest successful small snapshot committed by Actions.
# Local installs may continue to use the original data folder.
folders=[p for p in (root/"dashboard_data",root/"data") if (p/"momentum_all.csv").is_file() and (p/"momentum_breadth.json").is_file()]
if not folders:
    st.info("No published market snapshot yet. Check the daily GitHub Actions workflow.")
    st.link_button("Open scanner runs","https://github.com/Akshay-84/nse-high-adr-screener/actions")
    st.stop()
data=max(folders,key=lambda p:json.loads((p/"momentum_breadth.json").read_text())["date"])
try:
    a=pd.read_csv(data/"momentum_all.csv")
    b=json.loads((data/"momentum_breadth.json").read_text())
except FileNotFoundError:
    st.error("No completed V4 scan. Run engine.py then momentum.py.")
    st.stop()
st.caption(f"End-of-day: {b['date']} | IPO master available: {b['ipo_dates_available']}")
today=datetime.now(ZoneInfo("Asia/Kolkata")).date()
age=(today-datetime.strptime(b["date"],"%Y-%m-%d").date()).days
if age>0: st.info(f"Showing the latest published closing data ({b['date']}); not live quotes.")
if age>4: st.warning("Snapshot may be stale. Check whether recent scanner runs succeeded.")
st.link_button("View scanner run history","https://github.com/Akshay-84/nse-high-adr-screener/actions")
c=st.columns(4)
c[0].metric("Nifty 500 coverage",f"{b['coverage']:.0%}")
c[1].metric("Advancing",f"{b['advancing_pct']:.1f}%")
c[2].metric("Above 50 SMA",f"{b['above50_pct']:.1f}%")
c[3].metric("Qualified",int(a.Qualified.sum()))
if b['advancing_pct']<50: st.warning("Weak breadth: fewer than half the Nifty 500 sample advanced.")
def watchlist_export(frame, key):
    symbols=list(dict.fromkeys(frame["Symbol"].dropna().astype(str).str.strip().str.upper()))
    symbols=[s for s in symbols if s]
    if not symbols:
        return
    st.markdown("**Copy symbols to Dhan**")
    fmt=st.radio("Symbol format",["Comma-separated","One per line","NSE: prefixed"],horizontal=True,key=f"{key}_format")
    payload=("\n".join(symbols) if fmt=="One per line" else ",".join(("NSE:"+s if fmt=="NSE: prefixed" else s) for s in symbols))
    st.caption(f"{len(symbols)} symbols — use the copy icon in the top-right of the box.")
    st.code(payload,language=None,wrap_lines=True)
    st.download_button("Download symbols (.txt)",payload,file_name=f"{key}_symbols.txt",mime="text/plain",key=f"{key}_download")
    st.link_button("Open Dhan watchlist","https://web.dhan.co/")

t1,t2=st.tabs(["Top 15","Explore candidates"])
with t1:
    w=a[a.Qualified].head(15)
    if w.empty: st.info("No setups passed all strict filters on this data date.")
    st.dataframe(w[["Symbol","Price","ADR20","RVOL20","RS","Setups","Score","Trigger","Invalidation","RiskPct"]],hide_index=True)
    watchlist_export(w,"qualified")
    st.download_button("Download watchlist",w.to_csv(index=False),"momentum_watchlist.csv","text/csv")
with t2:
    strategies=sorted({s for x in a.Setups.dropna() for s in x.split("; ")})
    selected=st.multiselect("Strategy",strategies)
    adr=st.number_input("Minimum ADR20",0.,30.,3.)
    score=st.slider("Minimum score",0,100,60)
    f=a[(a.ADR20>=adr)&(a.Score>=score)&a.Setups.notna()]
    if selected: f=f[f.Setups.apply(lambda x:any(s in x.split("; ") for s in selected))]
    st.dataframe(f,hide_index=True)
    st.caption("Export includes the filtered research candidates, including unqualified names.")
    watchlist_export(f,"filtered")
st.caption("Research only: raw price data, proxy rules, catalyst verification and intraday confirmation required. No orders placed.")
