"""Offline checks: no broker or database writes."""
import os, pathlib, sys, unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
from market_symbols import market_family, enabled_markets, market_symbol_prefix
from multi_market_switch import MarketSwitch, Terminal
import multi_market_switch as switch
class Vol20Tests(unittest.TestCase):
    def test_exact_symbol(self):
        self.assertEqual(market_family("FX Vol 20"),"FXVOL20")
        self.assertEqual(market_family("FXVOL20"),"FXVOL20")
        for sym in ("SFX Vol 20","FX Vol 200","Vol 20","FX Vol 25"):
            self.assertIsNone(market_family(sym))
        self.assertEqual(market_symbol_prefix("FXVOL20"),"FX%20Vol%2020")
    def test_opt_in(self):
        with patch.dict(os.environ,{"ALZOOL_ENABLE_VOL20":"0"}):
            self.assertNotIn("FXVOL20",enabled_markets())
        with patch.dict(os.environ,{"ALZOOL_ENABLE_VOL20":"1"}):
            self.assertIn("FXVOL20",enabled_markets())
    def test_three_markets(self):
        with patch.object(switch,"MARKETS",("XAUUSD","BTCUSD","FXVOL20")):
            c=MarketSwitch("BTCUSD")
            c.observe(Terminal("BTCUSDm","1","Demo",100,ready=True))
            c.observe(Terminal("XAUUSDm","2","Demo",100,ready=True))
            c.observe(Terminal("FX Vol 20","3","Weltrade-Demo",100,ready=True))
            self.assertTrue(c.issue_entry("BTCUSD",100,115))
            self.assertTrue(c.choose("FXVOL20",101)["switching"])
            self.assertFalse(c.entry_allowed("FXVOL20",114))
            self.assertTrue(c.entry_allowed("FXVOL20",115))
            c.observe(Terminal("FX Vol 20","1","Demo",115,ready=True))
            self.assertFalse(c.entry_allowed("FXVOL20",115))
if __name__=="__main__":unittest.main()
