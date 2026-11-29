-- REVIEW ONLY. Apply in maintenance window with all settings readers/writers stopped.
-- Verify target AL-ZOOL project; never execute against BAYTFIX.
BEGIN;
LOCK TABLE public.alzool_engine_clients,public.alzool_engine_trade_settings,public.alzool_btc_trade_settings IN SHARE ROW EXCLUSIVE MODE;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.alzool_engine_trade_settings s LEFT JOIN public.alzool_engine_clients c USING(client_id) WHERE c.client_id IS NULL OR c.market IS NULL)
     OR EXISTS (SELECT 1 FROM public.alzool_btc_trade_settings s LEFT JOIN public.alzool_engine_clients c USING(client_id) WHERE c.client_id IS NULL OR c.market IS DISTINCT FROM 'BTCUSD') THEN
    RAISE EXCEPTION 'Unresolved client/market attribution; abort';
  END IF;
  IF EXISTS (SELECT 1 FROM public.alzool_engine_trade_settings g JOIN public.alzool_btc_trade_settings b USING(client_id)
    WHERE (to_jsonb(g)-'updated_at') IS DISTINCT FROM (to_jsonb(b)-'updated_at'))
    AND current_setting('alzool.review_btc_precedence',true) IS DISTINCT FROM 'approved' THEN
    RAISE EXCEPTION 'Conflicting settings; explicit BTC precedence approval required';
  END IF;
END $$;
-- For review only. This must be deliberately enabled by the migration operator
-- in the SAME session, after owner approves the conflict report:
-- SET alzool.review_btc_precedence = 'approved';
-- Preserve BOTH source snapshots; never overwrite an unarchived configuration.
CREATE SCHEMA IF NOT EXISTS alzool_review_backup;
REVOKE ALL ON SCHEMA alzool_review_backup FROM PUBLIC,anon,authenticated;
CREATE TABLE alzool_review_backup.settings_before_unification (
  source_table text NOT NULL, client_id text NOT NULL, snapshot jsonb NOT NULL,
  captured_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(source_table,client_id)
);
ALTER TABLE alzool_review_backup.settings_before_unification ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON alzool_review_backup.settings_before_unification FROM PUBLIC,anon,authenticated;
INSERT INTO alzool_review_backup.settings_before_unification(source_table,client_id,snapshot)
SELECT 'engine',client_id,to_jsonb(s) FROM public.alzool_engine_trade_settings s
UNION ALL
SELECT 'btc',client_id,to_jsonb(s) FROM public.alzool_btc_trade_settings s;
ALTER TABLE public.alzool_engine_trade_settings ADD COLUMN market text;
UPDATE public.alzool_engine_trade_settings s SET market=c.market FROM public.alzool_engine_clients c WHERE c.client_id=s.client_id;
INSERT INTO public.alzool_engine_trade_settings(client_id,market,single_enabled,single_profit_target,group_enabled,group_profit_target,updated_at,stop_loss_enabled,stop_loss_mode,stop_loss_value,position_management)
SELECT client_id,'BTCUSD',single_enabled,single_profit_target,group_enabled,group_profit_target,updated_at,stop_loss_enabled,stop_loss_mode,stop_loss_value,position_management
FROM public.alzool_btc_trade_settings ON CONFLICT(client_id) DO UPDATE SET
 market=excluded.market,single_enabled=excluded.single_enabled,single_profit_target=excluded.single_profit_target,
 group_enabled=excluded.group_enabled,group_profit_target=excluded.group_profit_target,
 updated_at=excluded.updated_at,stop_loss_enabled=excluded.stop_loss_enabled,
 stop_loss_mode=excluded.stop_loss_mode,stop_loss_value=excluded.stop_loss_value,
 position_management=excluded.position_management;
ALTER TABLE public.alzool_engine_trade_settings ALTER COLUMN market SET NOT NULL;
ALTER TABLE public.alzool_engine_trade_settings ADD CONSTRAINT alzool_unified_market_check CHECK (market IN ('BTCUSD','XAUUSD'));
ALTER TABLE public.alzool_engine_clients ADD CONSTRAINT alzool_client_market_pair_unique UNIQUE(client_id,market);
ALTER TABLE public.alzool_engine_trade_settings ADD CONSTRAINT alzool_settings_client_market_fk
FOREIGN KEY(client_id,market) REFERENCES public.alzool_engine_clients(client_id,market) ON DELETE CASCADE;
ALTER TABLE public.alzool_engine_trade_settings ALTER COLUMN stop_loss_enabled SET DEFAULT true;
UPDATE public.alzool_engine_trade_settings SET stop_loss_enabled=true
WHERE stop_loss_enabled=false AND position_management->'stop_loss_user_configured' IS DISTINCT FROM 'true'::jsonb;
ALTER TABLE public.alzool_engine_trade_settings ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM public.alzool_btc_trade_settings b LEFT JOIN public.alzool_engine_trade_settings s ON s.client_id=b.client_id AND s.market='BTCUSD' WHERE s.client_id IS NULL)
  THEN RAISE EXCEPTION 'BTC settings copy incomplete'; END IF;
END $$;
-- Deploy canonical readers/writers together. Legacy table is retained.
COMMIT;
