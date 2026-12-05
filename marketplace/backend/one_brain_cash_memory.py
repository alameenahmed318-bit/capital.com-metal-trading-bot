"""Observed realized cash evidence for ONE BRAIN; no trade or execution authority.

A closed position is attributed to the configured EA magic only if all entry
fills match it. Partial, mixed, reversed and incomplete histories are excluded.
Observed results describe the incumbent trading policy, not counterfactual V4
profit. Cash is in account currency, not necessarily USD.
"""
import math
from collections import defaultdict
from datetime import datetime, timezone
from action_cash_evidence import tag

def finite(value):
    v=float(value)
    if isinstance(value,bool) or not math.isfinite(v): raise ValueError("bad number")
    return v

def closed_position(deals,symbol,magic,now):
    if not deals: return None
    try:
        unique={}
        for d in deals:
            if d["symbol"]!=symbol: return None
            ticket=int(d["ticket"])
            if ticket<=0 or (ticket in unique and unique[ticket]!=d): return None
            unique[ticket]=d
        rows=sorted(unique.values(),key=lambda d:(finite(d["time"]),int(d["ticket"])))
        pids={int(d["position_id"]) for d in rows}
        if len(pids)!=1 or min(pids)<=0: return None
        entries=[d for d in rows if int(d["entry"])==0]
        if not entries or any(int(d["magic"])!=magic for d in entries): return None
        sides={int(d["type"]) for d in entries}
        tags={tag(d) or "ENTRY" for d in entries}
        if len(sides)!=1 or not sides.issubset({0,1}) or len(tags)!=1: return None
        side=sides.pop()
        bal=lots=net=0.
        for i,d in enumerate(rows):
            ts=finite(d["time"])
            vol=finite(d["volume"])
            cash=sum(finite(d[k]) for k in ("profit","commission","swap","fee"))
            entry,kind=int(d["entry"]),int(d["type"])
            if not 0<ts<=now or vol<=0 or (i and abs(bal)<1e-8): return None
            if entry==0 and kind==side: bal+=vol;lots+=vol
            elif entry==1 and kind==1-side: bal-=vol
            else: return None
            if bal< -1e-8: return None
            net+=cash
        if abs(bal)>1e-8 or lots<=0: return None
        return {"symbol":symbol,"side":"BUY" if side==0 else "SELL","action":tags.pop(),
                "opened":finite(rows[0]["time"]),"closed":finite(rows[-1]["time"]),
                "net":net,"lots":lots}
    except (ValueError,TypeError,OverflowError,KeyError): return None

def stats(rows):
    cash=[r["net"] for r in rows]
    net=sum(cash);lots=sum(r["lots"] for r in rows)
    running=peak=dd=0.
    for x in cash:
        running+=x;peak=max(peak,running);dd=max(dd,peak-running)
    return {"positions":len(rows),"net":round(net,8),
            "gross_profit":round(sum(x for x in cash if x>0),8),
            "gross_loss":round(sum(x for x in cash if x<0),8),
            "wins":sum(x>0 for x in cash),"net_per_lot":round(net/lots,8) if lots else None,
            "realized_drawdown":round(dd,8)}

def summarize(rows,symbols,start,end,currency):
    rows=sorted((r for r in rows if start<=r["closed"]<=end),key=lambda r:(r["closed"],r["opened"]))
    markets={}
    for symbol in symbols:
        local=[r for r in rows if r["symbol"]==symbol]
        daily={}
        day=int(start//86400)*86400
        while day<=end:
            label=datetime.fromtimestamp(day,timezone.utc).date().isoformat()
            daily[label]=stats([r for r in local if day<=r["closed"]<day+86400])
            day+=86400
        profiles={}
        for action in ("ENTRY","ADDON","COOLING","RECOVERY"):
            profiles[action]={}
            for side in ("BUY","SELL"):
                selected=[r for r in local if r["action"]==action and r["side"]==side]
                cut=int(.7*len(selected))
                if 0<cut<len(selected):
                    boundary=selected[cut]["closed"]
                    train=[r for r in selected if r["closed"]<boundary]
                    hold=[r for r in selected if r["opened"]>=boundary]
                else: train,hold=[],[]
                a,b=stats(train),stats(hold)
                enough=len(train)>=30 and len(hold)>=15
                # Do not infer causal success or use this as an execution gate.
                state=("POSITIVE_OBSERVED" if a["net"]>0 and b["net"]>0 else "NEGATIVE_OR_MIXED") if enough else "INSUFFICIENT"
                profiles[action][side]={"status":state,"train":a,"holdout":b,"all":stats(selected)}
        markets[symbol]={"total":stats(local),"daily_utc":daily,"observed_profiles":profiles}
    return {"metric":"OBSERVED_INCUMBENT_REALIZED_POSITION_CASH_NOT_V4_PROFIT",
            "currency":currency,"markets":markets,"floating_drawdown":None,
            "execution_authorized":False,"auto_promotion":False}

def read_mt5(mt5,symbols,magic,days,now):
    from datetime import timedelta
    if not isinstance(magic,int) or magic<=0: raise ValueError("Explicit positive EA magic required")
    start=now-timedelta(days=days)
    account=mt5.account_info()
    if account is None: raise RuntimeError("Account unavailable")
    recent=mt5.history_deals_get(start,now)
    current=mt5.positions_get()
    if recent is None or current is None: raise RuntimeError("MT5 history or positions unavailable")
    def record(x): return dict(x._asdict()) if hasattr(x,"_asdict") else dict(x)
    opened={int(p.identifier) for p in current}
    ids={}
    for raw in recent:
        d=record(raw)
        if d.get("symbol") in symbols and int(d.get("entry",-1)) in (1,2,3):
            pid=int(d.get("position_id",0))
            if pid>0: ids[pid]=d["symbol"]
    rows=[];skipped=0
    for pid,symbol in sorted(ids.items()):
        if pid in opened: skipped+=1;continue
        group=mt5.history_deals_get(position=pid)
        if group is None: skipped+=1;continue
        r=closed_position([record(d) for d in group],symbol,magic,now.timestamp())
        if r is None: skipped+=1
        else: rows.append(r)
    # Detect account switch during read without exposing account identity.
    after=mt5.account_info()
    if after is None or (after.login,after.server)!=(account.login,account.server):
        raise RuntimeError("Account switched during history read")
    report=summarize(rows,symbols,start.timestamp(),now.timestamp(),str(account.currency))
    report.update(excluded_positions=skipped,examined_positions=len(ids),magic=magic)
    return report
