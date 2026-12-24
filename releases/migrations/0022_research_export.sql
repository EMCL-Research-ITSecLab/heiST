CREATE TABLE public.research_export_audit (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    attempt_id BIGINT NOT NULL REFERENCES public.research_attempts(attempt_id),
    actor_id BIGINT NOT NULL,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE FUNCTION api.research_export_authorized(p_actor BIGINT,p_attempt BIGINT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.research_attempts a
        JOIN public.research_capture_identity i USING (attempt_id)
        JOIN public.training_preferences p ON p.user_id=i.user_id
        JOIN public.research_grants g ON g.exercise_id=a.exercise_id
        WHERE a.attempt_id=p_attempt AND g.user_id=p_actor AND g.permission='training_operator'
          AND a.ended_at<=statement_timestamp()-INTERVAL '15 minutes'
          AND NOT p.opted_out AND p.revision=i.preference_revision
          AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=a.attempt_id)
          AND EXISTS (SELECT 1 FROM public.research_chunks c WHERE c.attempt_id=a.attempt_id)
    );
$$;

CREATE FUNCTION api.research_begin_export(p_actor BIGINT,p_attempt BIGINT)
RETURNS TABLE(chunk_id TEXT,kind TEXT,raw_bytes BIGINT)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    IF NOT api.research_export_authorized(p_actor,p_attempt) THEN RETURN; END IF;
    INSERT INTO public.research_export_audit(actor_id,attempt_id) VALUES (p_actor,p_attempt);
    RETURN QUERY SELECT c.chunk_id,c.kind,c.raw_bytes FROM public.research_chunks c
      WHERE c.attempt_id=p_attempt ORDER BY c.started_at,c.kind,c.source_id,c.chunk_id;
END;
$$;

REVOKE ALL ON public.research_export_audit FROM PUBLIC;
REVOKE ALL ON FUNCTION api.research_export_authorized(BIGINT,BIGINT),
    api.research_begin_export(BIGINT,BIGINT) FROM PUBLIC;
DO $$ DECLARE role_name TEXT := current_setting('heist.web_api_role',TRUE);
BEGIN
    IF role_name IS NULL OR role_name='' THEN RAISE EXCEPTION 'Declare restricted web API role'; END IF;
    EXECUTE format('GRANT EXECUTE ON FUNCTION api.research_export_authorized(BIGINT,BIGINT) TO %I',role_name);
END $$;
