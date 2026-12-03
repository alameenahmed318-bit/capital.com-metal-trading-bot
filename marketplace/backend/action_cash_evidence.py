"""Chronological realized action outcomes, not counterfactual trade advice."""
import math
from collections import defaultdict

PREFIXES={"ALZOOL-ADD":"ADDON","ALZOOL-COOL":"COOLING","ALZOOL-RECOVERY":"RECOVERY"}

def tag(d):
    for field in ("strategy_comment","comment"):
        value=str(d.get(field) or "").upper()
        for prefix,action in PREFIXES.items():
            if value.startswith(prefix):
                return action
    return None

def stats(rows):
    cash=[r[1] for r in rows]
    lots=sum(r[2] for r in rows)
    net=sum(cash)
    peak=balance=dd=0.
    for n in cash:
        balance+=n;peak=max(peak,balance);dd=max(dd,peak-balance)
    return {"positions":len(rows),"net":round(net,8),"wins":sum(n>0 for n in cash),
            "net_per_lot":round(net/lots,8) if lots else None,"realized_drawdown":round(dd,8)}

def summarize(deals,symbol,now):
    """One exact broker symbol and client; full position records only."""
    groups=defaultdict(dict)
    conflicted=set()
    for d in deals or []:
        if not isinstance(d,dict) or d.get("symbol")!=symbol:
            continue
        pid=str(d.get("position_id") or "");ticket=str(d.get("ticket") or "")
        if not pid or not ticket:
            continue
        old=groups[pid].get(ticket)
        if old is not None and old!=d:
            conflicted.add(pid)
        groups[pid][ticket]=d
    buckets=defaultdict(list)
    incomplete=0
    for pid,group in groups.items():
        ds=list(group.values())
        if not any(tag(d) for d in ds):
            continue
        try:
            if pid in conflicted:
                raise ValueError("duplicate")
            rows=sorted(ds,key=lambda d:(float(d["time"]),int(d["ticket"])))
            ins=[d for d in rows if int(d["entry"])==0]
            actions={tag(d) for d in ins}
            sides={int(d.get("type",d.get("deal_type"))) for d in ins}
            if len(actions)!=1 or None in actions or sides not in ({0},{1}):
                raise ValueError("unattributed")
            action=next(iter(actions));side=next(iter(sides))
            balance=net=lots=0.
            for d in rows:
                stamp=float(d["time"]);vol=float(d["volume"])
                cash=[float(d[k]) for k in ("profit","commission","swap","fee")]
                entry=int(d["entry"]);kind=int(d.get("type",d.get("deal_type")))
                if not all(map(math.isfinite,[stamp,vol,*cash])) or not 0<stamp<=now or vol<=0:
                    raise ValueError("bad values")
                if entry==0 and kind==side:
                    balance+=vol;lots+=vol
                elif entry in (1,3) and kind==1-side:
                    balance-=vol
                else:
                    raise ValueError("ambiguous")
                if balance< -1e-7:
                    raise ValueError("volume")
                net+=sum(cash)
            if abs(balance)>1e-7 or lots<=0 or not math.isfinite(net):
                raise ValueError("unclosed")
            end=float(rows[-1]["time"])
            buckets[(action,"BUY" if side==0 else "SELL")].append((end,net,lots))
        except (ValueError,TypeError,KeyError,OverflowError):
            incomplete+=1
    result={}
    for action in PREFIXES.values():
        result[action]={}
        for side in ("BUY","SELL"):
            rows=sorted(buckets[(action,side)])
            cut=int(len(rows)*.7)
            # Keep identical exit timestamps on the same side of the boundary.
            while 0<cut<len(rows) and rows[cut-1][0]==rows[cut][0]:
                cut-=1
            train,holdout=stats(rows[:cut]),stats(rows[cut:])
            enough=train["positions"]>=30 and holdout["positions"]>=15
            status=("POSITIVE_OBSERVED" if train["net"]>0 and holdout["net"]>0 else "NEGATIVE_OR_MIXED") if enough else "INSUFFICIENT"
            result[action][side]={"all":stats(rows),"train":train,"holdout":holdout,"status":status}
    return {"symbol":symbol,"actions":result,"incomplete":incomplete,
            "metric":"OBSERVED_ACTION_POSITION_CASH_NOT_CAUSAL","execution_authorized":False,
            "floating_drawdown":None}
