import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace/backend"))
import one_brain_cash_memory as cash

def deal(ticket,entry,side,vol,profit=0,commission=0,swap=0,fee=0,magic=123,t=100,comment=""):
    return dict(ticket=ticket,position_id=55,symbol="BTCUSDm",entry=entry,type=side,
                volume=vol,profit=profit,commission=commission,swap=swap,fee=fee,
                magic=magic,time=t,comment=comment)

class CashTests(unittest.TestCase):
    def test_net_partial_exits_and_manual_close(self):
        a=deal(1,0,0,.02,commission=-.14,comment="ALZOOL-ADD")
        b=deal(2,1,1,.01,profit=2,commission=-.07,t=110,magic=0)
        c=deal(3,1,1,.01,profit=-1,commission=-.07,swap=-.1,fee=-.02,t=120)
        r=cash.closed_position([c,a,b,a],"BTCUSDm",123,200)
        self.assertAlmostEqual(r["net"],.6)
        self.assertEqual(r["action"],"ADDON")
        self.assertEqual(r["side"],"BUY")
    def test_incomplete_and_other_magic_rejected(self):
        a=deal(1,0,0,.02)
        b=deal(2,1,1,.01,t=110)
        self.assertIsNone(cash.closed_position([a,b],"BTCUSDm",123,200))
        b["volume"]=.02
        self.assertIsNone(cash.closed_position([a,b],"BTCUSDm",456,200))
    def test_conflicting_duplicates_and_reversal(self):
        a=deal(1,0,0,.02)
        b=deal(2,2,1,.02,t=110)
        self.assertIsNone(cash.closed_position([a,b],"BTCUSDm",123,200))
        b["entry"]=1
        self.assertIsNone(cash.closed_position([a,b,{**b,"profit":9}],"BTCUSDm",123,200))
    def test_market_and_missing_fees(self):
        a=deal(1,0,0,.02)
        b=deal(2,1,1,.02,t=110)
        self.assertIsNone(cash.closed_position([a,b],"XAUUSD",123,200))
        b.pop("fee")
        self.assertIsNone(cash.closed_position([a,b],"BTCUSDm",123,200))
    def test_daily_zero_and_currency(self):
        rows=[dict(symbol="BTCUSDm",side="BUY",action="ENTRY",opened=100,closed=200,net=1,lots=.01)]
        r=cash.summarize(rows,["BTCUSDm","XAUUSD"],0,172800,"USC")
        self.assertEqual(r["currency"],"USC")
        self.assertEqual(r["markets"]["BTCUSDm"]["daily_utc"]["1970-01-02"]["positions"],0)
        self.assertEqual(r["markets"]["XAUUSD"]["total"]["positions"],0)
        self.assertFalse(r["execution_authorized"])
    def test_chronological_profile(self):
        rows=[dict(symbol="BTCUSDm",side="BUY",action="ENTRY",opened=i*100+1,closed=i*100+2,net=1,lots=.01) for i in range(60)]
        r=cash.summarize(rows,["BTCUSDm"],0,10000,"USD")["markets"]["BTCUSDm"]["observed_profiles"]["ENTRY"]["BUY"]
        self.assertEqual(r["status"],"POSITIVE_OBSERVED")
        self.assertEqual(r["all"]["positions"],60)
        self.assertEqual(r["train"]["positions"],42)
        self.assertEqual(r["holdout"]["positions"],17)
if __name__=="__main__": unittest.main()
