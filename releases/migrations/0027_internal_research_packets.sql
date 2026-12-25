CREATE TABLE public.research_packet_endpoints (
    attempt_id BIGINT NOT NULL REFERENCES public.research_capture_identity(attempt_id),
    network_id BIGINT NOT NULL,
    address INET NOT NULL,
    PRIMARY KEY (attempt_id,network_id,address),
    CHECK (masklen(address)=CASE family(address) WHEN 4 THEN 32 ELSE 128 END)
);

CREATE FUNCTION public.research_packet_snapshot() RETURNS TRIGGER
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
BEGIN
    INSERT INTO public.research_packet_endpoints(attempt_id,network_id,address)
    SELECT DISTINCT s.attempt_id,s.source_id,host(conn.client_ip)::inet
    FROM public.research_capture_sources s
    JOIN public.networks n ON n.id=s.source_id AND n.challenge_id=NEW.challenge_id
    JOIN public.network_connections conn ON conn.network_id=n.id AND conn.client_ip <<= n.subnet
    JOIN public.machines m ON m.id=conn.machine_id AND m.challenge_id=NEW.challenge_id
    WHERE s.attempt_id=NEW.attempt_id AND s.kind='packets';
    RETURN NEW;
END;
$$;

CREATE TRIGGER research_packet_snapshot AFTER INSERT ON public.instance_activations
FOR EACH ROW EXECUTE FUNCTION public.research_packet_snapshot();

CREATE FUNCTION api.research_packet_scope(p_attempt BIGINT,p_instance BIGINT,p_source BIGINT)
RETURNS TABLE(local_addresses TEXT[],attempt_addresses TEXT[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT array_agg(DISTINCT host(e.address) ORDER BY host(e.address)) FILTER (WHERE e.network_id=p_source),
           array_agg(DISTINCT host(e.address) ORDER BY host(e.address))
    FROM public.research_packet_endpoints e JOIN public.research_attempts a USING (attempt_id)
    WHERE e.attempt_id=p_attempt AND a.instance_id=p_instance
    HAVING count(*) FILTER (WHERE e.network_id=p_source)>0;
$$;

ALTER TABLE public.research_chunks ADD COLUMN internal_packets BOOLEAN NOT NULL DEFAULT FALSE;

CREATE VIEW public.research_readable_chunks AS
SELECT * FROM public.research_chunks WHERE kind<>'packets' OR internal_packets;

REVOKE ALL ON public.research_packet_endpoints, public.research_readable_chunks FROM PUBLIC;
REVOKE ALL ON FUNCTION public.research_packet_snapshot(),
    api.research_packet_scope(BIGINT,BIGINT,BIGINT) FROM PUBLIC;

-- Old receivers may continue registering host events. Packet writes require the new verifier.
CREATE OR REPLACE FUNCTION api.research_commit_chunk(
    p_attempt BIGINT,p_instance BIGINT,p_kind TEXT,p_source BIGINT,
    p_start TIMESTAMPTZ,p_end TIMESTAMPTZ,p_user BIGINT,p_revision BIGINT,p_chunk TEXT,
    p_records BIGINT,p_dropped BIGINT,p_bytes BIGINT
) RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    IF p_kind='packets' THEN RETURN FALSE; END IF;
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

CREATE FUNCTION api.research_commit_internal_packet(
    p_attempt BIGINT,p_instance BIGINT,p_kind TEXT,p_source BIGINT,
    p_start TIMESTAMPTZ,p_end TIMESTAMPTZ,p_user BIGINT,p_revision BIGINT,p_chunk TEXT,
    p_records BIGINT,p_dropped BIGINT,p_bytes BIGINT
) RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    IF p_kind<>'packets' OR NOT EXISTS (
        SELECT 1 FROM api.research_packet_scope(p_attempt,p_instance,p_source)
    ) THEN RETURN FALSE; END IF;
    PERFORM 1 FROM public.research_retention WHERE singleton FOR UPDATE;
    PERFORM 1 FROM public.training_preferences p
      WHERE p.user_id=p_user AND p.revision=p_revision AND NOT p.opted_out FOR SHARE;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM api.research_receive_policy(p_attempt,p_instance,p_kind,p_source,p_start,p_end) policy
        WHERE policy.user_id=p_user AND policy.revision=p_revision
    ) THEN RETURN FALSE; END IF;
    INSERT INTO public.research_recordings(attempt_id) VALUES(p_attempt) ON CONFLICT DO NOTHING;
    INSERT INTO public.research_chunks(attempt_id,chunk_id,kind,source_id,started_at,ended_at,records,dropped,raw_bytes,internal_packets)
    VALUES(p_attempt,p_chunk,p_kind,p_source,p_start,p_end,p_records,p_dropped,p_bytes,TRUE)
    ON CONFLICT (attempt_id,chunk_id) DO NOTHING;
    RETURN TRUE;
END;
$$;

REVOKE ALL ON FUNCTION api.research_commit_internal_packet(BIGINT,BIGINT,TEXT,BIGINT,TIMESTAMPTZ,TIMESTAMPTZ,BIGINT,BIGINT,TEXT,BIGINT,BIGINT,BIGINT) FROM PUBLIC;

CREATE OR REPLACE FUNCTION api.web_research_recording_overview(p_actor BIGINT,p_attempt BIGINT)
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
            LEFT JOIN public.research_readable_chunks chunk
              ON chunk.attempt_id=source.attempt_id AND chunk.kind=source.kind
                 AND chunk.source_id=source.source_id
            GROUP BY kinds.kind
        ) stream
    ) totals;
$$;


CREATE OR REPLACE FUNCTION api.research_export_authorized(p_actor BIGINT,p_attempt BIGINT) RETURNS BOOLEAN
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
          AND EXISTS (SELECT 1 FROM public.research_readable_chunks c WHERE c.attempt_id=a.attempt_id)
    );
$$;

CREATE OR REPLACE FUNCTION api.research_begin_export(p_actor BIGINT,p_attempt BIGINT)
RETURNS TABLE(chunk_id TEXT,kind TEXT,raw_bytes BIGINT)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    IF NOT api.research_export_authorized(p_actor,p_attempt) THEN RETURN; END IF;
    INSERT INTO public.research_export_audit(actor_id,attempt_id) VALUES (p_actor,p_attempt);
    RETURN QUERY SELECT c.chunk_id,c.kind,c.raw_bytes FROM public.research_readable_chunks c
      WHERE c.attempt_id=p_attempt ORDER BY c.started_at,c.kind,c.source_id,c.chunk_id;
END;
$$;


CREATE OR REPLACE FUNCTION api.web_research_inspection_chunks(
    p_actor BIGINT,p_subject BIGINT,p_live BOOLEAN,p_kind TEXT,p_before TEXT
) RETURNS TABLE(chunk_id TEXT,source_id BIGINT,started_at TIMESTAMPTZ,ended_at TIMESTAMPTZ,records BIGINT,dropped BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT c.chunk_id,c.source_id,c.started_at,c.ended_at,c.records,c.dropped
    FROM public.research_readable_chunks c
    WHERE c.attempt_id=api.research_inspection_attempt(p_actor,p_subject,p_live) AND c.kind=p_kind
      AND (p_before IS NULL OR (c.ended_at,c.chunk_id)<(
        SELECT before_chunk.ended_at,before_chunk.chunk_id FROM public.research_readable_chunks before_chunk
        WHERE before_chunk.attempt_id=c.attempt_id AND before_chunk.chunk_id=p_before AND before_chunk.kind=p_kind))
    ORDER BY c.ended_at DESC,c.chunk_id DESC LIMIT 21;
$$;

CREATE OR REPLACE FUNCTION api.research_inspection_chunk(
    p_actor BIGINT,p_subject BIGINT,p_live BOOLEAN,p_chunk TEXT
) RETURNS TABLE(attempt_id BIGINT,kind TEXT,raw_bytes BIGINT,records BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT c.attempt_id,c.kind,c.raw_bytes,c.records FROM public.research_readable_chunks c
    WHERE c.attempt_id=api.research_inspection_attempt(p_actor,p_subject,p_live)
      AND c.chunk_id=p_chunk;
$$;
