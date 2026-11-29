"""Offline diagnostics on archived MT5 M1 fixtures; no credentials, API or orders."""
import json, math, statistics, sys
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/"research"))
import parallel_shadow_worker as w

def main():
    w.NAMES=("TCN","Patch Transformer","GRU")
    w.ENTRY_HORIZON=1
    w.USE_ANOMALY=False
    results={}
    for tag in ("gold","btc"):
        data=json.loads((ROOT/"tests"/"fixtures"/f"v3_replacement_{tag}_m1.json").read_text())
        bars=np.asarray(data["bars"],dtype=np.float64)
        eligible=[i for i in range(47,len(bars)-1,2) if bars[i+1,0]-bars[i-47,0]==48*60]
        if len(eligible)<300:raise RuntimeError(f"{tag}: insufficient contiguous history")
        fitted=w.fit(bars,8,(),0)
        if set(fitted[0])!=set(w.NAMES):raise RuntimeError(f"{tag}: missing model")
        samples={n:[] for n in w.NAMES}
        for i in eligible[int(.8*len(eligible)):][::2]:
            diag={};monitor={}
            pred,atr=w.predict(fitted,bars[i-47:i+1],monitor=monitor,diagnostics=diag)
            if atr<=0 or set(diag)!=set(w.NAMES):raise RuntimeError("missing diagnostics")
            for n,d in diag.items():
                raw=d["raw_forecast"]
                if not math.isfinite(raw):raise RuntimeError("nonfinite forecast")
                status=d["signal_status"]
                if status=="WAIT_LOW_EDGE" and pred.get(n)!=0:raise RuntimeError("WAIT mismatch")
                if status=="MONITOR_ONLY" and n in pred:raise RuntimeError("monitor emitted signal")
                # historical close/open proxy, not executable quotes or realized profit
                cost=.5*(bars[i+1,6]*bars[i+1,7]*2)/atr+.24
                move=float(np.clip((bars[i+1,4]-bars[i+1,1])/atr,-6,6))
                samples[n].append((raw,status,math.copysign(1,raw)*move-cost))
        report={}
        for n,rows in samples.items():
            raw=[r[0] for r in rows];signals=[r[2] for r in rows if r[1]=="SIGNAL"]
            report[n]={"test_samples":len(rows),"raw_exact_zero_pct":100*sum(v==0 for v in raw)/len(rows),
                "raw_std_atr":statistics.pstdev(raw),"wait_low_edge_pct":100*sum(r[1]=="WAIT_LOW_EDGE" for r in rows)/len(rows),
                "monitor_only_pct":100*sum(r[1]=="MONITOR_ONLY" for r in rows)/len(rows),
                "qualified_signals":len(signals),"net_proxy_atr":sum(signals),
                "threshold_atr":fitted[2][n] if math.isfinite(fitted[2][n]) else None}
        # Refit both tree advisers with the actual worker's chronological
        # validation and untouched holdout, on the same archived fixture.
        import arena_live_worker as tree
        tree.ENTRY_HORIZON=1
        records=[dict(zip(w.FIELDS,map(float,row))) for row in bars]
        samples_tree=tree.entry_samples(records)
        for name in ("CatBoost","Extra Trees"):
            sides={}
            for side in ("BUY","SELL"):
                _,detail=tree.validated_fit(name,samples_tree,lambda r:r["time"],
                    lambda r:r["end"],lambda r:r["x"],lambda r:r[side.lower()])
                sides[side]=detail
            report[name]={"sides":sides,"qualified":any(r.get("status")=="PASSED" for r in sides.values())}
        results[tag]={"symbol":data["symbol"],"source":data["source"],"models":report}
    print(json.dumps(results,indent=2,allow_nan=False))
    (ROOT/"review"/"alzool"/"offline_model_report.json").write_text(json.dumps(results,indent=2,allow_nan=False))
if __name__=="__main__":main()
