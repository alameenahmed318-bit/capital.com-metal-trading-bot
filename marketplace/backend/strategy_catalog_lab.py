"""Train-only, market-scoped combination catalog research. No live activation.

Build new five-family groups from observed strategy signals; evaluate them
against the original groups on untouched chronological validation and test.
IDs are namespaced strings and cannot be confused with the live numeric IDs.
"""
import argparse
import csv
import hashlib
import json
import math
import random
from collections import Counter, defaultdict
from itertools import combinations

from strategy_engine import STRATEGIES, COMBINATIONS, evaluate_market
from strategy_quality_lab import clean_candles, empty, record, summarize, MARKETS

VERSION = "AZ_CATALOG_V5_RESEARCH"
MIN_SIGNALS = 30
GROUP_COUNT = 1000
MAX_MEMBER_USES = 80
PROPOSALS = 3000
FAMILY = {s["id"]: s["family"] for s in STRATEGIES}
SIGN = {"BUY": 1, "SELL": -1, "WAIT": 0}


def collect(candles, indices, symbol):
    result = []
    for i in indices:
        target = candles[i+1]
        if target["time"] != candles[i]["time"] + 60:
            continue
        d = evaluate_market(candles[max(0,i-120):i+1], market_symbol=symbol)
        signals = {v["id"]: SIGN[v["signal"]] for v in d["votes"]}
        result.append((signals,target["close"]-target["open"]))
    return result


def group_signal(members, signals):
    buy = sum(signals.get(m,0)==1 for m in members)
    sell = sum(signals.get(m,0)==-1 for m in members)
    active = buy + sell
    if active < 2 or buy == sell or max(buy,sell)/active < .55:
        return 0
    return 1 if buy > sell else -1


def metric(rows, members, cost):
    bucket = empty()
    for signals, change in rows:
        side = group_signal(members, signals)
        if side:
            record(bucket,side*change-cost)
    return summarize(bucket)


def train_members(rows, cost):
    buckets = defaultdict(empty)
    for signals,change in rows:
        for ident,side in signals.items():
            if side:
                record(buckets[ident],side*change-cost)
    # Nonpositive members can be useful in combination, but no evidence
    # (or fewer than 30 signals) must not be mistaken for a strong member.
    scores = {}
    for ident,b in buckets.items():
        n = b["signals"]
        if n >= MIN_SIGNALS:
            scores[ident] = (b["net_price"]/n)*n/(n+60)
    return scores


def correlation(rows, a, b):
    # Cosine overlap of signed signals including WAIT as zero. Penalize
    # redundant same-side signals; opposing signals are not rewarded.
    dot = aa = bb = 0
    for signals,_ in rows:
        x,y = signals.get(a,0),signals.get(b,0)
        dot += x*y
        aa += x*x
        bb += y*y
    return max(0.,dot/math.sqrt(aa*bb)) if aa and bb else 0.


def build_catalog(train, cost, symbol, count=GROUP_COUNT, proposals=PROPOSALS):
    scores = train_members(train,cost)
    families = defaultdict(list)
    for ident in scores:
        families[FAMILY[ident]].append(ident)
    if len(families)<5 or len(scores)*MAX_MEMBER_USES < count*5:
        return [], "INSUFFICIENT_MEMBER_EVIDENCE"
    rng = random.Random({"XAUUSD":261213,"BTCUSD":261214,"FXVOL20":261215}[symbol])
    pool = {tuple(sorted(c["members"])) for c in COMBINATIONS
            if all(m in scores for m in c["members"])}
    # Train-only candidate search. Favor the strongest available members
    # while keeping random exploration and five different families.
    for _ in range(proposals*3):
        if len(pool)>=proposals:
            break
        chosen = []
        for family in rng.sample(sorted(families),5):
            ranked = sorted(families[family], key=lambda m:(-scores[m],m))
            chosen.append(rng.choices(ranked,weights=[1/(i+1) for i in range(len(ranked))],k=1)[0])
        pool.add(tuple(sorted(chosen)))
    pairs = {}
    ranked = []
    for members in sorted(pool):
        perf = metric(train,members,cost)
        n = perf["signals"]
        if n<MIN_SIGNALS or perf["net_price"]<=0:
            continue
        redundancy = 0.
        for a,b in combinations(members,2):
            if (a,b) not in pairs:
                pairs[(a,b)] = correlation(train,a,b)
            redundancy += pairs[(a,b)]/10
        score = perf["mean_net_price"]*n/(n+60)*(1-.35*redundancy)
        ranked.append((score,members,perf,redundancy))
    ranked.sort(key=lambda x:(-x[0],x[1]))
    usage = Counter()
    selected = []
    for score,members,perf,redundancy in ranked:
        if any(usage[m]>=MAX_MEMBER_USES for m in members):
            continue
        # Bound shared membership among accepted groups without demanding
        # artificial signal independence or changing the live strategy IDs.
        usage.update(members)
        digest = hashlib.sha256((symbol+":"+str(members)).encode()).hexdigest()[:16]
        selected.append({"id":f"{VERSION}:{symbol}:{digest}","members":list(members),
            "train":perf,"train_score":score,"train_redundancy":redundancy})
        if len(selected)==count:
            break
    return selected, "CATALOG_READY_FOR_REVIEW" if len(selected)==count else "PARTIAL_POSITIVE_TRAIN_CATALOG"


def inspect_groups(groups, val, test, cost, train=None):
    report = []
    for group in groups:
        m = group["members"]
        a = group["train"] if "train" in group else metric(train,m,cost)
        b,c = metric(val,m,cost),metric(test,m,cost)
        enough = min(a["signals"],b["signals"],c["signals"])>=MIN_SIGNALS
        positive = enough and min(a["net_price"],b["net_price"],c["net_price"])>0
        report.append({**group,"train":a,"validation":b,"test":c,
                       "status":"POSITIVE_PROXY_ALL_SPLITS" if positive else
                       "MIXED_OR_NEGATIVE_PROXY" if enough else "INSUFFICIENT"})
    return report


def audit(rows, symbol, cost):
    if symbol not in MARKETS or isinstance(cost,bool) or not math.isfinite(cost) or cost<=0:
        raise ValueError("explicit market and positive price-unit round-trip cost required")
    candles = clean_candles(rows)
    indices = list(range(120,len(candles)-1))
    if len(indices)<300:
        raise ValueError("at least 300 evaluable M1 bars required")
    a,b = int(len(indices)*.6),int(len(indices)*.8)
    train = collect(candles,indices[:a],symbol)
    groups,status = build_catalog(train,cost,symbol)
    # Never use validation/test data to generate or reorder the catalog.
    val = collect(candles,indices[a:b],symbol)
    test = collect(candles,indices[b:],symbol)
    candidate = inspect_groups(groups,val,test,cost)
    baseline = inspect_groups(COMBINATIONS,val,test,cost,train=train)
    return {"version":VERSION,"market":symbol,"status":status,
            "round_trip_cost_price_units":cost,"split":"60/20/20 chronological",
            "observations":{"train":len(train),"validation":len(val),"test":len(test)},
            "candidate_count":len(candidate),"baseline_count":len(baseline),
            "candidate_positive_all_splits":sum(x["status"]=="POSITIVE_PROXY_ALL_SPLITS" for x in candidate),
            "baseline_positive_all_splits":sum(x["status"]=="POSITIVE_PROXY_ALL_SPLITS" for x in baseline),
            "candidate_groups":candidate,"baseline_groups":baseline,
            "auto_activate":False,"execution_authorized":False,
            "limitations":"Equal-weight next-open to next-close proxy; no tick fills, exits or real-account P&L. Catalog is research-only; positive train groups are not guaranteed profitable."}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--symbol",required=True,choices=MARKETS)
    parser.add_argument("--cost",required=True,type=float)
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    with open(args.csv,newline="",encoding="utf-8-sig") as stream:
        report=audit(list(csv.DictReader(stream)),args.symbol,args.cost)
    with open(args.output,"w",encoding="utf-8") as stream:
        json.dump(report,stream,indent=2,ensure_ascii=False,allow_nan=False)


if __name__=="__main__":
    main()
