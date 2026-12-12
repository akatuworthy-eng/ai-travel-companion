# Roam product roadmap and implementation status

This document separates shipped behaviour from work that still requires infrastructure or verification.

## Phase 1 — Quality and stability
- Six dedicated page routes are present.
- Home destination search navigates to Explore with the submitted query.
- The app shell now has a web-app manifest and a root-scoped service worker.
- Offline caching is limited to the app shell and public destination/place/weather GET responses. Authenticated journey endpoints and map tiles are not cached.
- Accessibility metadata is shown only when the place provider supplies it; missing values are labelled as unavailable.
- Added an install icon and manifest, request IDs, request timing logs, security response headers and no-store policies for private cloud responses.
- CI checks every static JavaScript file and runs the Python API suite.
- Remaining: full browser-based mobile/desktop regression, screen-reader review, performance profiling, provider end-to-end tests and a distributed rate-limit/monitoring service.

## Phase 2 — Destination intelligence
- Destination geocoding and nearby-place discovery use the configured location provider.
- Explore includes a source-attributed Wikipedia background guide, selected using nearby geosearch and cached server-side for six hours.
- Place details can display mapped address, listed hours, phone, website and wheelchair-access metadata.
- Photos use Wikimedia Commons with source attribution.
- Remaining: verified local practical guidance, opening-hours validation and destination-specific accessibility coverage.

## Phase 3 — Immersive trip planning
- Itinerary generation, multi-day stop organisation and route planning are available.
- Route modes include driving, walking and cycling; estimates are not live traffic.
- A day-by-day overview is added to the travel studio.
- Added per-stop start/end time fields, same-day overlap detection and a 30-minute suggested transfer buffer.
- Remaining: map-aware transfer-time estimation, route-aware schedule re-optimisation and calendar integration.

## Phase 4 — Personal travel experience
- Device-local travel journal, packing checklist, travel document checklist, reminders and currency conversion are added.
- Dark appearance can be selected and remembered on the device.
- The offline shell supports cached pages and previously saved browser data.
- Currency values are indicative reference rates, not transaction quotes.
- Reminders are local and are not guaranteed while the app is closed.
- Added local JSON backup export/import for the active trip, journal and checklists.
- Reminders can have a due time and notify while the app is open; browser notifications are used only if permission has already been granted.
- Added authenticated cloud sync APIs for journal, checklists, reminders, preferences and trip budgets, plus a migration with per-user row-level security.
- Remaining: actual cloud sync activation requires the dedicated Roam Supabase project and migration 002. Offline map tiles and provider responses are still not bundled. Do not store identity document scans or payment details in the local checklist.

## Phase 5 — Connected travel platform
- Existing code contains Supabase Auth and saved-journey API integration behind server configuration.
- Cloud journey and personal travel-data sync APIs are implemented. Apply migrations `001_saved_journeys.sql` and `002_user_travel_data.sql` in a dedicated Roam Supabase project, then configure `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` in Render to activate them.
- Added authenticated cloud data export and atomic deletion endpoints. Deletion removes cloud journeys and synced personal travel data, not the Supabase login or device-local data.
- Collaborative editing, invitations and realtime presence remain unimplemented; they require a live dedicated project, tested membership/RLS policies and a defined invitation delivery channel.
- Live booking integrations remain external search links; no booking or payment provider has been connected.
- No unrelated Supabase project was reused. A new project may incur charges and requires an explicit cost review and organization selection before creation.

## Phase 6 — Production hardening
- Existing automated API tests and GitHub Actions provide a baseline.
- CI now checks syntax for every JavaScript file under `static/` before running the Python test suite.
- Remaining: browser/device test matrix, security review of auth and RLS, rate limiting strategy, structured monitoring, alerting, backup/restore drill, privacy/data deletion workflow and provider SLA review.

## Operational constraints
- Public map/place providers and the free OSRM demo are subject to their own limits and availability.
- Map tiles are intentionally not prefetched or cached for offline use.
- AI, weather, maps, routes and currency rates require internet access for fresh results.
- Flight and accommodation links are external research links; Roam does not currently book or process payments.
