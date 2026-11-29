-- REVIEW ONLY. Audit legacy RPC clients before revoking public access.
BEGIN;
CREATE OR REPLACE FUNCTION public.alzool_validate_license(p_license_hash text,p_device_hash text)
RETURNS TABLE(result text,license_id uuid,expires_at timestamptz)
LANGUAGE plpgsql SECURITY INVOKER SET search_path TO ''
AS $function$
DECLARE v_row public.alzool_licenses%rowtype;
BEGIN
  IF p_license_hash IS NULL OR btrim(p_license_hash)='' OR length(p_license_hash)>128 OR
     p_device_hash IS NULL OR btrim(p_device_hash)='' OR length(p_device_hash)>128 THEN
    RETURN QUERY SELECT 'invalid'::text,NULL::uuid,NULL::timestamptz; RETURN;
  END IF;
  SELECT l.* INTO v_row FROM public.alzool_licenses l WHERE l.license_hash=p_license_hash FOR UPDATE;
  IF NOT FOUND THEN RETURN QUERY SELECT 'invalid'::text,NULL::uuid,NULL::timestamptz; RETURN; END IF;
  IF v_row.status IN ('disabled','revoked') THEN RETURN QUERY SELECT v_row.status::text,v_row.id,v_row.expires_at; RETURN; END IF;
  IF v_row.expires_at IS NOT NULL AND v_row.expires_at<=now() THEN RETURN QUERY SELECT 'expired'::text,v_row.id,v_row.expires_at; RETURN; END IF;
  IF v_row.device_hash IS NOT NULL AND v_row.device_hash IS DISTINCT FROM p_device_hash THEN RETURN QUERY SELECT 'device_mismatch'::text,v_row.id,v_row.expires_at; RETURN; END IF;
  UPDATE public.alzool_licenses l SET device_hash=coalesce(l.device_hash,p_device_hash),device_bound_at=coalesce(l.device_bound_at,now()),last_seen_at=now(),updated_at=now() WHERE l.id=v_row.id;
  RETURN QUERY SELECT 'active'::text,v_row.id,v_row.expires_at;
END;
$function$;
REVOKE EXECUTE ON FUNCTION public.alzool_validate_license(text,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.alzool_validate_license(text,text) TO service_role;
DO $$ BEGIN
 IF has_function_privilege('anon','public.alzool_validate_license(text,text)','EXECUTE')
 OR has_function_privilege('authenticated','public.alzool_validate_license(text,text)','EXECUTE')
 OR NOT has_function_privilege('service_role','public.alzool_validate_license(text,text)','EXECUTE')
 OR NOT has_table_privilege('service_role','public.alzool_licenses','SELECT')
 OR NOT has_table_privilege('service_role','public.alzool_licenses','UPDATE')
 THEN RAISE EXCEPTION 'Unexpected license privileges'; END IF;
END $$;
COMMIT;
