-- REVIEW ONLY. A broker fill is not proof of an ORDER_SENT request receipt.
-- Historical view: no fabricated event insert and no mutation of archived deals.
BEGIN;
CREATE VIEW public.alzool_deal_event_candidates WITH (security_invoker=true) AS
WITH tagged AS (
 SELECT d.*,
 CASE
 WHEN d.payload->>'trade_source' IN ('ENTRY','ADDON','COOLING','RECOVERY','MIXED_OR_UNKNOWN') THEN d.payload->>'trade_source'
 WHEN coalesce(d.payload->>'strategy_comment','') LIKE 'ALZOOL-RECOVERY%' THEN 'RECOVERY'
 WHEN coalesce(d.payload->>'strategy_comment','') LIKE 'ALZOOL-ADD%' THEN 'ADDON'
 WHEN coalesce(d.payload->>'strategy_comment','') LIKE 'ALZOOL-COOL%' THEN 'COOLING'
 WHEN coalesce(d.payload->>'strategy_comment','') ~ '^ALZOOL-S[0-9]+-C[0-9]+' THEN 'ENTRY'
 WHEN d.payload->>'entry'='0' AND coalesce(d.payload->>'comment','') LIKE 'ALZOOL-RECOVERY%' THEN 'RECOVERY'
 WHEN d.payload->>'entry'='0' AND coalesce(d.payload->>'comment','') LIKE 'ALZOOL-ADD%' THEN 'ADDON'
 WHEN d.payload->>'entry'='0' AND coalesce(d.payload->>'comment','') LIKE 'ALZOOL-COOL%' THEN 'COOLING'
 WHEN d.payload->>'entry'='0' AND coalesce(d.payload->>'comment','') ~ '^ALZOOL-S[0-9]+-C[0-9]+' THEN 'ENTRY'
 ELSE 'UNKNOWN' END AS recorded_source
 FROM public.alzool_engine_closed_deals d
 WHERE d.payload->>'entry' IN ('0','1','2','3')
), entries AS (
 SELECT client_id,payload->>'symbol' symbol,payload->>'position_id' position_id,
 CASE WHEN count(DISTINCT recorded_source)=1 THEN min(recorded_source) ELSE 'MIXED_OR_UNKNOWN' END AS entry_source
 FROM tagged WHERE payload->>'entry'='0' AND coalesce(payload->>'position_id','')<>''
 GROUP BY client_id,payload->>'symbol',payload->>'position_id'
)
SELECT d.client_id,d.deal_id,d.deal_time,
 CASE d.payload->>'entry' WHEN '0' THEN 'TRADE_OPENED' WHEN '1' THEN 'TRADE_CLOSED' WHEN '3' THEN 'TRADE_CLOSED' WHEN '2' THEN 'TRADE_REVERSED' END AS candidate_event_type,
 CASE WHEN d.payload->>'entry'='0' THEN d.recorded_source
      WHEN d.payload->>'entry'='2' THEN 'MIXED_OR_UNKNOWN'
      WHEN d.recorded_source<>'UNKNOWN' THEN d.recorded_source
      ELSE coalesce(e.entry_source,'UNKNOWN') END AS recorded_source,
 d.payload
FROM tagged d LEFT JOIN entries e ON e.client_id=d.client_id AND e.symbol=d.payload->>'symbol' AND e.position_id=d.payload->>'position_id';
REVOKE ALL ON public.alzool_deal_event_candidates FROM PUBLIC,anon,authenticated;
GRANT SELECT ON public.alzool_deal_event_candidates TO service_role;
COMMIT;
