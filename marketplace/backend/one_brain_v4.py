"""One CatBoost brain, two markets. Research/shadow only; never authorizes orders.

Train offline with chronological M1 OHLC and observed spread in price units.
Target: signed three-minute bid-close return in ATR units (not cash P&L).
"""
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import threading
import time
from market_symbols import market_family

VERSION = "ALZOOL_ONE_BRAIN_V4_SHADOW"
HORIZON = 3
WINDOW = 24
MARKETS = ("XAUUSD", "BTCUSD")
FEATURES = ("btc", "return_1", "return_3", "return_6", "return_12",
            "body", "range", "upper_wick", "lower_wick", "trend_6",
            "trend_12", "volatility", "spread_atr")
MIN_EDGE = .15

def number(value):
    n = float(value)
    if isinstance(value, bool) or not math.isfinite(n):
        raise ValueError("Nonfinite input")
    return n

def features(candles, symbol, spread):
    """Only closed, continuous M1 candles, oldest first."""
    family = market_family(symbol)
    if family not in MARKETS or len(candles) < WINDOW:
        raise ValueError("Missing market or history")
    rows = candles[-WINDOW:]
    t = [number(r["time"]) for r in rows]
    if any(b-a != 60 for a,b in zip(t,t[1:])):
        raise ValueError("Noncontinuous M1 history")
    o,h,l,c = ([number(r[k]) for r in rows] for k in ("open","high","low","close"))
    if any(not 0 < lo <= min(op,cl) <= max(op,cl) <= hi for op,hi,lo,cl in zip(o,h,l,c)):
        raise ValueError("Invalid OHLC")
    tr = [max(h[i]-l[i], abs(h[i]-c[i-1]), abs(l[i]-c[i-1])) for i in range(1,len(c))]
    atr = statistics.mean(tr[-14:])
    spread = number(spread)
    if atr <= 0 or spread < 0:
        raise ValueError("Invalid ATR/spread")
    v = [float(family=="BTCUSD"), *((c[-1]-c[-1-k])/atr for k in (1,3,6,12)),
         (c[-1]-o[-1])/atr, (h[-1]-l[-1])/atr,
         (h[-1]-max(o[-1],c[-1]))/atr, (min(o[-1],c[-1])-l[-1])/atr,
         (c[-1]-statistics.mean(c[-6:]))/atr,
         (c[-1]-statistics.mean(c[-12:]))/atr,
         statistics.pstdev([c[i]-c[i-1] for i in range(1,len(c))])/atr,
         spread/atr]
    return v, atr

def examples(rows, extra_cost_atr=0.05):
    """CSV rows: symbol,time,open,high,low,close,spread. Separate exact broker symbols."""
    extra_cost_atr = number(extra_cost_atr)
    if extra_cost_atr < 0:
        raise ValueError("Negative cost")
    groups = {}
    for row in rows:
        symbol = str(row["symbol"]).strip().upper()
        if market_family(symbol) in MARKETS:
            groups.setdefault(symbol, []).append(row)
    out = []
    for symbol, data in groups.items():
        data.sort(key=lambda r: number(r["time"]))
        if len({number(r["time"]) for r in data}) != len(data):
            raise ValueError("Duplicate timestamps: "+symbol)
        for i in range(WINDOW-1,len(data)-HORIZON):
            try:
                a,b = data[i],data[i+HORIZON]
                t,end = number(a["time"]),number(b["time"])
                if any(number(data[j+1]["time"])-number(data[j]["time"])!=60 for j in range(i,i+HORIZON)): continue
                x,atr = features(data[i-WINDOW+1:i+1],symbol,a["spread"])
                future_spread = number(b["spread"])
                if future_spread < 0: continue
                y = (number(b["close"])-number(a["close"]))/atr
                cost = max(number(a["spread"]),future_spread)/atr+extra_cost_atr
                out.append({"t":t,"end":end,"symbol":symbol,"market":market_family(symbol),
                            "x":x,"y":y,"cost":cost,"entry_cost":number(a["spread"])/atr+extra_cost_atr})
            except (ValueError, KeyError, TypeError, OverflowError): continue
    return sorted(out,key=lambda r:(r["t"],r["symbol"]))

def chronological_split(rows):
    times=sorted({r["t"] for r in rows})
    if len(times)<200: raise ValueError("Insufficient chronological history")
    cut1,cut2=times[int(.65*len(times))],times[int(.82*len(times))]
    # Purge labels crossing train/validation/test boundaries.
    return ([r for r in rows if r["end"]<cut1],
            [r for r in rows if r["t"]>=cut1 and r["end"]<cut2],
            [r for r in rows if r["t"]>=cut2])

def direction(pred, cost):
    pred,cost=number(pred),number(cost)
    if cost<0: raise ValueError("Negative cost")
    return "BUY" if pred>cost+MIN_EDGE else "SELL" if pred<-(cost+MIN_EDGE) else "WAIT"

def metrics(rows, predictions, stress_multiplier=1.):
    result={}
    last={}
    for m in MARKETS:
        pairs=[]
        for r,p in zip(rows,predictions):
            if r["market"]!=m or r["t"]<last.get(r["symbol"],-1): continue
            side=direction(p,r["entry_cost"]*stress_multiplier)
            if side=="WAIT": continue
            last[r["symbol"]]=r["end"]
            pairs.append((r["y"] if side=="BUY" else -r["y"])-r["cost"]*stress_multiplier)
        result[m]={"samples":sum(r["market"]==m for r in rows),"trades":len(pairs),
                   "mean_net_atr_proxy":sum(pairs)/len(pairs) if pairs else 0.,
                   "win_rate_proxy":sum(x>0 for x in pairs)/len(pairs) if pairs else 0.}
    return result

def train(rows, output, extra_cost_atr=.05):
    """One CPU model for both markets. No promotion without positive held-out proxies."""
    from catboost import CatBoostRegressor
    tr,va,te=chronological_split(examples(rows,extra_cost_atr))
    for subset,minimum in ((tr,200),(va,80),(te,80)):
        if any(sum(r["market"]==m for r in subset)<minimum for m in MARKETS):
            raise ValueError("Insufficient samples in one or both markets")
    model=CatBoostRegressor(iterations=180,depth=5,learning_rate=.04,
                            thread_count=1,random_seed=42,verbose=False,allow_writing_files=False)
    model.fit([r["x"] for r in tr],[r["y"] for r in tr])
    reports={}; comparisons={}
    for name,s in (("validation",va),("test",te)):
        predictions=model.predict([r["x"] for r in s],thread_count=1)
        reports[name]=metrics(s,predictions)
        # Fixed reference: extrapolate the last 3-minute ATR return.
        # Same timestamps, cost assumptions and non-overlapping trade policy.
        comparisons[name]={"momentum_baseline":metrics(s,[r["x"][2] for r in s]),
                           "double_cost_stress":metrics(s,predictions,2.)}
    qualified=all(v["trades"]>=20 and v["mean_net_atr_proxy"]>0
                  for report in reports.values() for v in report.values())
    manifest={"version":VERSION,"features":list(FEATURES),"markets":list(MARKETS),
              "extra_cost_atr":extra_cost_atr,"qualified":qualified,"reports":reports,
              "comparisons":comparisons,
              "research_end_unix":max(r["end"] for r in te),
              "broker_symbols":sorted({r["symbol"] for r in tr+va+te}),
              "execution_authorized":False,"metric":"NET_ATR_PROXY_NOT_REALIZED_CASH"}
    if qualified:
        target=Path(output)
        target.mkdir(parents=True,exist_ok=False)
        file=target/"model.cbm"
        model.save_model(str(file))
        manifest["sha256"]=hashlib.sha256(file.read_bytes()).hexdigest()
        (target/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf8")
    return manifest

def proposal(pred,cost,positions,symbol):
    """One forecast governs entry and management review. Never emit executable orders."""
    side=direction(pred,cost)
    active=[p for p in positions if str(p.get("symbol","")).upper()==str(symbol).upper()]
    types={p.get("type") for p in active}
    action="HOLD"
    if len(active)!=len(positions) or not types.issubset({0,1}) or len(types)>1:
        action="HOLD_MIXED_EXPOSURE"
    elif not active:
        action="ENTRY_REVIEW" if side!="WAIT" else "HOLD"
    else:
        open_side="BUY" if 0 in types else "SELL"
        if side not in ("WAIT",open_side):
            action="EXIT_REVIEW"
        elif side==open_side and len(active)<2:
            action="SAME_DIRECTION_REVIEW"
    return {"direction":side,"action":action,"execution_authorized":False}

_lock=threading.Lock()
_model=None
_manifest=None
_status="NOT_LOADED"
_started=False

# Isolated in-memory basket tracker; no order authority and no cash guarantee.
# MT5 floating profit + swap excludes unknown close commission/slippage.
_peaks={}
def basket_review(item, forecast, cost, now):
    symbol=str(item.get("symbol",""))
    client=str(item.get("client_id",""))
    positions=item.get("positions") or []
    base=proposal(forecast,cost,positions,symbol)
    out={**base,"floating_cash":None,"peak_cash":None,"cash_kind":"PROFIT_PLUS_SWAP_BEFORE_UNKNOWN_EXIT_COST"}
    if not client or base["action"]=="HOLD_MIXED_EXPOSURE":
        return out
    key=(client,symbol)
    with _lock:
        if not positions:
            _peaks.pop(key,None)
            return out
        # Reset when basket membership changes; never share peaks across symbols.
        try:
            tickets=tuple(sorted(str(p["ticket"]) for p in positions))
            if len(set(tickets))!=len(tickets): return out
            cash=sum(number(p["profit"])+number(p["swap"]) for p in positions)
            old=_peaks.get(key)
            peak=max(cash,old[1]) if old and old[0]==tickets and 0<=now-old[2]<=120 else cash
            _peaks[key]=(tickets,peak,now)
            if len(_peaks)>256:
                for k in sorted(_peaks,key=lambda k:_peaks[k][2])[:-256]: _peaks.pop(k,None)
        except (ValueError,KeyError,TypeError,OverflowError):
            return out
    side=base["direction"]
    open_side="BUY" if positions[0]["type"]==0 else "SELL"
    out.update(floating_cash=cash,peak_cash=peak,peak_giveback_cash=peak-cash)
    if peak>0 and cash>0 and cash<=.65*peak:
        out["action"]="PROFIT_PROTECTION_REVIEW"
    elif side not in ("WAIT",open_side):
        out["action"]="PROFIT_EXIT_REVIEW" if cash>0 else "LOSS_EXIT_REVIEW"
    elif side==open_side and len(positions)<2:
        out["action"]="ADD_ON_REVIEW" if cash>0 else "RECOVERY_COOLING_REVIEW" if cash<0 else "HOLD"
    return out

def _load(folder):
    global _model,_manifest,_status
    try:
        from catboost import CatBoostRegressor
        p=Path(folder)
        m=json.loads((p/"manifest.json").read_text(encoding="utf8"))
        file=p/"model.cbm"
        if (m.get("version")!=VERSION or m.get("features")!=list(FEATURES)
                or m.get("markets")!=list(MARKETS) or m.get("qualified") is not True
                or m.get("execution_authorized") is not False
                or hashlib.sha256(file.read_bytes()).hexdigest()!=m.get("sha256")):
            raise ValueError("Unqualified artifact")
        model=CatBoostRegressor()
        model.load_model(str(file))
        with _lock:
            _model,_manifest,_status=model,m,"READY_SHADOW"
    except Exception as exc:
        with _lock: _status="LOAD_ERROR:"+type(exc).__name__

def shadow_report(d,item,now):
    global _started,_status
    out={"version":VERSION,"mode":"SHADOW_ONLY","execution_authorized":False,
         "direction":"WAIT","action":"HOLD","symbol":item.get("symbol")}
    folder=os.getenv("ALZOOL_ONE_BRAIN_MODEL")
    if not folder: return {**out,"status":"DISABLED"}
    with _lock:
        if not _started:
            _started=True;_status="LOADING"
            threading.Thread(target=_load,args=(folder,),daemon=True).start()
        model,manifest,status=_model,_manifest,_status
    if model is None: return {**out,"status":status}
    started=time.perf_counter()
    try:
        if str(item.get("timeframe","")).upper().replace("PERIOD_","")!="M1":
            raise ValueError("M1 only")
        if d.get("symbol")!=item.get("symbol"): raise ValueError("Market mismatch")
        candles=sorted(item.get("closed_candles") or [],key=lambda r:number(r["time"]))
        bar=number(candles[-1]["time"])
        if bar!=number(d.get("bar_time")) or not 0<=number(now)-bar-60<60:
            raise ValueError("Stale bar")
        tick=item.get("tick") or {}
        bid,ask=number(tick["bid"]),number(tick["ask"])
        if not 0<bid<=ask: raise ValueError("Invalid quote")
        x,atr=features(candles,item["symbol"],ask-bid)
        pred=number(model.predict([x],thread_count=1)[0])
        cost=(ask-bid)/atr+number(manifest["extra_cost_atr"])
        return {**out,**basket_review(item,pred,cost,number(now)),
                "status":status,"forecast_atr":pred,"cost_atr":cost,"bar_time":bar,
                "model":"CatBoost","validation":manifest["reports"],
                "local_analysis_ms":round((time.perf_counter()-started)*1000,3)}
    except Exception as exc:
        return {**out,"status":"INPUT_ERROR:"+type(exc).__name__}

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv",help="M1 CSV with both markets and actual spread in price units")
    parser.add_argument("output",help="New model directory, created only if qualified")
    parser.add_argument("--extra-cost-atr",type=float,default=.05)
    args=parser.parse_args()
    with open(args.csv,encoding="utf-8-sig",newline="") as f:
        print(json.dumps(train(list(csv.DictReader(f)),args.output,args.extra_cost_atr),indent=2))
