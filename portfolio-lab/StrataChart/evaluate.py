"""Rebuild offline metrics from the bundled hourly and trade fixtures."""
import json
from pathlib import Path
import pandas as pd
from stratachart.volatility_research import walk_forward_har_eval
from stratachart.journal import AppendOnlyJournal
from stratachart.bars_parity import aggregate_trades_to_ohlcv, verify_ohlcv_parity

def main():
    data = Path('data')
    bars = pd.read_csv(data/'synthetic_ohlcv_1h_3symbols.csv')
    runs, metrics = [], {}
    for symbol, frame in bars.groupby('symbol'):
        oos, scores = walk_forward_har_eval(frame)
        if oos.empty:
            raise ValueError(symbol)
        runs.append(oos.assign(symbol=symbol))
        metrics[symbol] = scores
    pd.concat(runs).to_csv(data/'volatility_walk_forward_oos.csv', index=False)
    trades = pd.read_csv(data/'synthetic_aggtrades_sample_10k.csv')
    agg = aggregate_trades_to_ohlcv(trades.to_dict('records'))
    # Independent pandas resampling of the same ticks, not exchange parity.
    ref = trades.sort_values(['trade_time_ms','agg_trade_id'])
    ref = ref.set_index(pd.to_datetime(ref.trade_time_ms,unit='ms'))
    grp = ref.resample('1h')
    hourly = grp.price.ohlc().assign(volume=grp.quantity.sum())
    hourly['open_time_ms'] = hourly.index.as_unit('ms').astype('int64')
    checks = dict(journal=AppendOnlyJournal(data/'sample_event_journal.ndjson').recover_index(),
                  ticks=len(trades), hourly_bars=len(bars), resample=verify_ohlcv_parity(agg,hourly))
    for name, obj in [('volatility_eval_summary',metrics),('checks',checks)]:
        (data/f'{name}.json').write_text(json.dumps(obj,indent=2,allow_nan=False))
    print(checks)
    for k,v in metrics.items():
        print(k,v['n_oos'],v['har_minus_ewma_qlike'])
if __name__ == '__main__':
    main()
