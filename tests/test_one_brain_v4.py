import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace/backend"))
import one_brain_v4 as brain

def candles(n=300,symbol="BTCUSDm",base=100.):
    return [dict(symbol=symbol,time=60*(i+1),open=base+i*.1,
                 high=base+i*.1+.3,low=base+i*.1-.2,
                 close=base+i*.1+.1,spread=.01) for i in range(n)]

class OneBrainTests(unittest.TestCase):
    def test_both_markets_same_schema(self):
        for symbol in ("BTCUSDm","XAUUSD"):
            rows=candles(symbol=symbol)
            x,atr=brain.features(rows,symbol,.01)
            self.assertEqual(len(x),len(brain.FEATURES))
            self.assertGreater(atr,0)
            self.assertEqual(x[0],float(symbol.startswith("BTC")))
    def test_gap_rejected(self):
        rows=candles(24)
        rows[-1]["time"]+=60
        with self.assertRaises(ValueError):
            brain.features(rows,"BTCUSDm",.01)
    def test_market_rejected(self):
        with self.assertRaises(ValueError):
            brain.features(candles(),"BTCUSDT",.01)
    def test_cost_before_entry(self):
        self.assertEqual(brain.direction(.5,.1),"BUY")
        self.assertEqual(brain.direction(-.5,.1),"SELL")
        self.assertEqual(brain.direction(.5,.4),"WAIT")
    def test_future_spread_not_used_for_signal(self):
        row={"market":"BTCUSD","symbol":"BTCUSDm","t":1,"end":181,
             "y":.6,"cost":1.,"entry_cost":.1}
        m=brain.metrics([row],[.5])["BTCUSD"]
        self.assertEqual(m["trades"],1)
        self.assertLess(m["mean_net_atr_proxy"],0)
    def test_split_purges_future_labels(self):
        rows=brain.examples(candles(400)+candles(400,"XAUUSD",200.))
        a,b,c=brain.chronological_split(rows)
        self.assertLess(max(r["end"] for r in a),min(r["t"] for r in b))
        self.assertLess(max(r["end"] for r in b),min(r["t"] for r in c))
        self.assertEqual({r["market"] for r in a},{"BTCUSD","XAUUSD"})
    def test_no_opposite_or_third_position(self):
        p={"symbol":"BTCUSDm","type":0}
        self.assertEqual(brain.proposal(-1,.1,[p],"BTCUSDm")["action"],"EXIT_REVIEW")
        self.assertEqual(brain.proposal(1,.1,[p,p],"BTCUSDm")["action"],"HOLD")
        self.assertFalse(brain.proposal(1,.1,[],"BTCUSDm")["execution_authorized"])
    def test_cross_market_and_mixed_hold(self):
        p={"symbol":"BTCUSDm","type":0}
        q={"symbol":"XAUUSD","type":1}
        self.assertEqual(brain.proposal(1,.1,[p,q],"BTCUSDm")["action"],"HOLD_MIXED_EXPOSURE")
    def test_disabled_default(self):
        with patch.dict(os.environ,{"ALZOOL_ONE_BRAIN_MODEL":""}):
            r=brain.shadow_report({},{"symbol":"BTCUSDm"},0)
        self.assertEqual(r["status"],"DISABLED")
        self.assertFalse(r["execution_authorized"])

    @unittest.skipUnless(os.getenv("ALZOOL_TEST_MODEL_FIT")=="1","optional actual CatBoost fit")
    def test_model_fit_and_reload(self):
        import math
        import tempfile
        from catboost import CatBoostRegressor
        rows=[]
        for symbol,base in (("XAUUSD",2000.),("BTCUSDm",30000.)):
            price=base
            for i in range(1500):
                close=price+.10+.025*math.sin(i/11)
                rows.append(dict(symbol=symbol,time=60*(i+1),open=price,
                    high=close+.13,low=price-.13,close=close,spread=.01))
                price=close
        with tempfile.TemporaryDirectory() as tmp:
            target=Path(tmp)/"qualified"
            m=brain.train(rows,target)
            self.assertTrue(m["qualified"],m)
            self.assertFalse(m["execution_authorized"])
            model=CatBoostRegressor()
            model.load_model(str(target/"model.cbm"))
            x,_=brain.features(rows[-24:],"BTCUSDm",.01)
            self.assertGreater(float(model.predict([x])[0]),.15)

    def test_basket_profit_protection_and_reset(self):
        p={"symbol":"BTCUSDm","type":0,"ticket":1,"profit":20,"swap":0}
        item={"client_id":"test-peak","symbol":"BTCUSDm","positions":[p]}
        self.assertEqual(brain.basket_review(item,1,.1,100)["action"],"ADD_ON_REVIEW")
        p["profit"]=12
        report=brain.basket_review(item,1,.1,101)
        self.assertEqual(report["action"],"PROFIT_PROTECTION_REVIEW")
        self.assertEqual(report["peak_cash"],20)
        self.assertFalse(report["execution_authorized"])
        item["positions"]=[]
        brain.basket_review(item,1,.1,102)
        item["positions"]=[p]
        self.assertEqual(brain.basket_review(item,1,.1,103)["peak_cash"],12)
    def test_basket_recovery_and_loss_exit(self):
        p={"symbol":"XAUUSD","type":1,"ticket":2,"profit":-5,"swap":0}
        item={"client_id":"test-loss","symbol":"XAUUSD","positions":[p]}
        self.assertEqual(brain.basket_review(item,-1,.1,100)["action"],"RECOVERY_COOLING_REVIEW")
        self.assertEqual(brain.basket_review(item,1,.1,101)["action"],"LOSS_EXIT_REVIEW")
    def test_basket_unknown_cost_data(self):
        p={"symbol":"XAUUSD","type":1,"ticket":3}
        item={"client_id":"test-unknown","symbol":"XAUUSD","positions":[p]}
        self.assertIsNone(brain.basket_review(item,-1,.1,100)["floating_cash"])

if __name__=="__main__": unittest.main()
