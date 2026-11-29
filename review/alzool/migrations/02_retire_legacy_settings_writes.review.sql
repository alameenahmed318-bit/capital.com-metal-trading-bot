-- REVIEW ONLY. Separate step AFTER canonical deployment and reconciliation.
BEGIN;
LOCK TABLE public.alzool_btc_trade_settings IN SHARE ROW EXCLUSIVE MODE;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.alzool_btc_trade_settings b LEFT JOIN public.alzool_engine_trade_settings s ON s.client_id=b.client_id AND s.market='BTCUSD' WHERE s.client_id IS NULL)
  THEN RAISE EXCEPTION 'Unreconciled legacy row; abort'; END IF;
END $$;
REVOKE INSERT,UPDATE,DELETE,TRUNCATE ON public.alzool_btc_trade_settings FROM PUBLIC,anon,authenticated,service_role;
DO $$ BEGIN
  IF has_table_privilege('service_role','public.alzool_btc_trade_settings','INSERT')
  OR has_table_privilege('service_role','public.alzool_btc_trade_settings','UPDATE')
  OR has_table_privilege('service_role','public.alzool_btc_trade_settings','DELETE')
  THEN RAISE EXCEPTION 'Legacy write privilege remains; review inherited grants'; END IF;
END $$;
-- Retain table for rollback/audit. Do not drop it.
COMMIT;
