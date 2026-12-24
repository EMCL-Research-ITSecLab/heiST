-- Resolve the learner's current assignment through the instance foreign key.
CREATE OR REPLACE FUNCTION api.get_running_challenge_data_dashboard(
    p_user_id BIGINT,
    p_challenge_template_id BIGINT
) RETURNS TABLE (
    id BIGINT,
    name TEXT,
    category public.challenge_category,
    difficulty public.challenge_difficulty,
    points BIGINT,
    current_attempt_started_at TIMESTAMP,
    completed_challenge_id BIGINT
)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,public AS $$
    SELECT t.id,t.name,t.category,t.difficulty,
           (SELECT sum(f.points) FROM public.challenge_flags f WHERE f.challenge_template_id=t.id)::bigint,
           attempt.started_at::timestamp,activation.attempt_id
    FROM public.users u
    JOIN public.challenges c ON c.id=u.running_challenge
    JOIN public.challenge_templates t ON t.id=c.challenge_template_id
    LEFT JOIN public.instance_activations activation ON activation.challenge_id=c.id AND activation.user_id=u.id
    LEFT JOIN public.completed_challenges attempt ON attempt.id=activation.attempt_id
    WHERE u.id=p_user_id AND (p_challenge_template_id IS NULL OR t.id=p_challenge_template_id);
$$;

REVOKE ALL ON FUNCTION api.get_running_challenge_data_dashboard(BIGINT,BIGINT) FROM PUBLIC;
