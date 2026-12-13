-- Keep privileged rate-limit logic in the non-exposed private schema.
-- The public RPC is an invoker-only wrapper; its private callee verifies HMAC.

alter function public.consume_roam_rate_limit(text, text, integer, integer, text)
    set schema private;

alter function private.consume_roam_rate_limit(text, text, integer, integer, text)
    security definer;

revoke all on function private.consume_roam_rate_limit(text, text, integer, integer, text) from public;
grant usage on schema private to anon, authenticated;
grant execute on function private.consume_roam_rate_limit(text, text, integer, integer, text) to anon, authenticated;

create or replace function public.consume_roam_rate_limit(
    p_bucket text,
    p_subject_hash text,
    p_limit integer,
    p_window_seconds integer,
    p_signature text
)
returns jsonb
language sql
security invoker
set search_path = ''
as $$
    select private.consume_roam_rate_limit(
        p_bucket, p_subject_hash, p_limit, p_window_seconds, p_signature
    )
$$;

revoke all on function public.consume_roam_rate_limit(text, text, integer, integer, text) from public;
grant execute on function public.consume_roam_rate_limit(text, text, integer, integer, text) to anon, authenticated;

drop policy if exists "No client access to rate limit config" on private.roam_rate_limit_config;
create policy "No client access to rate limit config"
    on private.roam_rate_limit_config for all to anon, authenticated
    using (false) with check (false);

drop policy if exists "No client access to rate limit counters" on private.roam_rate_limit_counters;
create policy "No client access to rate limit counters"
    on private.roam_rate_limit_counters for all to anon, authenticated
    using (false) with check (false);
