-- Roam shared-trip collaboration foundation.
-- Run after 001_saved_journeys.sql and 002_user_travel_data.sql.
-- Private journeys remain private; collaboration uses separate, explicitly shared rows.

create schema if not exists private;
revoke all on schema private from public, anon;
grant usage on schema private to authenticated;

create table if not exists public.shared_trips (
    id uuid primary key default gen_random_uuid(),
    owner_id uuid not null references auth.users (id) on delete cascade,
    title text not null check (char_length(title) between 1 and 120),
    journey jsonb not null check (
        jsonb_typeof(journey) = 'object'
        and pg_column_size(journey) <= 262144
    ),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists shared_trips_owner_updated_idx
    on public.shared_trips (owner_id, updated_at desc);

-- Ownership is immutable; transfer must be a separate, audited workflow.
create or replace function private.prevent_shared_trip_owner_change()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $
begin
    if new.owner_id is distinct from old.owner_id then
        raise exception 'Shared-trip ownership cannot be changed by this operation.'
            using errcode = '42501';
    end if;
    return new;
end;
$;

revoke all on function private.prevent_shared_trip_owner_change() from public, anon, authenticated;

drop trigger if exists prevent_shared_trip_owner_change on public.shared_trips;
create trigger prevent_shared_trip_owner_change
    before update of owner_id on public.shared_trips
    for each row execute function private.prevent_shared_trip_owner_change();

create table if not exists public.shared_trip_members (
    trip_id uuid not null references public.shared_trips (id) on delete cascade,
    user_id uuid not null references auth.users (id) on delete cascade,
    role text not null default 'viewer' check (role in ('editor', 'viewer')),
    joined_at timestamptz not null default now(),
    primary key (trip_id, user_id)
);

create index if not exists shared_trip_members_user_idx
    on public.shared_trip_members (user_id, trip_id);

create table if not exists public.shared_trip_invitations (
    id uuid primary key default gen_random_uuid(),
    trip_id uuid not null references public.shared_trips (id) on delete cascade,
    created_by uuid not null references auth.users (id) on delete cascade,
    invited_email text not null check (
        char_length(invited_email) between 3 and 254
        and invited_email = lower(btrim(invited_email))
    ),
    role text not null default 'viewer' check (role in ('editor', 'viewer')),
    token_hash text not null unique check (token_hash ~ '^[a-f0-9]{64}$'),
    expires_at timestamptz not null,
    accepted_at timestamptz,
    accepted_by uuid references auth.users (id) on delete set null,
    revoked_at timestamptz,
    created_at timestamptz not null default now(),
    check (expires_at > created_at and expires_at <= created_at + interval '30 days'),
    check (not (accepted_at is not null and revoked_at is not null))
);

create index if not exists shared_trip_invitations_trip_idx
    on public.shared_trip_invitations (trip_id, created_at desc);

alter table public.shared_trips enable row level security;
alter table public.shared_trip_members enable row level security;
alter table public.shared_trip_invitations enable row level security;

-- These narrowly scoped helpers avoid recursive membership-table RLS checks.
-- They are in a non-exposed schema, pin search_path, and derive identity only
-- from the verified Supabase JWT; callers cannot supply another user ID.
create or replace function private.is_shared_trip_member(p_trip_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
    select exists (
        select 1 from public.shared_trips t
        where t.id = p_trip_id and t.owner_id = (select auth.uid())
    ) or exists (
        select 1 from public.shared_trip_members m
        where m.trip_id = p_trip_id and m.user_id = (select auth.uid())
    );
$$;

create or replace function private.is_shared_trip_owner(p_trip_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
    select exists (
        select 1 from public.shared_trips t
        where t.id = p_trip_id and t.owner_id = (select auth.uid())
    );
$$;

create or replace function private.can_edit_shared_trip(p_trip_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
    select exists (
        select 1 from public.shared_trips t
        where t.id = p_trip_id and t.owner_id = (select auth.uid())
    ) or exists (
        select 1 from public.shared_trip_members m
        where m.trip_id = p_trip_id
          and m.user_id = (select auth.uid())
          and m.role = 'editor'
    );
$$;

revoke all on function private.is_shared_trip_member(uuid) from public, anon;
revoke all on function private.is_shared_trip_owner(uuid) from public, anon;
revoke all on function private.can_edit_shared_trip(uuid) from public, anon;
grant execute on function private.is_shared_trip_member(uuid) to authenticated;
grant execute on function private.is_shared_trip_owner(uuid) to authenticated;
grant execute on function private.can_edit_shared_trip(uuid) to authenticated;

drop policy if exists "Members can read shared trips" on public.shared_trips;
create policy "Members can read shared trips"
    on public.shared_trips for select to authenticated
    using ((select private.is_shared_trip_member(id)));

drop policy if exists "Owners and editors can update shared trips" on public.shared_trips;
create policy "Owners and editors can update shared trips"
    on public.shared_trips for update to authenticated
    using ((select private.can_edit_shared_trip(id)))
    with check ((select private.can_edit_shared_trip(id)));

drop policy if exists "Users can create their own shared trips" on public.shared_trips;
create policy "Users can create their own shared trips"
    on public.shared_trips for insert to authenticated
    with check ((select auth.uid()) = owner_id);

drop policy if exists "Owners can delete shared trips" on public.shared_trips;
create policy "Owners can delete shared trips"
    on public.shared_trips for delete to authenticated
    using ((select private.is_shared_trip_owner(id)));

drop policy if exists "Trip members can read member list" on public.shared_trip_members;
create policy "Trip members can read member list"
    on public.shared_trip_members for select to authenticated
    using ((select private.is_shared_trip_member(trip_id)));

drop policy if exists "Owners can add trip members" on public.shared_trip_members;
create policy "Owners can add trip members"
    on public.shared_trip_members for insert to authenticated
    with check ((select private.is_shared_trip_owner(trip_id)));

drop policy if exists "Owners can change member roles" on public.shared_trip_members;
create policy "Owners can change member roles"
    on public.shared_trip_members for update to authenticated
    using ((select private.is_shared_trip_owner(trip_id)))
    with check ((select private.is_shared_trip_owner(trip_id)));

drop policy if exists "Owners or members can leave a trip" on public.shared_trip_members;
create policy "Owners or members can leave a trip"
    on public.shared_trip_members for delete to authenticated
    using (
        (select private.is_shared_trip_owner(trip_id))
        or user_id = (select auth.uid())
    );

drop policy if exists "Owners can read invitations" on public.shared_trip_invitations;
create policy "Owners can read invitations"
    on public.shared_trip_invitations for select to authenticated
    using ((select private.is_shared_trip_owner(trip_id)));

drop policy if exists "Owners can create invitations" on public.shared_trip_invitations;
create policy "Owners can create invitations"
    on public.shared_trip_invitations for insert to authenticated
    with check (
        created_by = (select auth.uid())
        and (select private.is_shared_trip_owner(trip_id))
    );

drop policy if exists "Owners can revoke invitations" on public.shared_trip_invitations;
create policy "Owners can revoke invitations"
    on public.shared_trip_invitations for update to authenticated
    using ((select private.is_shared_trip_owner(trip_id)))
    with check ((select private.is_shared_trip_owner(trip_id)));

drop policy if exists "Owners can delete invitations" on public.shared_trip_invitations;
create policy "Owners can delete invitations"
    on public.shared_trip_invitations for delete to authenticated
    using ((select private.is_shared_trip_owner(trip_id)));

grant select, insert, update, delete on public.shared_trips to authenticated;
grant select, insert, update, delete on public.shared_trip_members to authenticated;
grant select, insert, update, delete on public.shared_trip_invitations to authenticated;
revoke all on public.shared_trips, public.shared_trip_members, public.shared_trip_invitations from anon;

-- Invitation acceptance is atomic. The raw invite token never enters the database:
-- the server hashes it and passes only the SHA-256 digest. The invite is bound to
-- the signed-in account's JWT email and can be accepted only once before expiry.
create or replace function private.accept_shared_trip_invite(p_token_hash text)
returns uuid
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_user_id uuid := (select auth.uid());
    v_email text := lower(coalesce((select auth.jwt() ->> 'email'), ''));
    v_invite public.shared_trip_invitations%rowtype;
begin
    if v_user_id is null or v_email = '' then
        raise exception 'Sign in with the invited email address to accept this invitation.'
            using errcode = '42501';
    end if;

    if p_token_hash is null or p_token_hash !~ '^[a-f0-9]{64}$' then
        raise exception 'Invitation is invalid or expired.' using errcode = '22023';
    end if;

    select * into v_invite
    from public.shared_trip_invitations i
    where i.token_hash = p_token_hash
      and i.invited_email = v_email
      and i.accepted_at is null
      and i.revoked_at is null
      and i.expires_at > now()
    for update;

    if not found then
        raise exception 'Invitation is invalid, expired, revoked, or belongs to another email.'
            using errcode = '42501';
    end if;

    insert into public.shared_trip_members (trip_id, user_id, role)
    values (v_invite.trip_id, v_user_id, v_invite.role)
    on conflict (trip_id, user_id) do nothing;

    update public.shared_trip_invitations
    set accepted_at = now(), accepted_by = v_user_id
    where id = v_invite.id;

    return v_invite.trip_id;
end;
$$;

revoke all on function private.accept_shared_trip_invite(text) from public, anon;
grant execute on function private.accept_shared_trip_invite(text) to authenticated;

-- PostgREST exposes public RPCs only. This invoker wrapper delegates to the
-- guarded private function; no elevated privileges are granted to API callers.
create or replace function public.accept_shared_trip_invite(p_token_hash text)
returns uuid
language sql
security invoker
set search_path = ''
as $$
    select private.accept_shared_trip_invite(p_token_hash);
$$;

revoke all on function public.accept_shared_trip_invite(text) from public, anon;
grant execute on function public.accept_shared_trip_invite(text) to authenticated;

-- Realtime authorization for private topics named shared-trip:<trip UUID>.
-- Turn off "Allow public access" in Supabase Realtime settings before enabling
-- client subscriptions. Do not create or modify objects in the realtime schema.
drop policy if exists "Shared trip members can receive private trip events" on realtime.messages;
create policy "Shared trip members can receive private trip events"
    on realtime.messages for select to authenticated
    using (
        extension in ('broadcast', 'presence')
        and case
            when (select realtime.topic()) ~ '^shared-trip:[0-9a-fA-F-]{36}
    );

drop policy if exists "Shared trip members can send private trip events" on realtime.messages;
create policy "Shared trip members can send private trip events"
    on realtime.messages for insert to authenticated
    with check (
        extension in ('broadcast', 'presence')
        and (select private.is_shared_trip_member(
            nullif(split_part((select realtime.topic()), ':', 2), '')::uuid
        ))
        and split_part((select realtime.topic()), ':', 1) = 'shared-trip'
    );

            then (select private.is_shared_trip_member(
                split_part((select realtime.topic()), ':', 2)::uuid
            ))
            else false
        end
    );

drop policy if exists "Shared trip members can send private trip events" on realtime.messages;
create policy "Shared trip members can send private trip events"
    on realtime.messages for insert to authenticated
    with check (
        extension in ('broadcast', 'presence')
        and (select private.is_shared_trip_member(
            nullif(split_part((select realtime.topic()), ':', 2), '')::uuid
        ))
        and split_part((select realtime.topic()), ':', 1) = 'shared-trip'
    );
