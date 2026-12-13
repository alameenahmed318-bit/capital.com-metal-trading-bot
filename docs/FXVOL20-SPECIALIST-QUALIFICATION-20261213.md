# FX Vol 20 research qualification — 2026-12-13

Integrated into the central SUPER AI research branch derived from the existing
FX Vol 20 integration. This is not the GOLD SNIPER EA.

## Data and evaluation
Two historical user-supplied tick archives, 24,612,297 valid bid/ask ticks,
410,852 one-minute mid-price bars; 196,791 bars from January 20 to June 6 and
214,061 from July 15 to December 11. There is a gap between files.
Train: first archive; validation: July 15 to September 30; later historical
test: October 1 to December 11. These periods were reused in prior research
and are not independent forward demo evidence. No raw data is committed.

153 directional rule variants x 5 horizons (1/3/5/10/15 minutes), 765 total.
Signal families: short momentum/reversal, z-score trend/reversion, EMA
alignment, breakouts/fades, large candle body/fades, wick rejection.
Features used closed MID bars; require 60 preceding consecutive one-minute
intervals; enter at next minute's first ask (buy) or bid (sell); exit at the
horizon's last bid (buy) or ask (sell). Additional 0.50 quote-price units per
round trip; no commissions, exact broker fill guarantee, lot or margin model.
Fixed horizon slots (epoch minutes mod horizon == 0) prevent overlapping
positions within each candidate. Outcomes across candidates are not additive.

Qualification requires at least 100 entries per train/validation and activity
on at least 60 training days and 50 validation days, positive net in both.
13 train-positive, 21 validation-positive, four positive in both, zero
qualified. The four sparse candidates were examined on the later historical
period for diagnostic purposes only.

| rule | horizon | train trades/net | validation trades/net | test trades/net | test active days |
|---|---:|---:|---:|---:|---:|
| reverse 1-bar movement >2x mean 14-bar range |10|48 / 222.47|29 / 546.14|32 / 529.94|24|
| same |15|32 / 894.39|21 / 1534.86|23 / 484.59|21|
| reverse 10-bar z-score >2.5 |15|19 / 216.84|11 / 949.69|11 / 453.99|10|
| reverse candle body >2x mean 14-bar range |15|34 / 686.93|18 / 878.99|16 / 83.06|13|

All net numbers are quote-price units, not USD account profit. Final verdict
NOT_VALIDATED, NO_QUALIFIED_CANDIDATE. Do not relax evidence requirements
merely to force daily trades.

## Integration
V4 combination scoring and V5 research catalog generation now support FXVOL20
alongside XAUUSD/BTCUSD. The four diagnostics are exposed only via an explicit
quality_v4=True, research_price_basis="MID" evaluation, under
vol20_specialist_shadow. BID-only bars cannot substitute for MID bars.
The legacy execution decision is not authorized by the shadow module; no
live flag, broker account, database, existing catalog, or owner settings
were changed. The branch is derived from the existing Vol20 integration
rather than a complete merge of all divergent One Brain V4 history.
