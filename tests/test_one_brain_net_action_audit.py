import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"research"))
import one_brain_net_action_audit as a

def bars(n=120,symbol="XAUUSDm"):
    return [dict(symbol=symbol,time=60*(i+1),open=100+i*.1,
                 high=100+i*.1+.2,low=100+i*.1-.1,
                 close=100+i*.1+.1,spread=.01,tick_volume=100+i) for i in range(n)]

class NetActionTests(unittest.TestCase):
    def test_original_features(self):
        x,atr=a.feature_vector(bars(100),"XAUUSDm")
        self.assertEqual(len(x)+2,len(a.FEATURE_NAMES))
        self.assertEqual(len(a.REPRESENTATIVES),20)
        self.assertGreater(atr,0)
    def test_directional_cost_and_no_future_feature(self):
        raw=bars()
        with patch.object(a,"HORIZONS",(3,)):
            baseline=a.build_rows(raw,.1)[3][0]
            raw[100]["spread"]=.2
            raw[103]["spread"]=.4
            changed=a.build_rows(raw,.1)[3][0]
        self.assertEqual(baseline["x"],changed["x"])
        self.assertAlmostEqual(changed["buy_cost"],.2/.3+.1)
        self.assertAlmostEqual(changed["sell_cost"],.4/.3+.1)
        self.assertAlmostEqual(changed["delta"],1.)
    def test_labels_and_action(self):
        row={"x":[0.],"delta":1.,"buy_cost":.2,"sell_cost":.3,"market":"BTCUSD","symbol":"BTCUSDM","t":60,"end":240}
        x,y=a.matrix([row],True)
        self.assertEqual(x.shape,(4,3))
        for v,w in zip(y,[.8,-1.3,.6,-1.6]): self.assertAlmostEqual(float(v),w,places=6)
        r=a.evaluate([row],[.5,-.5],0)["BTCUSD"]
        self.assertEqual(r["side_counts"]["BUY"],1)
        self.assertAlmostEqual(r["total_net_atr_proxy"],.8)
        r=a.evaluate([row],[-.5,.5],0,2)["BTCUSD"]
        self.assertAlmostEqual(r["total_net_atr_proxy"],-1.6)
        self.assertEqual(a.evaluate([row],[-.1,-.2],0)["BTCUSD"]["trades"],0)
    def test_gap_rejected(self):
        data=bars()
        data[100]["time"]+=1
        with patch.object(a,"HORIZONS",(3,)):
            result=a.build_rows(data,.1)[3]
        self.assertFalse(any(r["t"]==data[100]["time"] for r in result))
if __name__=="__main__": unittest.main()
