"""Offline V4 strategy quality lab; never activates profiles or authorizes orders.

Input: CSV of chronological M1 candles with epoch-second time and OHLC,
tick_volume. Costs are explicitly specified in PRICE units per round trip.
Next-bar open-to-close is a research proxy, not actual MT5 fills or P&L.
"""
import argparse
import csv
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from strategy_engine import STRATEGIES, COMBINATIONS, evaluate_market

MARKETS = ("XAUUSD", "BTCUSD", "FXVOL20")
MIN_TRAIN = 30
MIN_EVAL = 30


def clean_candles(rows):
    clean = []
    for row in rows:
        bar = {k: float(row[k]) for k in ("open", "high", "low", "close", "tick_volume")}
        raw_time = float(row["time"])
        if not math.isfinite(raw_time) or raw_time != int(raw_time):
            raise ValueError("time must be integer epoch seconds")
        bar["time"] = int(raw_time)
        if (not all(math.isfinite(v) for v in bar.values()) or
            min(bar[k] for k in ("open", "high", "low", "close")) <= 0 or
            bar["tick_volume"] < 0 or bar["low"] > min(bar["open"], bar["close"]) or
            bar["high"] < max(bar["open"], bar["close"]) or bar["time"] % 60):
            raise ValueError("invalid M1 candle")
        if clean and bar["time"] <= clean[-1]["time"]:
            raise ValueError("candles must be strictly chronological and unique")
        clean.append(bar)
    return clean


def payoff(side, target, cost):
    if side not in ("BUY", "SELL"):
        return None
    return (target["close"] - target["open"]) * (1 if side == "BUY" else -1) - cost


def record(bucket, value):
    if value is None:
        return
    bucket["signals"] += 1
    bucket["net_price"] += value
    bucket["absolute_payoff"] += abs(value)
    bucket["wins"] += int(value > 0)
    bucket["losses"] += int(value < 0)
    bucket["gross_profit"] += max(0.0, value)
    bucket["gross_loss"] += max(0.0, -value)


def empty():
    return dict(signals=0, net_price=0.0, absolute_payoff=0.0, wins=0,
                losses=0, gross_profit=0.0, gross_loss=0.0)


def summarize(bucket):
    n = bucket["signals"]
    return {**bucket, "mean_net_price": bucket["net_price"] / n if n else None,
            "profit_factor_proxy": bucket["gross_profit"] / bucket["gross_loss"]
                if bucket["gross_loss"] > 0 else None}


def train_weight(bucket, span):
    n = bucket["signals"]
    absolute = bucket["absolute_payoff"]
    if n < MIN_TRAIN or absolute <= 1e-12:
        return 1.0
    # Small, bounded, sample-shrunk adjustment, trained on NET payoff.
    ratio = max(-1.0, min(1.0, bucket["net_price"] / absolute))
    return round(1.0 + span * ratio * n / (n + 60), 6)


def replay(candles, indices, symbol, cost, *, profile=None, candidate=False):
    stats = {"strategy": defaultdict(empty), "combination": defaultdict(empty)}
    total = empty()
    daily = defaultdict(empty)
    opportunities = 0
    for idx in indices:
        target = candles[idx + 1]
        # Do not proxy orders across a market closure or missing minute.
        if target["time"] != candles[idx]["time"] + 60:
            continue
        opportunities += 1
        kwargs = profile or {}
        result = evaluate_market(candles[max(0, idx-120):idx+1],
            market_symbol=symbol, quality_v4=candidate, **kwargs)
        value = payoff(result["decision"], target, cost)
        record(total, value)
        day = datetime.fromtimestamp(target["time"], timezone.utc).date().isoformat()
        record(daily[day], value)
        for key, field in (("strategy", "votes"), ("combination", "combination_votes")):
            for item in result[field]:
                record(stats[key][item["id"]], payoff(item["signal"], target, cost))
    return {"stats": stats, "total": summarize(total), "opportunities": opportunities,
            "daily": {day: summarize(row) for day, row in sorted(daily.items())}}


def rank_items(catalog, training, validation, test):
    result = []
    for item in catalog:
        ident = item["id"]
        a, b, c = (summarize(x.get(ident, empty())) for x in (training, validation, test))
        enough = min(a["signals"], b["signals"], c["signals"]) >= MIN_EVAL
        positive = enough and min(a["net_price"], b["net_price"], c["net_price"]) > 0
        result.append({"id": ident, "name": item["name"], "train": a, "validation": b,
                       "test": c, "status": "POSITIVE_PROXY_ALL_SPLITS" if positive
                       else "MIXED_OR_NEGATIVE_PROXY" if enough else "INSUFFICIENT"})
    # Sorting on TRAIN only avoids selecting a champion using test outcomes.
    result.sort(key=lambda x: (x["train"]["signals"] >= MIN_TRAIN,
        x["train"]["mean_net_price"] if x["train"]["mean_net_price"] is not None else -math.inf,
        -x["id"]), reverse=True)
    return result


def audit(rows, symbol, cost):
    if symbol not in MARKETS:
        raise ValueError("choose XAUUSD, BTCUSD or FXVOL20 explicitly")
    if isinstance(cost, bool) or not math.isfinite(cost) or cost <= 0:
        raise ValueError("provide positive round-trip cost in price units")
    candles = clean_candles(rows)
    indices = list(range(120, len(candles)-1))
    if len(indices) < 300:
        raise ValueError("at least 300 evaluable bars required after warm-up")
    a, b = int(len(indices)*0.6), int(len(indices)*0.8)
    train, val, test = indices[:a], indices[a:b], indices[b:]
    base_train = replay(candles, train, symbol, cost)
    profile = {
        "weights": {str(s["id"]): train_weight(base_train["stats"]["strategy"].get(s["id"], empty()), .5) for s in STRATEGIES},
        "combination_weights": {str(c["id"]): train_weight(base_train["stats"]["combination"].get(c["id"], empty()), .15) for c in COMBINATIONS},
    }
    base_val = replay(candles, val, symbol, cost)
    base_test = replay(candles, test, symbol, cost)
    new_val = replay(candles, val, symbol, cost, profile=profile, candidate=True)
    new_test = replay(candles, test, symbol, cost, profile=profile, candidate=True)
    def public(x):
        return {k:v for k,v in x.items() if k != "stats"}
    enough = min(base_val["total"]["signals"], base_test["total"]["signals"],
                 new_val["total"]["signals"], new_test["total"]["signals"]) >= MIN_EVAL
    improved = enough and all(
        new["total"]["net_price"] > max(0, old["total"]["net_price"])
        for new, old in ((new_val, base_val), (new_test, base_test)))
    return {"version":"AZ_STRATEGY_QUALITY_V4_RESEARCH", "symbol":symbol,
        "round_trip_cost_price_units":cost, "auto_activate":False, "execution_authorized":False,
        "method":"NEXT_M1_OPEN_TO_CLOSE_MINUS_EXPLICIT_ROUND_TRIP_COST_PROXY",
        "split":"chronological 60/20/20, frozen train-only weights",
        "bars":len(candles), "train":public(base_train),
        "baseline_validation":public(base_val), "baseline_test":public(base_test),
        "candidate_validation":public(new_val), "candidate_test":public(new_test),
        "candidate_status":"REVIEW_POSITIVE_PROXY" if improved else
            "NO_VALIDATED_IMPROVEMENT" if enough else "INSUFFICIENT_EVIDENCE",
        "candidate_profile":profile,
        "strategies":rank_items(STRATEGIES,base_train["stats"]["strategy"],
            base_val["stats"]["strategy"],base_test["stats"]["strategy"]),
        "combinations":rank_items(COMBINATIONS,base_train["stats"]["combination"],
            base_val["stats"]["combination"],base_test["stats"]["combination"]),
        "limitations":"Fixed-horizon price proxy; no tick fills, variable spreads, position management, account-currency conversion or proof of profitability. All rankings research only."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--symbol", required=True, choices=MARKETS)
    parser.add_argument("--cost", required=True, type=float)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    with open(args.csv, newline="", encoding="utf-8-sig") as stream:
        result = audit(list(csv.DictReader(stream)), args.symbol, args.cost)
    with open(args.output,"w",encoding="utf-8") as stream:
        json.dump(result,stream,ensure_ascii=False,indent=2,allow_nan=False)


if __name__ == "__main__":
    main()
