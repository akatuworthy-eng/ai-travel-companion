#!/usr/bin/env bash
set -euo pipefail
umask 077

: "${SUPABASE_DB_URL:?Set SUPABASE_DB_URL to the Supabase Postgres connection string locally.}"
: "${ROAM_BACKUP_PASSPHRASE:?Set ROAM_BACKUP_PASSPHRASE in your local shell or password manager.}"

for command in supabase gpg tar; do
  command -v "$command" >/dev/null 2>&1 || {
    printf 'Required command not found: %s\n' "$command" >&2
    exit 1
  }
done

if (( ${#ROAM_BACKUP_PASSPHRASE} < 20 )); then
  printf 'Use a backup passphrase with at least 20 characters.\n' >&2
  exit 1
fi

backup_dir="${ROAM_BACKUP_DIR:-$HOME/.roam-backups}"
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT
backup_file="$backup_dir/roam-app-data-$timestamp.tar.gz.gpg"

printf 'Exporting application data from the configured Supabase database...\n'
supabase db dump --remote="$SUPABASE_DB_URL" --schema=public --data-only --use-copy -f "$work_dir/app-data.sql"

if [[ ! -s "$work_dir/app-data.sql" ]]; then
  printf 'The database export is empty; refusing to create a backup.\n' >&2
  exit 1
fi

{
  printf 'created_at_utc=%s\n' "$timestamp"
  printf 'backup_scope=public_schema_data_only\n'
  printf 'repository_commit=%s\n' "$(git rev-parse HEAD 2>/dev/null || printf 'unknown')"
  printf 'note=Supabase Auth, Storage objects, private schema and extensions are excluded.\n'
} > "$work_dir/manifest.txt"

tar -czf "$work_dir/archive.tar.gz" -C "$work_dir" app-data.sql manifest.txt
gpg --batch --yes --quiet --pinentry-mode loopback \
  --passphrase-fd 3 --symmetric --cipher-algo AES256 \
  --output "$backup_file" "$work_dir/archive.tar.gz" \
  3<<<"$ROAM_BACKUP_PASSPHRASE"

# Verify that the encrypted archive can be decrypted and its contents listed.
gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 \
  --decrypt --output "$work_dir/verify.tar.gz" "$backup_file" \
  3<<<"$ROAM_BACKUP_PASSPHRASE"
tar -tzf "$work_dir/verify.tar.gz" >/dev/null

chmod 600 "$backup_file"
printf 'Encrypted application-data backup created and verified: %s\n' "$backup_file"
