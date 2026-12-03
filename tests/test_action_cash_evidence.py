import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
from action_cash_evidence import summarize

def pair(pid,kind="ADD",side=0,net=10.,start=1000,symbol="XAUUSD"):
    row=dict(position_id=str(pid),symbol=symbol,volume=1.,commission=-.5,swap=0.,fee=0.)
    return [dict(row,ticket=str(pid*2),entry=0,type=side,time=start,profit=0.,comment="ALZOOL-"+kind),
            dict(row,ticket=str(pid*2+1),entry=1,type=1-side,time=start+10,profit=net,comment="")]

class ActionCashEvidenceTests(unittest.TestCase):
    def test_net_and_isolation(self):
        r=summarize(pair(1)+pair(2,symbol="BTCUSD")+pair(3,"COOL",1), "XAUUSD",100000)
        self.assertEqual(r["actions"]["ADDON"]["BUY"]["all"]["net"],9.)
        self.assertEqual(r["actions"]["COOLING"]["SELL"]["all"]["net"],9.)
        self.assertFalse(r["execution_authorized"])
    def test_missing_exit(self):
        r=summarize(pair(1)[:1],"XAUUSD",100000)
        self.assertEqual(r["incomplete"],1)
    def test_conflicting_duplicate(self):
        ds=pair(1)
        r=summarize(ds+[dict(ds[1],profit=1000)],"XAUUSD",100000)
        self.assertEqual(r["incomplete"],1)
    def test_chronological_validation(self):
        ds=[d for i in range(50) for d in pair(i+1,"RECOVERY",net=10 if i<35 else -10,start=1000+i*20)]
        r=summarize(ds,"XAUUSD",100000)["actions"]["RECOVERY"]["BUY"]
        self.assertEqual(r["status"],"NEGATIVE_OR_MIXED")
        self.assertEqual(r["train"]["positions"],35)
        self.assertEqual(r["holdout"]["positions"],15)
    def test_same_time_no_split(self):
        ds=[d for i in range(50) for d in pair(i+1)]
        r=summarize(ds,"XAUUSD",100000)["actions"]["ADDON"]["BUY"]
        self.assertEqual(r["status"],"INSUFFICIENT")
        self.assertEqual(r["train"]["positions"],0)
    def test_future_excluded(self):
        self.assertEqual(summarize(pair(1),"XAUUSD",1005)["incomplete"],1)

if __name__=="__main__":unittest.main()
