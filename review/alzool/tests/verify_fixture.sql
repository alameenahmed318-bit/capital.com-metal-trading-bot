\set ON_ERROR_STOP on
DO $$ BEGIN IF current_database()<>'alzool_review_test' THEN RAISE EXCEPTION 'Not the test database'; END IF; END $$;
DO $$ BEGIN
 IF (SELECT count(*) FROM alzool_review_backup.settings_before_unification)<>3 THEN RAISE EXCEPTION 'Missing backup'; END IF;
 IF (SELECT group_profit_target FROM public.alzool_engine_trade_settings WHERE client_id='fixture-btc')<>11 THEN RAISE EXCEPTION 'BTC selection wrong'; END IF;
 IF (SELECT group_profit_target FROM public.alzool_engine_trade_settings WHERE client_id='fixture-gold')<>7 THEN RAISE EXCEPTION 'Gold changed'; END IF;
 IF EXISTS (SELECT 1 FROM public.alzool_engine_trade_settings WHERE NOT stop_loss_enabled) THEN RAISE EXCEPTION 'SL default not enabled'; END IF;
 BEGIN
  UPDATE public.alzool_engine_trade_settings SET market='BTCUSD' WHERE client_id='fixture-gold';
  RAISE EXCEPTION 'Cross-market write allowed';
 EXCEPTION WHEN foreign_key_violation THEN NULL; END;
 IF has_table_privilege('service_role','public.alzool_btc_trade_settings','UPDATE') THEN RAISE EXCEPTION 'Legacy writable'; END IF;
 IF has_function_privilege('anon','public.alzool_validate_license(text,text)','EXECUTE') OR has_function_privilege('authenticated','public.alzool_validate_license(text,text)','EXECUTE') THEN RAISE EXCEPTION 'Public license RPC'; END IF;
 IF has_table_privilege('anon','public.alzool_deal_event_candidates','SELECT') THEN RAISE EXCEPTION 'Public deal view'; END IF;
END $$;
SET ROLE service_role;
DO $$ BEGIN
 IF (SELECT result FROM public.alzool_validate_license('test-only','device-one'))<>'active' THEN RAISE EXCEPTION 'Binding failed'; END IF;
 IF (SELECT result FROM public.alzool_validate_license('test-only','device-two'))<>'device_mismatch' THEN RAISE EXCEPTION 'Device mismatch ignored'; END IF;
 IF (SELECT result FROM public.alzool_validate_license('test-only',NULL))<>'invalid' THEN RAISE EXCEPTION 'Null device accepted'; END IF;
 IF (SELECT recorded_source FROM public.alzool_deal_event_candidates WHERE deal_id='2')<>'RECOVERY' THEN RAISE EXCEPTION 'Reconciliation wrong'; END IF;
END $$;
RESET ROLE;
SELECT 'REVIEW MIGRATION FIXTURE PASS' AS result;
