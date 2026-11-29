import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
from master_loss_exit import propose

class MasterLossExitTest(unittest.TestCase):
    def setUp(self):
        self.d={"symbol":"BTCUSDm","decision":"SELL","master":{"mode":"MASTER","scores":{"BUY":0.2,"SELL":0.8}}}
        self.s={"symbol":"BTCUSDm","account":{"trade_mode":"DEMO"},"positions":[
            {"symbol":"BTCUSDm","type":0,"ticket":"101","volume":0.01,"profit":-2,"swap":0},
            {"symbol":"BTCUSDm","type":0,"ticket":"102","volume":0.02,"profit":1,"swap":0}]}
    def run_policy(self, **kwargs):
        values=dict(decision=self.d,snapshot=self.s,review={"approved":True},mode="MASTER",fresh=True,owner=True,now=100)
        values.update(kwargs)
        return propose(**values)
    def test_negative_basket(self):
        r=self.run_policy()
        self.assertEqual(r["master_loss_exit_side"],"BUY")
        self.assertEqual(r["master_loss_exit_keys"],"101:0.01;102:0.02;")
        self.assertEqual(r["master_loss_exit_count"],2)
        self.assertEqual(r["master_loss_exit_expires"],108)
    def test_single(self):
        self.s["positions"].pop()
        self.assertEqual(self.run_policy()["master_loss_exit_count"],1)
    def test_positive_basket(self):
        self.s["positions"][1]["profit"]=3
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"WAIT")
    def test_stale_nonowner(self):
        for changes in ({"fresh":False},{"owner":False},{"mode":"HYBRID"}):
            self.assertEqual(self.run_policy(**changes)["master_loss_exit_side"],"WAIT")
    def test_entry_rejected_does_not_block_exit(self):
        self.d["decision"]="WAIT"
        self.d["master"]["balanced_entry"]={"approved":False,"model_direction":"SELL",
            "model_conviction":-.5,"evidence_mass":.15,"used_models":["CatBoost"]}
        self.assertEqual(self.run_policy(review={"approved":False})["master_loss_exit_side"],"BUY")

    def test_no_fresh_model_evidence(self):
        self.d["master"]["balanced_entry"]={"model_direction":"SELL",
            "model_conviction":-.5,"evidence_mass":0,"used_models":[]}
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"WAIT")

    def test_conflicting_model_direction(self):
        self.d["master"]["balanced_entry"]={"model_direction":"SELL",
            "model_conviction":.5,"evidence_mass":.15,"used_models":["CatBoost"]}
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"WAIT")

    def test_real_and_demo(self):
        for mode in ("REAL","DEMO","CONTEST"):
            self.s["account"]["trade_mode"]=mode
            self.assertEqual(self.run_policy()["master_loss_exit_side"],"BUY")
    def test_recovery_pending_orders(self):
        self.s["recovery_cycle_active"]=True
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"WAIT")
        self.s["recovery_cycle_active"]=False
        self.s["orders"]=[{"ticket":"55"}]
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"WAIT")
    def test_missing_bias(self):
        self.d["master"]={}
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"WAIT")
    def test_mixed_symbol_or_duplicate(self):
        self.s["positions"][1]["symbol"]="XAUUSD"
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"WAIT")
        self.s["positions"][1]=dict(self.s["positions"][0])
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"WAIT")
    def test_other_side_untouched(self):
        self.s["positions"].append({"symbol":"BTCUSDm","type":1,"ticket":"103","volume":0.01,"profit":10,"swap":0})
        self.assertEqual(self.run_policy()["master_loss_exit_keys"],"101:0.01;102:0.02;")

if __name__=="__main__":
    unittest.main()
