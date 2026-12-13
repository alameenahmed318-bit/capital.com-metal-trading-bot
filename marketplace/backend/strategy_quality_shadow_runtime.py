"""Read-only strategy comparison for verified owner demo M1 telemetry.

One bounded background worker; no broker access, no order authorizations,
no database writes. Results are scoped to a client and the exact symbol/bar.
"""
import queue
import threading
from collections import OrderedDict
from strategy_engine import evaluate_market
from market_symbols import market_family

VERSION="AZ_QUALITY_SHADOW_RUNTIME_V1"
QUEUE=queue.Queue(maxsize=4)
LOCK=threading.Lock()
RESULTS=OrderedDict()
PENDING=set()
STARTED=False
MAX_RESULTS=64

def _run():
    while True:
        key,rates,weights,combos,mtf,bots,baseline=QUEUE.get()
        try:
            result=evaluate_market(rates,weights=weights,combination_weights=combos,
                mtf_bias=mtf,bot_signals=bots,market_symbol=key[1],quality_v4=True)
            report={"version":VERSION,"status":"READY","mode":"SHADOW_ONLY",
                "execution_authorized":False,"symbol":key[1],"bar_time":key[2],
                "baseline":baseline,
                "candidate":{k:result.get(k) for k in ("decision","strategy_id","combination_id","confidence","selection_policy")},
                "vol20_specialist":result.get("vol20_specialist_shadow")}
        except Exception as exc:
            report={"version":VERSION,"status":"ERROR","error":type(exc).__name__,
                "execution_authorized":False,"symbol":key[1],"bar_time":key[2]}
        finally:
            with LOCK:
                RESULTS[key]=report
                RESULTS.move_to_end(key)
                while len(RESULTS)>MAX_RESULTS:RESULTS.popitem(last=False)
                PENDING.discard(key)
            QUEUE.task_done()

def submit(client,symbol,frame,bar,rates,weights,combos,mtf,bots,baseline,*,owner=False,trade_mode=None):
    global STARTED
    if owner is not True or trade_mode!="DEMO" or str(frame).upper().replace("PERIOD_","")!="M1":
        return False
    if not client or market_family(symbol) not in ("XAUUSD","BTCUSD","FXVOL20") or not bar or len(rates)<65:
        return False
    key=(str(client),str(symbol),int(bar))
    with LOCK:
        if key in PENDING or key in RESULTS:return False
        try:
            QUEUE.put_nowait((key,[dict(r) for r in rates[-121:]],dict(weights),dict(combos),
                              dict(mtf),dict(bots or {}),dict(baseline)))
        except queue.Full:return False
        PENDING.add(key)
        if not STARTED:
            threading.Thread(target=_run,daemon=True,name="alzool-quality-shadow").start()
            STARTED=True
    return True

def latest(client,symbol,bar):
    key=(str(client),str(symbol),int(bar or 0))
    with LOCK:
        return dict(RESULTS[key]) if key in RESULTS else {"version":VERSION,
            "status":"PENDING" if key in PENDING else "NO_CURRENT_RESULT",
            "symbol":key[1],"bar_time":key[2],"execution_authorized":False}
