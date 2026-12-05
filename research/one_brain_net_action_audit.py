"""Research-only net action value model with original AL-ZOOL strategy evidence.

One CatBoost model per candidate; one shared model predicts BUY/SELL net ATR
at each supported horizon. Training labels are next-bar executable-price
proxies, not actual fills. Previously inspected history is exploratory.
No order submission, model activation, or automatic promotion.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path
from datetime import datetime, timezone
import numpy as np
from one_brain_frequency_audit import brain, compact, rank
from one_brain_horizon_audit import boundaries, split, qualifies
from one_brain_mt5_train import fetch_rows, atomic_json
from strategy_engine import STRATEGIES, _CandleFeatures, candidate_evidence, analyze_market_context

WINDOW=100
HORIZONS=(1,3,5,10,15)
EDGES=(0.,.05,.10)
# One fixed original representative per family, not 200 votes or a veto.
REPRESENTATIVES=tuple(s for s in STRATEGIES if s["confirmation_id"]==1)
FEATURE_NAMES=tuple(brain.FEATURES)+("atr_ratio","trend_strength","adx","buy_quality","sell_quality",
    "buy_trap","sell_trap","support_distance","resistance_distance","vwap_distance","volume_ratio",
    "volume_available","hour_sin","hour_cos")+tuple("strategy_"+str(s["id"]) for s in REPRESENTATIVES)+("side","cost_scenario")

def progress(message):
    print("[AL-ZOOL] "+message,file=sys.stderr,flush=True)

def feature_vector(bars,symbol):
    x,atr=brain.features(bars,symbol,bars[-1]["spread"])
    ctx=analyze_market_context(bars)
    price=float(bars[-1]["close"])
    available=all("tick_volume" in r for r in bars[-30:])
    volumes=[float(r["tick_volume"]) for r in bars[-30:]] if available else []
    avg=sum(volumes[:-1])/29 if available else 0.
    ratio=volumes[-1]/avg if avg>0 else 0.
    hour=(float(bars[-1]["time"])/3600)%24
    x += [ctx["atr_ratio"],ctx["trend_strength"],ctx["adx"]/100,
          ctx["buy_quality"]/100,ctx["sell_quality"]/100,float(ctx["buy_trap"]),float(ctx["sell_trap"]),
          (price-ctx["support"])/atr,(ctx["resistance"]-price)/atr,
          (price-ctx["vwap"])/atr if ctx["vwap"] is not None else 0.,
          ratio,float(available),math.sin(hour*math.tau/24),math.cos(hour*math.tau/24)]
    shared=_CandleFeatures(bars)
    for s in REPRESENTATIVES:
        direction,_,strength=candidate_evidence(bars,s,shared)
        x.append(strength if direction=="BUY" else -strength if direction=="SELL" else 0.)
    return x,atr

def build_rows(raw,extra):
    if not math.isfinite(extra) or extra<0: raise ValueError("Invalid extra cost")
    groups={}
    for r in raw:
        symbol=str(r["symbol"]).strip().upper()
        if brain.market_family(symbol) in brain.MARKETS:
            groups.setdefault(symbol,[]).append(r)
    result={h:[] for h in HORIZONS}
    for symbol,data in groups.items():
        data.sort(key=lambda r:float(r["time"]))
        times=[float(r["time"]) for r in data]
        if len(set(times))!=len(times): raise ValueError("Duplicate bars")
        # Cache consecutive-bar run lengths once, rather than checking 100
        # timestamps repeatedly for every feature window and every horizon.
        run=[1]*len(times)
        for k in range(1,len(times)):
            if times[k]-times[k-1]==60: run[k]=run[k-1]+1
        total=max(1,len(data)-WINDOW-1)
        started=time.monotonic()
        progress(f"FEATURES {symbol}: {len(data):,} bars")
        for i in range(WINDOW-1,len(data)-2):
            done=i-WINDOW+1
            if done%1000==0:
                progress(f"FEATURES {symbol}: {done:,}/{total:,} ({100*done/total:.1f}%) | elapsed {time.monotonic()-started:.1f}s")
            if run[i]<WINDOW: continue
            entry=i+1
            try:
                x,atr=feature_vector(data[i-WINDOW+1:i+1],symbol)
                bid=brain.number(data[entry]["open"])
                entry_spread=brain.number(data[entry]["spread"])/atr
                if bid<=0 or entry_spread<0: continue
            except (ValueError,KeyError,TypeError,OverflowError): continue
            for h in HORIZONS:
                end=entry+h
                if end>=len(data): continue
                if run[end]<end-i+1: continue
                try:
                    exit_bid=brain.number(data[end]["open"])
                    exit_spread=brain.number(data[end]["spread"])/atr
                    if exit_bid<=0 or exit_spread<0: continue
                    delta=(exit_bid-bid)/atr
                    result[h].append({"t":times[entry],"end":times[end],"symbol":symbol,
                        "market":brain.market_family(symbol),"x":x,"delta":delta,
                        "buy_cost":entry_spread+extra,"sell_cost":exit_spread+extra})
                except (ValueError,KeyError,TypeError,OverflowError): continue
        progress(f"FEATURES {symbol}: DONE | {time.monotonic()-started:.1f}s")
    return {h:sorted(v,key=lambda r:(r["t"],r["symbol"])) for h,v in result.items()}

def matrix(rows,training=False):
    base=np.asarray([r["x"] for r in rows],dtype=np.float32)
    delta=np.asarray([r["delta"] for r in rows],dtype=np.float32)
    buy=np.asarray([r["buy_cost"] for r in rows],dtype=np.float32)
    sell=np.asarray([r["sell_cost"] for r in rows],dtype=np.float32)
    xs=[];ys=[]
    for stress in (1.,2.):
        for side,cost in ((1.,buy),(-1.,sell)):
            xs.append(np.column_stack((base,np.full(len(rows),side,dtype=np.float32),
                          np.full(len(rows),stress,dtype=np.float32))))
            if training: ys.append(side*delta-stress*cost)
    return np.concatenate(xs),np.concatenate(ys) if training else None

def evaluate(rows,predictions,edge,stress=1.):
    n=len(rows)
    buy,sell=predictions[:n],predictions[n:]
    if len(buy)!=n or len(sell)!=n: raise ValueError("Prediction length")
    reports={}
    for m in brain.MARKETS:
        daily={};busy={};trades=[];side_count={"BUY":0,"SELL":0};rejected=0
        for r,p,q in zip(rows,buy,sell):
            if r["market"]!=m: continue
            day=datetime.fromtimestamp(r["t"],timezone.utc).date().isoformat()
            d=daily.setdefault(day,{"samples":0,"trades":0,"net_atr_proxy":0.})
            d["samples"]+=1
            if not math.isfinite(p) or not math.isfinite(q) or max(p,q)<=edge or p==q:
                rejected+=1;continue
            if r["t"]<busy.get(r["symbol"],-1): continue
            busy[r["symbol"]]=r["end"]
            side="BUY" if p>q else "SELL"
            net=r["delta"]-stress*r["buy_cost"] if side=="BUY" else -r["delta"]-stress*r["sell_cost"]
            trades.append(net);side_count[side]+=1
            d["trades"]+=1;d["net_atr_proxy"]+=net
        total=sum(trades);peak=bal=dd=0.
        for value in trades:
            bal+=value;peak=max(peak,bal);dd=max(dd,peak-bal)
        active=sum(v["trades"]>0 for v in daily.values())
        reports[m]={"samples":sum(d["samples"] for d in daily.values()),
            "trades":len(trades),"days_with_data":len(daily),"days_traded":active,
            "day_coverage":active/len(daily) if daily else 0.,
            "total_net_atr_proxy":total,"mean_net_atr_proxy":total/len(trades) if trades else 0.,
            "win_rate_proxy":sum(x>0 for x in trades)/len(trades) if trades else 0.,
            "drawdown_atr_proxy":dd,"side_counts":side_count,"rejected_nonpositive_edge":rejected,
            "daily_utc":daily}
    return reports

def search(raw,extra):
    from catboost import CatBoostRegressor
    progress("Building closed-candle strategy features and labels")
    cuts=boundaries(raw);rows_by_h=build_rows(raw,extra)
    progress("Feature preparation complete. Starting five horizon models.")
    candidates=[];models={};tests={}
    for h,rows in rows_by_h.items():
        tr,va,te=split(rows,cuts)
        if any(sum(r["market"]==m for r in part)<n for part,n in ((tr,200),(va,80),(te,80)) for m in brain.MARKETS): continue
        progress(f"TRAIN {h}m: {len(tr):,} source samples; {len(tr)*4:,} action/cost rows")
        x,y=matrix(tr,True)
        counts={m:sum(r["market"]==m for r in tr) for m in brain.MARKETS}
        weights=np.tile([len(tr)/(2*counts[r["market"]]) for r in tr],4)
        model=CatBoostRegressor(depth=5,iterations=300,learning_rate=.04,
            thread_count=2,random_seed=42,verbose=False,allow_writing_files=False)
        model.fit(x,y,sample_weight=weights,verbose=50)
        progress(f"TRAIN {h}m: DONE; evaluating validation")
        del x,y,weights
        models[h]=model;tests[h]=te
        xx,_=matrix(va);pred=model.predict(xx,thread_count=2);n=len(va)
        for edge in EDGES:
            normal=evaluate(va,pred[:2*n],edge)
            stress=evaluate(va,pred[2*n:],edge,2.)
            candidates.append({"horizon_minutes":h,"edge":edge,"validation":compact(normal),
                "double_cost_validation":compact(stress),"eligible":qualifies(normal,stress)})
    if not candidates: raise ValueError("Insufficient data")
    progress(f"Validation complete: {len(candidates)} policies")
    eligible=[c for c in candidates if c["eligible"]]
    # Avoid ranking zero-trade candidates above actual trading candidates in failure diagnostics.
    traded=[c for c in candidates if all(x["trades"]>0 for x in c["validation"].values())]
    best=max(eligible or traded or candidates,key=rank)
    out={"status":"NO_VALIDATION_CANDIDATE" if not eligible else "EXPLORATORY_CANDIDATE",
        "metric":"DIRECTIONAL_NET_ATR_PROXY_NOT_CASH","model_saved":False,"execution_authorized":False,
        "auto_promotion":False,"research_data_may_overlap_previous_tests":True,
        "feature_count":len(FEATURE_NAMES),"original_strategy_count":len(REPRESENTATIVES),
        "policies_tested":len(candidates),"best_validation":best,"all_validation":candidates,"test":None}
    if eligible:
        h=best["horizon_minutes"];te=tests[h]
        progress(f"TEST {h}m: evaluating selected policy on {len(te):,} samples")
        xx,_=matrix(te);p=models[h].predict(xx,thread_count=2);n=len(te)
        normal=evaluate(te,p[:2*n],best["edge"]);stress=evaluate(te,p[2*n:],best["edge"],2.)
        out.update(test=normal,double_cost_test=stress,status="EXPLORATORY_POSITIVE" if qualifies(normal,stress) else "EXPLORATORY_TEST_REJECTED")
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbols",nargs=2,required=True)
    p.add_argument("--days",type=int,default=60)
    p.add_argument("--extra-cost-atr",type=float,required=True)
    p.add_argument("--output",default="one-brain-research/net-action-audit.json")
    args=p.parse_args()
    if not 7<=args.days<=90 or not math.isfinite(args.extra_cost_atr) or args.extra_cost_atr<0:
        p.error("Invalid days or cost")
    progress("Connecting to MT5 (read only)")
    import MetaTrader5 as mt5
    try:
        if not mt5.initialize(): raise RuntimeError("Connect MT5 first")
        progress(f"Reading {args.days} days of M1 bars: {args.symbols}")
        rows,counts=fetch_rows(mt5,args.symbols,args.days,datetime.now(timezone.utc))
        progress(f"History loaded: {counts}")
    finally: mt5.shutdown()
    report=search(rows,args.extra_cost_atr);report["bar_counts"]=counts
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True);atomic_json(path,report)
    summary={k:v for k,v in report.items() if k not in ("all_validation","test","double_cost_test")}
    if report["test"] is not None:
        summary["test"]=compact(report["test"]);summary["double_cost_test"]=compact(report["double_cost_test"])
    print(json.dumps(summary,indent=2));print("FULL_REPORT:",path.resolve())

if __name__=="__main__": main()
