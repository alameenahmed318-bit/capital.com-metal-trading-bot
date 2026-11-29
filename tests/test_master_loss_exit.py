import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
from master_loss_exit import propose

class MasterLossExitTest(unittest.TestCase):
    def setUp(self):
        self.d={"symbol":"BTCUSDm","bar_time":1000,"decision":"WAIT","master":{"balanced_entry":{
            "approved":False,"model_direction":"SELL","model_conviction":-.8,"evidence_mass":.2,"used_models":["CatBoost"]}}}
        self.s={"symbol":"BTCUSDm","timeframe":"M1","account":{"trade_mode":"DEMO"},"positions":[
            {"symbol":"BTCUSDm","type":0,"ticket":"101","volume":.01,"profit":-2,"swap":0,"time":800},
            {"symbol":"BTCUSDm","type":0,"ticket":"102","volume":.02,"profit":1,"swap":0,"time":800}],
            "tick":{"bid":98.39,"ask":98.49},
            "closed_candles":[
                {"time":1000,"open":99.5,"close":98.4,"high":99.6,"low":98.3},
                {"time":940,"open":100,"close":99.5,"high":100.1,"low":99.4},
                *[{"time":1000-i*60,"open":100,"close":100,"high":101,"low":99} for i in range(2,17)]
            ]}
    def run_policy(self, **kwargs):
        values=dict(decision=self.d,snapshot=self.s,review={"approved":False},mode="MASTER",fresh=True,owner=True,now=1065)
        values.update(kwargs)
        return propose(**values)
    def assert_hold(self,reason=None,**kwargs):
        r=self.run_policy(**kwargs)
        self.assertEqual(r["master_loss_exit_side"],"WAIT")
        self.assertEqual(r["master_loss_exit_keys"],"")
        self.assertEqual(r["master_loss_exit_expires"],0)
        if reason:self.assertEqual(r["master_loss_exit_reason"],reason)
    def test_negative_basket_confirmed_without_entry_approval(self):
        r=self.run_policy()
        self.assertEqual(r["master_loss_exit_side"],"BUY")
        self.assertEqual(r["master_loss_exit_keys"],"101:0.01;102:0.02;")
        self.assertEqual(r["master_loss_exit_count"],2)
        self.assertEqual(r["master_loss_exit_expires"],1073)
        self.assertEqual(r["master_loss_exit_reason"],"CONFIRMED_M1_STRUCTURE_REVERSAL")
    def test_single(self):
        self.s["positions"].pop()
        self.assertEqual(self.run_policy()["master_loss_exit_count"],1)
    def test_positive_basket(self):
        self.s["positions"][1]["profit"]=3
        self.assert_hold("HOLD_NOT_NEGATIVE")
    def test_stale_nonowner(self):
        for changes in ({"fresh":False},{"owner":False},{"mode":"HYBRID"}):self.assert_hold(**changes)
    def test_weak_or_conflicting_model_direction(self):
        trial=self.d["master"]["balanced_entry"]
        for conviction,mass in ((-.01,.2),(-.8,.01),(.8,.2)):
            trial.update(model_conviction=conviction,evidence_mass=mass)
            self.assert_hold("HOLD_WEAK_REVERSAL")
    def test_no_fresh_model_evidence(self):
        self.d["master"]["balanced_entry"]["used_models"]=[]
        self.assert_hold("HOLD_NO_INDEPENDENT_AI_EVIDENCE")
    def test_legacy_bias_alone_cannot_close(self):
        self.d["master"]={"mode":"MASTER","scores":{"BUY":.01,"SELL":.99}}
        self.assert_hold("HOLD_NO_INDEPENDENT_AI_EVIDENCE",review={"approved":True})
    def test_temporary_reversal_and_duplicate_bar(self):
        self.s["closed_candles"][1].update(open=99.5,close=99.5)
        for _ in range(4):self.assert_hold("HOLD_TEMPORARY_REVERSAL")
        self.s["closed_candles"][1]["time"]=1000
        self.assert_hold("STALE_OR_GAPPED_EXIT_CANDLES")
    def test_no_structure_break(self):
        self.s["closed_candles"][2]["low"]=98
        self.assert_hold("HOLD_NO_STRUCTURE_BREAK")
    def test_retraced_quote(self):
        self.s["tick"]={"bid":99,"ask":99.1}
        self.assert_hold("HOLD_REVERSAL_RETRACED")
    def test_wide_spread(self):
        self.s["tick"]={"bid":98.39,"ask":99.39}
        self.assert_hold("HOLD_WIDE_SPREAD")
    def test_missing_and_stale_market_data(self):
        self.s["closed_candles"][0]["time"]=1060
        self.assert_hold("STALE_OR_GAPPED_EXIT_CANDLES")
        self.s["closed_candles"]=[]
        self.assert_hold("MISSING_EXIT_M1_CONTEXT")
    def test_new_basket_requires_two_closed_bars(self):
        self.s["positions"][0]["time"]=941
        self.assert_hold("HOLD_NEW_BASKET_CONFIRMATION")
    def test_sell_basket_confirmed(self):
        self.d["master"]["balanced_entry"].update(model_direction="BUY",model_conviction=.8)
        for row in self.s["positions"]:row["type"]=1
        for row in self.s["closed_candles"]:
            row.update(open=200-row["open"],close=200-row["close"],high=200-row["low"],low=200-row["high"])
        self.s["tick"]={"bid":101.51,"ask":101.61}
        self.assertEqual(self.run_policy()["master_loss_exit_side"],"SELL")
    def test_real_and_demo(self):
        for mode in ("REAL","DEMO","CONTEST"):
            self.s["account"]["trade_mode"]=mode
            self.assertEqual(self.run_policy()["master_loss_exit_side"],"BUY")
    def test_recovery_pending_orders(self):
        self.s["recovery_cycle_active"]=True
        self.assert_hold()
        self.s["recovery_cycle_active"]=False
        self.s["orders"]=[{"ticket":"55"}]
        self.assert_hold()
    def test_mixed_symbol_or_duplicate(self):
        self.s["positions"][1]["symbol"]="XAUUSD"
        self.assert_hold()
        self.s["positions"][1]=dict(self.s["positions"][0])
        self.assert_hold("HOLD_INVALID_BASKET")
    def test_other_side_untouched(self):
        self.s["positions"].append({"symbol":"BTCUSDm","type":1,"ticket":"103","volume":.01,"profit":10,"swap":0,"time":800})
        self.assertEqual(self.run_policy()["master_loss_exit_keys"],"101:0.01;102:0.02;")
class MasterProtectionTest(unittest.TestCase):
    def setUp(self):
        from datetime import datetime,timezone
        self.now=1265
        self.decision={"symbol":"BTCUSDm","bar_time":1205}
        self.snapshot={"symbol":"BTCUSDm","timeframe":"M1",
            "received_at":datetime.fromtimestamp(1264,timezone.utc),
            "tick":{"bid":100.0,"ask":100.1,"point_size":.01},
            "closed_candles":[{"time":1205-60*i,"open":100,"high":101,"low":99,"close":100} for i in range(21)]}
        # Keep fixture timestamps positive, with exact contiguous M1 spacing.
    def plan(self,side):
        from master_stop_plan import plan
        return plan(self.snapshot,self.decision,side,self.now)
    def test_protection_tracks_structure_not_atr_setting(self):
        buy=self.plan("BUY");sell=self.plan("SELL")
        self.assertEqual(buy["master_stop_price"],98)
        self.assertEqual(sell["master_stop_price"],102)
        self.snapshot["closed_candles"][2]["low"]=96
        self.assertLess(self.plan("BUY")["master_stop_price"],buy["master_stop_price"])
        self.assertEqual(self.plan("SELL")["master_stop_price"],sell["master_stop_price"])
        self.assertEqual(buy["master_stop_expires"],1273)
    def test_no_protection_for_missing_stale_wrong_market_data(self):
        self.snapshot["symbol"]="XAUUSD"
        self.assertEqual(self.plan("BUY")["master_stop_price"],0)
        self.snapshot["symbol"]="BTCUSDm"
        self.snapshot["closed_candles"][2]["time"]+=60
        self.assertEqual(self.plan("SELL")["master_stop_price"],0)
        self.snapshot["closed_candles"][2]["time"]-=60
        self.now+=30
        self.assertEqual(self.plan("BUY")["master_stop_price"],0)
    def test_ea_owner_protection_has_no_fixed_fallback(self):
        source=(Path(__file__).resolve().parents[1]/"mt5_client/ALZOOL_Multi_Market_Client_V309.mq5").read_text()
        self.assertIn("sl=(InpOwnerMode?MasterProtectiveStop(direction,tick,masterStop):ProtectiveStop(direction,tick,slDist))",source)
        self.assertIn("if(InpOwnerMode) sl=MasterProtectiveStop(side,tick,masterStop)",source)
        self.assertIn("if(!NewOrderRiskAllowed(direction,lots,tick,sl)) return;",source)
        self.assertIn("sl<=old+_Point || sl<=entry",source)
        self.assertIn("sl>=old-_Point || sl>=entry",source)
        self.assertIn("if(InpOwnerMode) return; // Only the master",source)

if __name__=="__main__":unittest.main()
