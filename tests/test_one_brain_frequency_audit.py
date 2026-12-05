import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"research"))
import one_brain_frequency_audit as a

def row(t,y=.8,entry=.2,cost=.3):
    return {"t":t,"end":t+180,"symbol":"BTCUSDM","market":"BTCUSD",
            "x":[0]*13,"y":y,"cost":cost,"entry_cost":entry}

class AuditTests(unittest.TestCase):
    def test_rejections_and_no_future_cost_in_decision(self):
        rows=[row(60),row(120),row(180),row(240,cost=2),row(300)]
        r=a.audit(rows,[.1,.25,.5,.5,.6],.1)["BTCUSD"]
        self.assertEqual(r["rejected"],{"inside_cost":1,"extra_edge":1,"overlap":1})
        self.assertEqual(r["trades"],2)
        self.assertAlmostEqual(r["total_net_atr_proxy"],1.)
        # The row with future cost=2 is rejected for overlap, not future cost.
        r=a.audit([row(60,cost=2)],[.5],.1)["BTCUSD"]
        self.assertEqual(r["trades"],1)
        self.assertLess(r["total_net_atr_proxy"],0)
    def test_daily_coverage_and_cost_stress(self):
        r=a.audit([row(60),row(86460)],[.6,.1],.1)["BTCUSD"]
        self.assertEqual(r["days_with_data"],2)
        self.assertEqual(r["days_traded"],1)
        self.assertEqual(r["day_coverage"],.5)
        self.assertEqual(a.audit([row(60)],[.4],.1,2.)["BTCUSD"]["trades"],0)
    def test_no_qualification_without_both_markets(self):
        r=a.audit([row(60)],[.6],0)
        self.assertFalse(a.qualified(r))
if __name__=="__main__": unittest.main()
