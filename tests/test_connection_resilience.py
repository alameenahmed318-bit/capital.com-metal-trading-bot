import sys,unittest,threading,time,urllib.error
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
from connection_resilience import Lane,Busy,DiagnosticQueue,SingleFlight

class ResilienceTests(unittest.TestCase):
    def test_timeout_circuit_recovers(self):
        t=[100.];lane=Lane(2,5,3,lambda:t[0])
        def bad(timeout):
            self.assertEqual(timeout,5);raise TimeoutError()
        with self.assertRaises(TimeoutError):lane.call(bad)
        with self.assertRaises(Busy):lane.call(lambda _:self.fail("must not send during cooldown"))
        t[0]=104
        self.assertEqual(lane.call(lambda _:42),42)
        self.assertEqual(lane.call(lambda _:43),43)
    def test_capacity_is_nonblocking_and_separate(self):
        slow=Lane(1);live=Lane(1);started=threading.Event();release=threading.Event()
        def job(_):started.set();release.wait(2)
        th=threading.Thread(target=lambda:slow.call(job));th.start()
        try:
            self.assertTrue(started.wait(1))
            with self.assertRaises(Busy):slow.call(lambda _:None)
            self.assertEqual(live.call(lambda _:1),1)
        finally:release.set();th.join()
    def test_auth_failure_does_not_trip_transport(self):
        lane=Lane(1)
        def bad(_):raise urllib.error.HTTPError("https://example.test",401,"unauthorized",{},None)
        with self.assertRaises(urllib.error.HTTPError):lane.call(bad)
        self.assertEqual(lane.call(lambda _:True),True)
    def test_batch_retry_and_capacity(self):
        q=DiagnosticQueue(limit=2,batch=2);started=threading.Event();release=threading.Event();saved=[];attempts=[]
        def save(rows):
            attempts.append(len(rows));started.set()
            if len(attempts)==1:release.wait(2);raise TimeoutError()
            saved.extend(row["event_id"] for row in rows)
        self.assertTrue(q.submit({"event_id":"a"},save));self.assertTrue(started.wait(1))
        self.assertFalse(q.submit({"event_id":"a"},save));self.assertTrue(q.submit({"event_id":"b"},save));self.assertFalse(q.submit({"event_id":"c"},save))
        release.set()
        until=time.monotonic()+4
        while len(saved)<2 and time.monotonic()<until:time.sleep(.02)
        self.assertEqual(saved,["a","b"]);self.assertEqual(q.dropped,1)
    def test_identical_auth_reads_coalesce_without_caching(self):
        f=SingleFlight();started=threading.Event();release=threading.Event();calls=[];results=[]
        def job():
            calls.append(1);started.set();release.wait(2);return {"id":"verified"}
        a=threading.Thread(target=lambda:results.append(f.call("same",job)))
        b=threading.Thread(target=lambda:results.append(f.call("same",job)))
        a.start();self.assertTrue(started.wait(1));b.start();time.sleep(.05);release.set();a.join();b.join()
        self.assertEqual(len(calls),1);self.assertEqual(len(results),2)
        results[0]["id"]="mutated";self.assertEqual(results[1]["id"],"verified")
        self.assertEqual(f.call("same",job)["id"],"verified");self.assertEqual(len(calls),2)
    def test_separate_keys_never_share_identity(self):
        f=SingleFlight();started=threading.Event();release=threading.Event()
        def job():started.set();release.wait(2);return "A"
        a=threading.Thread(target=lambda:f.call("A",job));a.start()
        try:
            self.assertTrue(started.wait(1));self.assertEqual(f.call("B",lambda:"B"),"B")
        finally:release.set();a.join()
    def test_auth_500_cools_only_its_lane(self):
        t=[100.];auth=Lane(1,5,3,lambda:t[0]);live=Lane(1)
        def bad(_):raise urllib.error.HTTPError("https://example.test",500,"server error",{},None)
        with self.assertRaises(urllib.error.HTTPError):auth.call(bad)
        with self.assertRaises(Busy):auth.call(lambda _:None)
        self.assertEqual(live.call(lambda _:42),42)
        t[0]=104;self.assertEqual(auth.call(lambda _:True),True)
    def test_history_write_isolated_from_saturated_research(self):
        from connection_resilience import RESEARCH,ARCHIVE_WRITE,LIVE,database_call
        path="/rest/v1/alzool_engine_market_candles?on_conflict=client_id,symbol,timeframe,candle_time"
        self.assertTrue(RESEARCH.slots.acquire(blocking=False))
        self.assertTrue(RESEARCH.slots.acquire(blocking=False))
        try:
            with self.assertRaises(Busy):database_call(lambda _:None,path,"GET",admin=True)
            self.assertEqual(database_call(lambda timeout:timeout,path,"POST",admin=True),2.)
            self.assertEqual(database_call(lambda _:42,"/rest/v1/alzool_engine_clients","GET",admin=True),42)
        finally:
            RESEARCH.slots.release();RESEARCH.slots.release()
        self.assertTrue(ARCHIVE_WRITE.slots.acquire(blocking=False))
        try:
            with self.assertRaises(Busy):database_call(lambda _:None,path,"POST",admin=True)
            self.assertEqual(database_call(lambda _:7,path,"GET",admin=True),7)
            self.assertEqual(database_call(lambda _:8,"/rest/v1/alzool_engine_clients","GET",admin=True),8)
        finally:ARCHIVE_WRITE.slots.release()
    def test_history_route_does_not_acknowledge_busy_as_success(self):
        s=(Path(__file__).resolve().parents[1]/"marketplace/backend/app.py").read_text()
        section=s.split('if path.startswith("/v1/terminal-history/batch/"):',1)[1].split('if path=="/api/client/basic-settings":',1)[0]
        self.assertIn('return self.send_json(503,{"accepted":False,"retryable":True,',section)
        self.assertIn('"candles_saved":saved',section)
        self.assertLess(section.index('except (Busy,TimeoutError'),section.index('saved+=len(batch)'))
        self.assertIn('resolution=merge-duplicates',section)
    def test_ea_archive_retries_keep_pending_until_confirmed(self):
        s=(Path(__file__).resolve().parents[1]/"mt5_client/ALZOOL_Multi_Market_Client_V309.mq5").read_text()
        history=s.split("bool SendHistoricalBatch()",1)[1].split("int StrategyIdFromComment",1)[0]
        self.assertIn("StringToCharArray(g_pendingHistoryBody",history)
        self.assertIn("headers,3000,data,result,response_headers",history)
        self.assertIn("if(code!=200 || !accepted || saved!=g_pendingHistoryCount)",history)
        self.assertLess(history.index("if(code!=200 || !accepted"),history.index('g_pendingHistoryBody=""'))
        self.assertIn("g_historyRetrySeconds=(int)MathMin(300,g_historyRetrySeconds*2)",s)
        self.assertIn("g_nextHistoryAttemptMs=GetTickCount64()",s)
        self.assertNotIn("g_lastHistoryAttempt",s)
    def test_corrupt_event_fragment_cannot_break_heartbeat(self):
        import json
        from trade_event_outbox import prepare
        good={"id":"D42","event_type":"TRADE_CLOSED","symbol":"BTCUSDm",
              "deal_ticket":"42","broker_time":1795950000,"source":"UNKNOWN","comment":'quoted " comment'}
        fragments=['{"id":"D41","event_type":','{"broken":}',json.dumps(good),
            dict(good,event_type=[]),dict(good,source=[]),dict(good,broker_time=10**400)]
        packet=json.loads(json.dumps({"trade_events":fragments,"tick":{"bid":58000}}))
        self.assertEqual(packet["tick"]["bid"],58000)
        rows=prepare("fixture","BTCUSDm",packet["trade_events"])
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][0],"D42")
        self.assertEqual(rows[0][1]["payload"]["source"],"UNKNOWN")
        self.assertEqual(prepare("fixture","BTCUSDm",[good])[0][0],"D42")
        source=(Path(__file__).resolve().parents[1]/"mt5_client/ALZOOL_Multi_Market_Client_V309.mq5").read_text()
        collect=source.split("string CollectTradeEvents()",1)[1].split("void AckTradeEvents",1)[0]
        self.assertIn("JsonEscape(json)",collect)
        self.assertNotIn("body+=json;count++",collect)
    def test_worker_transport_is_bounded(self):
        s=(Path(__file__).resolve().parents[1]/"marketplace/backend/app.py").read_text()
        self.assertIn("return database_call(send,path,method,bearer=bearer,admin=admin)",s)
        self.assertIn("DIAGNOSTIC_QUEUE.submit",s)
        self.assertNotIn("threading.Thread(target=persist_ai_diagnostic_event",s)
if __name__=="__main__":unittest.main()
