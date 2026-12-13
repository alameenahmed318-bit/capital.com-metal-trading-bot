import unittest
from collections import Counter
from strategy_catalog_lab import (
    FAMILY, VERSION, build_catalog, group_signal, inspect_groups, metric,
)


class CatalogTests(unittest.TestCase):
    def test_group_signal(self):
        members=[1,2,3,4,5]
        self.assertEqual(group_signal(members,{1:1}),0)
        self.assertEqual(group_signal(members,{1:1,2:1,3:-1}),1)
        self.assertEqual(group_signal(members,{1:1,2:-1}),0)
        self.assertEqual(group_signal(members,{1:-1,2:-1,3:-1,4:1}),-1)

    def test_synthetic_train_catalog_invariants(self):
        rows=[]
        for i in range(100):
            direction=1 if i%2 else -1
            signals={m:direction if (i+m)%7 else 0 for m in FAMILY}
            rows.append((signals, direction*2.0))
        a,status=build_catalog(rows,.2,"XAUUSD",count=20,proposals=80)
        b,_=build_catalog(rows,.2,"XAUUSD",count=20,proposals=80)
        btc,_=build_catalog(rows,.2,"BTCUSD",count=20,proposals=80)
        self.assertEqual(a,b)
        self.assertEqual(status,"CATALOG_READY_FOR_REVIEW")
        self.assertEqual(len(a),20)
        self.assertEqual(len({tuple(g["members"]) for g in a}),20)
        self.assertTrue(all(len({FAMILY[m] for m in g["members"]})==5 for g in a))
        self.assertTrue(all(g["id"].startswith(VERSION+":XAUUSD:") for g in a))
        self.assertFalse({g["id"] for g in a}&{g["id"] for g in btc})
        self.assertLessEqual(max(Counter(m for g in a for m in g["members"]).values()),80)
        bad=[(signals,-change) for signals,change in rows]
        report=inspect_groups(a,bad,bad,.2)
        self.assertEqual([g["id"] for g in a],[g["id"] for g in report])
        self.assertTrue(all(g["status"]=="MIXED_OR_NEGATIVE_PROXY" for g in report))

    def test_no_fabricated_catalog(self):
        rows=[({m:1 for m in FAMILY},1.) for _ in range(10)]
        self.assertEqual(build_catalog(rows,.1,"BTCUSD",count=20)[0],[])
        self.assertEqual(metric(rows,[1,2,3,4,5],1.5)["net_price"],-5.)


if __name__=="__main__":
    unittest.main()
