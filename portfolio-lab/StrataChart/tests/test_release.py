import tempfile
import unittest
from pathlib import Path
import pandas as pd
from stratachart.volatility_research import walk_forward_har_eval
from stratachart.journal import AppendOnlyJournal

class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.bars = pd.read_csv('data/synthetic_ohlcv_1h_3symbols.csv').query("symbol=='BTCUSDT'").reset_index(drop=True)

    def test_gap_and_future_perturbation(self):
        a,_ = walk_forward_har_eval(self.bars)
        for col in ['har_train_last_target_ms','mean_train_last_target_ms']:
            assert ((a.open_time_ms-a[col]) >= 25*3600000).all()
        self.bars.loc[self.bars.open_time_ms>=a.open_time_ms[0],'close'] *= 1.2
        b,_ = walk_forward_har_eval(self.bars)
        self.assertNotEqual(a.y_true_rv[0], b.y_true_rv[0])
        for col in a.filter(like='pred_'):
            self.assertEqual(a[col][0], b[col][0])

    def test_missing_hour(self):
        with self.assertRaises(ValueError):
            walk_forward_har_eval(self.bars.drop(index=7))

    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'log'
            path.write_bytes(b'0|unfinished')
            j = AppendOnlyJournal(path)
            j.append({'id':1})
            j.close()
            self.assertEqual(list(j.iter_valid()), [(0,{'id':1})])
