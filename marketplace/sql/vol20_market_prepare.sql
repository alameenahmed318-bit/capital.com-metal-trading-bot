-- Review on the existing multi-market database before enabling the demo lane.
-- Do not run against an old single-market schema. No identities or trades copied.
begin;
alter table public.alzool_engine_clients drop constraint if exists alzool_engine_clients_market_check;
alter table public.alzool_engine_clients add constraint alzool_engine_clients_market_check check (market in ('BTCUSD','XAUUSD','FXVOL20'));
commit;
