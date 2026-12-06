-- Roam cloud journeys. Run once in the dedicated Supabase project's SQL editor.
create table if not exists public.saved_journeys (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users (id) on delete cascade,
    title text not null check (char_length(title) between 1 and 120),
    journey jsonb not null check (jsonb_typeof(journey) = 'object'),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists saved_journeys_user_updated_idx
    on public.saved_journeys (user_id, updated_at desc);

alter table public.saved_journeys enable row level security;

drop policy if exists "Users can read their own journeys" on public.saved_journeys;
create policy "Users can read their own journeys"
    on public.saved_journeys for select to authenticated
    using ((select auth.uid()) = user_id);

drop policy if exists "Users can create their own journeys" on public.saved_journeys;
create policy "Users can create their own journeys"
    on public.saved_journeys for insert to authenticated
    with check ((select auth.uid()) = user_id);

drop policy if exists "Users can update their own journeys" on public.saved_journeys;
create policy "Users can update their own journeys"
    on public.saved_journeys for update to authenticated
    using ((select auth.uid()) = user_id)
    with check ((select auth.uid()) = user_id);

drop policy if exists "Users can delete their own journeys" on public.saved_journeys;
create policy "Users can delete their own journeys"
    on public.saved_journeys for delete to authenticated
    using ((select auth.uid()) = user_id);

grant select, insert, update, delete on public.saved_journeys to authenticated;
revoke all on public.saved_journeys from anon;
