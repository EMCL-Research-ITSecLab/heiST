CREATE FUNCTION api.research_inspection_attempt(p_actor BIGINT,p_subject BIGINT,p_live BOOLEAN)
RETURNS BIGINT LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT a.attempt_id
    FROM public.research_attempts a
    JOIN public.users actor ON actor.id=p_actor
    JOIN public.research_capture_identity i USING (attempt_id)
    JOIN public.training_preferences p ON p.user_id=i.user_id
    WHERE NOT p.opted_out AND p.revision=i.preference_revision
      AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=a.attempt_id)
      AND CASE WHEN p_live THEN
            actor.is_admin IS TRUE AND a.instance_id=p_subject AND a.ended_at IS NULL
            AND EXISTS (SELECT 1 FROM public.challenges c WHERE c.id=a.instance_id
                        AND c.lifecycle_state='ACTIVE')
          ELSE a.attempt_id=p_subject AND (actor.is_admin IS TRUE OR EXISTS (
            SELECT 1 FROM public.research_grants g WHERE g.user_id=p_actor AND g.exercise_id=a.exercise_id
              AND g.permission='viewer'))
          END
    ORDER BY a.started_at DESC,a.attempt_id DESC LIMIT 1;
$$;

CREATE FUNCTION api.web_research_inspection_chunks(
    p_actor BIGINT,p_subject BIGINT,p_live BOOLEAN,p_kind TEXT,p_before TEXT
) RETURNS TABLE(chunk_id TEXT,source_id BIGINT,started_at TIMESTAMPTZ,ended_at TIMESTAMPTZ,records BIGINT,dropped BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT c.chunk_id,c.source_id,c.started_at,c.ended_at,c.records,c.dropped
    FROM public.research_chunks c
    WHERE c.attempt_id=api.research_inspection_attempt(p_actor,p_subject,p_live) AND c.kind=p_kind
      AND (p_before IS NULL OR (c.ended_at,c.chunk_id)<(
        SELECT before_chunk.ended_at,before_chunk.chunk_id FROM public.research_chunks before_chunk
        WHERE before_chunk.attempt_id=c.attempt_id AND before_chunk.chunk_id=p_before AND before_chunk.kind=p_kind))
    ORDER BY c.ended_at DESC,c.chunk_id DESC LIMIT 21;
$$;

CREATE FUNCTION api.research_inspection_chunk(
    p_actor BIGINT,p_subject BIGINT,p_live BOOLEAN,p_chunk TEXT
) RETURNS TABLE(attempt_id BIGINT,kind TEXT,raw_bytes BIGINT,records BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT c.attempt_id,c.kind,c.raw_bytes,c.records FROM public.research_chunks c
    WHERE c.attempt_id=api.research_inspection_attempt(p_actor,p_subject,p_live)
      AND c.chunk_id=p_chunk;
$$;

CREATE INDEX research_chunks_inspection_order
    ON public.research_chunks(attempt_id,kind,ended_at DESC,chunk_id DESC);

REVOKE ALL ON FUNCTION api.research_inspection_attempt(BIGINT,BIGINT,BOOLEAN),
    api.web_research_inspection_chunks(BIGINT,BIGINT,BOOLEAN,TEXT,TEXT),
    api.research_inspection_chunk(BIGINT,BIGINT,BOOLEAN,TEXT) FROM PUBLIC;
DO $$ DECLARE role_name TEXT := current_setting('heist.web_api_role',TRUE);
BEGIN
    IF role_name IS NULL OR role_name='' THEN RAISE EXCEPTION 'Declare restricted web API role'; END IF;
    EXECUTE format('GRANT EXECUTE ON FUNCTION api.research_inspection_attempt(BIGINT,BIGINT,BOOLEAN),
       api.web_research_inspection_chunks(BIGINT,BIGINT,BOOLEAN,TEXT,TEXT) TO %I',role_name);
END $$;
