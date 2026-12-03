import pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
from master_evidence_validation import split_rows,assess,metrics,excluded_models,compatible_exclusions,select_policy

def rows(n=200,y=(1.,-1.)):
    return [{"at":i*60,"end":i*60+60,"y":list(y),"pred":{"A":1.,"B":-1.}} for i in range(n)]

class EvidenceValidationTests(unittest.TestCase):
    def test_purged_split(self):
        t,v,h=split_rows(rows())
        self.assertLess(max(r["end"] for r in t),v[0]["at"])
        self.assertLess(max(r["end"] for r in v),h[0]["at"])
        self.assertEqual(len(h),40)
    def test_pass_positive_holdout(self):
        self.assertTrue(assess([[1.,-1.]]*40,rows(40))["passed"])
    def test_reject_losing_second_half(self):
        r=rows(20)+rows(20,(-.5,1.))
        self.assertFalse(assess([[1.,-1.]]*40,r)["passed"])
    def test_reject_tiny_or_tied_signal(self):
        self.assertEqual(metrics([[.1,-.1],[1.,1.]],rows(2))["signals"],0)
    def test_quarantine_recovers(self):
        r=rows(60)
        self.assertEqual(excluded_models(r,["A","B"],lambda x:x["pred"]),("B",))
        self.assertEqual(excluded_models(r+rows(60,(-1.,1.)),["A","B"],lambda x:x["pred"]),("A",))
    def test_missing_adviser_does_not_clear_quarantine(self):
        p={"excluded":["A","B"],"forecast_horizons":{"A":1,"B":1}}
        self.assertEqual(compatible_exclusions(p,{"A":1}),["A","B"])
        self.assertEqual(compatible_exclusions(p,{"A":3}),["B"])
    def test_low_predictions_can_be_calibrated_without_lower_cost(self):
        r=rows(40)
        p=[[.12,-.12]]*40
        selected,_=select_policy(p,p,r)
        self.assertIsNotNone(selected)
        self.assertLess(selected["cutoff_atr"],.12)
        self.assertAlmostEqual(selected["net_atr"],28.)
        self.assertTrue(assess(p,r,cutoff=selected["cutoff_atr"])["passed"])
    def test_no_policy_when_costs_exceed_returns(self):
        p=[[.12,-.12]]*40
        selected,_=select_policy(p,p,rows(40,(.2,-.2)))
        self.assertIsNone(selected)
    def test_length_mismatch(self):
        with self.assertRaises(ValueError): assess([],rows(1))

if __name__=="__main__":unittest.main()
