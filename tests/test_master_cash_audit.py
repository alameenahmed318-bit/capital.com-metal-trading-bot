import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"research"))
from master_cash_audit import report

def deal(ticket,pid,entry,side,profit=0,commission=-.5,volume=1,time=1700000000,magic="42"):
    return dict(ticket=str(ticket),position_id=str(pid),symbol="XAUUSD",entry=entry,type=side,volume=volume,
                time=time,magic=magic,profit=profit,commission=commission,swap=0,fee=0)

class CashAuditTests(unittest.TestCase):
    def test_net_costs_and_side(self):
        r=report([deal(1,1,0,0),deal(2,1,1,1,profit=10,time=1700000060)],"XAUUSD","42","USD")
        self.assertEqual(r["all"],{"positions":1,"net":9.,"wins":1})
        self.assertEqual(r["by_side"]["BUY"]["net"],9.)
        self.assertEqual(sum(x["net"] for x in r["daily"].values()),9.)
        self.assertIsNone(r["floating_drawdown"])
        self.assertFalse(r["execution_authorized"])
    def test_incomplete_and_foreign(self):
        r=report([deal(1,1,0,0),deal(2,2,0,1,magic="99")],"XAUUSD","42","USD")
        self.assertEqual(r["all"]["positions"],0)
        self.assertEqual(r["excluded_incomplete_positions"],1)
    def test_partial_exit_and_duplicate(self):
        a=deal(1,1,0,1)
        b=deal(2,1,1,0,profit=5,volume=.5,time=1700000060)
        c=deal(3,1,1,0,profit=3,volume=.5,time=1700000120)
        r=report([a,b,b,c],"XAUUSD","42","USD")
        self.assertEqual(r["by_side"]["SELL"]["net"],6.5)
    def test_wrong_direction(self):
        r=report([deal(1,1,0,0),deal(2,1,1,0,time=1700000060)],"XAUUSD","42","USD")
        self.assertEqual(r["excluded_incomplete_positions"],1)
    def test_realized_drawdown(self):
        r=report([deal(1,1,0,0),deal(2,1,1,1,profit=10,time=1700000060),
                  deal(3,2,0,0,time=1700000120),deal(4,2,1,1,profit=-4,time=1700000180)],"XAUUSD","42","USD")
        self.assertEqual(r["realized_drawdown"],5.)
if __name__=="__main__":unittest.main()
