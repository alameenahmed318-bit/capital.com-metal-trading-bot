import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace/backend"))
import parallel_shadow as p
class ShadowTests(unittest.TestCase):
    def setUp(self):
        p.CACHE.clear();self.ctx={"status":"READY","client":"c","symbol":"XAUUSD","bar_time":1000}
        self.data={"client":"c","symbol":"XAUUSD","bar_time":1000,"models":{"TCN":{"forecast":.6},"LSTM":{"forecast":.2},"Ensemble":{"forecast":6},"TimesFM-2.5":{"forecast":6}}}
    def test_no_execution_no_double_count(self):
        self.assertTrue(p.accept("a","XAUUSD",self.ctx,self.data,1065)["accepted"])
        r=p.snapshot("a","XAUUSD",1066)
        self.assertFalse(r["execution_authorized"]);self.assertEqual(r["models"]["Ensemble"]["weight"],0)
        self.assertNotIn("TimesFM-2.5",r["models"])
        self.assertLessEqual(sum(m["weight"] for m in r["models"].values()),1.00001)
    def test_monitor_weight_zero(self):
        data={**self.data,"models":{"GRU":{"forecast":.9,"monitor_only":True},"TCN":{"forecast":.3}}}
        self.assertTrue(p.accept("a","XAUUSD",self.ctx,data,1065)["accepted"])
        r=p.snapshot("a","XAUUSD",1066)
        self.assertEqual(r["models"]["GRU"]["forecast"],.9)
        self.assertEqual(r["models"]["GRU"]["status"],"MONITOR_ONLY")
        self.assertEqual(r["models"]["GRU"]["weight"],0)
        self.assertAlmostEqual(r["models"]["Ensemble"]["forecast"],.1,places=5)
    def test_scope_and_stale(self):
        p.accept("a","XAUUSD",self.ctx,self.data,1065)
        for uid,market,now in (("b","XAUUSD",1066),("a","BTCUSD",1066),("a","XAUUSD",1120)):
            self.assertEqual(p.snapshot(uid,market,now)["status"],"NO_FRESH_SHADOW")
        self.assertFalse(p.accept("a","XAUUSD",self.ctx,self.data,1120)["accepted"])
    def test_wrong_symbol_and_bad_number(self):
        self.assertFalse(p.accept("a","XAUUSD",self.ctx,{**self.data,"symbol":"BTCUSD"},1065)["accepted"])
        self.assertFalse(p.accept("a","XAUUSD",self.ctx,{**self.data,"models":{"TCN":{"forecast":float("nan")}}},1065)["accepted"])
    def test_raw_low_edge_is_not_execution_signal(self):
        data={**self.data,"models":{"TCN":{"forecast":0.,"raw_forecast":.09,"threshold":.1,"signal_status":"WAIT_LOW_EDGE"}}}
        self.assertTrue(p.accept("a","XAUUSD",self.ctx,data,1065)["accepted"])
        r=p.snapshot("a","XAUUSD",1066)
        self.assertEqual(r["models"]["TCN"]["forecast"],0.)
        self.assertEqual(r["models"]["TCN"]["raw_forecast"],.09)
        self.assertEqual(r["models"]["TCN"]["signal_status"],"WAIT_LOW_EDGE")
        self.assertFalse(r["execution_authorized"])

class TradeEventTests(unittest.TestCase):
    def test_event_identity_scope_and_ack_after_success(self):
        import trade_event_outbox as o
        event={"id":"D123","event_type":"TRADE_OPENED","symbol":"XAUUSD","deal_ticket":"123","broker_time":1000,"source":"RECOVERY","volume":.01}
        a=o.prepare("review-test","XAUUSD",[event,event])
        self.assertEqual(len(a),1)
        self.assertNotEqual(a[0][1]["event_id"],o.prepare("other-client","XAUUSD",[event])[0][1]["event_id"])
        self.assertEqual(o.prepare("review-test","BTCUSD",[event]),[])
        self.assertEqual(o.prepare("review-test","XAUUSD",[{**event,"id":"D999"}]),[])
        calls=[]
        def db(*args,**kw):
            calls.append(args)
            if len(calls)==1:raise RuntimeError("test retry")
        self.assertEqual(o.receive("review-test","XAUUSD",[event],db),"")
        o.JOBS.join()
        self.assertEqual(o.receive("review-test","XAUUSD",[event],db),"")
        o.JOBS.join()
        self.assertEqual(o.receive("review-test","XAUUSD",[event],db),";D123;")
        self.assertEqual(len(calls),2)
        self.assertEqual(calls[0][2],calls[1][2])

class TerminalRiskReviewTests(unittest.TestCase):
    def test_new_order_and_recovery_cap(self):
        from terminal_risk_policy import check
        p={"version":310,"per_order_lots":.5,"total_lots":1.,"entry_lot":.01}
        item={"terminal_risk_policy":p,"positions":[{"volume":.3}],"orders":[{"volume":.2}]}
        self.assertTrue(check(item))
        self.assertTrue(check(item,.5))
        self.assertFalse(check(item,.51))
        self.assertFalse(check(item,35.13))
        self.assertFalse(check({**item,"orders":[{"volume":.7}]}))
        self.assertFalse(check({**item,"terminal_risk_policy":{**p,"per_order_lots":0}}))
        self.assertFalse(check({**item,"terminal_risk_policy":{}}))
        self.assertFalse(check({**item,"positions":[{"volume":float("nan")}]}))
        self.assertFalse(check({**item,"positions":[{"volume":.001}]*200}))
if __name__=="__main__":unittest.main()
