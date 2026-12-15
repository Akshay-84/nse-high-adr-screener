import streamlit as st
import pandas as pd
from pathlib import Path
DATA=Path(__file__).parent/"data"
st.set_page_config(page_title="NSE ADR V3",layout="wide")
st.title("Nifty 500 • High ADR V3")
if not (DATA/"results.csv").exists():
    st.info("Run python engine.py or download the GitHub Actions adr-results artifact into data/")
    st.stop()
f=pd.read_csv(DATA/"results.csv")
st.caption(f"End-of-day NSE data | Latest available: {f.Date.max()} | {len(f)} stocks with history. Raw unadjusted prices.")
s=st.sidebar
adr=s.number_input("Minimum ADR 20D %",0.,30.,3.)
price=s.number_input("Minimum price ₹",0.,10000.,50.)
vol=s.number_input("Minimum average volume",0,100000000,200000)
turn=s.number_input("Minimum turnover ₹ crore",0.,10000.,5.)
rv=s.number_input("Minimum RVOL",0.,100.,0.)
ex=s.number_input("Minimum ADR expansion",0.,10.,0.)
con=s.number_input("Maximum ADR consumed %",0.,10000.,10000.)
trend=s.selectbox("Trend",["All","Bullish","Bearish","Neutral"])
pattern=s.selectbox("Pattern",["All","NR4","NR7","Inside day","VCP proxy"])
exclude=s.checkbox("Exclude corporate-action warnings",True)
g=f[(f.ADR20>=adr)&(f.Price>=price)&(f["Avg volume"]>=vol)&(f["Turnover Cr"]>=turn)&(f.RVOL>=rv)&(f.Expansion>=ex)&(f.Consumed<=con)&~f.Stale]
if trend!="All":g=g[g.Trend.eq(trend)]
if pattern!="All":g=g[g[pattern]]
if exclude:g=g[~g["Action warning"]]
a,b,c=st.columns(3)
a.metric("Matches",len(g))
b.metric("Highest ADR",f"{g.ADR20.max():.2f}%" if len(g) else "—")
c.metric("Expanding",int((g.Expansion>1).sum()))
if len(g):st.bar_chart(g.head(20).set_index("Symbol").ADR20)
st.dataframe(g,hide_index=True,use_container_width=True)
st.download_button("Export CSV",g.to_csv(index=False),"high_adr.csv")
st.download_button("TradingView watchlist",",".join("NSE:"+x for x in g.Symbol),"watchlist.txt")
st.caption("RVOL and ADR consumed are end-of-day. VCP is a heuristic.")
