CREATE FUNCTION api.web_lock_template_readiness(p_template_id BIGINT)
RETURNS BOOLEAN
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT t.ready_to_launch FROM public.challenge_templates t WHERE t.id=p_template_id FOR UPDATE;
$$;
REVOKE ALL ON FUNCTION api.web_lock_template_readiness(BIGINT) FROM PUBLIC;

DO $$
DECLARE v_role TEXT := current_setting('heist.web_api_role', TRUE);
BEGIN
    IF v_role IS NULL OR v_role = '' THEN
        RAISE EXCEPTION 'Declare the restricted web API role before this migration';
    END IF;
    EXECUTE format('GRANT EXECUTE ON FUNCTION api.web_lock_template_readiness(BIGINT) TO %I', v_role);
END;
$$;
