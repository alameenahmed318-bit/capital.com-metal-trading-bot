"""Master-owned structural protective stops. No order execution.
Never substitute a fixed ATR multiple for missing market context.
Cash-risk limits, broker distance/tick rules and emergency protection remain terminal-side.
"""
import math, statistics
from datetime import datetime

def num(v):
    try:
        if isinstance(v,bool):return None
        n=float(v)
        return n if math.isfinite(n) else None
    except (TypeError,ValueError,OverflowError):return None

def plan(snapshot,decision,side,now):
    empty={"master_stop_price":0.0,"master_stop_expires":0,"master_stop_reason":"WAIT_NO_MARKET_CONTEXT"}
    if side not in ("BUY","SELL") or not snapshot.get("symbol") or snapshot.get("symbol")!=decision.get("symbol"):
        return empty
    if str(snapshot.get("timeframe","")).upper().replace("PERIOD_","")!="M1":return empty
    seen=snapshot.get("received_at")
    if not isinstance(seen,datetime) or seen.tzinfo is None or not 0<=now-seen.timestamp()<=15:return empty
    bar=num(decision.get("bar_time"))
    if bar is None or not 60<=now-bar<120:return empty
    raw=snapshot.get("closed_candles") or []
    if len(raw)<21:return empty
    bars=[]
    for row in raw[:21]:
        if not isinstance(row,dict):return empty
        t,o,h,l,c=(num(row.get(k)) for k in ("time","open","high","low","close"))
        if None in (t,o,h,l,c) or t<=0 or not 0<l<=min(o,c)<=max(o,c)<=h:return empty
        bars.append((t,o,h,l,c))
    if bars[0][0]!=bar or any(a[0]-b[0]!=60 for a,b in zip(bars,bars[1:])):return empty
    tick=snapshot.get("tick") or {}
    bid,ask,point=(num(tick.get(k)) for k in ("bid","ask","point_size"))
    if None in (bid,ask,point) or not 0<bid<=ask or point<=0:return empty
    ranges=[max(bars[i][2]-bars[i][3],abs(bars[i][2]-bars[i+1][4]),abs(bars[i][3]-bars[i+1][4])) for i in range(20)]
    noise=statistics.median(ranges)
    if noise<=0:return empty
    # Recent realized volatility changes the lookback, not a fixed stop distance.
    recent=statistics.median(ranges[:5])
    window=12 if recent>noise else 6
    segment=bars[:window]
    # The nearest *confirmed* swing within the adaptive window; fallback to its range.
    index=3 if side=="BUY" else 2
    pivots=[segment[i][index] for i in range(1,len(segment)-1)
            if (segment[i][index]<min(segment[i-1][index],segment[i+1][index]) if side=="BUY"
                else segment[i][index]>max(segment[i-1][index],segment[i+1][index]))]
    edge=(min(x[index] for x in segment) if side=="BUY" else max(x[index] for x in segment))
    # Include the full recent adverse range, plus measured executable spread and
    # typical wick excursion. Do not pull a stop inward to make risk budget pass.
    wicks=[min(o,c)-l if side=="BUY" else h-max(o,c) for _,o,h,l,c in segment]
    padding=max(ask-bid,point,statistics.median(wicks))
    structural=min([edge,bid]+pivots)-padding if side=="BUY" else max([edge,ask]+pivots)+padding
    if not math.isfinite(structural) or structural<=0:return empty
    return {"master_stop_price":structural,"master_stop_expires":int(now)+8,
            "master_stop_reason":"MASTER_STRUCTURAL_PROTECTION","master_stop_bar":int(bar)}
