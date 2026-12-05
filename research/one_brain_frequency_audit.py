"""ONE BRAIN V4: research-only frequency/edge audit on historical MT5 bars.

The prior 30-day test has already been inspected. Results from overlapping
history are exploratory, not independent forward validation. No model is
saved or activated and no orders are sent.
"""
import argparse
import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace/backend"))
import one_brain_v4 as brain
from one_brain_mt5_train import fetch_rows, atomic_json

EDGES=(0.,.025,.05,.10,.15,.20)
CONFIGS=(
    {"depth":5,"iterations":180,"learning_rate":.04,"balanced":False},
    {"depth":5,"iterations":180,"learning_rate":.04,"balanced":True},
    {"depth":4,"iterations":400,"learning_rate":.035,"balanced":True},
    {"depth":7,"iterations":400,"learning_rate":.035,"balanced":True},
)

def audit(rows,predictions,edge,stress=1.):
    if len(rows)!=len(predictions) or edge<0 or stress<1:
        raise ValueError("Invalid audit inputs")
    reports={}
    for market in brain.MARKETS:
        daily={};busy={};total=[];rejected={"inside_cost":0,"extra_edge":0,"overlap":0}
        for r,p in zip(rows,predictions):
            if r["market"]!=market: continue
            p=brain.number(p)
            day=datetime.fromtimestamp(r["t"],timezone.utc).date().isoformat()
            d=daily.setdefault(day,{"samples":0,"trades":0,"net_atr_proxy":0.})
            d["samples"]+=1
            cost=r["entry_cost"]*stress
            if abs(p)<=cost:
                rejected["inside_cost"]+=1;continue
            if abs(p)<=cost+edge:
                rejected["extra_edge"]+=1;continue
            if r["t"]<busy.get(r["symbol"],-1):
                rejected["overlap"]+=1;continue
            busy[r["symbol"]]=r["end"]
            outcome=(r["y"] if p>0 else -r["y"])-r["cost"]*stress
            total.append(outcome);d["trades"]+=1;d["net_atr_proxy"]+=outcome
        active=[d for d in daily.values() if d["trades"]]
        balance=peak=dd=0.
        for x in total:
            balance+=x;peak=max(peak,balance);dd=max(dd,peak-balance)
        reports[market]={"samples":sum(d["samples"] for d in daily.values()),
            "trades":len(total),"days_with_data":len(daily),"days_traded":len(active),
            "day_coverage":len(active)/len(daily) if daily else 0.,
            "trades_per_active_market_day":len(total)/len(daily) if daily else 0.,
            "total_net_atr_proxy":sum(total),"mean_net_atr_proxy":statistics.mean(total) if total else 0.,
            "win_rate_proxy":sum(x>0 for x in total)/len(total) if total else 0.,
            "drawdown_atr_proxy":dd,"rejected":rejected,"daily_utc":daily}
    return reports

def qualified(report):
    return all(v["trades"]>=20 and v["day_coverage"]>=.6 and v["mean_net_atr_proxy"]>0 for v in report.values())

def rank(row):
    # Select only by validation, never by the later test segment.
    v=row["validation"]
    return (min(x["total_net_atr_proxy"]/max(1,x["days_with_data"]) for x in v.values()),
            min(x["day_coverage"] for x in v.values()))

def compact(report):
    return {m:{k:v for k,v in d.items() if k!="daily_utc"} for m,d in report.items()}

def search(raw,extra_cost):
    from catboost import CatBoostRegressor
    tr,va,te=brain.chronological_split(brain.examples(raw,extra_cost))
    for subset,minimum in ((tr,200),(va,80),(te,80)):
        if any(sum(r["market"]==m for r in subset)<minimum for m in brain.MARKETS):
            raise ValueError("Insufficient samples in one or both markets")
    counts={m:sum(r["market"]==m for r in tr) for m in brain.MARKETS}
    x=[r["x"] for r in tr];y=[r["y"] for r in tr]
    weights=[len(tr)/(2*counts[r["market"]]) for r in tr]
    candidates=[];models={}
    for i,cfg in enumerate(CONFIGS):
        model=CatBoostRegressor(**{k:v for k,v in cfg.items() if k!="balanced"},
                               thread_count=1,random_seed=42,verbose=False,allow_writing_files=False)
        model.fit(x,y,sample_weight=weights if cfg["balanced"] else None)
        models[i]=model
        p=model.predict([r["x"] for r in va],thread_count=1)
        for edge in EDGES:
            v=audit(va,p,edge)
            s=audit(va,p,edge,2.)
            candidates.append({"config_index":i,"config":cfg,"edge":edge,
                "validation":compact(v),"double_cost_validation":compact(s),
                "eligible":qualified(v) and all(z["trades"]>=10 and z["mean_net_atr_proxy"]>0 for z in s.values())})
    eligible=[c for c in candidates if c["eligible"]]
    best=max(eligible or candidates,key=rank)
    result={"status":"NO_VALIDATION_CANDIDATE" if not eligible else "EXPLORATORY_CANDIDATE",
        "execution_authorized":False,"auto_promotion":False,"model_saved":False,
        "metric":"NET_ATR_PROXY_NOT_CASH","test_reuse_warning":"PREVIOUSLY_INSPECTED_30_DAY_HISTORY",
        "train_counts":counts,"configs_tested":len(CONFIGS),"policies_tested":len(candidates),
        "best_validation":best,"all_validation":candidates,
        "test":None}
    if eligible:
        p=models[best["config_index"]].predict([r["x"] for r in te],thread_count=1)
        v=audit(te,p,best["edge"]);s=audit(te,p,best["edge"],2.)
        result.update(test=v,double_cost_test=s,
            status="EXPLORATORY_POSITIVE" if qualified(v) and all(z["trades"]>=10 and z["mean_net_atr_proxy"]>0 for z in s.values()) else "EXPLORATORY_TEST_REJECTED")
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols",nargs=2,required=True)
    parser.add_argument("--days",type=int,default=30)
    parser.add_argument("--extra-cost-atr",type=float,required=True)
    parser.add_argument("--output",default="one-brain-research/frequency-audit.json")
    args=parser.parse_args()
    if not 7<=args.days<=90 or not math.isfinite(args.extra_cost_atr) or args.extra_cost_atr<0:
        parser.error("Invalid days or extra cost")
    import MetaTrader5 as mt5
    try:
        if not mt5.initialize(): raise RuntimeError("Connect MT5 first")
        rows,counts=fetch_rows(mt5,args.symbols,args.days,datetime.now(timezone.utc))
    finally:
        mt5.shutdown()
    result=search(rows,args.extra_cost_atr)
    result["bar_counts"]=counts
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True)
    atomic_json(path,result)
    summary={k:v for k,v in result.items() if k not in ("all_validation","test","double_cost_test")}
    if result["test"] is not None:
        summary["test"]=compact(result["test"])
        summary["double_cost_test"]=compact(result["double_cost_test"])
    print(json.dumps(summary,indent=2))
    print("FULL_REPORT:",path.resolve())

if __name__=="__main__": main()
