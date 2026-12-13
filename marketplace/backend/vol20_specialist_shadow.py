"""FX Vol 20 specialist: research-only, no trade authorization.

Historical candidates were sparse and failed minimum activity requirements.
Do not use these as order permissions or mix their history with other markets.
Signal uses only consecutive closed M1 MID candles; broker bid candles are
not interchangeable. No inference is made when price basis is unspecified.
"""
import math
import statistics

VERSION = "FXVOL20_SPECIALIST_SHADOW_V1"
CANDIDATES = (
    ("shock_reversal_10m", 10, "shock"),
    ("shock_reversal_15m", 15, "shock"),
    ("mean_reversion_15m", 15, "z"),
    ("body_reversal_15m", 15, "body"),
)


def analyze(rates, *, market, price_basis):
    base = {"version":VERSION, "market":market, "mode":"SHADOW_ONLY",
            "execution_authorized":False, "status":"NOT_VALIDATED", "signals":[]}
    if market != "FXVOL20" or price_basis != "MID":
        return {**base,"reason":"MARKET_OR_PRICE_BASIS_MISMATCH"}
    if len(rates)<61:
        return {**base,"reason":"INSUFFICIENT_HISTORY"}
    try:
        rows=rates[-61:]
        times=[float(r["time"]) for r in rows]
        if any(not math.isfinite(t) or t%60 for t in times) or any(b-a!=60 for a,b in zip(times,times[1:])):
            return {**base,"reason":"NONCONTIGUOUS_M1"}
        closes=[float(r["close"]) for r in rows]
        ranges=[float(r["high"])-float(r["low"]) for r in rows[-14:]]
        op=float(rows[-1]["open"])
        if any(not math.isfinite(v) for v in closes+ranges+[op]) or min(closes+[op])<=0 or min(ranges)<0:
            return {**base,"reason":"INVALID_PRICES"}
        atr=sum(ranges)/14
        if atr<=0:
            return {**base,"reason":"ZERO_RANGE"}
        std=statistics.stdev(closes[-10:])
        features={"shock":(closes[-1]-closes[-2])/atr,
                  "body":(closes[-1]-op)/atr,
                  "z":(closes[-1]-statistics.mean(closes[-10:]))/std if std>0 else 0.}
        signals=[]
        for name,horizon,kind in CANDIDATES:
            threshold=2.5 if kind=="z" else 2.
            x=features[kind]
            side=("SELL" if x>threshold else "BUY" if x< -threshold else "WAIT") if (int(times[-1])//60)%horizon==0 else "WAIT"
            signals.append({"id":name,"direction":side,"horizon_minutes":horizon,"feature":x})
        return {**base,"reason":"SPARSE_CANDIDATES_ONLY","bar_time":int(times[-1]),"signals":signals}
    except (KeyError,ValueError,TypeError,OverflowError):
        return {**base,"reason":"INVALID_DATA"}
