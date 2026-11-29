\set ON_ERROR_STOP on
-- Disposable PostgreSQL test only; never point this script at a live database.
DO $$ BEGIN IF current_database() <> 'alzool_review_test' THEN RAISE EXCEPTION 'Not the test database'; END IF; END $$;
CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN BYPASSRLS;
CREATE TABLE public.alzool_engine_clients(client_id text PRIMARY KEY,market text NOT NULL);
CREATE TABLE public.alzool_engine_trade_settings(
 client_id text PRIMARY KEY,single_enabled boolean DEFAULT false NOT NULL,
 single_profit_target numeric DEFAULT 1 NOT NULL,group_enabled boolean DEFAULT false NOT NULL,
 group_profit_target numeric DEFAULT 5 NOT NULL,updated_at timestamptz DEFAULT now() NOT NULL,
 stop_loss_enabled boolean DEFAULT false NOT NULL,stop_loss_mode text DEFAULT 'ATR' NOT NULL,
 stop_loss_value numeric DEFAULT 1.8 NOT NULL,position_management jsonb DEFAULT '{}' NOT NULL
);
CREATE TABLE public.alzool_btc_trade_settings(LIKE public.alzool_engine_trade_settings INCLUDING ALL);
GRANT SELECT,INSERT,UPDATE,DELETE ON public.alzool_btc_trade_settings TO service_role;
CREATE TABLE public.alzool_licenses(id uuid PRIMARY KEY,license_hash text UNIQUE NOT NULL,status text NOT NULL,
 expires_at timestamptz,device_hash text,device_bound_at timestamptz,last_seen_at timestamptz,updated_at timestamptz);
ALTER TABLE public.alzool_licenses ENABLE ROW LEVEL SECURITY;
GRANT SELECT,UPDATE ON public.alzool_licenses TO service_role;
CREATE FUNCTION public.alzool_validate_license(p_license_hash text,p_device_hash text)
RETURNS TABLE(result text,license_id uuid,expires_at timestamptz)
LANGUAGE sql SECURITY DEFINER AS $$ SELECT 'old'::text,NULL::uuid,NULL::timestamptz $$;
CREATE TABLE public.alzool_engine_closed_deals(client_id text,deal_id text,deal_time timestamptz,payload jsonb,PRIMARY KEY(client_id,deal_id));
GRANT SELECT ON public.alzool_engine_closed_deals TO service_role;
INSERT INTO public.alzool_engine_clients VALUES ('fixture-btc','BTCUSD'),('fixture-gold','XAUUSD');
INSERT INTO public.alzool_engine_trade_settings(client_id,group_profit_target) VALUES ('fixture-btc',5),('fixture-gold',7);
INSERT INTO public.alzool_btc_trade_settings(client_id,group_profit_target) VALUES ('fixture-btc',11);
INSERT INTO public.alzool_licenses VALUES ('00000000-0000-0000-0000-000000000001','test-only','active',now()+interval '1 day',NULL,NULL,NULL,NULL);
INSERT INTO public.alzool_engine_closed_deals VALUES
 ('fixture-btc','1',now(),'{"entry":0,"symbol":"BTCUSD","position_id":"p","comment":"ALZOOL-RECOVERY"}'),
 ('fixture-btc','2',now(),'{"entry":1,"symbol":"BTCUSD","position_id":"p"}');
