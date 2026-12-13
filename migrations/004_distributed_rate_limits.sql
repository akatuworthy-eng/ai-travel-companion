-- Distributed API rate limits for the Roam FastAPI service.
-- The HMAC secret is provisioned separately in private.roam_rate_limit_config
-- and in Render as ROAM_RATE_LIMIT_SECRET. Never commit the secret.

create table if not exists private.roam_rate_limit_config (
    singleton boolean primary key default true check (singleton),
    secret_hex text not null check (secret_hex ~ '^[a-f0-9]{64}$'),
    updated_at timestamptz not null default now()
);
alter table private.roam_rate_limit_config enable row level security;
revoke all on private.roam_rate_limit_config from public, anon, authenticated;

create table if not exists private.roam_rate_limit_counters (
    bucket text not null,
    subject_hash text not null check (subject_hash ~ '^[a-f0-9]{64}$'),
    window_start timestamptz not null,
    hits integer not null check (hits > 0),
    primary key (bucket, subject_hash, window_start)
);
alter table private.roam_rate_limit_counters enable row level security;
revoke all on private.roam_rate_limit_counters from public, anon, authenticated;

create or replace function public.consume_roam_rate_limit(
    p_bucket text,
    p_subject_hash text,
    p_limit integer,
    p_window_seconds integer,
    p_signature text
)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_secret text;
    v_payload text;
    v_expected text;
    v_window_start timestamptz;
    v_reset_at timestamptz;
    v_hits integer;
    v_retry_after integer;
begin
    if p_bucket is null or p_bucket !~ '^[a-z][a-z0-9_-]{0,31}$'
       or p_subject_hash is null or p_subject_hash !~ '^[a-f0-9]{64}$'
       or p_limit is null or p_limit < 1 or p_limit > 300
       or p_window_seconds is null or p_window_seconds < 10 or p_window_seconds > 3600
       or p_signature is null or p_signature !~ '^[a-f0-9]{64}$' then
        raise exception 'Invalid rate-limit request.' using errcode = '22023';
    end if;

    select c.secret_hex into v_secret
    from private.roam_rate_limit_config c
    where c.singleton = true;

    if v_secret is null then
        raise exception 'Rate-limit service is not configured.' using errcode = '55000';
    end if;

    v_payload := p_bucket || ':' || p_subject_hash || ':' || p_limit::text || ':' || p_window_seconds::text;
    v_expected := encode(
        extensions.hmac(
            convert_to(v_payload, 'UTF8'),
            decode(v_secret, 'hex'),
            'sha256'
        ),
        'hex'
    );

    if v_expected <> p_signature then
        raise exception 'Invalid rate-limit signature.' using errcode = '42501';
    end if;

    v_window_start := to_timestamp(
        floor(extract(epoch from clock_timestamp()) / p_window_seconds) * p_window_seconds
    );
    v_reset_at := v_window_start + make_interval(secs => p_window_seconds);

    insert into private.roam_rate_limit_counters (bucket, subject_hash, window_start, hits)
    values (p_bucket, p_subject_hash, v_window_start, 1)
    on conflict (bucket, subject_hash, window_start)
    do update set hits = private.roam_rate_limit_counters.hits + 1
    returning hits into v_hits;

    -- Opportunistic cleanup keeps the counter table bounded without requiring
    -- a paid scheduler. The cleanup query is indexed by the primary key.
    if mod(hashtext(p_subject_hash)::bigint, 100) = 0 then
        delete from private.roam_rate_limit_counters
        where window_start < clock_timestamp() - interval '2 hours';
    end if;

    v_retry_after := greatest(1, ceil(extract(epoch from (v_reset_at - clock_timestamp())))::integer);

    return jsonb_build_object(
        'allowed', v_hits <= p_limit,
        'limit', p_limit,
        'remaining', greatest(0, p_limit - v_hits),
        'reset_at', v_reset_at,
        'retry_after', v_retry_after
    );
end;
$$;

revoke all on function public.consume_roam_rate_limit(text, text, integer, integer, text) from public;
grant execute on function public.consume_roam_rate_limit(text, text, integer, integer, text) to anon, authenticated;

comment on function public.consume_roam_rate_limit(text, text, integer, integer, text)
is 'HMAC-authenticated distributed rate limiter for the Roam API; caller must know the server-only secret.';
