import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"research"))
import one_brain_horizon_audit as a

def bars(n=100):
    return [dict(symbol="XAUUSDm",time=60*(i+1),open=100+i,
        high=101.2+i,low=99.8+i,close=100.9+i,spread=.1) for i in range(n)]

class HorizonTests(unittest.TestCase):
    def test_next_open_and_future_cost(self):
        data=bars()
        data[24]["spread"]=4.
        r=a.build_examples(data,3,.1)[0]
        self.assertEqual(r["t"],data[24]["time"])
        self.assertEqual(r["end"],data[27]["time"])
        self.assertAlmostEqual(r["y"],3/1.4)
        self.assertAlmostEqual(r["entry_cost"],.1/1.4+.1)
        self.assertAlmostEqual(r["cost"],4/1.4+.1)
    def test_gap_excluded(self):
        data=bars()
        data[25]["time"]+=15
        self.assertFalse(any(r["t"]==data[24]["time"] for r in a.build_examples(data,3,.1)))
    def test_purged_split(self):
        data=bars(400)
        cuts=a.boundaries(data)
        tr,va,te=a.split(a.build_examples(data,15,.1),cuts)
        self.assertLess(max(r["end"] for r in tr),min(r["t"] for r in va))
        self.assertLess(max(r["end"] for r in va),min(r["t"] for r in te))
if __name__=="__main__": unittest.main()
