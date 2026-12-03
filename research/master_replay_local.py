"""Read-only replay of one-minute learned quote observations on local PC.
No broker, network, database, or trading commands. No credentials printed.
"""
import argparse,json,math,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"marketplace"/"backend"))
import hybrid_demo_pilot as meta
from master_evidence_validation import split_rows,excluded_models

def valid(row,symbol):
    try:
        key=row.get("key") or []
        forecasts=meta.all_forecasts(row)
        h=row.get("horizons") or {}
        return (len(key)==2 and str(key[1]).upper()==symbol and bool(forecasts)
                and all(h.get(n)==1 for n in forecasts)
                and len(row["context"])==6 and len(row["y"])==2
                and all(math.isfinite(float(v)) for v in [row["at"],row["end"],*row["context"],*row["y"]])
                and 0<float(row["at"])<float(row["end"]))
    except (KeyError,TypeError,ValueError,OverflowError):
        return False

def replay(directory,symbol):
    choices=[]
    for p in directory.glob("*.json"):
        try:
            data=json.loads(p.read_text(encoding="utf-8"))
            rows=sorted({int(r["bar"]):r for r in data.get("rows",[]) if isinstance(r,dict) and valid(r,symbol)}.values(),key=lambda r:r["at"])
            if rows and len({tuple(r["key"]) for r in rows})==1:
                choices.append(rows)
        except (OSError,ValueError,TypeError,KeyError):continue
    if not choices:
        return {"symbol":symbol,"status":"NO_LOCAL_COMPATIBLE_ROWS"}
    rows=max(choices,key=lambda r:r[-1]["at"])
    t,v,_=split_rows(rows)
    excluded=excluded_models(t+v,meta.NAMES,meta.all_forecasts)
    model,report=meta.train(rows,excluded)
    return {"symbol":symbol,"samples":len(rows),"excluded":list(excluded),
            "status":"VALIDATED_QUOTE_PROXY" if model else "NOT_VALIDATED",
            "validation":report,"execution_authorized":False}

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state-dir",type=Path,default=Path.home()/".alzool-meta-demo")
    p.add_argument("--symbol",default="XAUUSD")
    a=p.parse_args()
    print(json.dumps(replay(a.state_dir,a.symbol.upper()),indent=2,allow_nan=False))
