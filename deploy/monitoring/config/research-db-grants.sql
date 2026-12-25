-- Supply names of existing dedicated logins with psql -v.
-- The platform's existing warmup role also needs INSERT on
-- public.research_host_enrollment if it is not the database owner.
BEGIN;
GRANT USAGE ON SCHEMA api TO :"packet_role", :"host_role", :"receiver_role", :"cleanup_role", :"export_role";
GRANT EXECUTE ON FUNCTION api.research_collect_source(TEXT,BIGINT),
    api.research_collect_active_networks() TO :"packet_role";
GRANT EXECUTE ON FUNCTION api.research_host_source(BIGINT,TEXT,TIMESTAMPTZ,BOOLEAN) TO :"host_role";
GRANT EXECUTE ON FUNCTION api.research_receive_policy(BIGINT,BIGINT,TEXT,BIGINT,TIMESTAMPTZ,TIMESTAMPTZ),
    api.research_commit_chunk(BIGINT,BIGINT,TEXT,BIGINT,TIMESTAMPTZ,TIMESTAMPTZ,BIGINT,BIGINT,TEXT,BIGINT,BIGINT,BIGINT)
    TO :"receiver_role";
GRANT EXECUTE ON FUNCTION api.research_queue_expired_deletion(), api.research_claim_deletion(),
    api.research_complete_deletion(BIGINT), api.research_chunk_exists(BIGINT,TEXT) TO :"cleanup_role";
GRANT EXECUTE ON FUNCTION api.research_begin_export(BIGINT,BIGINT),
    api.research_export_authorized(BIGINT,BIGINT) TO :"export_role";
COMMIT;

-- Run after migration 0026 with -v inspection_role=heist_research_inspection.
\if :{?inspection_role}
BEGIN;
GRANT USAGE ON SCHEMA api TO :"inspection_role";
GRANT EXECUTE ON FUNCTION api.research_inspection_chunk(BIGINT,BIGINT,BOOLEAN,TEXT) TO :"inspection_role";
COMMIT;
\endif

-- Assign after migration 0027, before restarting the packet pipeline.
BEGIN;
GRANT EXECUTE ON FUNCTION api.research_packet_scope(BIGINT,BIGINT,BIGINT) TO :"packet_role", :"receiver_role";
GRANT EXECUTE ON FUNCTION api.research_commit_internal_packet(BIGINT,BIGINT,TEXT,BIGINT,TIMESTAMPTZ,TIMESTAMPTZ,BIGINT,BIGINT,TEXT,BIGINT,BIGINT,BIGINT) TO :"receiver_role";
COMMIT;
