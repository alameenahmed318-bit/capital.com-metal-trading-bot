"""Server-side gross lot preflight; broker cash-risk check remains in the EA."""
import math

def positive(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)):return None
    return float(value) if math.isfinite(value) and value>0 else None

def check(snapshot,lots=None):
    policy=snapshot.get("terminal_risk_policy")
    if not isinstance(policy,dict) or policy.get("version")!=310:return False
    per=positive(policy.get("per_order_lots"));total=positive(policy.get("total_lots"))
    amount=positive(policy.get("entry_lot") if lots is None else lots)
    if per is None or total is None or amount is None or total<per or amount>per+1e-8:return False
    gross=0.0
    for key in ("positions","orders"):
        rows=snapshot.get(key)
        if not isinstance(rows,list) or len(rows)>=200:return False
        for row in rows:
            if not isinstance(row,dict):return False
            v=positive(row.get("volume"))
            if v is None:return False
            gross+=v
    return math.isfinite(gross) and gross+amount<=total+1e-8
