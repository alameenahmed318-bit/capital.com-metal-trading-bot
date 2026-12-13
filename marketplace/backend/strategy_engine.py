"""Central copy of the original AL-ZOOL 200 composite strategy engine."""
from __future__ import annotations
from functools import lru_cache
import random
import os
from market_symbols import market_family

FAMILIES=[
("EMA Trend","trend"),("RSI Momentum","rsi"),("MACD Momentum","macd"),
("Bollinger Reversion","bb"),("Donchian Breakout","breakout"),("ATR Expansion","atr"),
("Candle Momentum","candle"),("EMA Pullback","pullback"),("Range Reversion","range"),
("Hybrid Confluence","hybrid"),("Stochastic Reversal","stoch"),("CCI Momentum","cci"),
("Williams %R Reversal","williams"),("ROC Momentum","roc"),("Adaptive Swing Trend","parabolic"),
("VWAP Deviation","vwap"),("Pivot Breakout","pivot"),("Inside Bar Breakout","inside"),
("Engulfing Reversal","engulf"),("Volume Pressure","volume")]
GATES=[
("Candle Direction","candle"),("EMA Slope","ema_slope"),("RSI Momentum Zone","rsi_zone"),
("Volume Confirmation","volume"),("Range Expansion","range"),("Close Location","close_location"),
("Short Momentum","momentum"),("VWAP Side","vwap"),("Micro Breakout","micro_breakout"),
("Wick Rejection","wick")]
STRATEGIES=[]
for fi,(family,base_kind) in enumerate(FAMILIES):
    for gi,(gate_name,gate_kind) in enumerate(GATES):
        STRATEGIES.append({"id":len(STRATEGIES)+1,"name":f"{family} + {gate_name}",
        "family":family,"kind":"composite","base_kind":base_kind,"gate_kind":gate_kind,
        "fast":5+((fi*3+gi)%12),"slow":18+((fi*7+gi*2)%35),
        "period":7+((fi+gi*2)%18),"threshold":45+((fi*2+gi*3)%20),
        "variant":1+((fi+gi)%10),"base_family_id":fi+1,"confirmation_id":gi+1})
def _build_combinations():
    rng=random.Random(261102); by_family={}
    for s in STRATEGIES: by_family.setdefault(s["family"],[]).append(s["id"])
    families=sorted(by_family); out=[]; seen=set()
    while len(out)<1000:
        chosen=rng.sample(families,5); members=tuple(sorted(rng.choice(by_family[f]) for f in chosen))
        if members in seen: continue
        seen.add(members); out.append({"id":len(out)+1,"name":f"AZ Combination {len(out)+1:04d}","members":members})
    return out
COMBINATIONS=_build_combinations()
_STRATEGY_BY_ID={s["id"]:s for s in STRATEGIES}
_COMBO_NAMES={c["id"]:" + ".join(_STRATEGY_BY_ID[i]["name"] for i in c["members"]) for c in COMBINATIONS}
assert len(STRATEGIES)==200 and len({(s["base_kind"],s["gate_kind"]) for s in STRATEGIES})==200
assert len(COMBINATIONS)==1000 and len({c["members"] for c in COMBINATIONS})==1000
# Derived once at startup. Previously recomputed 5,000 member counts on
# every new candle even though combination membership is immutable.
_MEMBER_FREQUENCY={s["id"]:0 for s in STRATEGIES}
for _group in COMBINATIONS:
    for _member in _group["members"]:
        _MEMBER_FREQUENCY[_member]+=1
_COMBO_INDEPENDENT_BASE={
    c["id"]:sum(1/max(1,_MEMBER_FREQUENCY[mid]) for mid in c["members"])/5
    for c in COMBINATIONS
}
from strategy_replacements import build_candidates
from strategy_replacements_v3 import build_v3_candidates
# V2 is isolated from V1. Default live mode always uses original definitions.
_REPLACEMENT_CATALOGS={
    "BTCUSD":build_candidates(STRATEGIES,COMBINATIONS,"BTCUSD"),
    "XAUUSD":build_candidates(STRATEGIES,COMBINATIONS,"XAUUSD"),
}
_REPLACEMENT_CATALOGS_V3={
    "BTCUSD":build_v3_candidates(STRATEGIES,COMBINATIONS,"BTCUSD"),
    "XAUUSD":build_v3_candidates(STRATEGIES,COMBINATIONS,"XAUUSD"),
}

@lru_cache(maxsize=8192)
def _ema_cached(values,period):
    if len(values)<period:return None
    alpha=2.0/(period+1.0); out=values[0]
    for v in values[1:]:out=alpha*v+(1-alpha)*out
    return out
def ema(values,period):return _ema_cached(tuple(float(v) for v in values),int(period))
@lru_cache(maxsize=8192)
def _rsi_cached(closes,period):
    if len(closes)<period+1:return None
    changes=[b-a for a,b in zip(closes[-period-1:-1],closes[-period:])]
    gain=sum(max(x,0) for x in changes)/period; loss=sum(max(-x,0) for x in changes)/period
    return 100.0 if loss==0 else 100-100/(1+gain/loss)
def rsi(closes,period=14):return _rsi_cached(tuple(float(v) for v in closes),int(period))

def wilder_adx(rates,period=14):
    """Standard Wilder TR/+DM/-DM smoothing and DX smoothing; no future candles."""
    if len(rates)<2*period+1:return 0.0
    trs=[]; plus_dm=[]; minus_dm=[]
    for prev,current in zip(rates[:-1],rates[1:]):
        ph,pl,pc=float(prev["high"]),float(prev["low"]),float(prev["close"])
        h,l=float(current["high"]),float(current["low"])
        up=h-ph;down=pl-l
        trs.append(max(h-l,abs(h-pc),abs(l-pc)))
        plus_dm.append(up if up>down and up>0 else 0.0)
        minus_dm.append(down if down>up and down>0 else 0.0)
    tr=sum(trs[:period]);positive=sum(plus_dm[:period]);negative=sum(minus_dm[:period])
    dx_values=[]
    for i in range(period-1,len(trs)):
        if i>=period:
            tr=tr-tr/period+trs[i]
            positive=positive-positive/period+plus_dm[i]
            negative=negative-negative/period+minus_dm[i]
        plus_di=100*positive/tr if tr>0 else 0.0
        minus_di=100*negative/tr if tr>0 else 0.0
        total=plus_di+minus_di
        dx_values.append(100*abs(plus_di-minus_di)/total if total>0 else 0.0)
    if len(dx_values)<period:return 0.0
    adx=sum(dx_values[:period])/period
    for value in dx_values[period:]:
        adx=(adx*(period-1)+value)/period
    return round(max(0.,min(100.,adx)),3)



class _CandleFeatures:
    """One evaluation's immutable OHLC arrays and shared indicator results.

    Never shared across a bar, market or account. Keep the legacy arithmetic
    and window boundaries so the speed-only profile cannot alter a decision.
    """
    def __init__(self,rates):
        self.close=[float(x["close"]) for x in rates]
        self.high=[float(x["high"]) for x in rates]
        self.low=[float(x["low"]) for x in rates]
        self.open=[float(x["open"]) for x in rates]
        self.volume=[max(0.,float(x.get("tick_volume",0))) for x in rates]
        self.memo={}
    def value(self,key,fn):
        if key not in self.memo:self.memo[key]=fn()
        return self.memo[key]
    def ema(self,p,start=None,end=None):
        return self.value(("ema",p,start,end),lambda:ema(self.close[start:end],p))
    def rsi(self,p):
        return self.value(("rsi",p),lambda:rsi(self.close,p))
    def range(self,v):
        return self.value(("range",v),lambda:(
            max(self.high[-(10+v):-1]),min(self.low[-(10+v):-1]),
            sum(a-b for a,b in zip(self.high[-(14+v):-1],self.low[-(14+v):-1]))/(14+v)))

def _base(rates,s,features=None):
    if len(rates)<60:return "WAIT","بيانات الشموع غير كافية"
    f=features or _CandleFeatures(rates)
    c,h,l,o=f.close,f.high,f.low,f.open
    v=int(s["variant"]); kind=s["kind"]; close=c[-1]
    # Only compute an indicator for families that actually use it.
    fast=slow=mom=None
    if kind in ("trend","pullback","hybrid","parabolic"):
        fast=f.ema(s["fast"],-(s["fast"]*4))
        slow=f.ema(s["slow"],-(s["slow"]*4))
    if kind in ("rsi","hybrid"):mom=f.rsi(s["period"])
    if kind in ("breakout","atr","range","vwap"):rh,rl,ar=f.range(v)
    bull=close>o[-1]; bear=close<o[-1]; buy=sell=False; reason="لا توجد إشارة مؤكدة"
    if kind=="trend": buy,sell=fast>slow and close>fast,fast<slow and close<fast; reason="EMA trend alignment"
    elif kind=="rsi": buy,sell=mom is not None and mom>50+v,mom is not None and mom<50-v; reason=f"RSI momentum ({mom:.1f})" if mom is not None else reason
    elif kind=="macd":
        a,b=f.ema(12+v),f.ema(26+v); buy,sell=a is not None and b is not None and a>b,a is not None and b is not None and a<b; reason="MACD-style EMA momentum"
    elif kind=="bb":
        w=c[-(20+v):]; mean=sum(w)/len(w); sd=(sum((x-mean)**2 for x in w)/len(w))**.5
        buy,sell=close<mean-sd*(1.2+v*.05),close>mean+sd*(1.2+v*.05); reason="Bollinger-style mean reversion"
    elif kind=="breakout":buy,sell=close>rh,close<rl; reason="Closed-candle range breakout"
    elif kind=="atr":
        body=abs(close-o[-1]); buy,sell=body>ar*(.7+v*.08) and bull,body>ar*(.7+v*.08) and bear; reason="Range expansion candle"
    elif kind=="candle":
        prev=abs(c[-2]-o[-2]); body=abs(close-o[-1]); buy,sell=bull and body>prev*(1+v*.05),bear and body>prev*(1+v*.05); reason="Candle body momentum"
    elif kind=="pullback":buy,sell=fast>slow and close<fast and bull,fast<slow and close>fast and bear; reason="Trend pullback and candle confirmation"
    elif kind=="range":
        w=c[-(20+v):]; mean=sum(w)/len(w); buy,sell=close<mean-ar*(.5+v*.1),close>mean+ar*(.5+v*.1); reason="Range deviation reversion"
    elif kind=="hybrid":buy,sell=fast>slow and mom is not None and mom>52+v and bull,fast<slow and mom is not None and mom<48-v and bear; reason="EMA + RSI + candle confluence"
    elif kind=="stoch":
        hh,ll=max(h[-(14+v):-1]),min(l[-(14+v):-1]); k=100*(close-ll)/max(hh-ll,1e-9); buy,sell=k<25+v and bull,k>75-v and bear; reason=f"Stochastic reversal ({k:.1f})"
    elif kind=="cci":
        tp=[(a+b+d)/3 for a,b,d in zip(h,l,c)]; w=tp[-(14+v):]; mean=sum(w)/len(w); md=sum(abs(x-mean) for x in w)/len(w); z=(tp[-1]-mean)/(.015*md) if md else 0; buy,sell=z>70+v*3,z<-(70+v*3); reason=f"CCI directional momentum ({z:.1f})"
    elif kind=="williams":
        hh,ll=max(h[-(14+v):-1]),min(l[-(14+v):-1]); z=-100*(hh-close)/max(hh-ll,1e-9); buy,sell=z<(-80+v) and bull,z>(-20-v) and bear; reason=f"Williams %R reversal ({z:.1f})"
    elif kind=="roc":
        base=c[-(10+v)] if len(c)>10+v else close; z=100*(close-base)/max(abs(base),1e-9); buy,sell=z>.03*v,z<-.03*v; reason=f"Rate of change momentum ({z:.3f}%)"
    elif kind=="parabolic":
        lo,hi=min(l[-(8+v):-1]),max(h[-(8+v):-1]); buy,sell=fast>slow and close>lo+(hi-lo)*.62,fast<slow and close<hi-(hi-lo)*.62; reason="Adaptive swing-trend continuation"
    elif kind=="vwap":
        sample=rates[-(20+v):]; vol=[max(1.,float(x.get("tick_volume",1))) for x in sample]; px=[(float(x["high"])+float(x["low"])+float(x["close"]))/3 for x in sample]; vw=sum(a*b for a,b in zip(px,vol))/sum(vol); buy,sell=close>vw+ar*.05*v,close<vw-ar*.05*v; reason="Tick-volume weighted price pressure"
    elif kind=="pivot":
        pivot=(h[-2]+l[-2]+c[-2])/3; r1=2*pivot-l[-2]; s1=2*pivot-h[-2]; buy,sell=close>r1 and bull,close<s1 and bear; reason="Previous-session pivot level breakout"
    elif kind=="inside":
        inside=h[-1]<h[-2] and l[-1]>l[-2]; buy=inside and close>o[-1] and close>(h[-2]+l[-2])/2; sell=inside and close<o[-1] and close<(h[-2]+l[-2])/2; reason="Inside-bar compression and directional close"
    elif kind=="engulf":
        buy=c[-2]<o[-2] and close>o[-1] and o[-1]<=c[-2] and close>=o[-2]; sell=c[-2]>o[-2] and close<o[-1] and o[-1]>=c[-2] and close<=o[-2]; reason="Two-candle engulfing reversal pattern"
    elif kind=="volume":
        vols=[float(x.get("tick_volume",0)) for x in rates[-(20+v):-1]]; pressure=float(rates[-1].get("tick_volume",0))/max(sum(vols)/max(1,len(vols)),1); buy,sell=pressure>1.15+v*.04 and bull,pressure>1.15+v*.04 and bear; reason=f"Tick-volume expansion ({pressure:.2f}x)"
    # V2 research candidates: each uses only CLOSED candle values, and is
    # evaluated only when the explicit replacement-candidate profile is active.
    elif kind=="sweep_reclaim":
        old_high=max(h[-13:-1]);old_low=min(l[-13:-1])
        span=max(h[-1]-l[-1],1e-9);body=abs(close-o[-1])/span
        buy=l[-1]<old_low and close>old_low and bull and body>=.20
        sell=h[-1]>old_high and close<old_high and bear and body>=.20
        reason="Liquidity sweep and closing reclaim"
    elif kind=="failed_breakout":
        old_high=max(h[-14:-2]);old_low=min(l[-14:-2])
        buy=l[-2]<old_low and close>old_low and bull and close>c[-2]
        sell=h[-2]>old_high and close<old_high and bear and close<c[-2]
        reason="Failed prior-bar breakout and directional reclaim"
    elif kind=="vwap_reclaim":
        sample=rates[-19:];vweights=[max(1.,float(x.get("tick_volume",1))) for x in sample]
        typical=[(float(x["high"])+float(x["low"])+float(x["close"]))/3 for x in sample]
        vw=sum(a*b for a,b in zip(typical,vweights))/sum(vweights)
        old_vw=sum(a*b for a,b in zip(typical[:-1],vweights[:-1]))/sum(vweights[:-1])
        buy=c[-2]<=old_vw and close>vw and bull
        sell=c[-2]>=old_vw and close<vw and bear
        reason="Volume-weighted mean reclaimed on closed M1 candle"
    elif kind=="compression_release":
        prior_high=max(h[-7:-1]);prior_low=min(l[-7:-1])
        old_spans=[h[i]-l[i] for i in range(-21,-1)]
        reference=sum(old_spans)/max(1,len(old_spans))
        compression=(prior_high-prior_low)<=max(reference*3.5,1e-9)
        span=max(h[-1]-l[-1],1e-9);body=abs(close-o[-1])/span
        buy=compression and close>prior_high and bull and body>=.25
        sell=compression and close<prior_low and bear and body>=.25
        reason="Six-candle compression release"
    elif kind=="trend_retest":
        fast=f.ema(s["fast"],-(s["fast"]*4));slow=f.ema(s["slow"],-(s["slow"]*4))
        if fast is not None and slow is not None:
            tol=sum(h[i]-l[i] for i in range(-15,-1))/14*.25
            buy=fast>slow and l[-2]<=fast+tol and close>fast and bull
            sell=fast<slow and h[-2]>=fast-tol and close<fast and bear
        reason="Trend EMA retest and closed directional continuation"
    elif kind=="wick_reversal":
        span=max(h[-1]-l[-1],1e-9)
        lower_wick=min(o[-1],close)-l[-1];upper_wick=h[-1]-max(o[-1],close)
        buy=bull and lower_wick/span>=.40 and (close-l[-1])/span>=.65
        sell=bear and upper_wick/span>=.40 and (h[-1]-close)/span>=.65
        reason="Closed-candle long-wick rejection"
    elif kind=="ema_continuation":
        fast=f.ema(s["fast"],-(s["fast"]*4))
        slow=f.ema(s["slow"],-(s["slow"]*4))
        buy=fast is not None and slow is not None and fast>slow and bull and close>max(h[-4:-1])
        sell=fast is not None and slow is not None and fast<slow and bear and close<min(l[-4:-1])
        reason="EMA trend and short-range continuation breakout"
    elif kind=="median_reversion":
        mid=sum(c[-20:-1])/19
        atr=sum(h[i]-l[i] for i in range(-15,-1))/14
        buy=c[-2]<mid-.35*atr and bull and close>c[-2] and close<mid+.2*atr
        sell=c[-2]>mid+.35*atr and bear and close<c[-2] and close>mid-.2*atr
        reason="Short-window mean reversion confirmation"
    return ("BUY",reason) if buy and not sell else ("SELL",reason) if sell and not buy else ("WAIT",reason)

def _confirm(rates,s,features=None):
    f=features or _CandleFeatures(rates)
    c,h,l,o,vols=f.close,f.high,f.low,f.open,f.volume; gate=s["gate_kind"]; op,hi,lo,cl=o[-1],h[-1],l[-1],c[-1]; buy=sell=False
    if gate=="candle":buy,sell=cl>op,cl<op
    elif gate=="ema_slope":
        a,b=f.ema(s["fast"],-80),f.ema(s["fast"],-90,-10); buy,sell=a is not None and b is not None and a>b,a is not None and b is not None and a<b
    elif gate=="rsi_zone":
        value=f.rsi(s["period"]); t=s["threshold"]; buy,sell=value is not None and value>t,value is not None and value<100-t
    elif gate=="volume":
        avg=sum(vols[-21:-1])/max(1,len(vols[-21:-1])); buy,sell=vols[-1]>avg*1.15 and cl>op,vols[-1]>avg*1.15 and cl<op
    elif gate=="range":
        avg=sum(h[i]-l[i] for i in range(-15,-1))/14; buy,sell=hi-lo>avg*1.2 and cl>op,hi-lo>avg*1.2 and cl<op
    elif gate=="close_location":
        pos=(cl-lo)/max(hi-lo,1e-12); buy,sell=pos>=.70,pos<=.30
    elif gate=="momentum":
        delta=cl-c[-1-(s["variant"]+2)]; buy,sell=delta>0,delta<0
    elif gate=="vwap":
        sample=rates[-20:]; vv=[max(1.,float(x.get("tick_volume",1))) for x in sample]; vw=sum(((float(x["high"])+float(x["low"])+float(x["close"]))/3)*v for x,v in zip(sample,vv))/sum(vv); buy,sell=cl>vw,cl<vw
    elif gate=="micro_breakout":buy,sell=cl>max(h[-6:-1]),cl<min(l[-6:-1])
    elif gate=="wick":
        span=max(hi-lo,1e-12); buy,sell=(min(op,cl)-lo)/span>=.45 and cl>op,(hi-max(op,cl))/span>=.45 and cl<op
    label=GATES[s["confirmation_id"]-1][0]
    return ("BUY",f"تأكيد مستقل: {label}") if buy and not sell else ("SELL",f"تأكيد مستقل: {label}") if sell and not buy else ("WAIT",f"لم يتحقق تأكيد {label}")

def _arabic_trigger_reason(reason):
    exact={"EMA trend alignment":"المتوسطات المتحركة تشير إلى اتجاه السوق.",
    "MACD-style EMA momentum":"زخم المتوسطات المتحركة يحدد اتجاه الإشارة.",
    "Bollinger-style mean reversion":"السعر ابتعد عن متوسط النطاق وقد يعود نحوه.",
    "Closed-candle range breakout":"إغلاق الشمعة كسر نطاق الشموع السابقة.",
    "Range expansion candle":"مدى الشمعة أكبر من المعتاد، مع فحص اتجاهها.",
    "Candle body momentum":"جسم الشمعة الحالية أقوى من الشمعة السابقة وفي اتجاهها.",
    "Trend pullback and candle confirmation":"السعر في تراجع مؤقت داخل الاتجاه مع تأكيد الشمعة.",
    "Range deviation reversion":"السعر ابتعد عن متوسط النطاق.",
    "EMA + RSI + candle confluence":"توافق اتجاه المتوسطات والزخم واتجاه الشمعة."}
    if reason in exact:return exact[reason]
    if reason.startswith("RSI momentum ("):return "مؤشر القوة النسبية RSI يوضح زخم الحركة: "+reason.split("(",1)[1].rstrip(")")
    return reason

def calculate_signal(rates,s,features=None):
    if len(rates)<60:return "WAIT","بيانات الشموع غير كافية"
    base=dict(s); base["kind"]=s["base_kind"]
    trigger,why=_base(rates,base,features)
    if trigger=="WAIT":return "WAIT",f"المحفّز لم يكتمل: {_arabic_trigger_reason(why)}"
    confirm,gatewhy=_confirm(rates,s,features)
    return (trigger,f"المحفّز: {_arabic_trigger_reason(why)}؛ {gatewhy}") if confirm==trigger else ("WAIT",f"إشارة المحفّز {trigger} دون تأكيد مستقل؛ {gatewhy}")

def candidate_evidence(rates,s,features):
    """Research policy: a neutral confirmation is weak evidence, not a veto.

    An explicitly opposing confirmation still invalidates that individual
    strategy, and a missing trigger is always WAIT. No new entry rule,
    spread filter or minimum confidence is introduced.
    """
    if len(rates)<60:return "WAIT","بيانات الشموع غير كافية",0.0
    base=dict(s);base["kind"]=s["base_kind"]
    trigger,why=_base(rates,base,features)
    reason=_arabic_trigger_reason(why)
    if trigger=="WAIT":return "WAIT","المحفّز لم يكتمل: "+reason,0.0
    confirm,gatewhy=_confirm(rates,s,features)
    if confirm==trigger:return trigger,f"المحفّز: {reason}؛ {gatewhy}",1.0
    if confirm=="WAIT":return trigger,f"المحفّز: {reason}؛ تأكيد محايد (وزن جزئي)",0.35
    return "WAIT",f"المحفّز {trigger} وتأكيد معاكس؛ {gatewhy}",0.0

def analyze_market_context(rates):
    if len(rates)<65:return {"regime":"غير محدد","atr":0.,"atr_ratio":1.,"trend_strength":0.,"adx":0.,"vwap":None,"buy_quality":0.,"sell_quality":0.,"buy_trap":False,"sell_trap":False,"support":None,"resistance":None,"reason":"بيانات غير كافية"}
    c=[float(x["close"]) for x in rates]; h=[float(x["high"]) for x in rates]; l=[float(x["low"]) for x in rates]; o=[float(x["open"]) for x in rates]
    tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(1,len(rates))]
    atr=sum(tr[-14:])/14; base=sum(tr[-60:-14])/46; ratio=atr/base if base>0 else 1.
    e20,e50=ema(c[-100:],20),ema(c[-100:],50); old=ema(c[-30:-10],20); slope=(e20-old)/atr if e20 and old and atr>0 else 0.
    strength=min(1.,abs(slope)/1.5) if e20 and e50 else 0.
    regime="تقلب مرتفع" if ratio>=1.7 else ("اتجاه صاعد" if e20 and e50 and e20>e50 and abs(e20-e50)>atr*.65 and strength>.20 else "اتجاه هابط" if e20 and e50 and e20<e50 and abs(e20-e50)>atr*.65 and strength>.20 else "تذبذب جانبي")
    op,hi,lo,cl=o[-1],h[-1],l[-1],c[-1]; span=max(hi-lo,1e-9); pos=(cl-lo)/span; body=abs(cl-op)
    uw=(hi-max(op,cl))/span; lw=(min(op,cl)-lo)/span; ph=max(h[-21:-1]); pl=min(l[-21:-1])
    buy_trap=hi>ph and cl<ph and uw>.35; sell_trap=lo<pl and cl>pl and lw>.35; mom=rsi(c,14) or 50.
    adx=wilder_adx(rates,14)  # Actual Wilder ADX, not the old DI imbalance proxy.
    vw=None
    if "tick_volume" in rates[-1]:
        sample=rates[-30:]; vv=[max(1.,float(x.get("tick_volume",1))) for x in sample]; typical=[(float(x["high"])+float(x["low"])+float(x["close"]))/3 for x in sample]; vw=sum(a*b for a,b in zip(typical,vv))/sum(vv)
    db=1. if e20 and e50 and e20>e50 else 0.; ds=1. if e20 and e50 and e20<e50 else 0.
    cb=max(0.,min(1.,(pos-.35)/.65))*min(1.,body/max(atr*.25,1e-9)); cs=max(0.,min(1.,(.65-pos)/.65))*min(1.,body/max(atr*.25,1e-9))
    mb=max(0.,min(1.,(mom-45)/25)); ms=max(0.,min(1.,(55-mom)/25))
    tb=.45*db+.35*max(0.,min(1.,.5+slope/2))+.20*min(1.,adx/35); ts=.45*ds+.35*max(0.,min(1.,.5-slope/2))+.20*min(1.,adx/35)
    if vw is not None:mb=.85*mb+.15*(1. if cl>=vw else 0.);ms=.85*ms+.15*(1. if cl<=vw else 0.)
    penalty=.15 if ratio>2.2 else 0.
    bq=max(0.,min(100.,100*(.42*tb+.33*mb+.25*cb)-penalty*100-(25 if buy_trap else 0)))
    sq=max(0.,min(100.,100*(.42*ts+.33*ms+.25*cs)-penalty*100-(25 if sell_trap else 0)))
    return {"regime":regime,"atr":atr,"atr_ratio":ratio,"trend_strength":strength,"adx":adx,"vwap":vw,"buy_quality":bq,"sell_quality":sq,"buy_trap":buy_trap,"sell_trap":sell_trap,"support":min(l[-40:-1]),"resistance":max(h[-40:-1]),"reason":f"ATR ratio={ratio:.2f}; RSI={mom:.1f}; ADX={adx:.1f}; trend strength={strength:.2f}; candle close position={pos:.2f}"}

def adaptive_gold_parameters(rates,context=None):
    context=context or analyze_market_context(rates); ratio=float(context.get("atr_ratio",1.) or 1.); regime=context.get("regime","غير محدد")
    if ratio>=1.8: rp,ef,es,mode=9,8,21,"استجابة أسرع للتقلب المرتفع"
    elif regime.startswith("اتجاه"):rp,ef,es,mode=14,12,30,"تأكيد الاتجاه وتقليل ضوضاء الحركة"
    elif regime=="تذبذب جانبي":rp,ef,es,mode=18,9,26,"تنعيم الإشارات داخل النطاق"
    else:rp,ef,es,mode=14,10,26,"إعداد متوازن عند نقص وضوح الحالة"
    if ratio<.65:rp=min(21,rp+2);es=min(40,es+4);mode+="؛ تقلب منخفض"
    return {"rsi_period":rp,"ema_fast":ef,"ema_slow":es,"atr_ratio":ratio,"regime":regime,"mode":mode}

def adaptive_bitcoin_parameters(rates,context=None):
    """Independent BTC starting profile; heuristic until tested on Deriv history.

    ATR is a market-relative ratio; never copy XAUUSD saved weights or
    its gold-specific adaptive switch thresholds into the BTC evaluator.
    """
    context=context or analyze_market_context(rates)
    ratio=float(context.get("atr_ratio",1.0) or 1.0)
    regime=context.get("regime","غير محدد")
    if ratio>=1.7:
        rp,ef,es,mode=12,10,28,"BTC: نطاق تقلب مرتفع؛ إعداد أولي غير مختبر"
    elif regime.startswith("اتجاه"):
        rp,ef,es,mode=14,12,34,"BTC: ترجيح متابعة الاتجاه؛ إعداد أولي غير مختبر"
    elif regime=="تذبذب جانبي":
        rp,ef,es,mode=18,12,30,"BTC: تنعيم أولي أثناء التذبذب؛ غير مختبر"
    else:
        rp,ef,es,mode=14,12,30,"BTC: إعداد محايد مبدئي؛ بانتظار الاختبار التاريخي"
    return {"rsi_period":rp,"ema_fast":ef,"ema_slow":es,
            "atr_ratio":ratio,"regime":regime,"mode":mode,"market":"BTCUSD"}

def build_ai_council(rates,votes=None,context=None,adaptive=None):
    context=context or analyze_market_context(rates); votes=votes or []
    buy=sum(x["signal"]=="BUY" for x in votes); sell=sum(x["signal"]=="SELL" for x in votes); wait=sum(x["signal"]=="WAIT" for x in votes)
    regime=context.get("regime","غير محدد")
    trap="فخ شراء محتمل" if context.get("buy_trap") else "فخ بيع محتمل" if context.get("sell_trap") else "لا يظهر فخ اختراق واضح"
    direction="BUY" if buy>sell and context.get("buy_quality",0)>=50 and not context.get("buy_trap") else "SELL" if sell>buy and context.get("sell_quality",0)>=50 and not context.get("sell_trap") else "WAIT"
    seats=[("محلل الاتجاه",regime,f"قوة الاتجاه {context.get('trend_strength',0):.2f} | ADX {context.get('adx',0):.1f}"),
    ("محلل السيولة والفخاخ",trap,f"الدعم {context.get('support') or 0:.3f} | المقاومة {context.get('resistance') or 0:.3f}"),
    ("محلل الشموع",f"جودة شراء {context.get('buy_quality',0):.0f}/100 | جودة بيع {context.get('sell_quality',0):.0f}/100","تقييم موقع الإغلاق والفتائل وحجم جسم الشمعة"),
    ("محلل الاستراتيجيات",f"شراء {buy} | بيع {sell} | انتظار {wait}","تصويت الاستراتيجيات المحسوب من آخر شموع مغلقة"),
    ("محلل المخاطر","تقلب مرتفع؛ خفّض الثقة وراجع حجم المخاطرة" if context.get("atr_ratio",1)>=1.8 else "مخاطر الحركة ضمن النطاق المرصود",f"نسبة ATR {context.get('atr_ratio',1):.2f}"),
    ("القرار النهائي",{"BUY":"ميل للشراء","SELL":"ميل للبيع","WAIT":"انتظار وعدم استعجال"}[direction],"قرار تحليلي؛ لا يرسل أمراً")]
    return {"direction":direction,"seats":seats,"buy":buy,"sell":sell,"wait":wait}

from entry_evidence import closed_candle_pressure

def quality_combo_key(combo, byid, member_id, side):
    """Rank only a matching, actually supporting pair; no new entry gate."""
    if combo["signal"] != side or member_id not in combo["member_ids"]:
        return None
    if byid[member_id]["signal"] != side:
        return None
    supporting = [byid[i] for i in combo["member_ids"] if byid[i]["signal"] == side]
    # Reward breadth of real same-side signals, not inactive group members.
    breadth = len(supporting) / len(combo["member_ids"])
    strength = sum(max(0.0, min(1.5, m["adjusted_score"])) for m in supporting) / len(combo["member_ids"])
    return (combo["confidence"] * combo["weight"] * (0.5 + 0.5 * breadth),
            strength, combo["effective_weight"], -combo["id"])


def evaluate_market(rates,weights=None,mtf_bias=None,mode='AUTO',combination_weights=None,bot_signals=None,market_symbol="XAUUSD",research_policy=False,replacement_candidates=False,quality_v4=False,research_price_basis=None):
    weights=weights or {}; combination_weights=combination_weights or {}; mtf_bias=mtf_bias or {}; context=analyze_market_context(rates)
    # Experimental replacements are opt-in. No change to the real account or
    # live decisions unless the operator explicitly turns on V2.
    selected_market=market_family(market_symbol) or ""
    replacements=(replacement_candidates or os.getenv("ALZOOL_REPLACEMENTS_V2","0")=="1")
    catalog=(_REPLACEMENT_CATALOGS_V3.get(selected_market) if replacement_candidates=="V3" else
             _REPLACEMENT_CATALOGS.get(selected_market) if replacements else None)
    strategies=catalog["strategies"] if catalog else STRATEGIES
    combinations=catalog["combinations"] if catalog else COMBINATIONS
    combo_names=catalog["combo_names"] if catalog else _COMBO_NAMES
    combo_independence=catalog["independence"] if catalog else _COMBO_INDEPENDENT_BASE
    # The same rules are reusable, but profile tuning is per market.
    adaptive=(adaptive_bitcoin_parameters(rates,context) if selected_market=="BTCUSD" else
              {"rsi_period":14,"ema_fast":10,"ema_slow":26,"atr_ratio":context.get("atr_ratio",1.0),"regime":context.get("regime","غير محدد"),"mode":"FX Vol 20: unvalidated neutral demo profile","market":"FXVOL20"} if selected_market=="FXVOL20" else
              adaptive_gold_parameters(rates,context))
    # The last bar is already closed. Its body and close location are soft
    # evidence, never an additional entry veto or a waiting condition.
    pressure=closed_candle_pressure(rates)
    context["last_closed_candle_pressure"]=pressure
    features=_CandleFeatures(rates)
    votes=[]; counts={"BUY":0,"SELL":0,"WAIT":0}; candidates=[]
    for s in strategies:
        tuned=dict(s); tuned["fast"]=max(5,min(30,adaptive["ema_fast"]+s["fast"]-10)); tuned["slow"]=max(tuned["fast"]+3,min(60,adaptive["ema_slow"]+s["slow"]-26)); tuned["period"]=max(5,min(30,adaptive["rsi_period"]+s["period"]-14))
        if research_policy:
            sig,reason,evidence=candidate_evidence(rates,tuned,features)
        else:
            sig,reason=calculate_signal(rates,tuned,features)
            evidence=1.0
        weight=float(weights.get(str(s["id"]),1.)); fam=s["family"]; bonus=1.
        if context["regime"].startswith("اتجاه") and fam in ("EMA Trend","EMA Pullback","Hybrid Confluence","MACD Momentum"):bonus=1.2
        elif context["regime"]=="تذبذب جانبي" and fam in ("Bollinger Reversion","Range Reversion","RSI Momentum"):bonus=1.2
        elif context["regime"]=="تقلب مرتفع" and fam in ("Donchian Breakout","ATR Expansion","Candle Momentum"):bonus=1.15
        aligned=sum(b==sig for b in mtf_bias.values()) if sig!="WAIT" else 0; opposed=sum(b in ("BUY","SELL") and b!=sig for b in mtf_bias.values()) if sig!="WAIT" else 0
        score=weight*bonus*(1+.06*aligned-.04*opposed)*evidence; counts[sig]+=1
        vote={"id":s["id"],"family":fam,"name":s["name"],"signal":sig,"weight":weight,"adjusted_score":score,"reason":reason}
        if catalog and s.get("version"):vote["catalog_version"]=s["version"]
        if research_policy:vote["evidence_strength"]=evidence
        votes.append(vote)
        if sig in ("BUY","SELL"):candidates.append((score,s,sig,reason))
    byid={x["id"]:x for x in votes}; combo_votes=[]; cc={"BUY":0,"SELL":0,"WAIT":0}; cc_weighted={"BUY":0.0,"SELL":0.0,"WAIT":0.0}
    # Candidate mode preserves stable strategy/combination IDs and old history.
    # Count repeated membership once per evaluation; absent members cannot
    # inflate directional evidence. The legacy mode remains unchanged.
    member_frequency=_MEMBER_FREQUENCY
    if quality_v4 and catalog:
        member_frequency={}
        for group in combinations:
            for member in group["members"]:
                member_frequency[member]=member_frequency.get(member,0)+1
    # Repeated members are NOT independent votes. Normalize the entire combination
    # council by the number of appearances of each underlying strategy.
    for combo in combinations:
        combo_weight=max(0.85,min(1.15,float(combination_weights.get(str(combo["id"]),1.0))))
        members=[byid[i] for i in combo["members"]]; directional={d:sum(max(.25,m["weight"])*m.get("evidence_strength",1.0) for m in members if m["signal"]==d) for d in ("BUY","SELL")}; active=sum(m["signal"] in ("BUY","SELL") for m in members); total=sum(directional.values())
        if active<2 or total<=0:cs,conf,why="WAIT",0.,"أقل من عضوين لديهما إشارة اتجاهية"
        else:
            win="BUY" if directional["BUY"]>directional["SELL"] else "SELL" if directional["SELL"]>directional["BUY"] else "WAIT"; conf=max(directional.values())/total
            if win=="WAIT" or conf<.55:cs,why="WAIT","تضارب الأصوات أو توافق أقل من 55%"
            else:cs,why=win,f"{sum(m['signal']==win for m in members)} من 5 أعضاء يؤيدون الاتجاه"
        # Average inverse-member frequency: even 1000 overlapping groups cannot
        # masquerade as 1000 independent confirmations.
        independent_weight=combo_weight*combo_independence[combo["id"]]
        if quality_v4 and cs in ("BUY","SELL"):
            supporting=[m for m in members if m["signal"]==cs]
            independent_weight=(combo_weight*conf*
                sum(max(0.0,min(1.5,m["adjusted_score"]))/member_frequency[m["id"]]
                    for m in supporting)/len(members))
        cc[cs]+=1; cc_weighted[cs]+=independent_weight
        combo_votes.append({"id":combo["id"],"name":combo["name"],"members":combo_names[combo["id"]],"member_ids":list(combo["members"]),"signal":cs,"confidence":conf,"weight":combo_weight,"effective_weight":round(independent_weight,6),"reason":why})
        if catalog and combo.get("version"):combo_votes[-1]["catalog_version"]=combo["version"]
    fs={f:{"BUY":0.,"SELL":0.} for f,_ in FAMILIES}
    for v in votes:
        if v["signal"] in ("BUY","SELL"):fs[v["family"]][v["signal"]]+=max(.01,v["adjusted_score"])
    fv={}
    for f,x in fs.items():
        total=x["BUY"]+x["SELL"];fv[f]="WAIT" if total<=0 or abs(x["BUY"]-x["SELL"])/total<.10 else "BUY" if x["BUY"]>x["SELL"] else "SELL"
    fb=sum(x=="BUY" for x in fv.values());fsell=sum(x=="SELL" for x in fv.values());active=fb+fsell; bshare=fb/max(1,active); sshare=fsell/max(1,active)
    direction="BUY" if bshare>sshare else "SELL" if sshare>bshare else "WAIT"; famagree=max(bshare,sshare); dc=cc_weighted["BUY"]+cc_weighted["SELL"]; combo_share=cc_weighted[direction]/max(1e-9,dc) if direction in ("BUY","SELL") else 0.
    agreement=.85*famagree+.15*combo_share;quality=context["buy_quality"] if direction=="BUY" else context["sell_quality"] if direction=="SELL" else 0.;trap=context["buy_trap"] if direction=="BUY" else context["sell_trap"] if direction=="SELL" else False
    aligned=sum(b==direction for b in mtf_bias.values());opposed=sum(b in ("BUY","SELL") and b!=direction for b in mtf_bias.values());breadth=fb if direction=="BUY" else fsell if direction=="SELL" else 0
    # Strategy-first arbitration: use observed evidence rather than stacked
    # fixed confidence/quality/breadth thresholds that can suppress every bar.
    # No directional strategy = WAIT; this is not a forced-trading fallback.
    directional_candidates={"BUY":[x for x in candidates if x[2]=="BUY"],
                            "SELL":[x for x in candidates if x[2]=="SELL"]}
    family_strength={"BUY":fb/max(1,active),"SELL":fsell/max(1,active)}
    if research_policy:
        # Preserve one voice per family, but scale that voice by the
        # relative strength of its evidence rather than a binary majority.
        family_mass={"BUY":0.0,"SELL":0.0}
        for family,points in fs.items():
            denom=max(1.0,points["BUY"]+points["SELL"])
            delta=(points["BUY"]-points["SELL"])/denom
            family_mass["BUY"]+=max(0.0,delta)
            family_mass["SELL"]+=max(0.0,-delta)
        mass=sum(family_mass.values())
        if mass>0:family_strength={d:family_mass[d]/mass for d in family_mass}
    combo_total=cc_weighted["BUY"]+cc_weighted["SELL"]
    combo_strength={d:cc_weighted[d]/combo_total if combo_total>0 else 0.0
                    for d in ("BUY","SELL")}
    # Five bot advisors contribute evidence when they have evaluated the
    # same confirmed candle. They never create another mandatory veto.
    bot_report=bot_signals if isinstance(bot_signals,dict) else {}
    bot_items=(bot_report.get("advisors") or []) if (
        bot_report.get("status")=="READY" and
        int(bot_report.get("bar_time") or 0)==int(rates[-1].get("time") or 0)
    ) else []
    bot_counts={d:sum(1 for v in bot_items if isinstance(v,dict)
                      and v.get("signal")==d) for d in ("BUY","SELL")}
    bot_active=bot_counts["BUY"]+bot_counts["SELL"]
    score={}
    for d in ("BUY","SELL"):
        quality_d=max(0,min(1,context["buy_quality" if d=="BUY" else "sell_quality"]/100))
        trap_d=context["buy_trap" if d=="BUY" else "sell_trap"]
        frame_agree=sum(b==d for b in mtf_bias.values())
        frame_oppose=sum(b in ("BUY","SELL") and b!=d for b in mtf_bias.values())
        score[d]=(0.55*family_strength[d]+0.25*combo_strength[d]+0.20*quality_d
                  +0.03*(frame_agree-frame_oppose)/max(1,len(mtf_bias))
                  -(0.05 if trap_d else 0)
                  +(0.10*(bot_counts[d]-bot_counts["SELL" if d=="BUY" else "BUY"])/bot_active
                    if bot_active else 0)
                  +0.07*(pressure if d=="BUY" else -pressure))
    usable=[d for d in ("BUY","SELL") if directional_candidates[d]
            and (family_strength[d]>0 or combo_strength[d]>0)]
    chosen=None
    if not usable:
        final="WAIT"
        reason="لا توجد استراتيجية اتجاهية مؤيدة من العائلات أو التراكيب؛ انتظار بيانات سوق أفضل"
    else:
        ordered=sorted(usable,key=lambda d:score[d],reverse=True)
        if len(ordered)==2 and abs(score[ordered[0]]-score[ordered[1]])<1e-9:
            final="WAIT"
            reason="قوة BUY وSELL متساوية؛ لا يمكن اختيار اتجاه دون ترجيح"
        else:
            direction=ordered[0]
            pool=directional_candidates[direction]
            pool.sort(key=lambda x:(x[0],float(weights.get(str(x[1]["id"]),1.))),reverse=True)
            _,chosen,final,why=pool[0]
            reason=(f"AZ MASTER BRAIN: ترجيح {direction} حسب العائلات "
                    f"{fb} BUY / {fsell} SELL، والتركيبات {cc_weighted['BUY']:.2f} BUY / "
                    f"{cc_weighted['SELL']:.2f} SELL؛ البوتات {bot_counts['BUY']} BUY / "
                    f"{bot_counts['SELL']} SELL؛ حالة السوق {context['regime']}؛ "
                    f"ضغط الشمعة المغلقة {pressure:+.2f} (ترجيح لا شرط منع)؛ {why}")
    agreement=max(0.0,min(1.0,score.get(final,0.0)))
    # Compact strategy-backed alternatives allow same-bar AI votes to genuinely
    # change a close BUY/SELL ranking without inventing trades from model text.
    directional_details={}
    best_combo={}
    best_combo_key={}
    for combo in combo_votes:
        side=combo["signal"]
        if side not in ("BUY","SELL"):continue
        key=(combo["confidence"]*combo["weight"],combo["confidence"])
        if side not in best_combo_key or key>best_combo_key[side]:
            best_combo[side]=combo
            best_combo_key[side]=key
    for side in usable:
        pool=sorted(directional_candidates[side],
                    key=lambda x:(x[0],float(weights.get(str(x[1]["id"]),1.))),
                    reverse=True)
        if not pool:continue
        _,best,_,trigger_reason=pool[0]
        supported_combo=best_combo.get(side)
        if quality_v4:
            eligible_pairs=[(quality_combo_key(combo,byid,best["id"],side),combo)
                            for combo in combo_votes if combo["signal"]==side
                            and best["id"] in combo["member_ids"]]
            eligible_pairs=[(key,combo) for key,combo in eligible_pairs if key is not None]
            supported_combo=max(eligible_pairs,key=lambda pair:pair[0])[1] if eligible_pairs else None
        directional_details[side]={
            "strategy_id":int(best["id"]),"strategy_name":best["name"],
            "combination_id":int(supported_combo["id"]) if supported_combo else 0,
            "reason_ar":trigger_reason}
    sid=int(chosen["id"]) if chosen else 0; name=chosen["name"] if chosen else "AZ MASTER BRAIN — 1000 COMBINATIONS"
    selected_combo_id=(directional_details.get(final,{}).get("combination_id",0)
                       if quality_v4 else int(best_combo[final]["id"]) if final in best_combo else 0)
    council=build_ai_council(rates,votes,context,adaptive);council["direction"]=final
    council["seats"][-1]=(council["seats"][-1][0],{"BUY":"ميل للشراء","SELL":"ميل للبيع","WAIT":"انتظار وعدم استعجال"}[final],"القرار النهائي بعد سياسة AUTO وضوابط السوق")
    result={"effective_combination_votes":round(sum(cc_weighted.values()),3),"vote_method":"RESEARCH_SOFT_CONFIRMATION_V2" if research_policy else "FAMILY_20_PLUS_OVERLAP_NORMALIZED_COMBOS",
        "directional_scores":{d:round(score[d],6) for d in ("BUY","SELL")},
        "directional_candidates":directional_details,
        "decision":final,"strategy_id":sid,"strategy_name":name,"combination_id":selected_combo_id,"reason_ar":reason,"confidence":max(0.,min(1.,agreement)),"entry_reference_price":float(rates[-1]["close"]),"entry_atr":float(context.get("atr",0.0)),"context":context,"adaptive":adaptive,"council":council,"votes":votes,"vote_summary":counts,"combination_votes":combo_votes,"combination_summary":cc,"family_votes":fv,"bot_evidence":{"counts":bot_counts,"active":bot_active,
           "role":"advisory_evidence_no_veto"},"mtf_bias":mtf_bias,"strategy_count":200,"combination_count":1000}
    if selected_market=="FXVOL20" and quality_v4:
        from vol20_specialist_shadow import analyze as vol20_shadow
        result["vol20_specialist_shadow"]=vol20_shadow(rates,market=selected_market,price_basis=research_price_basis)
    if quality_v4:
        result["selection_policy"]="AZ_STRATEGY_QUALITY_V4_RESEARCH"
        result["pair_attribution"]="MATCHING_ACTIVE_MEMBER_OR_ZERO"
    if catalog:result["catalog_version"]=catalog["version"]
    return result
