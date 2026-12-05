import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"research"))
import one_brain_mt5_train as worker

class FakeMT5:
    TIMEFRAME_M1=1
    def symbol_info(self,s):
        return SimpleNamespace(point=.01 if s.startswith("XAU") else .1)
    def copy_rates_range(self,s,frame,start,end):
        t=int(end.timestamp())
        return [dict(time=t-i*60,open=100,high=101,low=99,close=100,
                     spread=0 if i==2 else 5) for i in range(605)]

class HistoryTests(unittest.TestCase):
    def test_exact_symbol_and_spread(self):
        rows,counts=worker.fetch_rows(FakeMT5(),["XAUUSDm","BTCUSDm"],7,datetime.now(timezone.utc))
        self.assertEqual(counts,{"XAUUSDm":603,"BTCUSDm":603})
        self.assertEqual({r["spread"] for r in rows if r["symbol"]=="BTCUSDm"},{.5})
    def test_wrong_market(self):
        with self.assertRaises(ValueError):
            worker.fetch_rows(FakeMT5(),["XAUUSD","XAUUSDm"],7,datetime.now(timezone.utc))
    def test_no_repeat_without_new_data(self):
        with TemporaryDirectory() as tmp:
            args=SimpleNamespace(output=tmp,symbols=["XAUUSDm","BTCUSDm"],
                                 days=7,extra_cost_atr=.1,min_new_minutes=1440)
            with patch.object(worker.brain,"train",return_value={"qualified":False}) as model:
                first=worker.run_once(FakeMT5(),args)
                second=worker.run_once(FakeMT5(),args)
                self.assertEqual(first["status"],"REJECTED")
                self.assertEqual(second["status"],"WAITING_FOR_NEW_HISTORY")
                self.assertEqual(model.call_count,1)
                self.assertFalse(first["auto_promotion"])
if __name__=="__main__": unittest.main()
