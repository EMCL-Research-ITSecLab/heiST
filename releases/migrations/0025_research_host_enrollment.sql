CREATE TABLE public.research_host_enrollment (
    machine_id BIGINT PRIMARY KEY REFERENCES public.machines(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL CHECK (agent_id ~ '^[0-9]{1,10}$' AND agent_id !~ '^0+$'),
    registered_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE public.research_attempt_host_enrollment (
    attempt_id BIGINT NOT NULL REFERENCES public.research_capture_identity(attempt_id),
    machine_id BIGINT NOT NULL,
    agent_id TEXT NOT NULL,
    registered_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (attempt_id,machine_id)
);
CREATE INDEX research_attempt_host_source_lookup ON public.research_attempt_host_enrollment(machine_id,agent_id);

CREATE FUNCTION public.research_host_snapshot() RETURNS TRIGGER
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
BEGIN
    INSERT INTO public.research_attempt_host_enrollment(attempt_id,machine_id,agent_id,registered_at)
    SELECT s.attempt_id,e.machine_id,e.agent_id,e.registered_at
    FROM public.research_capture_sources s
    JOIN public.research_host_enrollment e ON e.machine_id=s.source_id
    WHERE s.attempt_id=NEW.attempt_id AND s.kind='host-events' AND e.registered_at<=NEW.activated_at;
    RETURN NEW;
END;
$$;
-- Runs after research_capture_snapshot, which establishes eligible sources.
CREATE TRIGGER research_host_snapshot AFTER INSERT ON public.instance_activations
FOR EACH ROW EXECUTE FUNCTION public.research_host_snapshot();

CREATE FUNCTION api.research_host_source(p_machine BIGINT,p_agent TEXT,p_at TIMESTAMPTZ,p_closed BOOLEAN)
RETURNS TABLE(attempt_id BIGINT,instance_id BIGINT,user_id BIGINT,preference_revision BIGINT,registered_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT a.attempt_id,a.instance_id,i.user_id,i.preference_revision,e.registered_at
    FROM public.research_attempt_host_enrollment e
    JOIN public.research_attempts a USING (attempt_id)
    JOIN public.research_capture_identity i USING (attempt_id)
    JOIN public.training_preferences p ON p.user_id=i.user_id
    WHERE e.machine_id=p_machine AND e.agent_id=p_agent
      AND NOT p.opted_out AND p.revision=i.preference_revision
      AND p_at>=GREATEST(a.started_at,p.updated_at,e.registered_at)
      AND p_at<LEAST(statement_timestamp(),COALESCE(a.ended_at,statement_timestamp()))
      AND ((a.ended_at IS NULL AND EXISTS (SELECT 1 FROM public.challenges c
                                             WHERE c.id=a.instance_id AND c.lifecycle_state='ACTIVE'))
           OR (p_closed AND a.ended_at>statement_timestamp()-INTERVAL '15 minutes'))
      AND NOT EXISTS (SELECT 1 FROM public.research_deletions d WHERE d.attempt_id=a.attempt_id);
$$;

REVOKE ALL ON public.research_host_enrollment,public.research_attempt_host_enrollment FROM PUBLIC;
REVOKE ALL ON FUNCTION public.research_host_snapshot(),
    api.research_host_source(BIGINT,TEXT,TIMESTAMPTZ,BOOLEAN) FROM PUBLIC;

CREATE INDEX research_chunk_active_source
ON public.research_chunks(attempt_id,kind,source_id,ended_at DESC);
