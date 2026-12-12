-- Per-user Roam travel notes, preferences and checklists.
-- Run after 001_saved_journeys.sql in the dedicated Roam Supabase project.
create table if not exists public.user_travel_data (
    user_id uuid primary key references auth.users (id) on delete cascade,
    data jsonb not null default '{}'::jsonb
        check (jsonb_typeof(data) = 'object'),
    updated_at timestamptz not null default now(),
    constraint user_travel_data_size check (pg_column_size(data) <= 65536)
);

alter table public.user_travel_data enable row level security;

drop policy if exists "Users can read their own travel data" on public.user_travel_data;
create policy "Users can read their own travel data"
    on public.user_travel_data for select to authenticated
    using ((select auth.uid()) = user_id);

drop policy if exists "Users can create their own travel data" on public.user_travel_data;
create policy "Users can create their own travel data"
    on public.user_travel_data for insert to authenticated
    with check ((select auth.uid()) = user_id);

drop policy if exists "Users can update their own travel data" on public.user_travel_data;
create policy "Users can update their own travel data"
    on public.user_travel_data for update to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

drop policy if exists "Users can delete their own travel data" on public.user_travel_data;
create policy "Users can delete their own travel data"
    on public.user_travel_data for delete to authenticated
    using ((select auth.uid()) = user_id);

grant select, insert, update, delete on public.user_travel_data to authenticated;


-- Run both deletes in one Postgres transaction through an authenticated RPC.
create or replace function public.delete_my_roam_data()
returns void
language plpgsql
security invoker
set search_path = ''
as $$
begin
    delete from public.saved_journeys
    where user_id = (select auth.uid());

    delete from public.user_travel_data
    where user_id = (select auth.uid());
end;
$$;

revoke all on function public.delete_my_roam_data() from public, anon;
grant execute on function public.delete_my_roam_data() to authenticated;
