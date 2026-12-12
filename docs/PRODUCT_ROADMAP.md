# Roam product roadmap and implementation status

This document separates shipped behaviour from work that still requires infrastructure or verification.

## Phase 1 — Quality and stability
- Six dedicated page routes are present.
- Home destination search navigates to Explore with the submitted query.
- The app shell now has a web-app manifest and a root-scoped service worker.
- Offline caching is limited to the app shell and public destination/place/weather GET responses. Authenticated journey endpoints and map tiles are not cached.
- Accessibility metadata is shown only when the place provider supplies it; missing values are labelled as unavailable.
- Remaining: full browser-based mobile/desktop regression, screen-reader review, performance profiling and end-to-end provider tests.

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
- Remaining: scheduled time blocks, conflict detection, realistic transfer buffers and a route re-optimisation review.

## Phase 4 — Personal travel experience
- Device-local travel journal, packing checklist, travel document checklist, reminders and currency conversion are added.
- Dark appearance can be selected and remembered on the device.
- The offline shell supports cached pages and previously saved browser data.
- Currency values are indicative reference rates, not transaction quotes.
- Reminders are local and are not guaranteed while the app is closed.
- Remaining: cloud-synced notes/preferences, richer trip memories and validated offline trip bundles. Do not store identity document scans or payment details in the local checklist.

## Phase 5 — Connected travel platform
- Existing code contains Supabase Auth and saved-journey API integration behind server configuration.
- Cloud sync is not active until a dedicated Roam Supabase project is configured and the existing migration is applied.
- Collaborative editing, invitations, realtime presence, notifications and live booking integrations are not yet implemented.
- No unrelated Supabase project should be reused. A new project may incur charges and requires an explicit cost review before creation.

## Phase 6 — Production hardening
- Existing automated API tests and GitHub Actions provide a baseline.
- CI now checks syntax for every JavaScript file under `static/` before running the Python test suite.
- Remaining: browser/device test matrix, security review of auth and RLS, rate limiting strategy, structured monitoring, alerting, backup/restore drill, privacy/data deletion workflow and provider SLA review.

## Operational constraints
- Public map/place providers and the free OSRM demo are subject to their own limits and availability.
- Map tiles are intentionally not prefetched or cached for offline use.
- AI, weather, maps, routes and currency rates require internet access for fresh results.
- Flight and accommodation links are external research links; Roam does not currently book or process payments.
