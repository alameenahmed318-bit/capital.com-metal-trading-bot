"""Authenticated terminal event ingestion. No order authority.
Ack only after a durable idempotent database write; terminal retains unacked
files across restarts. Bounded RAM queue; retry on next heartbeat.
"""
import hashlib, math, re, threading, queue, json
from collections import OrderedDict

_ID=re.compile(r"[OD][1-9][0-9]{0,19}\Z")
_TICKET=re.compile(r"[1-9][0-9]{0,19}\Z")
TYPES={"ORDER_SENT","TRADE_OPENED","TRADE_CLOSED","TRADE_REVERSED"}
SOURCES={"ENTRY","ADDON","COOLING","RECOVERY","UNKNOWN","MIXED_OR_UNKNOWN"}
LOCK=threading.Lock()
JOBS=queue.Queue(maxsize=128)
PENDING=set()
ACKED=OrderedDict()
STARTED=False

def prepare(cid,symbol,events):
    if not isinstance(events,list) or len(events)>32:return []
    out={}
    for e in events:
        # New terminals send an escaped JSON string, old ones send objects.
        # A corrupt disk receipt must not reject the live account snapshot.
        if isinstance(e,str):
            if len(e)>4096:continue
            try:e=json.loads(e)
            except (ValueError,RecursionError):continue
        if not isinstance(e,dict):continue
        ident=e.get("id");kind=e.get("event_type")
        if not isinstance(ident,str) or not _ID.fullmatch(ident) or not isinstance(kind,str) or kind not in TYPES or e.get("symbol")!=symbol:continue
        ticket=e.get("order_ticket") if kind=="ORDER_SENT" else e.get("deal_ticket")
        if not isinstance(ticket,str) or not _TICKET.fullmatch(ticket) or ident!=("O" if kind=="ORDER_SENT" else "D")+ticket:continue
        stamp=e.get("broker_time")
        if isinstance(stamp,bool) or not isinstance(stamp,(int,float)) or not 0<stamp<1e12 or not math.isfinite(stamp):continue
        payload={"symbol":symbol,"broker_time":int(stamp),"terminal_event_id":ident,
                 "source":e.get("source") if isinstance(e.get("source"),str) and e.get("source") in SOURCES else "UNKNOWN",
                 "provenance":"TERMINAL_BROKER_REQUEST_RECEIPT" if kind=="ORDER_SENT" else "TERMINAL_BROKER_DEAL"}
        for field in ("order_ticket","deal_ticket","position_id","magic"):
            value=e.get(field)
            if isinstance(value,str) and re.fullmatch(r"[0-9]{1,20}",value):payload[field]=value
        for field in ("strategy_id","entry","retcode","volume","price"):
            value=e.get(field)
            if isinstance(value,(float,int)) and not isinstance(value,bool) and -1e15<value<1e15 and math.isfinite(value):payload[field]=value
        if isinstance(e.get("comment"),str):payload["comment"]=e["comment"][:128]
        key="trade-v1:"+hashlib.sha256((str(cid)+"\x00"+symbol+"\x00"+ident).encode()).hexdigest()
        out[key]=(ident,{"event_id":key,"client_id":cid,"event_type":kind,"payload":payload})
    return list(out.values())

def _run():
    while True:
        sb,batch=JOBS.get()
        keys=[r["event_id"] for r in batch]
        ok=False
        try:
            sb("POST","/rest/v1/alzool_engine_signal_events?on_conflict=event_id",batch,admin=True,prefer="resolution=ignore-duplicates,return=minimal")
            ok=True
        except Exception as exc:
            print("TRADE_EVENT_RETRY",type(exc).__name__,flush=True)
        finally:
            with LOCK:
                for key in keys:
                    PENDING.discard(key)
                    if ok:
                        ACKED[key]=True;ACKED.move_to_end(key)
                while len(ACKED)>8192:ACKED.popitem(last=False)
            JOBS.task_done()

def receive(cid,symbol,events,sb):
    global STARTED
    rows=prepare(cid,symbol,events)
    if not rows:return ""
    with LOCK:
        ack=[ident for ident,r in rows if r["event_id"] in ACKED]
        batch=[r for _,r in rows if r["event_id"] not in ACKED and r["event_id"] not in PENDING]
        if batch:
            if not STARTED:
                threading.Thread(target=_run,daemon=True,name="trade-event-outbox").start();STARTED=True
            try:
                JOBS.put_nowait((sb,batch))
                PENDING.update(r["event_id"] for r in batch)
            except queue.Full:pass
    return ";"+";".join(ack)+";" if ack else ""
