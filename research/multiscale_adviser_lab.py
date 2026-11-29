"""Offline multiscale adviser lab. Read-only archive; no orders or live promotion.
M1 forecasts with rolling M5/M15/M60 context, explicit bid/ask cost proxies.
Select candidates only on validation; report later chronological test once.
"""
import argparse,getpass,json,math,sys
from pathlib import Path
import numpy as np
import torch
from torch import nn
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"marketplace"/"backend"))
from adviser_validation import split_rows,nonoverlap,metrics,select_threshold
from parallel_shadow_worker import FIELDS
torch.set_num_threads(1)
WINDOW=96
NAMES=("CatBoost","Extra Trees","TCN","GRU","Patch Transformer")

def features(window):
    b=np.asarray(window,dtype=np.float64)
    if b.shape!=(WINDOW,8) or not np.isfinite(b).all() or not np.all(np.diff(b[:,0])==60):return None
    o,h,l,c=b[:,1],b[:,2],b[:,3],b[:,4]
    if np.any(l<=0) or np.any(l>np.minimum(o,c)) or np.any(h<np.maximum(o,c)) or np.any(b[:,6]<0) or np.any(b[:,7]<=0):return None
    prev=np.r_[o[0],c[:-1]]
    tr=np.maximum(h-l,np.maximum(abs(h-prev),abs(l-prev)))
    atr=float(tr[-14:].mean())
    if atr<=0:return None
    spread=b[:,6]*b[:,7]/atr
    volume=np.log1p(np.maximum(b[:,5],0))
    seq=np.column_stack(((c-prev)/atr,(c-o)/atr,(h-l)/atr,
                         (c-l)/np.maximum(h-l,1e-9),spread,volume-volume[-48:].mean()))
    context=[]
    for n in (5,15,60):
        r=c[-1]-c[-n-1];path=np.abs(np.diff(c[-n-1:])).sum()
        context.extend([r/atr,(h[-n:].max()-l[-n:].min())/atr,
                        r/max(path,1e-9),tr[-n:].mean()/atr,
                        (c[-1]-l[-n:].min())/max(h[-n:].max()-l[-n:].min(),1e-9)])
    context=np.asarray(context,dtype=np.float32)
    seq=np.clip(seq[-48:],-12,12).astype(np.float32)
    return seq,np.clip(context,-12,12),atr

def dataset(bars):
    rows=[]
    for i in range(WINDOW-1,len(bars)-1):
        f=features(bars[i-WINDOW+1:i+1])
        nxt=bars[i+1]
        if f is None or not np.isfinite(nxt).all() or nxt[0]-bars[i,0]!=60 or nxt[6]<0 or nxt[7]<=0:continue
        seq,context,atr=f
        move=(nxt[4]-nxt[1])/atr
        cost=nxt[6]*nxt[7]/atr
        rows.append({"time":int(bars[i,0]),"end":int(nxt[0]),"seq":seq,"context":context,
                     "y":[float(move-cost),float(-move-cost)]})
    return rows

class Net(nn.Module):
    def __init__(self,name):
        super().__init__();self.name=name
        if name=="GRU":self.body=nn.GRU(6,24,batch_first=True)
        elif name=="TCN":
            self.body=nn.Sequential(nn.Conv1d(6,24,3,padding=2,dilation=2),nn.GELU(),
                                    nn.Conv1d(24,24,3,padding=4,dilation=4),nn.GELU(),
                                    nn.AdaptiveAvgPool1d(1))
        else:
            self.embed=nn.Linear(36,24);self.pos=nn.Parameter(torch.zeros(1,8,24))
            self.body=nn.TransformerEncoder(nn.TransformerEncoderLayer(24,4,48,.1,batch_first=True),1)
        self.head=nn.Sequential(nn.Linear(39,32),nn.GELU(),nn.Linear(32,2))
    def forward(self,x,c):
        if self.name=="GRU":h=self.body(x)[0][:,-1]
        elif self.name=="TCN":h=self.body(x.transpose(1,2)).squeeze(-1)
        else:h=self.body(self.embed(x.reshape(-1,8,36))+self.pos).mean(1)
        return self.head(torch.cat((h,c),1))

def tensors(rows):
    return (torch.tensor(np.stack([r["seq"] for r in rows])),
            torch.tensor(np.stack([r["context"] for r in rows])),
            torch.tensor(np.clip([r["y"] for r in rows],-6,6),dtype=torch.float32))

def matrix(rows):
    return np.stack([np.r_[r["context"],r["seq"][-1],r["seq"][-5:].mean(0),
                            r["seq"][-15:].mean(0),r["seq"].std(0)] for r in rows])

def fit_candidate(name,train,variant):
    if name in ("CatBoost","Extra Trees"):
        from arena_live_worker import fit_regressor
        x=matrix(train);y=np.clip([r["y"] for r in train],-6,6)
        models=[fit_regressor(name,variant) for _ in range(2)]
        for i,m in enumerate(models):m.fit(x,y[:,i])
        return lambda rows:np.column_stack([m.predict(matrix(rows)) for m in models])
    torch.manual_seed(42)
    x,c,y=tensors(train);m=Net(name);opt=torch.optim.AdamW(m.parameters(),lr=.001,weight_decay=.01)
    for _ in range(variant):
        m.train()
        for ids in torch.randperm(len(x)).split(128):
            loss=nn.functional.smooth_l1_loss(m(x[ids],c[ids]),y[ids])
            opt.zero_grad();loss.backward();nn.utils.clip_grad_norm_(m.parameters(),1.);opt.step()
    m.eval()
    def predict(rows):
        a,b,_=tensors(rows)
        with torch.no_grad():return m(a,b).numpy()
    return predict

def evaluate(bars):
    rows=dataset(bars);parts=split_rows(rows,lambda r:r["time"],lambda r:r["end"],600)
    if parts is None:return {"status":"INSUFFICIENT_HISTORY","samples":len(rows)}
    tr,va,te=parts
    va=nonoverlap(va,lambda r:r["time"],lambda r:r["end"])
    te=nonoverlap(te,lambda r:r["time"],lambda r:r["end"])
    report={"status":"RESEARCH_ONLY","train":len(tr),"validation":len(va),"test":len(te),"models":{}}
    for name in NAMES:
        candidates=[]
        for v in ((2,3,4) if name in ("CatBoost","Extra Trees") else (8,20)):
            predict=fit_candidate(name,tr,v)
            p=predict(va);side=np.argmax(p,axis=1)
            scores=np.max(p,axis=1);truth=[r["y"][int(s)] for r,s in zip(va,side)]
            threshold=select_threshold(scores,truth,30)
            if threshold is not None:
                m=metrics(scores,truth,threshold,30)
                candidates.append((m["stress_net_proxy"],v,predict,threshold,m))
        if not candidates:
            report["models"][name]={"status":"VALIDATION_REJECTED"};continue
        _,v,predict,t,val=max(candidates,key=lambda r:r[0])
        p=predict(te);s=np.argmax(p,axis=1);truth=[r["y"][int(i)] for r,i in zip(te,s)]
        result=metrics(np.max(p,axis=1),truth,t,30)
        report["models"][name]={"status":"PASSED" if result["eligible"] else "HOLDOUT_REJECTED",
                                "variant":v,"threshold":t,"validation":val,"holdout":result}
    return report

def main():
    p=argparse.ArgumentParser();p.add_argument("--archive",action="store_true")
    p.add_argument("--market",choices=["BTCUSD","XAUUSD","BOTH"],default="BOTH")
    p.add_argument("--output",default="multiscale_report.json");a=p.parse_args()
    markets=("BTCUSD","XAUUSD") if a.market=="BOTH" else (a.market,)
    result={"execution_authorized":False,"source":"OWNER_ARCHIVE" if a.archive else "REUSED_DEVELOPMENT_FIXTURES","markets":{}}
    if a.archive:
        import model_arena_worker as arena
        from parallel_shadow_worker import exact_archive
        token=arena.login(input("Owner email: ").strip(),getpass.getpass("Owner password: "))
    for market in markets:
        if a.archive:
            ctx=arena.live_context(market,token,None)
            if ctx.get("status")!="READY":
                result["markets"][market]={"status":"NO_CURRENT_MARKET_CONTEXT"};continue
            data=exact_archive(market,token,ctx["client"],ctx["symbol"])
            bars=np.asarray([[float(r[k]) for k in FIELDS] for r in data],dtype=np.float64)
        else:
            tag="btc" if market=="BTCUSD" else "gold"
            bars=np.asarray(json.loads((ROOT/"tests"/"fixtures"/f"v3_replacement_{tag}_m1.json").read_text())["bars"],dtype=np.float64)
        result["markets"][market]={"candles":len(bars),**evaluate(bars)}
        print(market,json.dumps(result["markets"][market],allow_nan=False),flush=True)
    Path(a.output).write_text(json.dumps(result,indent=2,allow_nan=False),encoding="utf-8")
if __name__=="__main__":main()
