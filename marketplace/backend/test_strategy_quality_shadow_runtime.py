import unittest
from unittest.mock import patch
import strategy_quality_shadow_runtime as shadow
from test_strategy_quality_v4 import candles

class RuntimeTests(unittest.TestCase):
    def test_demo_owner_only_and_isolation(self):
        rows=candles(120)
        bar=rows[-1]["time"]
        args=("test-client","FX Vol 20","PERIOD_M1",bar,rows,{},{},{},{},{"decision":"WAIT"})
        self.assertFalse(shadow.submit(*args,owner=False,trade_mode="DEMO"))
        self.assertFalse(shadow.submit(*args,owner=True,trade_mode="REAL"))
        self.assertFalse(shadow.submit(*args,owner=True,trade_mode="UNKNOWN"))
        fake={"decision":"BUY","strategy_id":1,"combination_id":1,"confidence":.5,
              "vol20_specialist_shadow":{"execution_authorized":False,"reason":"MARKET_OR_PRICE_BASIS_MISMATCH"}}
        with patch.object(shadow,"evaluate_market",return_value=fake) as fn:
            self.assertTrue(shadow.submit(*args,owner=True,trade_mode="DEMO"))
            shadow.QUEUE.join()
            self.assertFalse(shadow.submit(*args,owner=True,trade_mode="DEMO"))
            self.assertEqual(fn.call_count,1)
        report=shadow.latest("test-client","FX Vol 20",bar)
        self.assertEqual(report["status"],"READY")
        self.assertEqual(report["baseline"]["decision"],"WAIT")
        self.assertEqual(report["candidate"]["decision"],"BUY")
        self.assertFalse(report["execution_authorized"])
        self.assertEqual(shadow.latest("other","FX Vol 20",bar)["status"],"NO_CURRENT_RESULT")
        self.assertEqual(shadow.latest("test-client","BTCUSD",bar)["status"],"NO_CURRENT_RESULT")
        self.assertEqual(shadow.latest("test-client","FX Vol 20",bar+60)["status"],"NO_CURRENT_RESULT")

if __name__=="__main__":
    unittest.main()
