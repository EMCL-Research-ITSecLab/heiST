CREATE TABLE public.research_retention (
    singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
    days INTEGER CHECK (days BETWEEN 1 AND 36500),
    revision BIGINT NOT NULL DEFAULT 0,
    changed_by BIGINT
);
INSERT INTO public.research_retention DEFAULT VALUES;

-- Only the archive integration may register a verified recording.
CREATE TABLE public.research_recordings (
    attempt_id BIGINT PRIMARY KEY REFERENCES public.research_attempts(attempt_id),
    registered_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE public.research_deletions (
    attempt_id BIGINT PRIMARY KEY REFERENCES public.research_recordings(attempt_id),
    actor_id BIGINT NOT NULL,
    reason TEXT NOT NULL CHECK (reason IN ('manual','retention')),
    requested_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    completed_at TIMESTAMPTZ
);
CREATE TABLE public.research_retention_audit (
    revision BIGINT PRIMARY KEY,
    actor_id BIGINT NOT NULL,
    days INTEGER,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE FUNCTION public.research_expired(p_days INTEGER,p_at TIMESTAMPTZ)
RETURNS TABLE(attempt_id BIGINT) LANGUAGE sql STABLE SET search_path=pg_catalog,public AS $$
    SELECT r.attempt_id FROM public.research_recordings r
    JOIN public.research_attempts a USING (attempt_id)
    WHERE a.ended_at <= p_at - make_interval(days => p_days)
      AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=r.attempt_id);
$$;

CREATE FUNCTION api.web_research_retention(p_actor BIGINT)
RETURNS TABLE(days INTEGER,revision BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT r.days,r.revision FROM public.research_retention r
    WHERE EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE);
$$;

CREATE FUNCTION api.web_research_retention_preview(p_actor BIGINT,p_days INTEGER)
RETURNS TABLE(affected BIGINT,sample BIGINT[],fingerprint TEXT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    WITH expired AS (SELECT attempt_id FROM public.research_expired(p_days,statement_timestamp()))
    SELECT count(e.attempt_id),
           ARRAY(SELECT s.attempt_id FROM expired s ORDER BY s.attempt_id LIMIT 25),
           encode(sha256(convert_to(jsonb_build_array(r.revision,p_days,
                string_agg(e.attempt_id::text,',' ORDER BY e.attempt_id))::text,'UTF8')),'hex')
    FROM public.research_retention r LEFT JOIN expired e ON TRUE
    WHERE (p_days IS NULL OR p_days BETWEEN 1 AND 36500)
      AND EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE)
    GROUP BY r.revision;
$$;

CREATE FUNCTION api.web_apply_research_retention(p_actor BIGINT,p_days INTEGER,p_fingerprint TEXT)
RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE current_fingerprint TEXT;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE FOR SHARE) THEN
        RAISE insufficient_privilege USING MESSAGE='Administrator access required';
    END IF;
    PERFORM 1 FROM public.research_retention WHERE singleton FOR UPDATE;
    SELECT p.fingerprint INTO current_fingerprint
      FROM api.web_research_retention_preview(p_actor,p_days) p;
    IF current_fingerprint IS NULL OR current_fingerprint IS DISTINCT FROM p_fingerprint THEN
        RETURN FALSE;
    END IF;
    IF EXISTS (SELECT 1 FROM public.research_retention WHERE days IS NOT DISTINCT FROM p_days) THEN
        RETURN TRUE;
    END IF;
    UPDATE public.research_retention SET days=p_days,revision=revision+1,changed_by=p_actor;
    INSERT INTO public.research_retention_audit(revision,actor_id,days)
    SELECT revision,p_actor,days FROM public.research_retention;
    RETURN TRUE;
END;
$$;

CREATE FUNCTION api.web_research_recording_states(p_actor BIGINT,p_attempts BIGINT[])
RETURNS TABLE(attempt_id BIGINT,state TEXT,may_delete BOOLEAN)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT a.attempt_id,
           CASE WHEN d.completed_at IS NOT NULL THEN 'deleted' WHEN d.attempt_id IS NOT NULL THEN 'pending'
                WHEN r.attempt_id IS NOT NULL THEN 'available' ELSE 'unavailable' END,
           a.ended_at IS NOT NULL AND r.attempt_id IS NOT NULL AND d.attempt_id IS NULL
             AND EXISTS (SELECT 1 FROM public.research_grants g WHERE g.user_id=p_actor
                          AND g.exercise_id=a.exercise_id AND g.permission='delete_recording')
    FROM public.research_attempts a
    LEFT JOIN public.research_recordings r USING (attempt_id)
    LEFT JOIN public.research_deletions d USING (attempt_id)
    WHERE cardinality(p_attempts)<=50 AND a.attempt_id=ANY(p_attempts)
      AND (EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE)
        OR EXISTS (SELECT 1 FROM public.research_grants g WHERE g.user_id=p_actor
                   AND g.exercise_id=a.exercise_id AND g.permission IN ('viewer','training_operator')));
$$;

CREATE FUNCTION api.web_request_research_deletion(p_actor BIGINT,p_attempt BIGINT)
RETURNS TEXT LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE deleted_at TIMESTAMPTZ;
BEGIN
    PERFORM 1 FROM public.research_retention WHERE singleton FOR UPDATE;
    IF NOT EXISTS (
        SELECT 1 FROM public.research_attempts a JOIN public.research_recordings r USING (attempt_id)
        WHERE a.attempt_id=p_attempt AND a.ended_at IS NOT NULL
          AND EXISTS (SELECT 1 FROM public.research_grants g WHERE g.user_id=p_actor
                      AND g.exercise_id=a.exercise_id AND g.permission='delete_recording' FOR SHARE)
          AND (EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE FOR SHARE)
            OR EXISTS (SELECT 1 FROM public.research_grants g WHERE g.user_id=p_actor
                        AND g.exercise_id=a.exercise_id AND g.permission IN ('viewer','training_operator') FOR SHARE))
    ) THEN RETURN NULL;
    END IF;
    INSERT INTO public.research_deletions(attempt_id,actor_id,reason)
    VALUES (p_attempt,p_actor,'manual') ON CONFLICT DO NOTHING;
    SELECT completed_at INTO deleted_at FROM public.research_deletions WHERE attempt_id=p_attempt;
    RETURN CASE WHEN deleted_at IS NULL THEN 'pending' ELSE 'deleted' END;
END;
$$;

-- Restricted storage-side entry points. Never grant these to the web role.
CREATE FUNCTION api.research_register_recording(p_attempt BIGINT) RETURNS VOID
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM 1 FROM public.research_retention WHERE singleton FOR UPDATE;
    INSERT INTO public.research_recordings(attempt_id) VALUES (p_attempt) ON CONFLICT DO NOTHING;
END;
$$;

CREATE FUNCTION api.research_queue_expired_deletion() RETURNS VOID
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM 1 FROM public.research_retention WHERE singleton FOR UPDATE;
    INSERT INTO public.research_deletions(attempt_id,actor_id,reason)
    SELECT e.attempt_id,r.changed_by,'retention'
    FROM public.research_retention r
    CROSS JOIN LATERAL public.research_expired(r.days,statement_timestamp()) e
    WHERE r.changed_by IS NOT NULL
    ORDER BY e.attempt_id LIMIT 1
    ON CONFLICT DO NOTHING;
END;
$$;

CREATE FUNCTION api.research_claim_deletion()
RETURNS TABLE(attempt_id BIGINT,actor_id BIGINT)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    RETURN QUERY SELECT d.attempt_id,d.actor_id FROM public.research_deletions d
      WHERE d.completed_at IS NULL ORDER BY d.requested_at,d.attempt_id
      LIMIT 1 FOR UPDATE SKIP LOCKED;
END;
$$;

CREATE FUNCTION api.research_complete_deletion(p_attempt BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    UPDATE public.research_deletions SET completed_at=clock_timestamp()
    WHERE attempt_id=p_attempt AND completed_at IS NULL;
    RETURN FOUND;
END;
$$;

REVOKE ALL ON public.research_retention,public.research_recordings,public.research_deletions,
    public.research_retention_audit FROM PUBLIC;
REVOKE ALL ON FUNCTION public.research_expired(INTEGER,TIMESTAMPTZ),
    api.research_register_recording(BIGINT),api.research_queue_expired_deletion(),api.research_claim_deletion(),
    api.research_complete_deletion(BIGINT) FROM PUBLIC;
REVOKE ALL ON FUNCTION api.web_research_retention(BIGINT),
    api.web_research_retention_preview(BIGINT,INTEGER),
    api.web_apply_research_retention(BIGINT,INTEGER,TEXT),
    api.web_research_recording_states(BIGINT,BIGINT[]),
    api.web_request_research_deletion(BIGINT,BIGINT) FROM PUBLIC;
DO $$ DECLARE role_name TEXT := current_setting('heist.web_api_role',TRUE);
BEGIN
    IF role_name IS NULL OR role_name='' THEN RAISE EXCEPTION 'Declare restricted web API role'; END IF;
    EXECUTE format('GRANT EXECUTE ON FUNCTION api.web_research_retention(BIGINT),api.web_research_retention_preview(BIGINT,INTEGER),api.web_apply_research_retention(BIGINT,INTEGER,TEXT),api.web_research_recording_states(BIGINT,BIGINT[]),api.web_request_research_deletion(BIGINT,BIGINT) TO %I',role_name);
END $$;
