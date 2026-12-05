"""Research only: multi-horizon CatBoost with next-bar-open execution proxy.

One candidate model uses one horizon for both markets. Previous data may have
been inspected; no result here constitutes independent forward evidence.
Never sends orders or saves/activates a trading model.
"""
import argparse
import json
import math
import statistics
from datetime import datetime, timezone
from pathlib import Path
from one_brain_frequency_audit import brain, audit, compact, rank
from one_brain_mt5_train import fetch_rows, atomic_json

HORIZONS=(1,3,5,10,15)
EDGES=(0.,.05,.15)
COST_STRESS=2.

def build_examples(raw,horizon,extra_cost):
    if horizon not in HORIZONS or not math.isfinite(extra_cost) or extra_cost<0:
        raise ValueError("Invalid horizon or cost")
    groups={}
    for r in raw:
        s=str(r["symbol"]).strip().upper()
        if brain.market_family(s) in brain.MARKETS:
            groups.setdefault(s,[]).append(r)
    out=[]
    for symbol,data in groups.items():
        data.sort(key=lambda r:brain.number(r["time"]))
        times=[brain.number(r["time"]) for r in data]
        if len(set(times))!=len(times): raise ValueError("Duplicate bars")
        for i in range(brain.WINDOW-1,len(data)-horizon-1):
            # Signal on completed bar i; enter at open i+1 and exit at open i+1+h.
            entry=i+1;exit=entry+horizon
            if any(times[j+1]-times[j]!=60 for j in range(i,exit)): continue
            try:
                a,b,c=data[i],data[entry],data[exit]
                x,atr=brain.features(data[i-brain.WINDOW+1:i+1],symbol,a["spread"])
                spreads=[brain.number(r["spread"]) for r in (a,b,c)]
                if min(spreads)<0: continue
                op,cl=brain.number(b["open"]),brain.number(c["open"])
                if min(op,cl)<=0: continue
                # Only the signal-bar spread can be used for the entry decision.
                # Historical entry/exit bar spreads are used only to score outcomes.
                out.append({"t":times[entry],"end":times[exit],"symbol":symbol,
                    "market":brain.market_family(symbol),"x":x,"y":(cl-op)/atr,
                    "entry_cost":spreads[0]/atr+extra_cost,
                    "cost":max(spreads[1:])/atr+extra_cost})
            except (ValueError,KeyError,TypeError,OverflowError): continue
    return sorted(out,key=lambda r:(r["t"],r["symbol"]))

def boundaries(raw):
    times=sorted({brain.number(r["time"]) for r in raw})
    if len(times)<200: raise ValueError("Insufficient history")
    return times[int(.65*len(times))],times[int(.82*len(times))]

def split(rows,cuts):
    a,b=cuts
    return ([r for r in rows if r["end"]<a],
            [r for r in rows if r["t"]>=a and r["end"]<b],
            [r for r in rows if r["t"]>=b])

def qualifies(report,stress):
    return all(report[m]["trades"]>=20 and report[m]["day_coverage"]>=.6
               and report[m]["total_net_atr_proxy"]>0
               and stress[m]["trades"]>=10 and stress[m]["total_net_atr_proxy"]>0
               for m in brain.MARKETS)

def diagnostics(rows,pred):
    return {m:{"median_abs_forecast_atr":statistics.median(abs(float(p)) for r,p in zip(rows,pred) if r["market"]==m),
               "median_entry_cost_atr":statistics.median(r["entry_cost"] for r in rows if r["market"]==m)}
            for m in brain.MARKETS}

def search(raw,extra_cost):
    from catboost import CatBoostRegressor
    cuts=boundaries(raw);candidates=[];models={};tests={}
    for h in HORIZONS:
        tr,va,te=split(build_examples(raw,h,extra_cost),cuts)
        if any(sum(r["market"]==m for r in part)<n for part,n in ((tr,200),(va,80),(te,80)) for m in brain.MARKETS):
            continue
        counts={m:sum(r["market"]==m for r in tr) for m in brain.MARKETS}
        # Equal market weight. Each candidate is a single model, not an ensemble.
        model=CatBoostRegressor(depth=5,iterations=300,learning_rate=.04,
                thread_count=1,random_seed=42,verbose=False,allow_writing_files=False)
        model.fit([r["x"] for r in tr],[r["y"] for r in tr],
                  sample_weight=[len(tr)/(2*counts[r["market"]]) for r in tr])
        models[h]=model;tests[h]=te
        p=model.predict([r["x"] for r in va],thread_count=1)
        diag=diagnostics(va,p)
        for edge in EDGES:
            normal=audit(va,p,edge);stress=audit(va,p,edge,COST_STRESS)
            candidates.append({"horizon_minutes":h,"edge":edge,"validation":compact(normal),
                "double_cost_validation":compact(stress),"diagnostics":diag,
                "eligible":qualifies(normal,stress)})
    if not candidates: raise ValueError("No horizon has sufficient data")
    eligible=[c for c in candidates if c["eligible"]]
    best=max(eligible or candidates,key=rank)
    out={"status":"NO_VALIDATION_CANDIDATE" if not eligible else "EXPLORATORY_CANDIDATE",
         "metric":"NEXT_BAR_OPEN_NET_ATR_PROXY_NOT_CASH","execution_authorized":False,
         "model_saved":False,"auto_promotion":False,"horizons_tested":len(models),
         "policies_tested":len(candidates),"research_data_may_overlap_previous_tests":True,
         "best_validation":best,"all_validation":candidates,"test":None}
    if eligible:
        h=best["horizon_minutes"];te=tests[h]
        p=models[h].predict([r["x"] for r in te],thread_count=1)
        n=audit(te,p,best["edge"]);s=audit(te,p,best["edge"],COST_STRESS)
        out.update(test=n,double_cost_test=s,status="EXPLORATORY_POSITIVE" if qualifies(n,s) else "EXPLORATORY_TEST_REJECTED")
    return out

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols",nargs=2,required=True)
    parser.add_argument("--days",type=int,default=60)
    parser.add_argument("--extra-cost-atr",type=float,required=True)
    parser.add_argument("--output",default="one-brain-research/horizon-audit.json")
    args=parser.parse_args()
    if not 7<=args.days<=90 or not math.isfinite(args.extra_cost_atr) or args.extra_cost_atr<0:
        parser.error("Invalid history or cost")
    import MetaTrader5 as mt5
    try:
        if not mt5.initialize(): raise RuntimeError("Connect MT5 first")
        rows,counts=fetch_rows(mt5,args.symbols,args.days,datetime.now(timezone.utc))
    finally:
        mt5.shutdown()
    out=search(rows,args.extra_cost_atr);out["bar_counts"]=counts
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True);atomic_json(path,out)
    summary={k:v for k,v in out.items() if k not in ("all_validation","test","double_cost_test")}
    if out["test"] is not None:
        summary["test"]=compact(out["test"]);summary["double_cost_test"]=compact(out["double_cost_test"])
    print(json.dumps(summary,indent=2));print("FULL_REPORT:",path.resolve())

if __name__=="__main__": main()
