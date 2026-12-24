from unittest import TestCase
from stress import engine,cases
import json
from pathlib import Path
from gate import score,calibrate

class StressTests(TestCase):
    def test_separation(self):
        known={q.casefold() for f in ['check','challenge'] for q,k in json.loads(Path('data/'+f+'.json').read_text())}
        new={q.casefold() for q,k in cases()}
        self.assertFalse(new & known)
        self.assertEqual(len(new),120)
    def test_coverage(self):
        ids={book['sop_id'] for book in engine().runbooks}
        labels=[k for q,k in cases()]
        self.assertEqual(set(labels),ids|{None})
        self.assertTrue(all(labels.count(k)==6 for k in ids))
        self.assertEqual(labels.count(None),24)
    def test_calibrate(self):
        rows=[('supported','A','A',.4),('unrelated',None,'A',.15)]
        self.assertEqual(score(rows,calibrate(rows))['balanced'],1)
