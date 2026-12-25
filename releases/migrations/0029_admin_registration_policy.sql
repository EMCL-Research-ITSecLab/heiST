CREATE TABLE public.web_registration_policy (
    singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    revision BIGINT NOT NULL DEFAULT 0,
    changed_at TIMESTAMPTZ
);

INSERT INTO public.web_registration_policy DEFAULT VALUES;

CREATE TABLE public.web_registration_audit (
    revision BIGINT PRIMARY KEY,
    actor_id BIGINT NOT NULL,
    enabled BOOLEAN NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL
);

REVOKE ALL ON public.web_registration_policy, public.web_registration_audit FROM PUBLIC;

CREATE FUNCTION api.web_registration_allowed(p_lock BOOLEAN)
RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE allowed BOOLEAN;
BEGIN
    IF p_lock THEN
        SELECT enabled INTO allowed FROM public.web_registration_policy WHERE singleton FOR SHARE;
    ELSE
        SELECT enabled INTO allowed FROM public.web_registration_policy WHERE singleton;
    END IF;
    RETURN COALESCE(allowed,FALSE);
END;
$$;

CREATE FUNCTION api.web_admin_registration_policy(p_actor BIGINT)
RETURNS TABLE(enabled BOOLEAN,revision BIGINT,changed_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT p.enabled,p.revision,p.changed_at FROM public.web_registration_policy p
    WHERE p.singleton AND EXISTS (SELECT 1 FROM public.users u WHERE u.id=p_actor AND u.is_admin IS TRUE);
$$;

CREATE FUNCTION api.web_set_registration_policy(p_actor BIGINT,p_enabled BOOLEAN,p_revision BIGINT)
RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE policy public.web_registration_policy%ROWTYPE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE FOR SHARE) THEN
        RAISE insufficient_privilege USING MESSAGE='Administrator access required';
    END IF;
    SELECT * INTO policy FROM public.web_registration_policy WHERE singleton FOR UPDATE;
    IF NOT FOUND OR policy.revision IS DISTINCT FROM p_revision OR p_enabled IS NULL THEN
        RETURN FALSE;
    END IF;
    IF policy.enabled IS DISTINCT FROM p_enabled THEN
        UPDATE public.web_registration_policy
          SET enabled=p_enabled,revision=revision+1,changed_at=clock_timestamp()
          WHERE singleton RETURNING * INTO policy;
        INSERT INTO public.web_registration_audit(revision,actor_id,enabled,changed_at)
          VALUES(policy.revision,p_actor,policy.enabled,policy.changed_at);
    END IF;
    RETURN TRUE;
END;
$$;

REVOKE ALL ON FUNCTION api.web_registration_allowed(BOOLEAN),
    api.web_admin_registration_policy(BIGINT), api.web_set_registration_policy(BIGINT,BOOLEAN,BIGINT)
    FROM PUBLIC;
DO $$ DECLARE role_name TEXT := current_setting('heist.web_api_role',TRUE);
BEGIN
    IF role_name IS NULL OR role_name='' THEN RAISE EXCEPTION 'Declare restricted web API role'; END IF;
    EXECUTE format('GRANT EXECUTE ON FUNCTION api.web_registration_allowed(BOOLEAN),
       api.web_admin_registration_policy(BIGINT),api.web_set_registration_policy(BIGINT,BOOLEAN,BIGINT)
       TO %I',role_name);
END $$;
