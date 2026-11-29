import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
from post_close_confirmation import master_reentry_confirmation

class MasterReentryTest(unittest.TestCase):
    def setUp(self):
        self.now=datetime.fromtimestamp(1250, timezone.utc)
        self.s={"symbol":"BTCUSDm","last_closed_deal_time":1240,
                "last_m1_closed_open":1140,"received_at":self.now,
                "master_fast_reentry_capable":True}
        self.d={"symbol":"BTCUSDm","decision":"BUY","bar_time":1140}

    def check(self, **override):
        kw={"master_approved":True,"fresh":True,"owner_master":True}
        kw.update(override)
        return master_reentry_confirmation(self.s,self.d,self.now,**kw)

    def test_master_can_reenter(self):
        r=self.check()
        self.assertTrue(r["approved"])
        self.assertEqual(r["state"],"MASTER_REENTRY")
        self.assertEqual(r["master_reentry_close_time"],1240)

    def test_legacy_terminal(self):
        self.s["master_fast_reentry_capable"]=False
        self.assertFalse(self.check()["approved"])

    def test_stale_or_rejected(self):
        for kw in ({"fresh":False},{"master_approved":False},{"owner_master":False}):
            self.assertFalse(self.check(**kw)["approved"])

    def test_snapshot_predates_close(self):
        self.s["received_at"]=datetime.fromtimestamp(1239,timezone.utc)
        self.assertFalse(self.check()["approved"])

    def test_mismatched_market(self):
        self.d["symbol"]="XAUUSD"
        self.assertFalse(self.check()["approved"])

    def test_future_close(self):
        self.s["last_closed_deal_time"]=1300
        self.assertFalse(self.check()["approved"])

if __name__=="__main__":
    unittest.main()
