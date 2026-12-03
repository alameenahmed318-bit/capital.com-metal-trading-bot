"""Pure chronological quote-evidence validation; no execution or network."""
import math

EXTRA_STRESS_ATR = 0.30

def split_rows(rows):
    """Three chronological partitions; purge outcomes crossing boundaries."""
    rows=sorted(rows,key=lambda r:r["at"])
    a,b=int(len(rows)*.60),int(len(rows)*.80)
    if not a or b<=a or b>=len(rows):
        return [],[],[]
    train=[r for r in rows[:a] if r["end"]<rows[a]["at"]]
    validation=[r for r in rows[a:b] if r["end"]<rows[b]["at"]]
    return train,validation,rows[b:]

def metrics(predictions, rows, stress=EXTRA_STRESS_ATR, *, cutoff=None):
    """Observed executable-quote return in ATR, not actual cash P&L."""
    if len(predictions)!=len(rows):
        raise ValueError("Prediction alignment mismatch")
    cutoff=stress if cutoff is None else float(cutoff)
    if not math.isfinite(cutoff) or cutoff<0:raise ValueError("Invalid cutoff")
    net=0.;peak=0.;dd=0.;count=0;wins=0
    for p,r in zip(predictions,rows):
        if len(p)!=2 or any(not math.isfinite(x) for x in p):
            raise ValueError("Invalid prediction")
        i=max(range(2),key=lambda i:p[i])
        if p[i]<=cutoff or p[0]==p[1]:
            continue
        outcome=float(r["y"][i])-stress
        if not math.isfinite(outcome):
            raise ValueError("Invalid outcome")
        count+=1;wins+=outcome>0;net+=outcome
        peak=max(peak,net);dd=max(dd,peak-net)
    return {"signals":count,"net_atr":net,"drawdown_atr":dd,"wins":wins}

def assess(predictions,rows,*,cutoff=EXTRA_STRESS_ATR):
    """Require positive two chronological holdout halves; no threshold search."""
    if len(predictions)!=len(rows):
        raise ValueError("Prediction alignment mismatch")
    cut=len(rows)//2
    all_m=metrics(predictions,rows,cutoff=cutoff)
    halves=[metrics(predictions[:cut],rows[:cut],cutoff=cutoff),metrics(predictions[cut:],rows[cut:],cutoff=cutoff)]
    passed=all_m["signals"]>=30 and all(h["signals"]>=10 and h["net_atr"]>0 for h in halves)
    return {"passed":passed,"overall":all_m,"halves":halves,
            "metric":"QUOTE_PROXY_ATR_NOT_REALIZED_CASH","stress_atr":EXTRA_STRESS_ATR,
            "cutoff_atr":cutoff,"reason":"PASSED" if passed else "NO_SIGNALS" if not all_m["signals"] else "INSUFFICIENT_OR_NEGATIVE_HOLDOUT"}

def excluded_models(rows,names,forecasts):
    """Quarantine repeated negative quote outcomes; continue collecting evidence."""
    excluded=[]
    for n in names:
        q=[]
        for r in rows:
            v=forecasts(r).get(n,0.)
            if abs(v)>.05:
                y=float(r["y"][0 if v>0 else 1])-EXTRA_STRESS_ATR
                if math.isfinite(y):q.append(y)
        if len(q)>=60 and sum(q[-60:-30])<0 and sum(q[-30:])<0:
            excluded.append(n)
    return tuple(excluded)

def compatible_exclusions(previous, horizons):
    """Do not re-enable a losing adviser merely because another misses a poll."""
    before=previous.get("forecast_horizons") or {}
    return sorted(n for n in previous.get("excluded",())
                  if n in before and (n not in horizons or before[n]==horizons[n]))

def select_policy(pa,pb,rows):
    """Tune forecast cutoff separately from the unchanged realized stress cost.
    Only validation rows are permitted. No profitable candidate means abstain.
    """
    candidates=[]
    for w in (0.,.25,.5,.75,1.):
        pred=[[w*a[i]+(1-w)*b[i] for i in range(2)] for a,b in zip(pa,pb)]
        for cutoff in (.30,.15,.05,0.):
            m=metrics(pred,rows,cutoff=cutoff)
            candidates.append({"weight":w,"cutoff_atr":cutoff,**m})
    viable=[c for c in candidates if c["signals"]>=15 and c["net_atr"]>0]
    selected=max(viable,key=lambda c:(c["net_atr"]-.5*c["drawdown_atr"],c["cutoff_atr"])) if viable else None
    return selected,candidates
