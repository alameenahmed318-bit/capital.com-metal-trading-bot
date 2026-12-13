import math
import unittest
from unittest.mock import patch
from strategy_engine import evaluate_market, quality_combo_key
import strategy_quality_lab as lab


def candles(n=430):
    rows = []
    for i in range(n):
        p = 2000 + .03*i + .7*math.sin(i/8)
        q = p + .12*math.sin(i/3)
        rows.append(dict(time=1800000000+60*i,open=p,close=q,
                         high=max(p,q)+.15,low=min(p,q)-.15,tick_volume=100+i%20))
    return rows


class QualityTests(unittest.TestCase):
    def test_matching_pair_only(self):
        votes = {1:dict(signal="BUY",adjusted_score=1.0),
                 2:dict(signal="BUY",adjusted_score=.8),
                 3:dict(signal="WAIT",adjusted_score=1.0)}
        group = dict(id=1,member_ids=[1,2,3],signal="BUY",
                     confidence=1.0,weight=1.0,effective_weight=.1)
        self.assertIsNotNone(quality_combo_key(group,votes,1,"BUY"))
        self.assertIsNone(quality_combo_key(group,votes,3,"BUY"))
        self.assertIsNone(quality_combo_key(group,votes,4,"BUY"))
        self.assertIsNone(quality_combo_key(group,votes,1,"SELL"))

    def test_real_engine_catalog_and_pair_invariants(self):
        for symbol in ("XAUUSD","BTCUSD","FXVOL20"):
            for i in (120,150,180):
                rows=candles(i+1)[-121:]
                legacy=evaluate_market(rows,market_symbol=symbol)
                self.assertNotIn("selection_policy",legacy)
                trial=evaluate_market(rows,market_symbol=symbol,quality_v4=True)
                self.assertEqual((len(trial["votes"]),len(trial["combination_votes"])),(200,1000))
                combos={c["id"]:c for c in trial["combination_votes"]}
                for side,pair in trial["directional_candidates"].items():
                    cid=pair["combination_id"]
                    if cid:
                        self.assertIn(pair["strategy_id"],combos[cid]["member_ids"])
                        self.assertEqual(combos[cid]["signal"],side)
                if trial["decision"] in ("BUY","SELL"):
                    self.assertEqual(trial["combination_id"],trial["directional_candidates"][trial["decision"]]["combination_id"])

    def test_cost_and_insufficient_samples(self):
        target={"open":100,"close":102}
        self.assertEqual(lab.payoff("BUY",target,.5),1.5)
        self.assertEqual(lab.payoff("SELL",target,.5),-2.5)
        self.assertIsNone(lab.payoff("WAIT",target,.5))
        stats=lab.empty()
        for _ in range(29):lab.record(stats,1)
        self.assertEqual(lab.train_weight(stats,.5),1)
        lab.record(stats,1)
        self.assertGreater(lab.train_weight(stats,.5),1)

    def test_frozen_training_and_no_lookahead(self):
        observed=[]
        def fake(window, **kwargs):
            observed.append((window[-1]["time"],kwargs.get("quality_v4"),kwargs.get("weights")))
            return {"decision":"BUY","votes":[{"id":1,"signal":"BUY"}],
                    "combination_votes":[{"id":1,"signal":"BUY"}]}
        with patch.object(lab,"evaluate_market",side_effect=fake):
            result=lab.audit(candles(),"XAUUSD",.02)
        self.assertFalse(result["auto_activate"])
        self.assertFalse(result["execution_authorized"])
        candidates=[x for x in observed if x[1]]
        self.assertTrue(candidates)
        self.assertTrue(all(x[2]==candidates[0][2] for x in candidates))
        self.assertGreater(candidates[0][0],observed[0][0])
        self.assertEqual(result["baseline_test"]["opportunities"],result["candidate_test"]["opportunities"])
        self.assertEqual(len(result["strategies"]),200)
        self.assertEqual(len(result["combinations"]),1000)

    def test_reject_invalid_inputs(self):
        rows=candles()
        with self.assertRaises(ValueError):lab.audit(rows,"BTCUSD",0)
        with self.assertRaises(ValueError):lab.audit(rows,"OTHER",.1)
        with self.assertRaises(ValueError):lab.clean_candles([rows[1],rows[0]])


if __name__ == "__main__":
    unittest.main()
