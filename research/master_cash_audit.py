"""Offline broker-deal cash report. Input: one account, one currency, full deal history.
No trading API, credentials, database access or live execution."""
import argparse
import csv
import json
import math
from collections import defaultdict
from datetime import datetime, timezone, timedelta

def finite(v):
    n=float(v)
    if not math.isfinite(n):
        raise ValueError("Non-finite deal value")
    return n

def report(deals, symbol, magic, currency, utc_offset=0):
    tz=timezone(timedelta(hours=utc_offset))
    groups=defaultdict(list)
    seen={}
    for d in deals:
        if d.get("symbol")!=symbol:
            continue
        ticket=str(d["ticket"])
        if ticket in seen:
            if d!=seen[ticket]:
                raise ValueError("Conflicting duplicate deal "+ticket)
            continue
        seen[ticket]=d
        groups[str(d["position_id"])].append(d)
    days=defaultdict(lambda:{"net":0.,"gross_profit":0.,"gross_loss":0.,"costs":0.,"deals":0})
    outcomes=[]
    events=[]
    incomplete=0
    for pid,group in groups.items():
        if not any(str(d.get("magic"))==str(magic) and int(d["entry"])==0 for d in group):
            continue
        # Reject ambiguous positions instead of attributing other systems' trades.
        if any(str(d.get("magic"))!=str(magic) for d in group):
            incomplete+=1
            continue
        try:
            rows=sorted(group,key=lambda d:(finite(d["time"]),int(d["ticket"])))
            entries=[d for d in rows if int(d["entry"])==0]
            exits=[d for d in rows if int(d["entry"]) in (1,3)]
            if not entries or not exits or len(entries)+len(exits)!=len(rows):
                raise ValueError("Incomplete position")
            sides={int(d["type"]) for d in entries}
            if sides not in ({0},{1}):
                raise ValueError("Ambiguous entry")
            side=next(iter(sides))
            volume=0.
            cash=[]
            for d in rows:
                entry=int(d["entry"])
                vol=finite(d["volume"])
                if vol<=0 or int(d["type"])!=(side if entry==0 else 1-side):
                    raise ValueError("Invalid direction or volume")
                volume+=vol if entry==0 else -vol
                if volume< -1e-7:
                    raise ValueError("Exit before entry")
                stamp=finite(d["time"])
                if stamp<=0:
                    raise ValueError("Invalid time")
                profit=finite(d["profit"])
                costs=sum(finite(d[k]) for k in ("commission","swap","fee"))
                cash.append((stamp,int(d["ticket"]),profit,costs))
            if abs(volume)>1e-7:
                raise ValueError("Unclosed volume")
        except (ValueError,TypeError,KeyError,OverflowError):
            incomplete+=1
            continue
        net=sum(p+c for _,_,p,c in cash)
        outcomes.append({"closed_at":cash[-1][0],"side":"BUY" if side==0 else "SELL","net":net})
        for stamp,ticket,p,c in cash:
            day=datetime.fromtimestamp(stamp,tz).date().isoformat()
            item=days[day]
            item["net"]+=p+c
            item["gross_profit"]+=max(p,0.)
            item["gross_loss"]+=min(p,0.)
            item["costs"]+=c
            item["deals"]+=1
            events.append((stamp,ticket,p+c))
    outcomes.sort(key=lambda r:r["closed_at"])
    balance=peak=drawdown=0.
    for _,_,net in sorted(events):
        balance+=net
        peak=max(peak,balance)
        drawdown=max(drawdown,peak-balance)
    def stats(items):
        return {"positions":len(items),"net":round(sum(r["net"] for r in items),8),
                "wins":sum(r["net"]>0 for r in items)}
    cut=int(len(outcomes)*.7)
    return {"symbol":symbol,"currency":currency,"magic":str(magic),"utc_offset":utc_offset,
            "metric":"REALIZED_CASH_COMPLETE_POSITIONS_ONLY","execution_authorized":False,
            "daily":{day:{k:round(v,8) if isinstance(v,float) else v for k,v in r.items()} for day,r in sorted(days.items())},
            "all":stats(outcomes),"train":stats(outcomes[:cut]),"holdout":stats(outcomes[cut:]),
            "by_side":{side:stats([r for r in outcomes if r["side"]==side]) for side in ("BUY","SELL")},
            "realized_drawdown":round(drawdown,8),"excluded_incomplete_positions":incomplete,
            "floating_drawdown":None,"causal_model_attribution":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv_file")
    p.add_argument("--symbol",required=True)
    p.add_argument("--magic",required=True)
    p.add_argument("--currency",required=True)
    p.add_argument("--utc-offset",type=float,default=0.)
    a=p.parse_args()
    with open(a.csv_file,newline="",encoding="utf-8-sig") as f:
        result=report(csv.DictReader(f),a.symbol,a.magic,a.currency,a.utc_offset)
    print(json.dumps(result,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
