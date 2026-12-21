"""Fremoverlogg: Yahoo-rapportdato for faste 30 US-aksjer (utvalg seed 1 fra scan_v02_2026-12-04). Én rad per ticker per kjøring."""
import pandas as pd, yfinance as yf, datetime as dt, warnings, os
warnings.filterwarnings('ignore')
H=os.path.dirname(os.path.abspath(__file__)); S=f'{H}/us30_sample.csv'; L=f'{H}/us30_yahoo_dates_log.csv'
if not os.path.exists(S):
    d=pd.read_csv(f'{H}/../results/scan_v02_2026-12-04.csv'); d=d[d.valid==True]
    d[d.market=='US'].sample(30,random_state=1)[['ticker']].to_csv(S,index=False)
now=dt.datetime.now().isoformat(timespec='seconds'); rows=[]
for t in pd.read_csv(S).ticker:
    r=dict(fetched=now,ticker=t,earn_date_1=None,earn_date_2=None,eps_avg=None,err=None)
    try:
        c=yf.Ticker(t).calendar or {}; ed=c.get('Earnings Date') or []
        r['earn_date_1']=str(ed[0]) if ed else None; r['earn_date_2']=str(ed[1]) if len(ed)>1 else None  # 2 datoer = Yahoo-intervall (anslått)
        r['eps_avg']=c.get('Earnings Average')
    except Exception as e: r['err']=repr(e)[:200]
    rows.append(r)
df=pd.DataFrame(rows); df.to_csv(L,mode='a',header=not os.path.exists(L),index=False)
print(len(df),'rader', df.earn_date_1.notna().sum(),'med dato', df.earn_date_2.notna().sum(),'med intervall')
