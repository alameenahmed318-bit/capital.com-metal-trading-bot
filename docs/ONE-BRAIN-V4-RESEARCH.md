# ONE BRAIN V4 — research only
The existing engine remains authoritative. No live execution, automatic model
promotion, or order submission is added by this branch.

## Local history and training
From a separate checkout with Python and the connected Windows MT5 terminal:
```powershell
python -m pip install MetaTrader5 catboost==1.2.10
python research/one_brain_mt5_train.py --symbols XAUUSD BTCUSDm --days 30 --output one-brain-research --extra-cost-atr 0.1
```
Use the exact terminal symbols, and replace 0.1 with a justified estimate of
commission/slippage in ATR units. MT5 historical bar spreads are a proxy, not
tick replay or realized cash. Increase the terminal's history limit if bars
are unavailable. Add `--repeat-minutes 60` for a foreground local training
worker that checks hourly and retrains only after both markets advance by at
least 1440 minutes by default. Stop the worker with Ctrl+C.

Read `one-brain-research/latest-report.json` for qualification and separate
market metrics. Qualified candidates remain separate directories; no model
is selected automatically. Repeated rolling holdout results are research,
not independent evidence of improved profit. For live shadow comparison
only, the existing server can load an explicitly selected qualified candidate
using ALZOOL_ONE_BRAIN_MODEL at startup. Do not restart while managing trades.

## Management
The shadow report adds same-direction entry/add-on/cooling/recovery review,
loss exit review and peak giveback review. Peak tracking is in memory and
resets with basket membership changes, long observation gaps or restart.
A 35% giveback of positive floating profit is an experimental review trigger,
not a live stop. Floating cash excludes unknown exit commissions and slippage.
No realized-deal learning or actual execution integration has been qualified.

## Observed realized cash memory
Supply `--magic` with the actual EA Magic Number to also write
`one-brain-research/cash-memory.json`. The worker reads historical position
fills, includes profit, commission, swap and fee, and excludes incomplete,
reversed, ambiguous, currently open, and other-EA positions. Position totals
are assigned to their final close date (UTC); they are not daily deal-ledger
cash flow. Account currency is preserved (including cent accounts). A day
with zero complete positions is not proof that no trades occurred.
The account's existing policy generated these fills, not V4. Action profiles
are observational, not causal and do not change model weights or authorize
orders. Actual V4 trade-outcome training remains unqualified.

Each candidate now reports a fixed momentum reference and double-cost stress
on the same held-out timestamps. These are diagnostic comparisons, not
promotion gates. The shadow report also measures local analysis time; it
does not include HTTP or broker execution latency.
