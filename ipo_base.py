"""IPO base guide: daily OHLCV approximations, not intraday confirmations."""
import numpy as np
import pandas as pd

# Operational defaults, not numerical rules specified by the guide.
MAX_AGE_DAYS=90
MIN_ADR=3.0

def ipo_base(g, listing_date, asof):
    g=g.sort_values('date').reset_index(drop=True)
    if pd.isna(listing_date): return None
    age=(pd.Timestamp(asof)-pd.Timestamp(listing_date)).days
    if not 0<=age<=MAX_AGE_DAYS or len(g)<5: return None
    if pd.Timestamp(g.date.iloc[0])!=pd.Timestamp(listing_date) or g.date.iloc[-1]!=asof: return None
    # Never substitute first cached bar for the official listing day.
    h,l,c,v,o=[g[k].astype(float) for k in ('high','low','close','volume','open')]
    if (l<=0).any() or (c<=0).any() or not np.isfinite(g[['open','high','low','close','volume']]).all().all(): return None
    ldh=float(h.iloc[0]); price=float(c.iloc[-1])
    # Exclude unusually volatile listing day and signal day from averages.
    hist=g.iloc[max(1,len(g)-21):-1]
    adr=float((100*(hist.high/hist.low-1)).mean())
    avgvol=float(hist.volume.mean())
    turnover=float(hist.turnover.mean()/1e7)
    if not np.isfinite([adr,avgvol,turnover]).all() or adr<=0 or avgvol<=0: return None
    action_warning=bool((g.prev/c.shift()-1).abs().gt(.02).any())
    # Last three sessions represent the right-side base; preceding sessions provide comparison.
    base=g.iloc[-3:]
    earlier=g.iloc[1:-3]
    if earlier.empty: return None
    top=float(base.high.max()); bottom=float(base.low.min())
    base_range=100*(top/bottom-1)
    recent_adr=float((100*(base.high/base.low-1)).mean())
    previous_adr=float((100*(earlier.high/earlier.low-1)).mean())
    dry=float(base.volume.mean()/earlier.volume.mean()) if earlier.volume.mean()>0 else np.inf
    inside=bool(h.iloc[-1]<=h.iloc[-2] and l.iloc[-1]>=l.iloc[-2] and (h.iloc[-1]<h.iloc[-2] or l.iloc[-1]>l.iloc[-2]))
    contraction=recent_adr<=.8*previous_adr
    tight=base_range<=min(12,2.5*adr)
    # Require the whole base on the relevant side of listing-day resistance.
    if bottom>=ldh and (c.iloc[1:]>ldh).sum()>=3:
        kind='ALDH'
    elif top<=ldh:
        kind='BLDH'
    else:
        return None
    # Right-side recovery: close in upper half of base and not far from resistance.
    near=price>=top*.95 and price>=(top+bottom)/2
    rising_lows=bool(l.iloc[-1]>=l.iloc[-2])
    if not (tight and near and (contraction or inside) and (rising_lows or inside)): return None
    # For BLDH, an early pivot must leave room to the listing-day high.
    pivot=float(h.iloc[-2] if inside else top)
    stop=float(l.iloc[-1])
    risk=100*(pivot-stop)/pivot
    ldh_room=(ldh-pivot)/(pivot-stop) if kind=='BLDH' and pivot>stop else np.nan
    # Erratic candles proxy: extreme latest range or multiple large gaps, excluding listing.
    gap=(o/c.shift()-1).abs()*100
    erratic=bool((100*(h.iloc[-3:]/l.iloc[-3:]-1)>2.5*adr).any() or (gap.iloc[-3:]>2*adr).sum()>=2)
    qualified=bool(adr>=MIN_ADR and price>=50 and avgvol>=200000 and turnover>=5 and not action_warning and not erratic and 0<risk<=adr and dry<=1.0)
    # A score describes pattern quality, not forecast odds.
    score=int(20*tight+20*contraction+15*inside+15*(dry<=.8)+10*rising_lows+10*(0<risk<=adr)+10*(adr>=MIN_ADR))
    reasons=[]
    if adr<MIN_ADR: reasons.append('ADR below 3%')
    if price<50 or avgvol<200000 or turnover<5: reasons.append('Liquidity/price filter')
    if action_warning: reasons.append('Corporate action warning')
    if erratic: reasons.append('Erratic price action')
    if not 0<risk<=adr: reasons.append('Stop distance')
    if dry>1: reasons.append('Volume not contracting')
    return dict(Symbol=g.symbol.iloc[-1],Date=asof,IPOType=kind,IPOListingDate=str(pd.Timestamp(listing_date).date()),IPODays=age,IPOSessions=len(g),IPOLDH=ldh,IPOPrice=price,IPOADR=adr,IPOADRPeriods=len(hist),IPOAvgVolume=avgvol,IPOTurnoverCr=turnover,IPODry=dry,IPOBaseRange=base_range,IPOContraction=bool(contraction),IPOInside=inside,IPOPivot=pivot,IPOBabyHigh=float(h.iloc[-1]) if inside else np.nan,IPOStop=stop,IPORisk=risk,IPOLDHRoomR=ldh_room,IPOScore=score,IPOQualified=qualified,IPOReview='; '.join(reasons) if reasons else 'Check hourly/15m, sector and size',IPOChartReview='Daily candidate only; verify hourly/15m, sector/theme and market cap')

