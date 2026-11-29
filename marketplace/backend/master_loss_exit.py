"""Discretionary MASTER loss exit. Entry approval is not exit evidence.
Two closed candles and fresh, material model evidence must agree with price.
Broker SL and independent emergency protection are never delayed by this policy.
Thresholds are provisional demo-review values, not a profitability guarantee.
"""
import math

MIN_CONVICTION=.60
MIN_EVIDENCE_MASS=.12
MIN_BODY_ATR=.12
MAX_SPREAD_ATR=.25
MAX_RETRACE_ATR=.15

def number(v):
    try:
        if isinstance(v,bool):return None
        n=float(v)
        return n if math.isfinite(n) else None
    except (TypeError,ValueError,OverflowError):
        return None

def market_confirmation(decision,snapshot,direction):
    # The same closed M1 stream used by the engine; exclude the forming candle.
    candles=snapshot.get("closed_candles") or []
    if str(snapshot.get("timeframe","")).upper().replace("PERIOD_","")!="M1" or len(candles)<17:
        return "MISSING_EXIT_M1_CONTEXT"
    bars=[]
    for row in candles[:17]:
        if not isinstance(row,dict):return "INVALID_EXIT_CANDLE"
        t,o,h,l,c=(number(row.get(k)) for k in ("time","open","high","low","close"))
        if None in (t,o,h,l,c) or t<=0 or l<=0 or not l<=min(o,c)<=max(o,c)<=h:
            return "INVALID_EXIT_CANDLE"
        bars.append((t,o,h,l,c))
    if bars[0][0]!=number(decision.get("bar_time")) or any(a[0]-b[0]!=60 for a,b in zip(bars,bars[1:])):
        return "STALE_OR_GAPPED_EXIT_CANDLES"
    # Volatility from 14 bars preceding the two confirmation candles.
    atr=sum(max(bars[i][2]-bars[i][3],abs(bars[i][2]-bars[i+1][4]),
                abs(bars[i][3]-bars[i+1][4])) for i in range(2,16))/14
    if not math.isfinite(atr) or atr<=0:return "INVALID_EXIT_ATR"
    sign=1 if direction=="BUY" else -1
    a,b=bars[:2]
    if any(sign*(x[4]-x[1])<MIN_BODY_ATR*atr for x in (a,b)) or sign*(a[4]-b[4])<MIN_BODY_ATR*atr:
        return "HOLD_TEMPORARY_REVERSAL"
    # A two-candle move that remains inside the preceding range is not enough.
    boundary=max(x[2] for x in bars[2:5]) if sign>0 else min(x[3] for x in bars[2:5])
    if sign*(a[4]-boundary)<MIN_BODY_ATR*atr:return "HOLD_NO_STRUCTURE_BREAK"
    tick=snapshot.get("tick") or {}
    bid,ask=number(tick.get("bid")),number(tick.get("ask"))
    if bid is None or ask is None or not 0<bid<=ask:return "HOLD_NO_LIVE_QUOTE"
    if ask-bid>MAX_SPREAD_ATR*atr:return "HOLD_WIDE_SPREAD"
    # Use the price at which the threatened side would actually close.
    executable=ask if direction=="BUY" else bid
    if sign*(executable-a[4])< -MAX_RETRACE_ATR*atr:return "HOLD_REVERSAL_RETRACED"
    return "CONFIRMED"

def propose(decision,snapshot,review,mode,fresh,owner,now):
    result={"master_loss_exit_side":"WAIT","master_loss_exit_keys":"",
            "master_loss_exit_expires":0,"master_loss_exit_reason":"NO_FRESH_MASTER_EXIT"}
    def hold(reason):return {**result,"master_loss_exit_reason":reason}
    if not owner or mode!="MASTER" or not fresh or snapshot.get("recovery_cycle_active") is True or snapshot.get("orders"):
        return result
    if decision.get("symbol")!=snapshot.get("symbol") or not snapshot.get("symbol"):
        return result
    trial=(decision.get("master") or {}).get("balanced_entry") or {}
    direction=trial.get("model_direction")
    conviction=number(trial.get("model_conviction"))
    mass=number(trial.get("evidence_mass"))
    if direction not in ("BUY","SELL") or not trial.get("used_models") or conviction is None or mass is None:
        return hold("HOLD_NO_INDEPENDENT_AI_EVIDENCE")
    sign=1 if direction=="BUY" else -1
    if sign*conviction<MIN_CONVICTION or mass<MIN_EVIDENCE_MASS:
        return hold("HOLD_WEAK_REVERSAL")
    # Entry approval, strategy ID, and number of responding models are not gates.
    side="SELL" if direction=="BUY" else "BUY"
    target_type=1 if side=="SELL" else 0
    positions=snapshot.get("positions") or []
    if not positions or len(positions)>=200 or any(not isinstance(x,dict) or x.get("symbol")!=snapshot.get("symbol") for x in positions):
        return result
    rows=[x for x in positions if number(x.get("type"))==target_type]
    if not rows:return result
    keys=[];net=0.;latest_open=0.
    for row in rows:
        ticket=str(row.get("ticket",""))
        v=number(row.get("volume"));profit=number(row.get("profit"));swap=number(row.get("swap"));opened=number(row.get("time"))
        if not ticket.isascii() or not ticket.isdigit() or int(ticket)<=0 or v is None or v<=0 or profit is None or swap is None or opened is None or opened<=0:
            return hold("HOLD_INVALID_BASKET")
        key=f"{ticket}:{v:.2f};"
        if key in keys:return hold("HOLD_INVALID_BASKET")
        keys.append(key);net+=profit+swap;latest_open=max(latest_open,opened)
    if net>=0 or not math.isfinite(net):return hold("HOLD_NOT_NEGATIVE")
    bar=number(decision.get("bar_time"))
    if bar is None or latest_open>bar-60:return hold("HOLD_NEW_BASKET_CONFIRMATION")
    reason=market_confirmation(decision,snapshot,direction)
    if reason!="CONFIRMED":return hold(reason)
    return {"master_loss_exit_side":side,"master_loss_exit_keys":"".join(sorted(keys)),
            "master_loss_exit_expires":int(now)+8,"master_loss_exit_reason":"CONFIRMED_M1_STRUCTURE_REVERSAL",
            "master_loss_exit_count":len(keys)}
