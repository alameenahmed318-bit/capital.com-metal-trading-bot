import os,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
import hybrid_demo_pilot as m
class PilotTest(unittest.TestCase):
    def item(self,mode="DEMO"):
        return {"account":{"trade_mode":mode},"master_direct_demo_capable":True,"timeframe":"M1","client_id":"test","symbol":"XAUUSD","tick":{"bid":100,"ask":100.1}}
    def test_verified_owner_legacy_protocol(self):
        item={**self.item(),"master_direct_demo_capable":False,"owner_master_compatible":True}
        with patch.dict(os.environ,{"ALZOOL_HYBRID_DEMO":"1"}):
            self.assertTrue(m.allowed(item))
            self.assertFalse(m.allowed({**item,"owner_master_compatible":False}))
            self.assertFalse(m.allowed({**item,"client_id":""}))
            self.assertFalse(m.allowed({**item,"timeframe":"M5"}))
        with patch.dict(os.environ,{"ALZOOL_HYBRID_DEMO":"0"}):self.assertFalse(m.allowed(item))
    def test_all_account_modes(self):
        with patch.dict(os.environ,{"ALZOOL_HYBRID_DEMO":"1"}):
            self.assertTrue(m.allowed(self.item()))
            for mode in ("REAL","CONTEST","UNKNOWN",None):self.assertTrue(m.allowed(self.item(mode)))
            self.assertFalse(m.allowed({**self.item(),"master_direct_demo_capable":False}))
        with patch.dict(os.environ,{"ALZOOL_HYBRID_DEMO":"0"}):self.assertFalse(m.allowed(self.item()))
    def test_seven_exact_and_stale(self):
        with patch.dict(os.environ,{"ALZOOL_HYBRID_DEMO":"1"}):
            d={"symbol":"XAUUSD","bar_time":1000,"entry_atr":1,"master":{"arena_shadow":{"status":"SHADOW_READY","symbol":"XAUUSD","bar_time":1000,"received_at":1065,"models":{"CatBoost":.2,"Extra Trees":.4,"XGBoost":.7,"LightGBM":.8,"TimesFM-2.5":.9,"Chronos-2":.7}}}}
            p={"status":"SHADOW_READY","client_id":"test","symbol":"XAUUSD","bar_time":1000,"received_at":1066,"models":{"TCN":{"forecast":.3},"GRU":{"forecast":.6},"LSTM Multi":{"forecast":.9},"Isolation Forest":{"forecast":.5}}}
            self.assertEqual(m.collect(d,self.item(),p,1070)["raw"],{"CatBoost":.2,"Extra Trees":.4,"TCN":.3,"GRU":.6})
            self.assertEqual(m.collect(d,self.item(),{**p,"client_id":"other"},1070)["raw"],{"CatBoost":.2,"Extra Trees":.4})
            self.assertEqual(m.collect(d,self.item("REAL"),p,1070)["raw"],m.collect(d,self.item("DEMO"),p,1070)["raw"])
    def test_master_evaluates_all_local_analyses(self):
        with patch.dict(os.environ,{"ALZOOL_HYBRID_DEMO":"1"}):
            d={"symbol":"XAUUSD","bar_time":1000,"entry_atr":1,"master":{"arena_shadow":{"status":"SHADOW_READY","symbol":"XAUUSD","bar_time":1000,"received_at":1065,"models":{"TiRex-2":.2},"monitor_models":{"Extra Trees":.8,"CatBoost":-.7}}}}
            p={"status":"SHADOW_READY","client_id":"test","symbol":"XAUUSD","bar_time":1000,"received_at":1066,"models":{"GRU":{"forecast":.9,"status":"MONITOR_ONLY"},"TCN":{"forecast":.3}}}
            row=m.collect(d,self.item(),p,1070)
            self.assertEqual(row["raw"],{"TiRex-2":.2,"TCN":.3})
            self.assertEqual(row["monitor"],{"Extra Trees":.8,"CatBoost":-.7,"GRU":.9})
            vec=m.vector(row)
            for n in row["monitor"]:
                i=m.NAMES.index(n)*2
                self.assertEqual(vec[i:i+2],[row["monitor"][n],1.])
    def test_master_adaptive_weights_never_hard_zero(self):
        rows=[{"at":i*120,"end":i*120+60,"horizons":{"TCN":1,"GRU":1},"raw":{"TCN":.2},"monitor":{"GRU":-.4},"y":[1.,-2.]} for i in range(120)]
        p=m.performance_profile(rows)
        self.assertEqual(set(p["weights"]),set(m.NAMES))
        self.assertAlmostEqual(sum(p["weights"].values()),1.)
        self.assertTrue(all(w>0 for w in p["weights"].values()))
        self.assertGreater(p["weights"]["TCN"],p["weights"]["GRU"])
        self.assertEqual(p["counts"]["GRU"],120)
        self.assertEqual(p["weight_basis"]["TCN"],"QUOTE_AFTER_SPREAD")
        self.assertEqual(p["weight_basis"]["Extra Trees"],"PRIOR_NOT_EARNED")
        self.assertAlmostEqual(p["mean_after_spread_atr"]["TCN"],1.0)
        self.assertAlmostEqual(p["mean_after_spread_atr"]["GRU"],-2.0)
    def test_weight_rejects_overlapping_and_wrong_horizon(self):
        rows=[{"at":i*10,"end":i*10+60,"horizons":{"TCN":1,"GRU":3},"raw":{"TCN":.2,"GRU":.4},"y":[.1,-.2]} for i in range(120)]
        p=m.performance_profile(rows)
        self.assertEqual(p["counts"]["TCN"],20)
        self.assertEqual(p["counts"]["GRU"],0)
        self.assertEqual(p["weight_basis"]["TCN"],"PRIOR_NOT_EARNED")
    def test_strength_not_unanimity_or_probability(self):
        self.assertLess(m.calibrated_strength(.03,.03),.2)
        self.assertLess(m.calibrated_strength(.2,.2),.8)
        self.assertGreater(m.calibrated_strength(.7,.7),.8)
        self.assertLess(m.calibrated_strength(1.,1.),1.)
        self.assertEqual(m.calibrated_strength(0.,.9),0.)
        self.assertAlmostEqual(m.calibrated_strength(-.2,.2),-m.calibrated_strength(.2,.2))
    def test_durable_scope_and_idempotent_outcome(self):
        key=("test","XAUUSD")
        row={"key":list(key),"bar":1000,"raw":{"GRU":.2},"context":[0]*6,"y":[.1,-.2]}
        other={**row,"key":["test","BTCUSD"]}
        calls=[]
        def db(method,path,payload=None,**kw):
            calls.append((method,path,payload,kw))
            return [{"payload":{"symbol":"XAUUSD","sample":row}},{"payload":{"symbol":"BTCUSD","sample":other}}] if method=="GET" else []
        with patch.object(m,"MEMORY_DB",db):
            self.assertEqual(m.durable_load(key),[row])
            m.durable_save(key,row)
            m.durable_save(key,row)
        self.assertEqual(calls[1][2]["event_id"],calls[2][2]["event_id"])
        self.assertNotEqual(m.memory_id(key,1000),m.memory_id(("test","BTCUSD"),1000))
        self.assertEqual(calls[1][2]["client_id"],"test")
        self.assertIn("ignore-duplicates",calls[1][3]["prefer"])
    def test_m1_samples_isolated_and_richer_snapshot_causal(self):
        key=("test","XAUUSD")
        old={"key":list(key),"bar":900,"raw":{"GRU":.2},"context":[0]*6,"y":[.1,-.2],"horizons":{"GRU":3},"at":960,"end":1020}
        first={"key":key,"bar":1000,"at":1061,"raw":{"GRU":.2},"monitor":{},"horizons":{"GRU":1},"context":[0]*6,"atr":1.,"bid":100.,"ask":100.1}
        rich={**first,"at":1067,"bid":101.,"ask":101.1,"raw":{"GRU":.2,"TCN":.3},"horizons":{"GRU":1,"TCN":1}}
        later={**rich,"bar":1060,"at":1127,"bid":102.,"ask":102.1}
        with patch.object(m,"STATE",{}),patch.object(m,"PUBLISHED",{}),patch.object(m,"MEMORY_HEALTH",{}),patch.object(m,"load",return_value=[old]),patch.object(m,"durable_load",return_value=[]),patch.object(m,"save"),patch.object(m,"queue_memory") as persist:
            m.work(first)
            self.assertEqual(m.PUBLISHED[key]["samples"],0)
            m.work(rich)
            m.work(later)
            rows=m.STATE[key]["rows"]
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[-1]["at"],1067)
            self.assertAlmostEqual(rows[-1]["y"][0],.9)
            self.assertEqual(m.PUBLISHED[key]["samples"],1)
            self.assertEqual(m.PUBLISHED[key]["stored_samples"],2)
            self.assertEqual(persist.call_args.args[1]["bar"],1000)
    def test_demo_threshold_68_preserves_direction_and_price_guards(self):
        from master_balanced import evaluate,THRESHOLD
        now=1070
        item=self.item()
        d={"symbol":"XAUUSD","bar_time":1000,"entry_atr":1.,
           "entry_reference_price":100.05,"directional_scores":{"BUY":.8,"SELL":.2},
           "directional_candidates":{"BUY":{"strategy_id":1,"combination_id":1}},
           "context":{"buy_quality":80,"sell_quality":20,"buy_trap":False,"sell_trap":False},
           "master":{"hybrid_meta_demo":{"bar":1000,"at":now,"status":"BOOTSTRAP","raw":{n:.08 for n in m.NAMES}}}}
        with patch.dict(os.environ,{"ALZOOL_HYBRID_DEMO":"1"}):
            out=evaluate(d,item,{},now)
            self.assertEqual(out["threshold"],.68)
            self.assertGreaterEqual(out["scores"]["BUY"]["score"],.68)
            self.assertLess(out["scores"]["BUY"]["score"],.72)
            self.assertTrue(out["approved"])
            self.assertEqual(out["direction"],"BUY")
            self.assertFalse(evaluate(d,item,{"position_management":{"entry_max_deviation_atr":.001}},now)["approved"])
            self.assertFalse(evaluate({**d,"context":{**d["context"],"buy_trap":True}},item,{},now)["approved"])
            self.assertFalse(evaluate({**d,"directional_candidates":{}},item,{},now)["approved"])
            self.assertFalse(evaluate(d,item,{},1120)["approved"])
            self.assertEqual(evaluate(d,self.item("REAL"),{},now)["threshold"],.68)
            self.assertTrue(evaluate(d,self.item("REAL"),{},now)["approved"])
            self.assertEqual(evaluate(d,item,{},now,legacy=True)["threshold"],THRESHOLD)
    def test_async_submit_preserves_current_causal_forecasts(self):
        key=("test","XAUUSD")
        row={"key":key,"bar":1000,"at":1065.,"raw":{"TiRex-2":.8},
             "monitor":{"CatBoost":-.9},"horizons":{"TiRex-2":1,"CatBoost":1}}
        stale={"bar":940,"at":1005.,"status":"READY","direction":"SELL",
               "forecast_snapshot":{"TiRex-2":-.9},"forecast_horizons":{"TiRex-2":1}}
        with patch.object(m,"STARTED",True),patch.object(m,"RECENT",{key:1065.}),patch.object(m,"PUBLISHED",{key:stale}):
            out=m.submit(row)
        self.assertEqual(out["status"],"PENDING")
        self.assertEqual(out["bar"],1000)
        self.assertEqual(out["at"],1065.)
        self.assertEqual(m.all_forecasts(out),{"TiRex-2":.8,"CatBoost":-.9})
        self.assertNotIn("direction",out)
        self.assertEqual(out["forecast_horizons"],row["horizons"])
    def test_resource_limit_keeps_raw_evidence_and_monitor_separate(self):
        from master_balanced import evaluate
        key=("test","XAUUSD")
        now=1070.
        row={"key":key,"bar":1000,"at":now,"raw":{"TiRex-2":.8,"Chronos-Bolt Tiny":.8},
             "monitor":{"CatBoost":-.9,"Extra Trees":-.9},"horizons":{n:1 for n in m.NAMES[:4]}}
        pub={"status":"RESOURCE_LIMIT","bar":1000,"at":now-1,
             "forecast_snapshot":m.all_forecasts(row),"forecast_horizons":row["horizons"],
             "model_profile":m.performance_profile([])}
        with patch.object(m,"STARTED",True),patch.object(m,"RECENT",{key:now}),patch.object(m,"PUBLISHED",{key:pub}):
            out=m.submit(row)
        self.assertEqual(out["status"],"RESOURCE_LIMIT")
        self.assertEqual(m.all_forecasts(out),m.all_forecasts(row))
        d={"symbol":"XAUUSD","bar_time":1000,"entry_atr":1.,
           "entry_reference_price":100.05,"directional_scores":{"BUY":.8,"SELL":.2},
           "directional_candidates":{"BUY":{"strategy_id":1}},
           "context":{"buy_quality":80,"buy_trap":False},
           "master":{"hybrid_meta_demo":out}}
        with patch.dict(os.environ,{"ALZOOL_HYBRID_DEMO":"1"}):
            trial=evaluate(d,self.item(),{},now)
            self.assertEqual(trial["model_direction"],"BUY")
            self.assertEqual(set(trial["used_models"]),set(row["raw"]))
            self.assertEqual(set(trial["evaluated_models"]),set(m.all_forecasts(row)))
            self.assertTrue(trial["meta_fallback"])
            monitor_only={**out,"raw":{}}
            trial=evaluate({**d,"master":{"hybrid_meta_demo":monitor_only}},self.item(),{},now)
            self.assertFalse(trial["approved"])
            self.assertEqual(trial["reason"],"NO_FRESH_AI_EVIDENCE")
    def test_resource_limited_monitor_can_earn_participation(self):
        rows=[{"at":i*120,"end":i*120+60,"horizons":{"CatBoost":1,"GRU":1},
               "monitor":{"CatBoost":.6,"GRU":-.7},"y":[.8,-.8]} for i in range(60)]
        p=m.performance_profile(rows)
        self.assertTrue(p["fallback_qualified"]["CatBoost"])
        self.assertFalse(p["fallback_qualified"]["GRU"])
        row={"raw":{"TiRex-2":.4},"monitor":{"CatBoost":.6,"GRU":-.7},
             "horizons":{"CatBoost":1,"GRU":1,"TiRex-2":1}}
        self.assertEqual(m.fallback_forecasts(row,p),{"TiRex-2":.4,"CatBoost":.6})
        self.assertEqual(m.fallback_forecasts(row,m.performance_profile(rows[:59])),row["raw"])
        row["horizons"]["CatBoost"]=3
        self.assertEqual(m.fallback_forecasts(row,p),row["raw"])
        self.assertFalse(m.performance_profile(rows[:30]+[{**r,"y":[-.8,.8]} for r in rows[30:]])["fallback_qualified"]["CatBoost"])
    def test_matching_ready_prediction_keeps_current_forecasts(self):
        key=("test","XAUUSD")
        row={"key":key,"bar":1000,"at":1065.,"raw":{"TiRex-2":.5},"horizons":{"TiRex-2":1}}
        pub={"status":"READY","bar":1000,"at":1064.,"direction":"BUY",
             "forecast_snapshot":m.all_forecasts(row),"forecast_horizons":row["horizons"]}
        with patch.object(m,"STARTED",True),patch.object(m,"RECENT",{key:1065.}),patch.object(m,"PUBLISHED",{key:pub}):
            out=m.submit(row)
        self.assertEqual(out["status"],"READY")
        self.assertEqual(out["direction"],"BUY")
        self.assertEqual(m.all_forecasts(out),{"TiRex-2":.5})
    def test_resource_guard(self):
        with patch.dict(os.environ,{"ALZOOL_META_RESOURCE_GUARD":"1"}):
            with patch.object(m,"memory_headroom",return_value=200*1024*1024):self.assertFalse(m.training_resources_ready())
            with patch.object(m,"memory_headroom",return_value=None):self.assertFalse(m.training_resources_ready())
            with patch.object(m,"memory_headroom",return_value=450*1024*1024):self.assertTrue(m.training_resources_ready())
    def test_retirement(self):
        rows=[{"raw":{"TCN":.2,"CatBoost":.4},"y":[-.1,.1]} for _ in range(60)]
        self.assertEqual(set(m.retired(rows)),{"TCN","CatBoost"})
        self.assertEqual(m.retired(rows[:59]),())
        row={"raw":{"TCN":.2},"context":[0]*6}
        self.assertEqual(m.vector(row,("TCN",))[8:10],[0.,0.])
if __name__=="__main__":unittest.main()
