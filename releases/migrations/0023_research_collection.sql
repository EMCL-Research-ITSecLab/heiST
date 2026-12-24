CREATE INDEX research_capture_source_lookup ON public.research_capture_sources(kind,source_id);

CREATE FUNCTION api.research_collect_source(p_kind TEXT,p_source BIGINT)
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
    WHERE s.kind=p_kind AND s.source_id=p_source AND a.ended_at IS NULL
      AND (n.id IS NOT NULL OR m.id IS NOT NULL)
      AND instance.lifecycle_state='ACTIVE'
      AND NOT p.opted_out AND p.revision=i.preference_revision
      AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=a.attempt_id);
$$;
REVOKE ALL ON FUNCTION api.research_collect_source(TEXT,BIGINT) FROM PUBLIC;

CREATE FUNCTION api.research_collect_active_networks()
RETURNS TABLE(source_id BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT DISTINCT s.source_id
    FROM public.research_attempts a
    JOIN public.research_capture_sources s USING (attempt_id)
    JOIN LATERAL api.research_collect_source('packets', s.source_id) scope ON scope.attempt_id=a.attempt_id
    WHERE a.ended_at IS NULL AND s.kind='packets'
    ORDER BY s.source_id;
$$;
REVOKE ALL ON FUNCTION api.research_collect_active_networks() FROM PUBLIC;
