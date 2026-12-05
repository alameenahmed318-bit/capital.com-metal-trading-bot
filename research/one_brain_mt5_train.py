"""Read-only MT5 history acquisition and repeatable shadow training.
No orders, account credentials, terminal login or live model activation.
Run locally with an already connected MT5 terminal and exact broker symbols.
Historical bar spread is a proxy; it is not an executable tick replay.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time
from datetime import datetime, timezone, timedelta
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace/backend"))
import one_brain_v4 as brain

def fetch_rows(mt5, symbols, days, now):
    if len(symbols)!=2 or {brain.market_family(s) for s in symbols}!=set(brain.MARKETS):
        raise ValueError("Supply one exact gold and one exact bitcoin symbol")
    rows=[]
    stats={}
    for symbol in symbols:
        info=mt5.symbol_info(symbol)
        if info is None or not float(info.point)>0:
            raise RuntimeError("Unknown symbol: "+symbol)
        rates=mt5.copy_rates_range(symbol,mt5.TIMEFRAME_M1,now-timedelta(days=days),now)
        if rates is None or len(rates)==0:
            raise RuntimeError("No M1 history: "+symbol)
        count=0
        for r in rates:
            t=int(r["time"])
            # Do not include a forming bar or a missing/zero spread quote.
            if t+60>now.timestamp() or int(r["spread"])<=0: continue
            row={"symbol":symbol,"time":t,
                 **{k:float(r[k]) for k in ("open","high","low","close")},
                 "spread":float(r["spread"])*float(info.point)}
            try:
                volume=float(r["tick_volume"])
                if volume>=0 and volume<float("inf"): row["tick_volume"]=volume
            except (KeyError,ValueError,IndexError,TypeError):
                pass
            rows.append(row)
            count+=1
        if count<600: raise RuntimeError("Insufficient closed bars with spread: "+symbol)
        stats[symbol]=count
    return rows,stats

def atomic_json(path, data):
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(data,indent=2),encoding="utf8")
    os.replace(temp,path)

def run_once(mt5,args):
    root=Path(args.output)
    root.mkdir(parents=True,exist_ok=True)
    rows,counts=fetch_rows(mt5,args.symbols,args.days,datetime.now(timezone.utc))
    if getattr(args,"magic",None) is not None:
        import one_brain_cash_memory as cash
        atomic_json(root/"cash-memory.json",cash.read_mt5(mt5,args.symbols,args.magic,args.days,datetime.now(timezone.utc)))
    if getattr(args,"forward_candidate",None):
        import one_brain_forward as forward
        atomic_json(root/"forward-report.json",forward.evaluate(rows,args.forward_candidate))
    newest={s:max(r["time"] for r in rows if r["symbol"]==s) for s in args.symbols}
    status=root/"latest-report.json"
    old=json.loads(status.read_text(encoding="utf8")) if status.exists() else {}
    prior=old.get("newest",{})
    if prior and (set(prior)!=set(newest) or any(newest[s]-prior[s]<args.min_new_minutes*60 for s in newest)):
        return {"status":"WAITING_FOR_NEW_HISTORY","newest":newest,"execution_authorized":False}
    stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    target=root/("candidate-"+stamp)
    result=brain.train(rows,target,args.extra_cost_atr)
    report={"status":"CANDIDATE_SAVED" if result["qualified"] else "REJECTED",
            "bar_counts":counts,"newest":newest,"candidate":str(target) if result["qualified"] else None,
            "source":"MT5_M1_HISTORICAL_BAR_SPREAD_PROXY","result":result,
            "execution_authorized":False,"auto_promotion":False}
    atomic_json(status,report)
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols",nargs=2,required=True)
    parser.add_argument("--days",type=int,default=30)
    parser.add_argument("--forward-candidate",help="Explicit frozen candidate folder for independent forward research")
    parser.add_argument("--magic",type=int,help="Exact EA magic for optional realized cash history")
    parser.add_argument("--output",required=True)
    parser.add_argument("--extra-cost-atr",type=float,required=True,help="Estimated commission/slippage in ATR units")
    parser.add_argument("--repeat-minutes",type=int,default=0)
    parser.add_argument("--min-new-minutes",type=int,default=1440)
    args=parser.parse_args()
    if not 7<=args.days<=90 or args.repeat_minutes<0 or args.min_new_minutes<60 or args.extra_cost_atr<0 or (args.magic is not None and args.magic<=0):
        parser.error("Invalid training interval/cost")
    import MetaTrader5 as mt5
    while True:
        try:
            if not mt5.initialize(): raise RuntimeError("Connect MT5 first")
            print(json.dumps(run_once(mt5,args),indent=2),flush=True)
        except Exception as exc:
            print(json.dumps({"status":"ERROR","reason":str(exc),"execution_authorized":False}),flush=True)
            if not args.repeat_minutes: return 1
        finally:
            mt5.shutdown()
        if not args.repeat_minutes: return 0
        time.sleep(args.repeat_minutes*60)

if __name__=="__main__": raise SystemExit(main())
