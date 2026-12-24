DROP FUNCTION api.research_register_recording(BIGINT);

CREATE TABLE public.research_capture_identity (
    attempt_id BIGINT PRIMARY KEY REFERENCES public.research_attempts(attempt_id),
    user_id BIGINT REFERENCES public.users(id) ON DELETE SET NULL,
    preference_revision BIGINT NOT NULL
);
CREATE TABLE public.research_capture_sources (
    attempt_id BIGINT NOT NULL REFERENCES public.research_capture_identity(attempt_id),
    kind TEXT NOT NULL CHECK (kind IN ('host-events','packets')),
    source_id BIGINT NOT NULL,
    PRIMARY KEY (attempt_id,kind,source_id)
);
CREATE TABLE public.research_chunks (
    attempt_id BIGINT NOT NULL REFERENCES public.research_recordings(attempt_id),
    chunk_id TEXT NOT NULL CHECK (chunk_id ~ '^[0-9a-f]{64}$'),
    kind TEXT NOT NULL,
    source_id BIGINT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ NOT NULL CHECK (ended_at > started_at),
    records BIGINT NOT NULL CHECK (records > 0),
    dropped BIGINT CHECK (dropped >= 0),
    raw_bytes BIGINT NOT NULL CHECK (raw_bytes BETWEEN 1 AND 67108864),
    PRIMARY KEY (attempt_id,chunk_id),
    FOREIGN KEY (attempt_id,kind,source_id)
      REFERENCES public.research_capture_sources(attempt_id,kind,source_id)
);

CREATE FUNCTION public.research_capture_snapshot() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
BEGIN
    INSERT INTO public.research_capture_identity(attempt_id,user_id,preference_revision)
    SELECT NEW.attempt_id,p.user_id,p.revision FROM public.training_preferences p
    WHERE p.user_id=NEW.user_id AND NOT p.opted_out AND p.updated_at<=NEW.activated_at;
    IF NOT FOUND THEN RETURN NEW; END IF;
    INSERT INTO public.research_capture_sources(attempt_id,kind,source_id)
    SELECT NEW.attempt_id,'host-events',m.id FROM public.machines m WHERE m.challenge_id=NEW.challenge_id
    UNION ALL
    SELECT NEW.attempt_id,'packets',n.id FROM public.networks n
    JOIN public.network_templates t ON t.id=n.network_template_id
    WHERE n.challenge_id=NEW.challenge_id AND NOT t.is_dmz;
    RETURN NEW;
END;
$$;
-- PostgreSQL fires triggers of the same kind in name order. The catalog row
-- must exist before its private source binding.
CREATE TRIGGER research_capture_snapshot AFTER INSERT ON public.instance_activations
FOR EACH ROW EXECUTE FUNCTION public.research_capture_snapshot();

CREATE FUNCTION api.research_receive_policy(
    p_attempt BIGINT,p_instance BIGINT,p_kind TEXT,p_source BIGINT,
    p_start TIMESTAMPTZ,p_end TIMESTAMPTZ
) RETURNS TABLE(user_id BIGINT,opted_out BOOLEAN,revision BIGINT,updated_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT p.user_id,p.opted_out,p.revision,p.updated_at
    FROM public.research_attempts a
    JOIN public.research_capture_identity i USING (attempt_id)
    JOIN public.research_capture_sources s USING (attempt_id)
    JOIN public.training_preferences p ON p.user_id=i.user_id
    WHERE a.attempt_id=p_attempt AND a.instance_id=p_instance
      AND s.kind=p_kind AND s.source_id=p_source
      AND NOT p.opted_out AND p.revision=i.preference_revision
      AND p_start>=GREATEST(a.started_at,p.updated_at) AND p_end>p_start
      AND p_end<=LEAST(statement_timestamp(),COALESCE(a.ended_at,statement_timestamp()))
      AND (a.ended_at IS NULL OR a.ended_at>statement_timestamp()-INTERVAL '15 minutes')
      AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=a.attempt_id);
$$;

CREATE FUNCTION api.research_commit_chunk(
    p_attempt BIGINT,p_instance BIGINT,p_kind TEXT,p_source BIGINT,
    p_start TIMESTAMPTZ,p_end TIMESTAMPTZ,p_user BIGINT,p_revision BIGINT,p_chunk TEXT,
    p_records BIGINT,p_dropped BIGINT,p_bytes BIGINT
) RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM 1 FROM public.research_retention WHERE singleton FOR UPDATE;
    PERFORM 1 FROM public.training_preferences p
      WHERE p.user_id=p_user AND p.revision=p_revision AND NOT p.opted_out FOR SHARE;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM api.research_receive_policy(p_attempt,p_instance,p_kind,p_source,p_start,p_end) policy
        WHERE policy.user_id=p_user AND policy.revision=p_revision
    ) THEN RETURN FALSE; END IF;
    INSERT INTO public.research_recordings(attempt_id) VALUES(p_attempt) ON CONFLICT DO NOTHING;
    INSERT INTO public.research_chunks(attempt_id,chunk_id,kind,source_id,started_at,ended_at,records,dropped,raw_bytes)
    VALUES(p_attempt,p_chunk,p_kind,p_source,p_start,p_end,p_records,p_dropped,p_bytes)
    ON CONFLICT (attempt_id,chunk_id) DO NOTHING;
    RETURN TRUE;
END;
$$;

CREATE FUNCTION api.research_chunk_exists(p_attempt BIGINT,p_chunk TEXT) RETURNS BOOLEAN
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    PERFORM 1 FROM public.research_retention WHERE singleton FOR SHARE;
    RETURN EXISTS (SELECT 1 FROM public.research_chunks WHERE attempt_id=p_attempt AND chunk_id=p_chunk);
END;
$$;

CREATE OR REPLACE FUNCTION api.research_complete_deletion(p_attempt BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    UPDATE public.research_deletions SET completed_at=clock_timestamp()
    WHERE attempt_id=p_attempt AND completed_at IS NULL;
    IF NOT FOUND THEN RETURN FALSE; END IF;
    DELETE FROM public.research_chunks WHERE attempt_id=p_attempt;
    RETURN TRUE;
END;
$$;

REVOKE ALL ON public.research_capture_identity,public.research_capture_sources,public.research_chunks FROM PUBLIC;
REVOKE ALL ON FUNCTION public.research_capture_snapshot(),
    api.research_receive_policy(BIGINT,BIGINT,TEXT,BIGINT,TIMESTAMPTZ,TIMESTAMPTZ),
    api.research_commit_chunk(BIGINT,BIGINT,TEXT,BIGINT,TIMESTAMPTZ,TIMESTAMPTZ,BIGINT,BIGINT,TEXT,BIGINT,BIGINT,BIGINT),
    api.research_chunk_exists(BIGINT,TEXT) FROM PUBLIC;
