CREATE TABLE public.research_collection_policy (
    kind TEXT PRIMARY KEY CHECK (kind IN ('packets','host-events')),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    revision BIGINT NOT NULL DEFAULT 0,
    changed_at TIMESTAMPTZ
);

INSERT INTO public.research_collection_policy(kind) VALUES ('packets'),('host-events');

CREATE TABLE public.research_collection_audit (
    kind TEXT NOT NULL REFERENCES public.research_collection_policy(kind),
    revision BIGINT NOT NULL,
    actor_id BIGINT NOT NULL,
    enabled BOOLEAN NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (kind,revision)
);
REVOKE ALL ON public.research_collection_policy,public.research_collection_audit FROM PUBLIC;

CREATE FUNCTION api.web_research_collection(p_actor BIGINT)
RETURNS TABLE(kind TEXT,enabled BOOLEAN,revision BIGINT,changed_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT p.kind,p.enabled,p.revision,p.changed_at FROM public.research_collection_policy p
    WHERE EXISTS (SELECT 1 FROM public.users u WHERE u.id=p_actor AND u.is_admin IS TRUE)
    ORDER BY p.kind;
$$;

CREATE FUNCTION api.web_set_research_collection(p_actor BIGINT,p_kind TEXT,p_enabled BOOLEAN,p_revision BIGINT)
RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE policy public.research_collection_policy%ROWTYPE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE FOR SHARE) THEN
        RAISE insufficient_privilege USING MESSAGE='Administrator access required';
    END IF;
    SELECT * INTO policy FROM public.research_collection_policy WHERE kind=p_kind FOR UPDATE;
    IF NOT FOUND OR policy.revision IS DISTINCT FROM p_revision OR p_enabled IS NULL THEN
        RETURN FALSE;
    END IF;
    IF policy.enabled IS DISTINCT FROM p_enabled THEN
        UPDATE public.research_collection_policy
            SET enabled=p_enabled,revision=revision+1,changed_at=clock_timestamp()
            WHERE kind=p_kind RETURNING * INTO policy;
        INSERT INTO public.research_collection_audit(kind,revision,actor_id,enabled,changed_at)
            VALUES(policy.kind,policy.revision,p_actor,policy.enabled,policy.changed_at);
    END IF;
    RETURN TRUE;
END;
$$;

CREATE FUNCTION api.web_research_grants(p_actor BIGINT,p_page INTEGER)
RETURNS TABLE(user_id BIGINT,username TEXT,exercise_id BIGINT,exercise_name TEXT,permission TEXT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT g.user_id,u.username::text,g.exercise_id,t.name::text,g.permission
    FROM public.research_grants g
    JOIN public.users u ON u.id=g.user_id
    JOIN public.challenge_templates t ON t.id=g.exercise_id
    WHERE EXISTS (SELECT 1 FROM public.users a WHERE a.id=p_actor AND a.is_admin IS TRUE)
    ORDER BY g.user_id,g.exercise_id,g.permission
    LIMIT 51 OFFSET (GREATEST(p_page::bigint,1)-1)*50;
$$;

REVOKE ALL ON FUNCTION api.web_research_collection(BIGINT),
    api.web_set_research_collection(BIGINT,TEXT,BOOLEAN,BIGINT),api.web_research_grants(BIGINT,INTEGER) FROM PUBLIC;
DO $$ DECLARE role_name TEXT := current_setting('heist.web_api_role',TRUE);
BEGIN
    IF role_name IS NULL OR role_name='' THEN RAISE EXCEPTION 'Declare restricted web API role'; END IF;
    EXECUTE format('GRANT EXECUTE ON FUNCTION api.web_research_collection(BIGINT),
        api.web_set_research_collection(BIGINT,TEXT,BOOLEAN,BIGINT),api.web_research_grants(BIGINT,INTEGER) TO %I',role_name);
END $$;

CREATE OR REPLACE FUNCTION api.research_collect_source(p_kind TEXT,p_source BIGINT)
RETURNS TABLE(attempt_id BIGINT,instance_id BIGINT,user_id BIGINT,preference_revision BIGINT,bridge TEXT,guests BIGINT[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT a.attempt_id,a.instance_id,i.user_id,i.preference_revision,n.host_device,
           ARRAY(SELECT c.machine_id FROM public.network_connections c
                 JOIN public.machines m ON m.id=c.machine_id
                 WHERE c.network_id=n.id AND m.challenge_id=a.instance_id ORDER BY c.machine_id)
    FROM public.research_capture_sources s
    JOIN public.research_capture_identity i USING (attempt_id)
    JOIN public.research_attempts a USING (attempt_id)
    JOIN public.challenges instance ON instance.id=a.instance_id
    JOIN public.training_preferences p ON p.user_id=i.user_id
    LEFT JOIN public.networks n ON p_kind='packets' AND n.id=p_source AND n.challenge_id=a.instance_id
    LEFT JOIN public.machines m ON p_kind='host-events' AND m.id=p_source AND m.challenge_id=a.instance_id
    JOIN public.research_collection_policy policy ON policy.kind=s.kind
    WHERE policy.enabled AND s.kind=p_kind AND s.source_id=p_source AND a.ended_at IS NULL
      AND (n.id IS NOT NULL OR m.id IS NOT NULL)
      AND instance.lifecycle_state='ACTIVE'
      AND NOT p.opted_out AND p.revision=i.preference_revision
      AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=a.attempt_id);
$$;

CREATE OR REPLACE FUNCTION api.research_host_source(p_machine BIGINT,p_agent TEXT,p_at TIMESTAMPTZ,p_closed BOOLEAN)
RETURNS TABLE(attempt_id BIGINT,instance_id BIGINT,user_id BIGINT,preference_revision BIGINT,registered_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT a.attempt_id,a.instance_id,i.user_id,i.preference_revision,e.registered_at
    FROM public.research_attempt_host_enrollment e
    JOIN public.research_attempts a USING (attempt_id)
    JOIN public.research_capture_identity i USING (attempt_id)
    JOIN public.training_preferences p ON p.user_id=i.user_id
    JOIN public.research_collection_policy policy ON policy.kind='host-events'
    WHERE policy.enabled AND (policy.changed_at IS NULL OR p_at>=policy.changed_at)
      AND e.machine_id=p_machine AND e.agent_id=p_agent
      AND NOT p.opted_out AND p.revision=i.preference_revision
      AND p_at>=GREATEST(a.started_at,p.updated_at,e.registered_at)
      AND p_at<LEAST(statement_timestamp(),COALESCE(a.ended_at,statement_timestamp()))
      AND ((a.ended_at IS NULL AND EXISTS (SELECT 1 FROM public.challenges c
                                             WHERE c.id=a.instance_id AND c.lifecycle_state='ACTIVE'))
           OR (p_closed AND a.ended_at>statement_timestamp()-INTERVAL '15 minutes'))
      AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=a.attempt_id);
$$;

CREATE OR REPLACE FUNCTION api.research_receive_policy(
    p_attempt BIGINT,p_instance BIGINT,p_kind TEXT,p_source BIGINT,
    p_start TIMESTAMPTZ,p_end TIMESTAMPTZ
) RETURNS TABLE(user_id BIGINT,opted_out BOOLEAN,revision BIGINT,updated_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT p.user_id,p.opted_out,p.revision,p.updated_at
    FROM public.research_attempts a
    JOIN public.research_capture_identity i USING (attempt_id)
    JOIN public.research_capture_sources s USING (attempt_id)
    JOIN public.training_preferences p ON p.user_id=i.user_id
    JOIN public.research_collection_policy policy ON policy.kind=s.kind
    WHERE policy.enabled AND (policy.changed_at IS NULL OR p_start>=policy.changed_at)
      AND a.attempt_id=p_attempt AND a.instance_id=p_instance
      AND s.kind=p_kind AND s.source_id=p_source
      AND NOT p.opted_out AND p.revision=i.preference_revision
      AND p_start>=GREATEST(a.started_at,p.updated_at) AND p_end>p_start
      AND p_end<=LEAST(statement_timestamp(),COALESCE(a.ended_at,statement_timestamp()))
      AND (a.ended_at IS NULL OR a.ended_at>statement_timestamp()-INTERVAL '15 minutes')
      AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=a.attempt_id);
$$;

CREATE OR REPLACE FUNCTION api.research_commit_chunk(
    p_attempt BIGINT,p_instance BIGINT,p_kind TEXT,p_source BIGINT,
    p_start TIMESTAMPTZ,p_end TIMESTAMPTZ,p_user BIGINT,p_revision BIGINT,p_chunk TEXT,
    p_records BIGINT,p_dropped BIGINT,p_bytes BIGINT
) RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    IF p_kind='packets' THEN RETURN FALSE; END IF;
    PERFORM 1 FROM public.research_retention WHERE singleton FOR UPDATE;
    -- Lock the policy until the receipt transaction commits. A pause and a
    -- concurrent receipt are ordered by this lock.
    PERFORM 1 FROM public.research_collection_policy
      WHERE kind=p_kind AND enabled AND (changed_at IS NULL OR p_start>=changed_at) FOR SHARE;
    IF NOT FOUND THEN RETURN FALSE; END IF;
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

CREATE OR REPLACE FUNCTION api.research_commit_internal_packet(
    p_attempt BIGINT,p_instance BIGINT,p_kind TEXT,p_source BIGINT,
    p_start TIMESTAMPTZ,p_end TIMESTAMPTZ,p_user BIGINT,p_revision BIGINT,p_chunk TEXT,
    p_records BIGINT,p_dropped BIGINT,p_bytes BIGINT
) RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
BEGIN
    IF p_kind<>'packets' OR NOT EXISTS (
        SELECT 1 FROM api.research_packet_scope(p_attempt,p_instance,p_source)
    ) THEN RETURN FALSE; END IF;
    PERFORM 1 FROM public.research_retention WHERE singleton FOR UPDATE;
    -- Lock the policy until the receipt transaction commits. A pause and a
    -- concurrent receipt are ordered by this lock.
    PERFORM 1 FROM public.research_collection_policy
      WHERE kind=p_kind AND enabled AND (changed_at IS NULL OR p_start>=changed_at) FOR SHARE;
    IF NOT FOUND THEN RETURN FALSE; END IF;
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
