# Supabase setup for Roam

Cloud journeys and cross-device personal travel sync are implemented but remain disabled until a dedicated Supabase project is connected.

## Create or select the dedicated project

1. Use a Supabase project dedicated to Roam. Do not reuse a project belonging to another app.
2. Review the project's current pricing and usage limits before creating it.
3. Choose a region based on expected users and data location requirements.
4. Wait until the project reports healthy before applying migrations.

## Apply database migrations

Run these files in order in the dedicated project's SQL editor:

1. migrations/001_saved_journeys.sql
2. migrations/002_user_travel_data.sql

Both tables enable row-level security and scope records to the authenticated user. Do not disable RLS.

## Configure Render

Add these server-side environment variables to the Roam Render service:

- SUPABASE_URL — project API URL.
- SUPABASE_PUBLISHABLE_KEY — browser-safe publishable key.

The publishable key is also returned by the app's /api/cloud/config endpoint. Never put a Supabase secret/service-role key in the browser or in the repository.

After setting the variables, redeploy the service and inspect /health/ready. Its integrations.supabase value reports whether the two required settings are present; it does not prove database reachability.

## Verify

- Create a test account using an email address you control.
- Confirm email if the project requires it.
- Save a test journey and personal travel note.
- Sign out and sign back in.
- Confirm the journey and personal data return.
- Confirm one account cannot access another account's rows.
- Test cloud export and deletion using non-production test data first.

Cloud deletion removes Roam journey rows and synced travel data. It does not delete the Supabase Auth account or browser-local backups.

## Not included yet

Collaborative editing, invitations, realtime presence, booking APIs and payment processing are not activated by this setup. They require separate design, policy testing and provider agreements.
