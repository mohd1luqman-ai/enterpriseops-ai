import unittest
import numpy as np
from history import read_prices,predict

class HistoricalTests(unittest.TestCase):
    def test_sample(self):
        self.assertEqual(read_prices().shape,(384,4))
    def test_future_does_not_change_forecast(self):
        p=read_prices()['^GSPC'].copy()
        original=predict(p)
        p.iloc[240:]*=1.2
        revised=predict(p)
        np.testing.assert_allclose(original.iloc[:121,2:],revised.iloc[:121,2:])
        self.assertNotEqual(original.target.iloc[120],revised.target.iloc[120])
    def test_labels(self):
        p=read_prices()['IBM']
        df=predict(p)
        np.testing.assert_allclose(df.target,np.log(p).diff().iloc[120:]**2)
        self.assertTrue((df.iloc[:,2:]>0).all().all())
