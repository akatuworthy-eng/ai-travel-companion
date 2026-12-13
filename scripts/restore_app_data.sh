#!/usr/bin/env bash
set -euo pipefail
umask 077

: "${ROAM_BACKUP_FILE:?Set ROAM_BACKUP_FILE to the encrypted .tar.gz.gpg backup.}"
: "${ROAM_RESTORE_DB_URL:?Set ROAM_RESTORE_DB_URL to a disposable staging Supabase Postgres connection string.}"
: "${ROAM_BACKUP_PASSPHRASE:?Set ROAM_BACKUP_PASSPHRASE locally.}"
: "${ROAM_RESTORE_CONFIRM:?Set the exact confirmation phrase shown below.}"

confirmation='I CONFIRM THIS IS A DISPOSABLE STAGING DATABASE'
if [[ "$ROAM_RESTORE_CONFIRM" != "$confirmation" ]]; then
  printf 'Restore blocked. Set ROAM_RESTORE_CONFIRM to: %s\n' "$confirmation" >&2
  exit 1
fi

if [[ -n "${SUPABASE_DB_URL:-}" && "$ROAM_RESTORE_DB_URL" == "$SUPABASE_DB_URL" ]]; then
  printf 'Restore blocked: target matches SUPABASE_DB_URL. Never run a restore against production.\n' >&2
  exit 1
fi

for command in gpg tar psql; do
  command -v "$command" >/dev/null 2>&1 || {
    printf 'Required command not found: %s\n' "$command" >&2
    exit 1
  }
done

work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT

gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 \
  --decrypt --output "$work_dir/archive.tar.gz" "$ROAM_BACKUP_FILE" \
  3<<<"$ROAM_BACKUP_PASSPHRASE"
tar -xzf "$work_dir/archive.tar.gz" -C "$work_dir"

[[ -s "$work_dir/app-data.sql" ]] || {
  printf 'Backup archive does not contain application data.\n' >&2
  exit 1
}

printf 'Restoring public application data to the disposable staging database...\n'
printf 'The target must already have the Roam migrations applied and matching Auth user IDs.\n'
psql "$ROAM_RESTORE_DB_URL" --no-psqlrc --set ON_ERROR_STOP=1 \
  --single-transaction --file "$work_dir/app-data.sql"

printf 'Staging data restore completed. Run the row-count, RLS, sign-in and shared-trip checks in docs/production-readiness.md.\n'
