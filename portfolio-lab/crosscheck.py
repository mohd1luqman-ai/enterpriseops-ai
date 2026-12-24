"""Recompute every monthly prediction using a separate scikit-learn solver."""
import csv
import json
from pathlib import Path
import matplotlib
import numpy as np
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

def check():
    path = Path(matplotlib.get_data_path()) / 'sample_data' / 'Stocks.csv'
    with path.open() as stream:
        source = [r for r in csv.DictReader(line for line in stream if not line.startswith('#'))
                  if '1990' <= r['Date'][:4] <= '2021' and r['^GSPC']]
    with open('StrataChart/data/monthly_predictions.csv') as stream:
        rows = list(csv.DictReader(stream))
    saved = {(r['symbol'], r['month']): r for r in rows}
    assert len(saved) == len(rows) == 1056
    errors = []
    for symbol in ('^GSPC','^IXIC','IBM','MSFT'):
        p = np.array([float(r[symbol]) for r in source])
        returns = np.log(p[1:] / p[:-1]) ** 2
        windows = np.array([[returns[j-w:j].mean() for w in (1,3,12)]
                            for j in range(12, len(returns))])
        ewma = returns[0]
        for j in range(1,len(returns)):
            ewma = .94 * ewma + .06 * returns[j-1]
            if j < 119:
                continue
            model = make_pipeline(StandardScaler(), Ridge(alpha=5,solver='svd'))
            labels = returns[12:j]
            model.fit(windows[:j-12],labels)
            ridge = model.predict(windows[j-12:j-11])[0]
            reference = [returns[j], max(ridge, .05*labels.mean()), ewma, labels.mean(), returns[j-12:j].mean()]
            actual = saved[symbol, source[j+1]['Date'][:7]]
            observed = [float(actual[k]) for k in ('target','ridge','ewma','mean','trailing12')]
            errors.append(np.abs(np.subtract(observed,reference)))
    maximum = float(np.max(errors))
    if not np.isfinite(maximum) or maximum > 1e-10:
        raise ValueError(f'Unexpected absolute error: {maximum}')
    return {'monthly_targets':len(errors),'model_predictions':4*len(errors),'max_absolute_difference':maximum,
            'tolerance':1e-10, 'scope':'Same data and model specification, different implementation. No external reviewer.'}

if __name__=='__main__':
    print(json.dumps(check(),indent=2))
