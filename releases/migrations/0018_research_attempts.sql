-- Keep the research catalog independent of grading and instance teardown.
CREATE TABLE public.research_attempts (
    attempt_id BIGINT PRIMARY KEY,
    instance_id BIGINT NOT NULL,
    exercise_id BIGINT NOT NULL,
    exercise_name TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    ended_at TIMESTAMPTZ,
    CHECK (ended_at IS NULL OR ended_at >= started_at)
);
CREATE INDEX research_attempts_exercise_attempt ON public.research_attempts(exercise_id,attempt_id DESC);

CREATE TABLE public.research_grants (
    user_id BIGINT NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    exercise_id BIGINT NOT NULL REFERENCES public.challenge_templates(id) ON DELETE CASCADE,
    permission TEXT NOT NULL CHECK (permission IN ('viewer','training_operator','delete_recording')),
    PRIMARY KEY (user_id,exercise_id,permission)
);
CREATE TABLE public.research_grant_audit (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor_id BIGINT NOT NULL,
    user_id BIGINT NOT NULL,
    exercise_id BIGINT NOT NULL,
    permission TEXT NOT NULL,
    enabled BOOLEAN NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE FUNCTION public.research_attempt_activate() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
BEGIN
    INSERT INTO public.research_attempts(attempt_id,instance_id,exercise_id,exercise_name,started_at)
    SELECT NEW.attempt_id,NEW.challenge_id,t.id,t.name,NEW.activated_at
    FROM public.challenges c JOIN public.challenge_templates t ON t.id=c.challenge_template_id
    WHERE c.id=NEW.challenge_id
    ON CONFLICT (attempt_id) DO NOTHING;
    RETURN NEW;
END;
$$;
CREATE TRIGGER research_attempt_activate AFTER INSERT ON public.instance_activations
FOR EACH ROW EXECUTE FUNCTION public.research_attempt_activate();

CREATE FUNCTION public.research_attempt_finish() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog,public AS $$
BEGIN
    UPDATE public.research_attempts
      SET ended_at=GREATEST(started_at,clock_timestamp())
      WHERE instance_id=OLD.id AND ended_at IS NULL;
    IF TG_OP='UPDATE' THEN
        RETURN NEW;
    END IF;
    RETURN OLD;
END;
$$;
CREATE INDEX research_attempts_active_instance ON public.research_attempts(instance_id) WHERE ended_at IS NULL;
CREATE TRIGGER research_attempt_finish BEFORE UPDATE OF lifecycle_state ON public.challenges
FOR EACH ROW WHEN (OLD.lifecycle_state='ACTIVE' AND NEW.lifecycle_state<>'ACTIVE')
EXECUTE FUNCTION public.research_attempt_finish();
CREATE TRIGGER research_attempt_remove BEFORE DELETE ON public.challenges
FOR EACH ROW EXECUTE FUNCTION public.research_attempt_finish();

-- Only currently active assignments have a reliable attempt binding.
INSERT INTO public.research_attempts(attempt_id,instance_id,exercise_id,exercise_name,started_at)
SELECT a.attempt_id,c.id,t.id,t.name,a.activated_at
FROM public.instance_activations a JOIN public.challenges c ON c.id=a.challenge_id
JOIN public.challenge_templates t ON t.id=c.challenge_template_id
WHERE c.lifecycle_state='ACTIVE';

CREATE FUNCTION api.web_research_access(p_actor BIGINT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE)
        OR EXISTS (SELECT 1 FROM public.research_grants
                   WHERE user_id=p_actor AND permission IN ('viewer','training_operator'));
$$;

CREATE FUNCTION api.web_research_attempts(p_actor BIGINT,p_before BIGINT,p_search TEXT,p_state TEXT)
RETURNS TABLE(attempt_id BIGINT,instance_id BIGINT,exercise_id BIGINT,exercise_name TEXT,
              started_at TIMESTAMPTZ,ended_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT a.attempt_id,a.instance_id,a.exercise_id,a.exercise_name,a.started_at,a.ended_at
    FROM public.research_attempts a
    WHERE (p_before IS NULL OR a.attempt_id<p_before)
      AND (p_state='all' OR (p_state='running' AND a.ended_at IS NULL)
           OR (p_state='ended' AND a.ended_at IS NOT NULL))
      AND (p_search='' OR strpos(lower(a.exercise_name),lower(p_search))>0 OR a.attempt_id::text=p_search)
      AND (EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE)
        OR EXISTS (SELECT 1 FROM public.research_grants g WHERE g.user_id=p_actor
                   AND g.exercise_id=a.exercise_id AND g.permission IN ('viewer','training_operator')))
    ORDER BY a.attempt_id DESC
    LIMIT 51;
$$;

CREATE FUNCTION api.web_manage_research_grant(
    p_actor BIGINT,p_user BIGINT,p_exercise BIGINT,p_permission TEXT,p_enabled BOOLEAN
) RETURNS BOOLEAN LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE changed BOOLEAN;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.users WHERE id=p_actor AND is_admin IS TRUE FOR SHARE) THEN
        RAISE insufficient_privilege USING MESSAGE='Administrator access required';
    END IF;
    IF p_permission IS NULL OR p_permission NOT IN ('viewer','training_operator','delete_recording')
        OR p_enabled IS NULL THEN
        RAISE invalid_parameter_value USING MESSAGE='Invalid research grant';
    END IF;
    IF p_enabled THEN
        INSERT INTO public.research_grants(user_id,exercise_id,permission)
        VALUES(p_user,p_exercise,p_permission) ON CONFLICT DO NOTHING;
    ELSE
        DELETE FROM public.research_grants
        WHERE user_id=p_user AND exercise_id=p_exercise AND permission=p_permission;
    END IF;
    changed := FOUND;
    IF changed THEN
        INSERT INTO public.research_grant_audit(actor_id,user_id,exercise_id,permission,enabled)
        VALUES(p_actor,p_user,p_exercise,p_permission,p_enabled);
    END IF;
    RETURN changed;
END;
$$;

REVOKE ALL ON public.research_attempts, public.research_grants, public.research_grant_audit FROM PUBLIC;
REVOKE ALL ON FUNCTION public.research_attempt_activate(), public.research_attempt_finish() FROM PUBLIC;
REVOKE ALL ON FUNCTION api.web_research_access(BIGINT), api.web_research_attempts(BIGINT,BIGINT,TEXT,TEXT),
    api.web_manage_research_grant(BIGINT,BIGINT,BIGINT,TEXT,BOOLEAN) FROM PUBLIC;
DO $$ DECLARE role_name TEXT := current_setting('heist.web_api_role',TRUE);
BEGIN
    IF role_name IS NULL OR role_name='' THEN RAISE EXCEPTION 'Declare restricted web API role'; END IF;
    EXECUTE format('GRANT EXECUTE ON FUNCTION api.web_research_access(BIGINT), api.web_research_attempts(BIGINT,BIGINT,TEXT,TEXT), api.web_manage_research_grant(BIGINT,BIGINT,BIGINT,TEXT,BOOLEAN) TO %I',role_name);
END $$;
