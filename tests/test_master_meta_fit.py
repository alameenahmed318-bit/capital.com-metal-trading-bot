"""Offline integration of the actual meta model fit, with synthetic outcomes."""
import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
import hybrid_demo_pilot as m

def rows(reverse_holdout=False):
    return [{"at":i*60,"end":i*60+60,"raw":{"CatBoost":1.0},
             "monitor":{},"context":[0.0,0.0],
             "y":([-2.,2.] if reverse_holdout and i>=160 else [2.,-2.])}
            for i in range(200)]

class MetaFitTests(unittest.TestCase):
    def test_accept_positive_holdout(self):
        model,report=m.train(rows(),())
        self.assertIsNotNone(model)
        self.assertTrue(report["passed"])
        self.assertGreater(report["overall"]["net_atr"],0)
    def test_reject_negative_holdout(self):
        model,report=m.train(rows(True),())
        self.assertIsNone(model)
        self.assertFalse(report["passed"])
    def test_reject_insufficient_data(self):
        model,report=m.train(rows()[:20],())
        self.assertIsNone(model)
        self.assertEqual(report["reason"],"INSUFFICIENT_PURGED_SAMPLES")

if __name__=="__main__":unittest.main()
