# Roam production-readiness runbook

This document separates implemented controls from operational work that still needs external configuration or a real device/account test.

## 1. Distributed rate limiting

Implemented in `rate_limit.py` and `migrations/004_distributed_rate_limits.sql`.

- AI generation: 10 requests per client IP per 60 seconds.
- Destination discovery, place search, routing and weather: 90 requests per client IP per 60 seconds.
- Map tiles: 240 requests per client IP per 60 seconds.
- Authenticated account and shared-trip APIs: 120 requests per client IP per 60 seconds.
- Counters live in Supabase Postgres, so they are shared across app instances.
- The server signs RPC requests with `ROAM_RATE_LIMIT_SECRET`; only a hash of the client IP is stored. The public RPC is an invoker-only wrapper; its HMAC-checking privileged helper lives in the non-exposed `private` schema.
- When the limiter's database call fails, the app currently fails open to preserve service availability and logs a warning. Responses carry `X-RateLimit-Degraded: true` in this condition.

The secret is configured separately in the Supabase private schema and Render. Do not rotate or replace one side without updating the other in a coordinated change. Do not place the secret in browser code, GitHub, tickets or chat.

Verification performed: the database RPC was called twice for a test bucket; the first request was allowed and the second was denied at the configured limit. The FastAPI middleware still needs its CI and deployed HTTP verification before this is considered fully validated.

## 2. Monitoring and alerting

Implemented:
- Request IDs and Cloudflare `CF-Ray` IDs are included in structured application logs.
- Render provides service logs and service metrics for request volume, latency, CPU and memory.
- A GitHub Actions uptime workflow checks the public homepage, process health and required integration configuration on pushes to `main` and every 15 minutes. Failed checks appear in GitHub Actions; email/push delivery depends on the repository owner's GitHub notification settings.
- Optional Sentry initialization is wired through `SENTRY_DSN`; user identity, request bodies, query parameters, headers, GenAI inputs/outputs and stack-frame variables are disabled by default. Tracing defaults to off.

Still needed:
1. Create/configure an error-monitoring project and set `SENTRY_DSN` in Render.
2. Trigger a controlled test exception in a non-production environment and confirm it appears in the monitoring dashboard.
3. Configure alert thresholds for elevated 5xx rates, repeated startup failures, sustained high latency, and provider failures.
4. Verify who receives alerts and how they are acknowledged.

No Sentry account or external alert destination has been configured by this repository change. Render log/metric visibility is not the same as configured alert delivery.

## 3. Database backup and restoration

The current Supabase project is on the Free plan. Supabase documents that Free projects do not include automatic database backups; daily backups are included on Pro and higher plans. No paid plan or PITR add-on has been enabled.

For a manual application-data backup, use `scripts/backup_app_data.sh` from a trusted local machine. It exports the `public` schema's data with the Supabase CLI, encrypts the archive with GPG/AES-256, and verifies that it can be decrypted. The default destination is `$HOME/.roam-backups`, outside the Git repository.

Set these variables locally (do not put their values in chat or GitHub):
- `SUPABASE_DB_URL`: direct Postgres connection string from the Supabase dashboard.
- `ROAM_BACKUP_PASSPHRASE`: a strong passphrase kept in a password manager.
- Optional `ROAM_BACKUP_DIR`: alternate encrypted-backup folder.

Run `bash scripts/backup_app_data.sh`. The script requires the Supabase CLI, Docker (used by the CLI dump process), GPG, and Git. Keep database credentials and the backup passphrase out of source control and chat.

Important scope limitation: the CLI dump excludes Supabase-managed schemas such as Auth and Storage. A dump of application tables alone is therefore not a complete disaster-recovery backup for user accounts or uploaded Storage objects. A full recovery plan must also account for Auth identities, Storage objects, project configuration, and the encryption key used by Roam's rate limiter.

For a guarded staging restore, set `ROAM_BACKUP_FILE`, `ROAM_RESTORE_DB_URL`, `ROAM_BACKUP_PASSPHRASE`, and the explicit `ROAM_RESTORE_CONFIRM="I CONFIRM THIS IS A DISPOSABLE STAGING DATABASE"` acknowledgement, then run `bash scripts/restore_app_data.sh`. The script rejects a target identical to `SUPABASE_DB_URL` and uses a single database transaction.

Before any restoration:
1. Create or identify a separate, disposable staging Supabase project.
2. Apply the Roam migrations and required extensions to the staging project.
3. Confirm the target has matching Auth user IDs; the CLI dump excludes the managed Auth schema, so user identities are not restored by this script.
4. Restore only into that staging project; never test restore against production.
5. Verify row counts, RLS policies, permissions, shared-trip membership, and sign-in.
6. Record the backup timestamp, restore duration, missing items and outcome.

The scripts are added and shell syntax is covered by CI, but no real backup or restore has been run because the direct database connection string and a separate staging target are not available in this environment. The current project does not have automated backups on its Free plan. Do not upgrade or enable PITR without reviewing the cost first.

References:
- [Supabase database backups](https://supabase.com/docs/guides/platform/backups)
- [Supabase CLI database dump](https://supabase.com/docs/reference/cli/supabase-db-dump)
- [Supabase backup and restore](https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore)

## 4. Flight and hotel search / booking

The app currently offers external flight and hotel research links only. It does not confirm live inventory, prices, reservations or payments.

Provider integration is blocked on selecting an eligible provider account and obtaining credentials/production access. Amadeus' former Self-Service portal was decommissioned in July 2026; its current Enterprise APIs require access approval. Amadeus also states that issuing flight tickets in production requires the applicable market/legal requirements and an airline consolidator. Hotel booking flows can transmit payment details and introduce PCI DSS responsibilities.

Safe next scope:
- Add read-only live search only after an approved provider account and test credentials are available.
- Keep booking/payment on the provider's secure checkout until legal, support, cancellation/refund and payment-compliance requirements are reviewed.
- Do not store card data in Roam.
- Production booking activation requires an adult account owner/guardian to review provider contracts and payment responsibilities.

References:
- [Amadeus Enterprise Hotel APIs](https://developers.amadeus.com/enterprise/category/hotel/api/search-and-shopping)
- [Amadeus API FAQ: production booking and ticketing](https://admin.developers.amadeus.com/self-service/apis-docs/guides/developer-guides/faq/)
- [Duffel flight offers](https://duffel.com/docs/api/offers)

## 5. Two-account shared-trip verification

The shared-trip API and workspace are deployed, but two-account end-to-end testing is still outstanding.

Use two controlled test accounts with separate email addresses:
1. Account A creates a shared trip and invites Account B as a viewer.
2. Account B signs in with the invited email and accepts the link.
3. Confirm B can read the shared trip but cannot update or delete it.
4. A changes B to editor; confirm B can update the itinerary.
5. A revokes a pending invitation and confirm the old link no longer works.
6. Confirm an unrelated account cannot read the trip or subscribe to its private Realtime topic.
7. Confirm a private personal journey is never exposed through the shared-trip API.

Realtime must be configured to reject public channels. Do not claim collaborative presence is verified until these tests pass against separate signed-in accounts.

## 6. Physical-device visual QA

No physical-device QA has been performed from this development environment. Test the production URL on:
- Android phone at narrow width (approximately 360 CSS px).
- Android phone at a common width (approximately 390–430 CSS px).
- Tablet portrait and landscape.
- Desktop browser.

For each device, check sign-up/sign-in, Explore map rendering and tile attribution, itinerary editing, shared-trip creation, invitation acceptance, role restrictions, presence reconnect, offline/PWA shell, keyboard focus, text scaling, and reduced-motion behavior. Record screenshots and any failing steps before marking the release verified.

## 7. Current release gate

A production-ready sign-off requires all of the following:
- Rate-limit middleware CI and deployed 429 smoke test pass.
- Two-account RLS and invitation tests pass.
- Private Realtime channel settings and unauthorized subscription test pass.
- Monitoring event and alert delivery are verified.
- Encrypted backup procedure is configured and a restore drill succeeds in a separate staging project.
- Flight/hotel provider access and the intended booking scope are approved.
- Physical-device QA has no release-blocking defects.
