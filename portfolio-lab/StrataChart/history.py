"""Separate monthly variance benchmark. No live feeds, trade decisions or tuning."""
from pathlib import Path
import json
import hashlib
import matplotlib
import numpy as np
import pandas as pd
from stratachart.volatility_research import ridge_ols_fit, qlike_loss, block_bootstrap_ci

SOURCE = Path(matplotlib.get_data_path())/'sample_data/Stocks.csv'
SYMBOLS = ['^GSPC','^IXIC','IBM','MSFT']

def read_prices():
    data=pd.read_csv(SOURCE,comment='#',parse_dates=['Date']).set_index('Date')
    # The fixture also has empty plotting rows and a partial end month.
    sample=data.loc['1990':'2021', SYMBOLS].dropna(how='all')
    if not sample.index.equals(pd.date_range('1990-01','2021-12',freq='MS')) or not np.all(np.isfinite(sample)&(sample>0)):
        raise ValueError('Require one positive observation for every calendar month')
    return sample

def predict(p):
    rv=np.log(p).diff()**2
    X=pd.concat([rv.rolling(w).mean() for w in (1,3,12)],axis=1).shift(1)
    ewma=rv.ewm(alpha=.06,adjust=False).mean().shift(1)
    records=[]
    for i in range(120,len(p)):
        # Use only outcomes strictly before the target month.
        train=X.iloc[13:i].to_numpy()
        y=rv.iloc[13:i].to_numpy()
        beta=ridge_ols_fit(train,y,alpha=5.)
        forecast=(beta[0]+X.iloc[i].to_numpy()@beta[1:])
        records.append([p.index[i].strftime('%Y-%m'),rv.iloc[i],max(forecast,.05*y.mean()),ewma.iloc[i],y.mean(),X.iloc[i,2]])
    return pd.DataFrame(records,columns=['month','target','ridge','ewma','mean','trailing12'])

def main():
    df=read_prices()
    frames=[]
    results={}
    for ticker in SYMBOLS:
        out=predict(df[ticker])
        frames.append(out.assign(symbol=ticker))
        losses={k:qlike_loss(out.target.values,out[k].values) for k in out.columns[2:]}
        difference=losses['ridge']-losses['ewma']
        groups={}
        for key,mask in [('full',out.month>'1999'),('2000-2007',out.month<'2008'),('2008-2015',(out.month>='2008')&(out.month<'2016')),('2016-2021',out.month>='2016')]:
            groups[key]={k:round(float(v[mask].mean()),5) for k,v in losses.items()}
        groups['delta_95']=[round(float(x),5) for x in block_bootstrap_ci(difference,12,2000)]
        results[ticker]=groups
    all_rows=pd.concat(frames)
    all_rows.to_csv('data/monthly_predictions.csv',index=False)
    report=dict(rows=len(all_rows),source_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),results=results)
    Path('data/monthly.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print(len(all_rows),[(k,v['full'],v['delta_95']) for k,v in results.items()])
if __name__=='__main__':
    main()
