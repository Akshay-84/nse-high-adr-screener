"""V4 EOD momentum research scanner. No orders; raw NSE prices."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import engine
from ipo_base import ipo_base, MAX_AGE_DAYS

def features(g):
    g=g.sort_values('date').reset_index(drop=True)
    c,h,l,v,o=[g[k] for k in ('close','high','low','volume','open')]
    p=c.iloc[-1]; prev=c.iloc[-2]; r=100*(h/l-1)
    adr=r.iloc[-21:-1].mean()
    avg=v.iloc[-21:-1].mean()
    if avg<=0 or adr<=0: return None
    ema=lambda n:c.ewm(span=n,adjust=False,min_periods=n).mean()
    e10,e20,e50=ema(10),ema(20),ema(50)
    ret=lambda n:100*(p/c.iloc[-n-1]-1) if len(c)>n else np.nan
    span=lambda a,b:100*(h.iloc[a:b].max()/l.iloc[a:b].min()-1)
    prior=h.iloc[-21:-1].max(); base=h.iloc[-5:].max()
    tight=span(-5,None); wide=span(-20,None)
    dry=v.iloc[-5:].mean()/avg
    gain=100*(p/prev-1); gap=100*(o.iloc[-1]/prev-1)
    rvol=v.iloc[-1]/avg
    rally=100*(h.iloc[-65:-5].max()/l.iloc[-65:-5].min()-1) if len(g)>=65 else np.nan
    trend=p>e20.iloc[-1] and e20.iloc[-1]>e20.iloc[-6]
    near=p>=.96*base
    contractions=[span(-30,-20),span(-20,-10),span(-10,None)] if len(g)>=30 else [np.nan]*3
    vcp=contractions[0]>contractions[1]>contractions[2] and dry<.8 and tight<=wide*.65
    support=l.iloc[-21:-1].min()
    warnings=(g.prev/c.shift()-1).abs().iloc[-126:].gt(.02).any()
    return dict(Symbol=g.symbol.iloc[-1],Date=g.date.iloc[-1],Price=p,ADR20=adr,RVOL20=rvol,Change=gain,Gap=gap,AvgVolume=avg,TurnoverCr=g.turnover.iloc[-21:-1].mean()/1e7,Return21=ret(21),Return63=ret(63),Return126=ret(126),EMA10=e10.iloc[-1],EMA20=e20.iloc[-1],EMA50=e50.iloc[-1],Above50=p>c.rolling(50).mean().iloc[-1] if len(g)>=50 else np.nan,Trend=trend,PriorRally=rally,Tight5=tight,Range20=wide,VolumeDry=dry,VCP=vcp,NearPivot=near,PriorHigh20=prior,BaseHigh5=base,BaseLow5=l.iloc[-5:].min(),DayLow=l.iloc[-1],DayHigh=h.iloc[-1],Burst=gain>=4 and rvol>=1.5 and v.iloc[-1]>v.iloc[-2] and not (c.diff().iloc[-4:-1]>0).all(),EP=gap>=5 and rvol>=3 and p>o.iloc[-1],Pullback=trend and p>=e20.iloc[-1] and p<=1.05*e20.iloc[-1] and dry<=.8 and rally>=25,Reversal=p>e20.iloc[-1] and prev<=e20.iloc[-2] and gain>0 and rvol>=1.2,Bounce=l.iloc[-1]<=1.03*support and p>o.iloc[-1] and gain>0,ActionWarning=warnings)

def scan():
    data=engine.DATA
    for name in ('momentum_watchlist.csv','momentum_all.csv','momentum_breadth.json'):
        (data/name).unlink(missing_ok=True)
    with engine.db() as db:
        bars=pd.read_sql_query('SELECT * FROM bars ORDER BY date',db)
    if bars.empty: raise RuntimeError('No NSE bars')
    latest=bars.date.max()
    u=pd.read_csv(data/'universe.csv')
    universe=set(u.Symbol)
    # Official security master listing dates, not first observed trade dates.
    listing={}
    try:
        import io
        raw=engine.get('https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv')
        master=pd.read_csv(io.BytesIO(raw))
        master.columns=master.columns.str.strip()
        listing=pd.to_datetime(master['DATE OF LISTING'],dayfirst=True,errors='coerce').set_axis(master.SYMBOL.str.strip()).to_dict()
    except Exception as exc:
        print('IPO dates unavailable:',exc)
    asof=pd.Timestamp(latest)
    ipo={s for s,d in listing.items() if pd.notna(d) and 0<=(asof-d).days<=730}
    rows=[]
    ipo_rows=[]
    for s,g in bars[bars.symbol.isin(universe|ipo)].groupby('symbol'):
        if s in ipo:
            candidate=ipo_base(g,listing[s],latest)
            if candidate is not None: ipo_rows.append(candidate)
        if len(g)>=22 and g.date.iloc[-1]==latest:
            f=features(g)
            if f is not None:
                f['IPO']=s in ipo; f['Nifty500']=s in universe; rows.append(f)
    if not rows: raise RuntimeError('Insufficient history')
    a=pd.DataFrame(rows)
    b=a[a.Nifty500]
    coverage=len(b)/len(universe)
    if coverage<.90: raise RuntimeError('Nifty 500 coverage below 90%')
    advancing=float((b.Change>0).mean()*100)
    breadth=dict(date=latest,coverage=coverage,advancing_pct=advancing,above50_pct=float(b.Above50.dropna().mean()*100),ipo_dates_available=bool(listing))
    a['RS']=a[['Return21','Return63','Return126']].rank(pct=True).mean(axis=1)*100
    output=[]
    for _,r in a.iterrows():
        setups=[]
        if r.PriorRally>=30 and r.RS>=70 and r.Trend and r.Tight5<=10 and r.NearPivot and r.VolumeDry<=.85: setups.append('Five-star proxy')
        if r.VCP and r.Trend and r.NearPivot: setups.append('VCP proxy')
        if r.EP: setups.append('EP candidate: verify catalyst')
        if r.Burst: setups.append('Momentum burst')
        if r.Pullback: setups.append('Low-volume pullback')
        if r.Reversal: setups.append('Trend reversal')
        if r.Bounce: setups.append('Support bounce')
        triggered=r.EP or r.Burst
        trigger=r.DayHigh if triggered else r.BaseHigh5
        stop=r.DayLow if triggered else r.BaseLow5
        risk=100*(trigger-stop)/trigger
        score=10*(r.ADR20>=3)+15*(r.RS>=70)+15*(r.PriorRally>=30)+20*(r.Tight5<=10)+15*(r.VolumeDry<=.8)+10*bool(r.Trend)+10*(0<risk<=r.ADR20)+5*(advancing>=50)
        # Expansion strategies get a separate ranking so they are not penalised for expansion volume.
        if triggered: score=max(score,40+20*(r.RVOL20>=2)+15*(r.RS>=70)+15*(0<risk<=r.ADR20)+10*(advancing>=50))
        qualified=bool(setups and r.ADR20>=3 and r.Price>=50 and r.AvgVolume>=200000 and r.TurnoverCr>=5 and not r.ActionWarning and 0<risk<=r.ADR20 and score>=60)
        output.append({**r.to_dict(),'Setups':'; '.join(setups),'Trigger':trigger,'Invalidation':stop,'RiskPct':risk,'Score':score,'Qualified':qualified})
    out=pd.DataFrame(output)
    ipo_columns=['Symbol','Date','IPOType','IPOListingDate','IPODays','IPOSessions','IPOLDH','IPOPrice','IPOADR','IPOADRPeriods','IPOAvgVolume','IPOTurnoverCr','IPODry','IPOBaseRange','IPOContraction','IPOInside','IPOPivot','IPOBabyHigh','IPOStop','IPORisk','IPOLDHRoomR','IPOScore','IPOQualified','IPOReview','IPOChartReview']
    ip=pd.DataFrame(ipo_rows,columns=ipo_columns)
    out=out.merge(ip,on=['Symbol','Date'],how='outer')
    out['IPOQualified']=out.IPOQualified.eq(True)
    out['Qualified']=out.Qualified.eq(True)
    for i,r in out[out.IPOType.notna()].iterrows():
        label='IPO base - '+r.IPOType
        existing=r.Setups if isinstance(r.Setups,str) else ''
        out.at[i,'Setups']='; '.join(filter(None,[existing,label]))
        out.at[i,'IPO']=True
        if pd.isna(r.Price):
            for k,source in [('Price','IPOPrice'),('ADR20','IPOADR'),('AvgVolume','IPOAvgVolume'),('TurnoverCr','IPOTurnoverCr')]:
                out.at[i,k]=r[source]
            out.at[i,'Nifty500']=r.Symbol in universe
        if r.IPOQualified and not r.Qualified or not existing:
            for k,source in [('Trigger','IPOPivot'),('Invalidation','IPOStop'),('RiskPct','IPORisk'),('Score','IPOScore')]:
                out.at[i,k]=r[source]
        out.at[i,'Qualified']=bool(r.Qualified or r.IPOQualified)
    out=out.sort_values(['Score','RS','ADR20'],ascending=False)
    breadth['ipo_rule_version']='guide-aldh-bldh-v1'
    breadth['ipo_age_limit']=MAX_AGE_DAYS
    breadth['ipo_candidates']=len(ip)
    breadth['ipo_qualified']=int(out.IPOQualified.sum())
    print('IPO GUIDE RESULTS', latest, 'candidates',len(ip),'qualified',breadth['ipo_qualified'])
    print(ip[['Symbol','IPOType','IPODays','IPOPrice','IPOLDH','IPOADR','IPOPivot','IPOStop','IPORisk','IPOScore','IPOQualified','IPOReview']].to_string(index=False))
    out.to_csv(data/'momentum_all.csv',index=False)
    watch=out[out.Qualified].head(15)
    watch.to_csv(data/'momentum_watchlist.csv',index=False)
    (data/'momentum_breadth.json').write_text(json.dumps(breadth,indent=2))
    print('V4 market date:',latest,'coverage:',coverage,'advancing:',advancing)
    print(watch[['Symbol','Price','ADR20','RVOL20','Setups','Score','Trigger','Invalidation']].to_string(index=False))
    return watch

if __name__=='__main__':
    scan()
