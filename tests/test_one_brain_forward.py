import os
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace/backend"))
import one_brain_forward as forward
import one_brain_v4 as brain

def candles(start=0,n=1500):
    import math
    rows=[]
    for symbol,base in (("XAUUSD",2000.),("BTCUSDm",30000.)):
        price=base
        for i in range(n):
            close=price+.1+.025*math.sin(i/11)
            rows.append(dict(symbol=symbol,time=start+60*(i+1),open=price,
                             high=close+.13,low=price-.13,close=close,spread=.01))
            price=close
    return rows

class ForwardTests(unittest.TestCase):
    def test_purge_entire_feature_window(self):
        rows=candles(n=200)
        fresh=forward.forward_rows(rows,{"research_end_unix":6000,
            "broker_symbols":["XAUUSD","BTCUSDM"],"extra_cost_atr":.05})
        self.assertTrue(fresh)
        self.assertTrue(all(r["t"]-23*60>6000 for r in fresh))
    def test_broker_scope(self):
        with self.assertRaises(ValueError):
            forward.forward_rows(candles(n=100),{"research_end_unix":0,
                "broker_symbols":["XAUUSDM","BTCUSDM"],"extra_cost_atr":.05})
    @unittest.skipUnless(os.getenv("ALZOOL_TEST_MODEL_FIT")=="1","actual model fit")
    def test_frozen_model_forward_no_overlap(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/"candidate"
            rows=candles()
            m=brain.train(rows,folder)
            self.assertTrue(m["qualified"])
            self.assertEqual(forward.evaluate(rows,folder)["status"],"WAITING_FOR_UNSEEN_DATA")
            report=forward.evaluate(candles(start=1500*60,n=240),folder)
            self.assertIn(report["status"],("POSITIVE_FORWARD_RESEARCH","FORWARD_NOT_QUALIFIED"))
            self.assertFalse(report["execution_authorized"])
            self.assertFalse(report["auto_promotion"])
            self.assertGreaterEqual(report["samples"]["BTCUSD"],80)
            self.assertGreaterEqual(report["prediction_ms"]["p95"],0)
if __name__=="__main__": unittest.main()
