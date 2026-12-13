import unittest
from vol20_specialist_shadow import analyze
from strategy_engine import evaluate_market
from test_strategy_quality_v4 import candles

class Vol20ShadowTests(unittest.TestCase):
    def test_isolation_and_price_basis(self):
        rows=candles(121)
        self.assertEqual(analyze(rows,market="XAUUSD",price_basis="MID")["reason"],"MARKET_OR_PRICE_BASIS_MISMATCH")
        self.assertEqual(analyze(rows,market="FXVOL20",price_basis="BID")["reason"],"MARKET_OR_PRICE_BASIS_MISMATCH")
        report=analyze(rows,market="FXVOL20",price_basis="MID")
        self.assertEqual(len(report["signals"]),4)
        self.assertFalse(report["execution_authorized"])
        self.assertEqual(report["status"],"NOT_VALIDATED")

    def test_research_attachment_no_authority(self):
        rows=candles(121)
        result=evaluate_market(rows,market_symbol="FX Vol 20",quality_v4=True,research_price_basis="MID")
        self.assertEqual(result["adaptive"]["market"],"FXVOL20")
        self.assertFalse(result["vol20_specialist_shadow"]["execution_authorized"])
        self.assertEqual(len(result["vol20_specialist_shadow"]["signals"]),4)
        baseline=evaluate_market(rows,market_symbol="FX Vol 20")
        self.assertNotIn("vol20_specialist_shadow",baseline)
        other=evaluate_market(rows,market_symbol="XAUUSD",quality_v4=True,research_price_basis="MID")
        self.assertNotIn("vol20_specialist_shadow",other)

if __name__=="__main__":
    unittest.main()
