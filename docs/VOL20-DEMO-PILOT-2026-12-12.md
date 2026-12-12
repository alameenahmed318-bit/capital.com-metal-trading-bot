# AL-ZOOL SUPER AI — FX Vol 20 integration draft
Based on the central engine branch at f3ed85c875214a5e28cd9c81b42b94a51f5e0061. This is not the small desktop Sniper.
- Opt in via ALZOOL_ENABLE_VOL20=1 only after reviewing migration and testing. Existing defaults remain two markets.
- Separate FXVOL20 worker on localhost:10003; exact broker chart FX Vol 20 M1; new pairing hash and client identity; no Gold/BTC history migration.
- MT5 V315 adds symbol routing; real and demo accounts use the existing common authentication, account isolation and owner-controlled trading settings. No FXVOL20-specific demo-only restriction.
- Strategy engine keeps existing 200/1000 library with a neutral, unvalidated VOL20 parameter profile; no profitability claim. No new replacement catalog or trained model.
- Run existing market/learning/gateway regression suite plus tests/test_vol20_market.py. Compile V315 in MetaEditor. Verify account pairing, history, permissions, order/exit behavior in a controlled test before enabling the lane.
- Review and apply SQL separately on the current multi-market schema; no database changes or deployment performed by this branch.
- Local checkout has historically had uncommitted changes; compare and merge carefully rather than resetting it.
