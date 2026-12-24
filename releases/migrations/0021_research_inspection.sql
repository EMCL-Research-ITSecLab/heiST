CREATE FUNCTION api.web_research_recording_overview(p_actor BIGINT,p_attempt BIGINT)
RETURNS TABLE(state TEXT,coverage TEXT,streams JSONB)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT status.state, CASE
               WHEN status.state IN ('pending','deleted') THEN status.state
               WHEN identity.attempt_id IS NULL THEN 'unbound'
               WHEN p.user_id IS NULL OR p.opted_out OR p.revision<>identity.preference_revision THEN 'restricted'
               WHEN NOT totals.has_sources THEN 'no_sources'
               ELSE 'measured'
           END,
           CASE WHEN status.state IN ('pending','deleted') OR p.user_id IS NULL
                     OR p.opted_out OR p.revision<>identity.preference_revision
                THEN '[]'::jsonb ELSE totals.streams END
    FROM api.web_research_recording_states(p_actor,ARRAY[p_attempt]) status
    LEFT JOIN public.research_capture_identity identity USING (attempt_id)
    LEFT JOIN public.training_preferences p ON p.user_id=identity.user_id
    CROSS JOIN LATERAL (
        SELECT jsonb_agg(to_jsonb(stream) ORDER BY stream.kind) AS streams,
               bool_or(stream.expected_sources>0) AS has_sources
        FROM (
            SELECT kinds.kind, count(DISTINCT source.source_id) AS expected_sources,
                   count(DISTINCT chunk.source_id) AS reporting_sources,
                   count(chunk.chunk_id) AS chunks,
                   COALESCE(sum(chunk.records),0)::text AS records,
                   CASE WHEN count(chunk.dropped)=count(chunk.chunk_id)
                        THEN COALESCE(sum(chunk.dropped),0)::text END AS dropped,
                   COALESCE(sum(chunk.raw_bytes),0)::text AS raw_bytes,
                   min(chunk.started_at) AS first_at, max(chunk.ended_at) AS last_at
            FROM (VALUES ('host-events'),('packets')) kinds(kind)
            LEFT JOIN public.research_capture_sources source
              ON source.attempt_id=status.attempt_id AND source.kind=kinds.kind
            LEFT JOIN public.research_chunks chunk
              ON chunk.attempt_id=source.attempt_id AND chunk.kind=source.kind
                 AND chunk.source_id=source.source_id
            GROUP BY kinds.kind
        ) stream
    ) totals;
$$;

REVOKE ALL ON FUNCTION api.web_research_recording_overview(BIGINT,BIGINT) FROM PUBLIC;
DO $$ DECLARE role_name TEXT := current_setting('heist.web_api_role',TRUE);
BEGIN
    IF role_name IS NULL OR role_name='' THEN RAISE EXCEPTION 'Declare restricted web API role'; END IF;
    EXECUTE format('GRANT EXECUTE ON FUNCTION api.web_research_recording_overview(BIGINT,BIGINT) TO %I',role_name);
END $$;
