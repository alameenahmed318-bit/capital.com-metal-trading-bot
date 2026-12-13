# AL-ZOOL strategy quality V4 (research branch)

This opt-in experiment is based on work/alzool-one-brain-v4-shadow-20261205.
The default engine call remains unchanged; no live trading setting is changed.

Changes:
- Keep existing 200 strategy and 1000 combination IDs and historical attribution.
- Weight directional combination evidence by actually supporting members and their
  overlap, rather than inactive members. Choose a combination that contains the
  selected strategy and supports the same side, or ID 0 without an extra veto.
- Train bounded weights from net next-bar payoff using only the first 60% of
  chronological M1 observations; freeze them for validation and final test.
- Run independently for XAUUSD and BTCUSD. Report all 1200 items and daily
  baseline/candidate proxy metrics. Do not auto-activate any weights or catalog.
- Cost is mandatory, in quote-price units per round trip, not account currency.
  Estimate spread, both-side slippage and commissions converted to price units
  using the actual broker contract. Use multiple realistic cost scenarios.
- This is a fixed next-bar open-to-close proxy, not a tick-level MT5 backtest.
  No live deployment, profitability certification, or catalog replacement.

From the repository root:
```
python marketplace/backend/test_strategy_quality_v4.py
python marketplace/backend/strategy_quality_lab.py gold_m1.csv --symbol XAUUSD --cost YOUR_POSITIVE_PRICE_COST --output gold_quality.json
python marketplace/backend/strategy_quality_lab.py btc_m1.csv --symbol BTCUSD --cost YOUR_POSITIVE_PRICE_COST --output btc_quality.json
```

CSV columns: time (integer UTC epoch seconds aligned to M1), open, high, low,
close, tick_volume. Sorted unique chronological rows only. No gaps are used
as execution targets. At least 421 rows are required, but substantially more
history across diverse regimes is necessary for useful evidence.

Next step before any live release: validate actual broker tick fills and
variable costs, compare drawdown and entry frequency, and review the winning
research configuration on an untouched holdout. Never rewrite existing
combination IDs; new membership needs a separately versioned catalog and
new outcome attribution.
