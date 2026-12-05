"""Evaluate a frozen ONE BRAIN candidate on never-before-seen bars.

No orders, no automatic promotion. MT5 bars are a proxy, not actual fills.
"""
import hashlib
import json
import time
from pathlib import Path
from datetime import datetime, timezone
import one_brain_v4 as brain

def forward_rows(rows, manifest):
    end=brain.number(manifest["research_end_unix"])
    symbols=set(manifest["broker_symbols"])
    if len(symbols)!=2 or {brain.market_family(s) for s in symbols}!=set(brain.MARKETS):
        raise ValueError("Invalid candidate symbol scope")
    actual={str(r["symbol"]).strip().upper() for r in rows}
    if actual!=symbols: raise ValueError("Forward data must match exact broker symbols")
    # Purge the entire feature window, not just its prediction timestamp.
    return [r for r in brain.examples(rows,manifest["extra_cost_atr"])
            if r["t"]-(brain.WINDOW-1)*60>end]

def evaluate(rows, folder):
    from catboost import CatBoostRegressor
    p=Path(folder)
    manifest=json.loads((p/"manifest.json").read_text(encoding="utf8"))
    file=p/"model.cbm"
    if (manifest.get("version")!=brain.VERSION or manifest.get("features")!=list(brain.FEATURES)
            or manifest.get("qualified") is not True or manifest.get("execution_authorized") is not False
            or hashlib.sha256(file.read_bytes()).hexdigest()!=manifest.get("sha256")):
        raise ValueError("Unqualified or corrupted model")
    fresh=forward_rows(rows,manifest)
    counts={m:sum(r["market"]==m for r in fresh) for m in brain.MARKETS}
    out={"status":"WAITING_FOR_UNSEEN_DATA","samples":counts,
         "after_unix":manifest["research_end_unix"],"execution_authorized":False,
         "auto_promotion":False,"metric":"FORWARD_NET_ATR_PROXY_NOT_REALIZED_CASH"}
    if min(counts.values())<80: return out
    model=CatBoostRegressor()
    model.load_model(str(file))
    predictions=[]
    latency=[]
    for row in fresh:
        t=time.perf_counter()
        predictions.append(float(model.predict([row["x"]],thread_count=1)[0]))
        latency.append((time.perf_counter()-t)*1000)
    base=brain.metrics(fresh,predictions)
    stress=brain.metrics(fresh,predictions,2.)
    ref=brain.metrics(fresh,[r["x"][2] for r in fresh])
    dates=sorted({datetime.fromtimestamp(r["t"],timezone.utc).date().isoformat() for r in fresh})
    daily={}
    for day in dates:
        # A daily split is diagnostic only; resetting overlap protection at midnight
        # may differ from the overall continuous report.
        indices=[i for i,r in enumerate(fresh) if datetime.fromtimestamp(r["t"],timezone.utc).date().isoformat()==day]
        daily[day]=brain.metrics([fresh[i] for i in indices],[predictions[i] for i in indices])
    good=all(base[m]["trades"]>=20 and base[m]["mean_net_atr_proxy"]>0
             and stress[m]["trades"]>=20 and stress[m]["mean_net_atr_proxy"]>0
             and base[m]["mean_net_atr_proxy"]*base[m]["trades"]>
                 max(0.,ref[m]["mean_net_atr_proxy"]*ref[m]["trades"])
             for m in brain.MARKETS)
    latency.sort()
    out.update(status="POSITIVE_FORWARD_RESEARCH" if good else "FORWARD_NOT_QUALIFIED",
               last_label_unix=max(r["end"] for r in fresh),report=base,double_cost=stress,
               momentum_reference=ref,daily_utc=daily,
               prediction_ms={"median":round(latency[len(latency)//2],4),
                              "p95":round(latency[min(len(latency)-1,int(.95*len(latency)))],4)})
    return out
