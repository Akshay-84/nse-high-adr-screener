import json
import pandas as pd
import streamlit as st
from pathlib import Path
st.set_page_config(page_title="NSE V4 Momentum",layout="wide")
st.title("NSE V4 Multi-Strategy Momentum")
data=Path(__file__).resolve().parent/"data"
try:
    a=pd.read_csv(data/"momentum_all.csv")
    b=json.loads((data/"momentum_breadth.json").read_text())
except FileNotFoundError:
    st.error("No completed V4 scan. Run engine.py then momentum.py.")
    st.stop()
st.caption(f"End-of-day: {b['date']} | IPO master available: {b['ipo_dates_available']}")
c=st.columns(4)
c[0].metric("Nifty 500 coverage",f"{b['coverage']:.0%}")
c[1].metric("Advancing",f"{b['advancing_pct']:.1f}%")
c[2].metric("Above 50 SMA",f"{b['above50_pct']:.1f}%")
c[3].metric("Qualified",int(a.Qualified.sum()))
if b['advancing_pct']<50: st.warning("Weak breadth: fewer than half the Nifty 500 sample advanced.")
t1,t2=st.tabs(["Top 15","Explore candidates"])
with t1:
    w=a[a.Qualified].head(15)
    st.dataframe(w[["Symbol","Price","ADR20","RVOL20","RS","Setups","Score","Trigger","Invalidation","RiskPct"]],hide_index=True)
    st.download_button("Download watchlist",w.to_csv(index=False),"momentum_watchlist.csv","text/csv")
with t2:
    strategies=sorted({s for x in a.Setups.dropna() for s in x.split("; ")})
    selected=st.multiselect("Strategy",strategies)
    adr=st.number_input("Minimum ADR20",0.,30.,3.)
    score=st.slider("Minimum score",0,100,60)
    f=a[(a.ADR20>=adr)&(a.Score>=score)&a.Setups.notna()]
    if selected: f=f[f.Setups.apply(lambda x:any(s in x.split("; ") for s in selected))]
    st.dataframe(f,hide_index=True)
st.caption("Research only: raw price data, proxy rules, catalyst verification and intraday confirmation required. No orders placed.")
