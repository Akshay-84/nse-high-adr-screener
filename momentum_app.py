import json
import pandas as pd
import streamlit as st
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
st.set_page_config(page_title="NSE V4 Momentum",layout="wide")
st.title("NSE V4 Multi-Strategy Momentum")
mode=st.sidebar.radio("Scanner mode",["End-of-day scanner","Live scanner"])
if mode=="End-of-day scanner":
    st.session_state["live_running"]=False
import io
import uuid
import time
import requests
from streamlit.errors import StreamlitSecretNotFoundError

API="https://api.github.com/repos/Akshay-84/nse-high-adr-screener"
WORKFLOW=API+"/actions/workflows/daily.yml"
RUNS_URL="https://github.com/Akshay-84/nse-high-adr-screener/actions/workflows/daily.yml"

try:
    token=str(st.secrets.get("GITHUB_TOKEN","")).strip()
except (StreamlitSecretNotFoundError, FileNotFoundError):
    token=""

def github(method, url, **kwargs):
    headers={"Authorization":f"Bearer {token}","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
    headers.update(kwargs.pop("headers",{}))
    result=requests.request(method,url,headers=headers,timeout=25,**kwargs)
    result.raise_for_status()
    return result

def get_snapshot():
    # Pin both files to the same commit so results and breadth cannot disagree.
    sha=github("GET",API+"/git/ref/heads/main").json()["object"]["sha"]
    def raw(name):
        return github("GET",API+"/contents/dashboard_data/"+name,params={"ref":sha},headers={"Accept":"application/vnd.github.raw+json"}).content
    breadth=json.loads(raw("momentum_breadth.json"))
    table=pd.read_csv(io.BytesIO(raw("momentum_all.csv")))
    if not table.empty and not table.Date.astype(str).eq(str(breadth["date"])).all():
        raise ValueError("Inconsistent snapshot date")
    return table,breadth

def refresh_snapshot():
    st.session_state["remote_snapshot"]=get_snapshot()

def recent_runs():
    return github("GET",WORKFLOW+"/runs",params={"branch":"main","per_page":30}).json()["workflow_runs"]

if token and "snapshot_attempted" not in st.session_state:
    st.session_state["snapshot_attempted"]=True
    try:
        refresh_snapshot()
    except (requests.RequestException,ValueError,KeyError):
        pass

@st.fragment(run_every=10 if st.session_state.get("pending_scan") else None)
def scanner_controls():
    st.subheader("Run scanner")
    st.caption("Refreshes the latest available NSE closing data; this is not a live intraday scanner.")
    if not token:
        st.info("To enable the in-app Run Scanner button, add GITHUB_TOKEN in this private app's Streamlit Secrets. You can still run the workflow from GitHub.")
        st.link_button("Run scanner on GitHub",RUNS_URL)
        return
    pending=st.session_state.get("pending_scan")
    left,right=st.columns(2)
    if left.button("Run Scanner",type="primary",disabled=bool(pending),use_container_width=True):
        try:
            active=next((r for r in recent_runs() if r["status"] in ("queued","in_progress","requested","waiting","pending")),None)
            if active:
                st.session_state["pending_scan"]={"run_id":active["id"],"started":time.time()}
            else:
                request_id=uuid.uuid4().hex
                github("POST",WORKFLOW+"/dispatches",json={"ref":"main","inputs":{"request_id":request_id}})
                st.session_state["pending_scan"]={"request_id":request_id,"started":time.time()}
            st.session_state.pop("scan_message",None)
            st.rerun()
        except (requests.RequestException,ValueError,KeyError):
            st.error("Could not start the scanner. Check the GitHub token, permissions and workflow settings.")
    if right.button("Refresh latest list",disabled=bool(pending),use_container_width=True):
        try:
            refresh_snapshot()
            st.session_state["scan_message"]=("success","Latest published watchlist loaded.")
            st.rerun()
        except (requests.RequestException,ValueError,KeyError):
            st.error("Could not fetch the latest snapshot. The previous data is retained.")
    if pending:
        try:
            if pending.get("run_id"):
                run=github("GET",API+"/actions/runs/"+str(pending["run_id"])).json()
            else:
                run=next((r for r in recent_runs() if r.get("display_title")=="Dashboard scan "+pending["request_id"]),None)
                if run:
                    pending["run_id"]=run["id"]
                    st.session_state["pending_scan"]=pending
            if not run:
                st.info("Scan requested. Waiting for GitHub to register the run.")
            else:
                st.link_button("View this scan in GitHub","https://github.com/Akshay-84/nse-high-adr-screener/actions/runs/"+str(run["id"]))
                if run["status"]=="completed":
                    if run["conclusion"]=="success":
                        refresh_snapshot()
                        date=st.session_state["remote_snapshot"][1]["date"]
                        st.session_state["scan_message"]=("success",f"Scan completed. Watchlist loaded for {date}.")
                    else:
                        st.session_state["scan_message"]=("error","Scan did not succeed. Previous published watchlist retained.")
                    st.session_state.pop("pending_scan",None)
                    st.rerun()
                else:
                    st.info("Scanner status: "+run["status"].replace("_"," ").title()+" — checking automatically.")
            if time.time()-pending["started"]>7500:
                st.session_state.pop("pending_scan",None)
                st.session_state["scan_message"]=("warning","Stopped monitoring. Check GitHub for the run status, then refresh the latest list.")
                st.rerun()
        except (requests.RequestException,ValueError,KeyError):
            st.warning("Could not retrieve scan status or results. The app will retry while this page is open.")
        if st.button("Stop monitoring",key="stop_scan"):
            st.session_state.pop("pending_scan",None)
            st.session_state["scan_message"]=("warning","Monitoring stopped; the GitHub scan may still be running.")
            st.rerun()
    elif st.session_state.get("scan_message"):
        kind,msg=st.session_state["scan_message"]
        getattr(st,kind)(msg)

if mode=="End-of-day scanner":
    scanner_controls()


root=Path(__file__).resolve().parent
# Cloud reads the latest successful small snapshot committed by Actions.
# Local installs may continue to use the original data folder.
folders=[p for p in (root/"dashboard_data",root/"data") if (p/"momentum_all.csv").is_file() and (p/"momentum_breadth.json").is_file()]
snapshots=[]
if folders:
    data=max(folders,key=lambda p:json.loads((p/"momentum_breadth.json").read_text())["date"])
    snapshots.append((pd.read_csv(data/"momentum_all.csv"),json.loads((data/"momentum_breadth.json").read_text())))
if "remote_snapshot" in st.session_state:
    snapshots.append(st.session_state["remote_snapshot"])
if not snapshots:
    st.info("No published market snapshot yet. Check the daily GitHub Actions workflow.")
    st.link_button("Open scanner runs",RUNS_URL)
    st.stop()
# On the same date prefer the explicitly refreshed remote snapshot.
a,b=max(reversed(snapshots),key=lambda pair:pair[1]["date"])
if mode=="Live scanner":
    from live_app import render_live
    render_live(a,b)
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

t1,t2,t3=st.tabs(["Top 15","Explore candidates","IPO Base — ALDH / BLDH"])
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
with t3:
    st.subheader("IPO Base — guide-based screening")
    st.caption("Early listing bases above or below listing-day high. Daily OHLCV proxies; verify hourly and 15-minute charts.")
    if "IPOType" not in a or b.get("ipo_rule_version")!="guide-aldh-bldh-v1":
        st.info("Run Scanner to publish the new IPO rules.")
    else:
        i=a[a.IPOType.notna()].copy()
        left,right=st.columns(2)
        left.metric("IPO pattern candidates",len(i))
        right.metric("Qualified IPO bases",int(i.IPOQualified.eq(True).sum()))
        kind=st.selectbox("IPO setup",["All","ALDH","BLDH"])
        qualified_only=st.checkbox("Qualified only",value=True,key="ipo_qualified_only")
        if kind!="All": i=i[i.IPOType.eq(kind)]
        if qualified_only: i=i[i.IPOQualified.eq(True)]
        i=i.sort_values(["IPOScore","IPORisk"],ascending=[False,True])
        cols=["Symbol","IPOType","IPOListingDate","IPODays","IPOSessions","IPOPrice","IPOLDH","IPOADR","IPOADRPeriods","IPOPivot","IPOBabyHigh","IPOStop","IPORisk","IPOLDHRoomR","IPOBaseRange","IPODry","IPOContraction","IPOInside","IPOScore","IPOQualified","IPOReview"]
        if i.empty: st.info("No IPO candidates match these filters. Uncheck Qualified only to inspect near misses.")
        st.dataframe(i[cols],hide_index=True)
        watchlist_export(i,"ipo")
        st.download_button("Download IPO base results",i[cols].to_csv(index=False),"ipo_base_watchlist.csv","text/csv")
        st.caption("Defaults: listing age up to 90 days, at least 5 daily sessions, ADR at least 3% over available prior post-listing sessions (up to 20), price ≥ ₹50, average volume ≥ 2 lakh and turnover ≥ ₹5 crore. Large-cap or thematic exceptions, actual IPO status, intraday cheat entries and sector prioritization need chart/fundamental review. LDHRoomR is potential distance to listing-day resistance, not an exit target.")
st.caption("Research only: raw price data, proxy rules, catalyst verification and intraday confirmation required. No orders placed.")
