import argparse, io, sqlite3, zipfile, time, logging
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import pandas as pd
import requests

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data'
DATA.mkdir(exist_ok=True)
BASE='https://nsearchives.nseindia.com'
S=requests.Session()
S.headers.update({'User-Agent':'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36','Accept':'application/zip,text/csv,*/*'})

def get(url):
    for i in range(3):
        try:
            r=S.get(url,timeout=30)
            if r.status_code==404: return None
            r.raise_for_status()
            return r.content
        except requests.RequestException:
            if i==2: raise
            time.sleep(2**i)

def db():
    c=sqlite3.connect(DATA/'market.sqlite')
    c.execute('CREATE TABLE IF NOT EXISTS bars (date TEXT,symbol TEXT,open REAL,high REAL,low REAL,close REAL,volume REAL,turnover REAL,prev REAL,delivery REAL,PRIMARY KEY(date,symbol))')
    c.execute('CREATE TABLE IF NOT EXISTS sessions(date TEXT PRIMARY KEY)')
    return c

def parse(raw,day):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if n.lower().endswith('.csv')]
        if not names: raise ValueError('Bhavcopy ZIP has no CSV')
        f=pd.read_csv(z.open(names[0]))
    f.columns=f.columns.str.strip()
    required={'TradDt','TckrSymb','SctySrs','OpnPric','HghPric','LwPric','ClsPric','TtlTradgVol','TtlTrfVal','PrvsClsgPric'}
    if not required.issubset(f.columns): raise ValueError(f'Bhavcopy missing fields: {required-set(f.columns)}')
    f=f[f.SctySrs.astype(str).str.strip().eq('EQ')].rename(columns={'TradDt':'date','TckrSymb':'symbol','OpnPric':'open','HghPric':'high','LwPric':'low','ClsPric':'close','TtlTradgVol':'volume','TtlTrfVal':'turnover','PrvsClsgPric':'prev'})
    f['date']=pd.to_datetime(f.date,format='mixed',dayfirst=False).dt.strftime('%Y-%m-%d')
    if len(f)<100 or not f.date.eq(day).all(): raise ValueError('Unexpected row count or trading date')
    cols=['date','symbol','open','high','low','close','volume','turnover','prev']
    f=f[cols].copy()
    f['delivery']=None
    for k in cols[2:]: f[k]=pd.to_numeric(f[k],errors='coerce')
    return f.dropna(subset=['open','high','low','close','volume']).query('low > 0 and high >= low and close > 0').drop_duplicates(['date','symbol'])

def universe():
    raw=get('https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv')
    if raw is None: raise RuntimeError('Nifty 500 constituents returned HTTP 404')
    f=pd.read_csv(io.BytesIO(raw))
    if 'Symbol' not in f.columns or not 450<=len(f)<=550: raise ValueError('Unexpected Nifty 500 constituent format')
    f['Symbol']=f.Symbol.astype(str).str.strip()
    if f.Symbol.duplicated().any(): raise ValueError('Duplicate constituent symbols')
    (DATA/'universe.csv').write_bytes(f.to_csv(index=False).encode())

def metrics(g):
    g=g.sort_values('date')
    p=g.close; h=g.high; l=g.low; v=g.volume
    r=(h/l-1)*100
    a=r.shift().rolling(20).mean()
    prev=p.shift()
    tr=pd.concat([h-l,(h-prev).abs(),(l-prev).abs()],axis=1).max(axis=1)
    e20=p.ewm(span=20,adjust=False,min_periods=20).mean()
    e50=p.ewm(span=50,adjust=False,min_periods=50).mean()
    e200=p.ewm(span=200,adjust=False,min_periods=200).mean()
    rng=h-l
    gap=(g.prev/prev-1).abs().gt(.02)
    out=pd.DataFrame({
       'Date':g.date,'Price':p,
       'ADR5':r.shift().rolling(5).mean(),
       'ADR10':r.shift().rolling(10).mean(),
       'ADR20':a,'ADR60':r.shift().rolling(60).mean(),
       'RVOL':v/v.shift().rolling(20).mean(),
       'Expansion':r.shift().rolling(5).mean()/a,
       'Consumed':100*r/a,
       'High52 distance':100*(p/h.rolling(252).max()-1),
       'Low52 distance':100*(p/l.rolling(252).min()-1),
       'Avg volume':v.shift().rolling(20).mean(),
       'Turnover Cr':g.turnover.shift().rolling(20).mean()/1e7,
       'ATR%':100*tr.ewm(alpha=1/14,adjust=False,min_periods=14).mean()/p,
       'EMA20':e20,'EMA50':e50,'EMA200':e200,
       'Change%':100*(p/g.prev-1),
       'Delivery%':g.delivery,
       'Delivery spike':g.delivery/g.delivery.shift().rolling(20,min_periods=10).mean(),
       'NR4':rng.eq(rng.rolling(4).min()),
       'NR7':rng.eq(rng.rolling(7).min()),
       'Inside day':(h<h.shift())&(l>l.shift()),
       'VCP proxy':(r.rolling(5).mean()<r.rolling(20).mean()*.7)&(v.rolling(5).mean()<v.rolling(20).mean()),
       'Action warning':gap.rolling(252,min_periods=1).max().astype(bool)
    })
    out['Trend']='Neutral'
    out.loc[(p>e20)&(e20>e50),'Trend']='Bullish'
    out.loc[(p<e20)&(e20<e50),'Trend']='Bearish'
    return out.iloc[-1].to_dict()

def scan():
    c=db()
    f=pd.read_sql_query('SELECT * FROM bars ORDER BY date',c)
    c.close()
    u=pd.read_csv(DATA/'universe.csv')
    f=f[f.symbol.isin(u.Symbol)]
    rows=[]
    for s,g in f.groupby('symbol'):
        if len(g)>=21: rows.append({'Symbol':s,**metrics(g)})
    if not rows: raise RuntimeError('Insufficient history for Nifty 500 screen')
    out=pd.DataFrame(rows)
    out['Stale']=out.Date.ne(out.Date.max())
    out['Qualified']=(out.ADR20>=3)&(out.Price>=50)&(out['Avg volume']>=200000)&(out['Turnover Cr']>=5)&~out.Stale
    out=out.sort_values('ADR20',ascending=False)
    out.to_csv(DATA/'results.csv',index=False)
    out[out.Qualified].to_csv(DATA/'watchlist.csv',index=False)
    return out

def sync(years=2):
    now=datetime.now(ZoneInfo('Asia/Kolkata'))
    end=now.date() if now.hour>=18 else now.date()-timedelta(days=1)
    c=db()
    done={r[0] for r in c.execute('SELECT date FROM sessions')}
    errors=[]
    try: universe()
    except Exception as e:
        logging.warning('Universe refresh: %s',e)
        if not (DATA/'universe.csv').exists(): raise
    for d in pd.date_range(end-pd.DateOffset(years=years),end):
        if d.weekday()>=5: continue
        day=d.strftime('%Y-%m-%d')
        if day in done: continue
        try:
            raw=get(f'{BASE}/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip')
            if raw is None: continue
            f=parse(raw,day)
            try:
                extra=get(f'{BASE}/products/content/sec_bhavdata_full_{d:%d%m%Y}.csv')
                if extra:
                    x=pd.read_csv(io.BytesIO(extra))
                    x.columns=x.columns.str.strip()
                    x=x[x.SERIES.str.strip().eq('EQ')]
                    assert pd.to_datetime(x.DATE1.str.strip(),dayfirst=True).dt.strftime('%Y-%m-%d').eq(day).all()
                    f['delivery']=f.symbol.map(x.set_index('SYMBOL').DELIV_PER.pipe(pd.to_numeric,errors='coerce'))
            except Exception as e: logging.warning('Delivery %s: %s',day,e)
            with c:
                c.executemany('INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?,?)',f.astype(object).where(pd.notna(f),None).itertuples(index=False,name=None))
                c.execute('INSERT INTO sessions VALUES (?)',(day,))
        except Exception as e:
            errors.append(day)
            logging.warning('%s: %s',day,e)
        time.sleep(.35)
    c.close()
    scan()
    if errors:
        (DATA/'failed_dates.txt').write_text('\n'.join(errors)+'\n')
        raise RuntimeError(f'{len(errors)} transient downloads failed; rerun to recover')
    (DATA/'failed_dates.txt').unlink(missing_ok=True)
    print('NSE update and screen complete.')

if __name__=='__main__':
    logging.basicConfig(level=logging.INFO)
    p=argparse.ArgumentParser()
    p.add_argument('--years',type=int,default=2)
    p.add_argument('--scan-only',action='store_true')
    a=p.parse_args()
    scan() if a.scan_only else sync(a.years)
