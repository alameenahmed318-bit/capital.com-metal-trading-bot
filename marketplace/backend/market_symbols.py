"""Whitelist of AL-ZOOL market symbols. Never authorize arbitrary pairs.

XAUUSD broker suffixes remain backward compatible. BTCUSD may have a common
MT5 suffix; BTCUSDT and all other quote currencies are deliberately excluded.
The current terminal/engine connection tracks ONE active symbol at a time.
"""
import re
import os
from urllib.parse import quote

VOL20 = "FXVOL20"

def enabled_markets():
    return ("XAUUSD", "BTCUSD", VOL20) if os.getenv("ALZOOL_ENABLE_VOL20", "0") == "1" else ("XAUUSD", "BTCUSD")

def market_symbol_prefix(market):
    return quote("FX Vol 20" if market == VOL20 else market, safe="")

def broker_market_symbol(market):
    return "FX Vol 20" if market == VOL20 else market


_BTC = re.compile(r"^BTCUSD(?:[._-][A-Za-z0-9]{1,8}|m)?$", re.IGNORECASE)

def market_family(symbol):
    code = str(symbol or "").strip()
    if not code:
        return None
    if code.casefold() in ("fx vol 20", "fxvol20"):
        return VOL20
    if code.upper().startswith("XAUUSD"):
        return "XAUUSD"
    if _BTC.fullmatch(code):
        return "BTCUSD"
    return None

def supported_market_symbol(symbol):
    return market_family(symbol) is not None

def same_market_symbol(left, right):
    return str(left or "").strip().upper() == str(right or "").strip().upper()
