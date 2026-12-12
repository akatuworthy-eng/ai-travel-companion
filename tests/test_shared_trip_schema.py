from pathlib import Path


def test_shared_trip_migration_keeps_private_journeys_separate():
    sql = Path("migrations/003_shared_trips.sql").read_text()
    assert "create table if not exists public.shared_trips" in sql
    assert "create table if not exists public.shared_trip_members" in sql
    assert "create table if not exists public.shared_trip_invitations" in sql
    assert "public.saved_journeys" not in sql


def test_shared_trip_migration_enforces_roles_and_invite_expiry():
    sql = Path("migrations/003_shared_trips.sql").read_text()
    assert "role in ('editor', 'viewer')" in sql
    assert "expires_at <= created_at + interval '30 days'" in sql
    assert "accepted_at is null" in sql
    assert "revoked_at is null" in sql
    assert "for update" in sql.lower()


def test_shared_trip_migration_hashes_and_email_binds_invites():
    sql = Path("migrations/003_shared_trips.sql").read_text()
    assert "token_hash ~ '^[a-f0-9]{64}$'" in sql
    assert "lower(coalesce((select auth.jwt() ->> 'email'), ''))" in sql
    assert "i.invited_email = v_email" in sql
    assert "private.accept_shared_trip_invite" in sql


def test_shared_trip_migration_protects_data_and_private_realtime_channels():
    sql = Path("migrations/003_shared_trips.sql").read_text()
    for table in ("shared_trips", "shared_trip_members", "shared_trip_invitations"):
        assert f"alter table public.{table} enable row level security" in sql
    assert "owners and editors can update shared trips" in sql.lower()
    assert "shared-trip:" in sql
    assert "extension in ('broadcast', 'presence')" in sql
    assert "grant update (title, journey, updated_at) on public.shared_trips to authenticated" in sql
    assert "grant update (role) on public.shared_trip_members to authenticated" in sql
    assert "grant update (revoked_at) on public.shared_trip_invitations to authenticated" in sql
