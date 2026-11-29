"""Explicit MASTER loss-exit proposal; no account-type restriction.
Uses current MASTER directional evidence independently of entry approval.
No order execution, fixed cash stop, or changes to emergency SL.
"""
import math
from smart_profit_advice import master_bias

def number(v):
    try:
        n=float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError, OverflowError):
        return None

def propose(decision, snapshot, review, mode, fresh, owner, now):
    result={"master_loss_exit_side":"WAIT","master_loss_exit_keys":"",
            "master_loss_exit_expires":0,"master_loss_exit_reason":"NO_FRESH_MASTER_EXIT"}
    if (not owner or mode!="MASTER" or not fresh
        or snapshot.get("recovery_cycle_active") is True
        or snapshot.get("orders")):
        return result
    trial=(decision.get("master") or {}).get("balanced_entry") or {}
    # Entry eligibility, strategy ID and entry score do not determine exits.
    if trial:
        direction=trial.get("model_direction")
        conviction=number(trial.get("model_conviction"))
        mass=number(trial.get("evidence_mass"))
        valid=bool(trial.get("used_models") and mass is not None and mass>0 and conviction is not None)
        bias={"smart_profit_bias_valid":valid,"smart_profit_bias":conviction if valid else 0.0}
    else:
        # Compatibility for older decision payloads without independent model evidence.
        if review.get("approved") is not True:
            return result
        direction=decision.get("decision")
        bias=master_bias(decision,fresh)
    if direction not in ("BUY","SELL") or decision.get("symbol")!=snapshot.get("symbol"):
        return result
    if not bias["smart_profit_bias_valid"] or bias["smart_profit_bias"]*(1 if direction=="BUY" else -1)<=0:
        return result
    side="SELL" if direction=="BUY" else "BUY"
    target_type=1 if side=="SELL" else 0
    positions=snapshot.get("positions") or []
    # Refuse potentially truncated telemetry and mixed-symbol accounts.
    if not positions or len(positions)>=200 or any(x.get("symbol")!=snapshot.get("symbol") for x in positions):
        return result
    rows=[x for x in positions if number(x.get("type"))==target_type]
    if not rows:
        return result
    keys=[]
    net=0.
    for row in rows:
        ticket=str(row.get("ticket",""))
        v=number(row.get("volume")); profit=number(row.get("profit")); swap=number(row.get("swap"))
        if not ticket.isascii() or not ticket.isdigit() or int(ticket)<=0 or v is None or v<=0 or profit is None or swap is None:
            return result
        key=f"{ticket}:{v:.2f};"
        if key in keys:
            return result
        keys.append(key)
        net+=profit+swap
    if net>=0 or not math.isfinite(net):
        return result
    return {"master_loss_exit_side":side,"master_loss_exit_keys":"".join(sorted(keys)),
            "master_loss_exit_expires":int(now)+8,"master_loss_exit_reason":"FRESH_MASTER_REVERSAL_NEGATIVE_BASKET",
            "master_loss_exit_count":len(keys)}
