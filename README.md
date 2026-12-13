# Roam — AI Travel Companion

A FastAPI travel companion with Geoapify-powered destination search, nearby place discovery, map tiles and road routing; Groq-assisted itinerary generation; and browser-local saved journeys.

## Current capabilities

- Destination search through Geoapify Geocoding API.
- Nearby place discovery through Geoapify Places API, with filters for attractions, food, nature, culture and stays.
- Interactive Leaflet map with Geoapify Dark Matter tiles, category markers, place focus and responsive map controls. Raster tiles are proxied by the backend so the provider key stays server-side.
- Photo-enriched place cards and detail drawer using Wikimedia Commons results where available, with visible source/license attribution and graceful fallbacks.
- Reorderable trip stops with drag-and-drop and accessible move controls.
- AI itinerary generation through Groq when `GROQ_API_KEY` (or the legacy Render variable name `GROQ_API_JEY`) is configured.
- Deterministic fallback itinerary when AI is unavailable.
- Save, reopen and delete journeys in the current browser using local storage.
- Roam AI destination assistant through Groq, with a clear fallback when the provider is unavailable.\n- Three-day destination weather forecast through Open-Meteo, with a 15-minute server cache and a clear forecast disclaimer.\n- Local trip budget tracker with editable expense categories and currency formatting.\n- Browser-local travel preferences for pace, interests, group type and currency.\n- Read-only shareable trip snapshots and print-to-PDF itinerary export.\n- Duffel-backed flight and accommodation search when `DUFFEL_ACCESS_TOKEN` is configured; search-only, with no booking or payment flow.\n- Health and readiness endpoints that report provider configuration without returning secret values, plus automated provider tests.

## Quick start

```bash
git clone https://github.com/akatuworthy-eng/ai-travel-companion.git
cd ai-travel-companion
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Open http://127.0.0.1:8000.

## Environment

- `GEOAPIFY_API_KEY` — server-side key for geocoding, nearby Places, routing and proxied map tiles.
- `GROQ_API_KEY` — server-side Groq key for itinerary generation. The app also accepts `GROQ_API_JEY` as a compatibility alias for the existing Render setting.
- `GROQ_MODEL` — optional; defaults to `openai/gpt-oss-20b`.
- `GROQ_TIMEOUT_SECONDS` — optional; defaults to 25 seconds.
- `ROAM_TILE_URL` — optional override for the Leaflet tile layer. When unset and Geoapify is configured, the app uses the backend tile proxy; without a Geoapify key, the existing CARTO fallback remains.
- `ROAM_RATE_LIMIT_SECRET` — server-only 256-bit hex secret used to sign requests to the distributed Supabase rate-limit RPC. The same secret is provisioned in the private database config; never expose it to the browser or commit it.
- `SENTRY_DSN` — optional Sentry project DSN for centralized exception monitoring. Without it, Sentry remains disabled and Render logs/metrics remain the available operational signals.
- `SENTRY_ENVIRONMENT` and `SENTRY_TRACES_SAMPLE_RATE` — optional Sentry environment and trace-sampling settings (sampling defaults to 0).\n- `DUFFEL_ACCESS_TOKEN` — optional server-only Duffel token for flight and stays search. Never expose it to the browser or commit it.

Groq credentials are never sent to the browser. Geoapify credentials are kept server-side by proxying raster map tiles. Never commit API keys or secrets.

## API

### `GET /api/destinations?q=Kyoto%2C%20Japan`

Searches destination names through Geoapify and returns candidate coordinates and labels. Searches are explicit; the app does not issue autocomplete requests.

### `GET /api/places?lat=35.01&lon=135.76&radius=3500&category=food`

Returns Geoapify places near the chosen coordinate. Supported categories: `all`, `attractions`, `food`, `nature`, `culture`, `stay`. Radius is limited to 500–8,000 metres.

### `POST /itinerary`

```json
{"destination":"Kyoto, Japan","days":3,"interests":"food, history, nature"}
```

### `GET /health`

Returns process health and application version.

### `GET /ready`

Reports whether Geoapify, Groq and Supabase are configured without returning secret values.

### `GET /api/tiles/{z}/{x}/{y}.png`

Proxies Geoapify Dark Matter raster tiles through the backend so the Geoapify key is not exposed to the browser.

## Data providers and important limitations

- Destination lookup: [Geoapify Geocoding API](https://apidocs.geoapify.com/docs/geocoding/).
- Nearby place data: [Geoapify Places API](https://apidocs.geoapify.com/docs/places/). Results depend on local map-data completeness and provider coverage.
- Map tiles: [Geoapify Map Tiles API](https://apidocs.geoapify.com/docs/maps/), using the Dark Matter raster style. The free plan requires Geoapify, OpenMapTiles and OpenStreetMap attribution; those credits are shown on the map. The backend proxy keeps the key out of browser URLs but adds tile traffic to the Render service. Geoapify documents a free allowance of 3,000 credits/day and 0.25 credits per map tile request; review current quotas and terms before scaling.
- Road routing: [Geoapify Routing API](https://apidocs.geoapify.com/docs/routing/). Routes are estimates and do not verify live traffic or current road conditions.
- Place photography: the browser searches [Wikimedia Commons](https://commons.wikimedia.org/) for a matching image. Search coverage and relevance vary by place; images are optional, and the app displays creator/license/source details when an image is returned. Verify the individual file page and license before reusing images outside the app.
- Groq uses the OpenAI-compatible Chat Completions API at `https://api.groq.com/openai/v1`; the default model is `openai/gpt-oss-20b`, which is listed by Groq as a production model. Check the current [Groq model catalogue](https://console.groq.com/docs/models) before changing models.
- If Geoapify or Groq is not configured, the original Nominatim/Overpass/OSRM or OpenAI/fallback paths remain registered. The readiness endpoint shows which providers are configured.
- AI-generated suggestions are not live venue verification. Confirm opening hours, prices, availability, access and local conditions directly before travelling.

## Shared trips and collaboration

Shared trips are implemented separately from personal `saved_journeys`: users explicitly create a shared copy before inviting collaborators. The Trips workspace supports shared-trip creation, invitation links, member management, JSON itinerary editing, and private Realtime presence/broadcast subscriptions with manual refresh as a fallback.

The API includes `GET/POST /api/shared-trips`, `GET/PATCH/DELETE /api/shared-trips/{id}`, member listing and role management, invitation creation/list/revocation, and `POST /api/shared-trip-invitations/accept`. All routes validate the signed-in user through Supabase Auth and rely on RLS for row authorization. Invite tokens are random, stored as SHA-256 digests, email-bound, single-use and time-limited. Invitations are copied as links; outbound email delivery is not configured.

Before relying on live presence in production, confirm that Supabase Realtime enforces private channels and run the two-account verification in `docs/production-readiness.md`.


## Production operations

See [docs/production-readiness.md](docs/production-readiness.md) for rate-limit policies, monitoring setup, backup/restore constraints, travel-provider integration gates, and the physical-device QA checklist.

### Distributed rate limiting

The API uses a shared Postgres counter through a signed RPC, so limits are shared across Render instances rather than stored in process memory. The server signs each request with `ROAM_RATE_LIMIT_SECRET`; the database stores only a hash of the client IP and rate-limit counters. Current defaults are 10 AI requests/minute, 90 discovery requests/minute, 240 map-tile requests/minute, and 120 account requests/minute per client IP. If Supabase is temporarily unavailable, the API fails open and emits a warning plus `X-RateLimit-Degraded: true`; this preserves discovery availability but means the limit is temporarily unenforced.

### Error monitoring

Sentry is optional and initialized only when `SENTRY_DSN` is set. The SDK is configured with PII collection disabled and tracing off by default. Render's built-in logs and service metrics remain useful even without Sentry.
## Saved journey storage

Personal journeys are saved locally and, when the user signs in and cloud configuration is available, synced to the dedicated Supabase project. The browser keeps a local copy for responsiveness/offline use; cloud persistence is account-scoped through authenticated API requests and RLS. Shared trips are a separate opt-in copy and do not expose private saved journeys.


## Cloud accounts and saved journeys

Cloud saving is enabled only when the dedicated Supabase project is configured. Set these Render environment variables:

- `SUPABASE_URL` — project API URL.
- `SUPABASE_PUBLISHABLE_KEY` — browser-safe publishable key. The legacy `SUPABASE_ANON_KEY` is accepted as a compatibility fallback.

Never set a Supabase secret/service-role key in the browser or expose it in this app. The browser receives only the publishable key. The FastAPI service validates the signed-in user through Supabase Auth and forwards that user's access token to PostgREST, so database Row Level Security remains the ownership boundary.

Before enabling cloud journeys, apply [migrations/001_saved_journeys.sql](migrations/001_saved_journeys.sql) to the dedicated Supabase project. The migration creates `saved_journeys`, enables RLS, and grants authenticated users access only to rows where `user_id = auth.uid()`. User deletion cascades to that user's journeys. Users can delete individual saved journeys in the app; account deletion must be handled through the account support process and Supabase Auth administration.

Supabase Auth supports email/password signup and sign-in. If email confirmation is enabled, users must confirm their email before signing in. Configure the project's allowed redirect/site URLs to match the deployed app.

### Cloud API

- `GET /api/cloud/config` — returns whether cloud features are configured and the browser-safe project URL/key.
- `GET /api/auth/me` — validates the current bearer token.
- `GET /api/journeys` — list the signed-in user's journeys.
- `POST /api/journeys` — save a journey.
- `PATCH /api/journeys/{id}` — update a journey.
- `DELETE /api/journeys/{id}` — delete a journey.

### Road routing

- `POST /api/route` — accepts 2–10 ordered waypoints and an optional `mode` (`drive`, `walk` or `bicycle`; defaults to `drive`). Returns Geoapify route geometry, distance, estimated duration and turn instructions when `GEOAPIFY_API_KEY` is configured. The Smart Route Planner can reorder 3–10 selected stops with a nearest-neighbour heuristic; this is an approximate ordering suggestion, not a guaranteed globally shortest route. Route estimates do not include live traffic or verified road conditions.
- Without Geoapify configured, the existing OSRM route implementation remains available through `OSRM_BASE_URL` (defaulting to the public OSRM demo endpoint).

The public OSRM demo is best-effort shared infrastructure, not a production SLA. Geoapify route estimates are not verified live traffic or road-condition data. Always follow road signs and confirm local travel conditions.

## Tests

```bash
python -m pip install pytest
python -m pytest -q
```

## License

MIT


## Additional trip studio features

- `POST /api/assistant` uses Groq when configured and returns a clearly labelled fallback otherwise. AI answers are suggestions, not live venue verification.
- `GET /api/weather?lat=<latitude>&lon=<longitude>` retrieves current conditions and a three-day forecast from Open-Meteo. Forecasts are estimates, not emergency alerts.
- Budget totals, preferences and trip planning data remain in the current browser's local storage unless cloud journeys are configured. Shared links contain a read-only trip snapshot in the URL; anyone with the link can view its itinerary and selected places. Avoid putting sensitive information in shared trips.
- Export uses the browser print dialog; choose “Save as PDF” where supported.
- When Duffel is configured, Roam offers provider-backed flight and stay search. Google Travel links remain as an external fallback. Roam does not book, reserve, process payments or guarantee live rates.

## Flight and accommodation search\n\n- `GET /api/travel/providers` reports whether Duffel is configured.\n- `POST /api/travel/flights/search` searches flight offers using IATA airport codes and dates.\n- `POST /api/travel/stays/search` searches accommodation near the selected destination coordinates.\n- These endpoints are search-only: they do not create orders, reservations or payments. Prices and availability can change.\n- Duffel test mode is sandbox data, not realistic live schedules or prices. Request Duffel Stays access separately.\n- Configure `DUFFEL_ACCESS_TOKEN` as a private Render environment variable. Never paste provider credentials into chat or commit them.\n\nSee [docs/TRAVEL_PROVIDER_SETUP.md](docs/TRAVEL_PROVIDER_SETUP.md) for setup and limitations.\n\n## Remaining production integrations

Cloud account sync requires a dedicated Supabase project, the existing saved-journeys migration, and `SUPABASE_URL` plus `SUPABASE_PUBLISHABLE_KEY` in Render. Do not reuse unrelated Supabase projects. Collaborative multi-user editing, live flight/hotel inventory, booking, payments, live traffic, and verified safety alerts require additional providers and product/security work; the current trip-share link is a static snapshot, not collaborative editing.


## Smart route planner

The planner connects 2–10 places already added to the trip, draws the returned GeoJSON route on the Leaflet map, and displays estimated distance, duration and available turn instructions. Driving, walking and cycling modes are requested from Geoapify. The optional stop-order optimiser keeps the first stop fixed and uses a nearest-neighbour distance heuristic; it is a convenience estimate, not a global optimisation algorithm. Route data is stored with the current trip object in the browser. Routes are estimates only and do not represent live traffic, closures, road safety or accessibility conditions.


### Shared trips
Signed-in users can create a shared copy of a saved journey from the Trips page, invite a specific email address as a viewer or editor, accept an email-bound invitation, manage members and permissions, leave a trip, or delete a trip they own. Invite tokens are generated by the API, stored only as SHA-256 digests, expire within 1–30 days, and are returned once so the creator can copy and share the link. No invitation email delivery is configured.

Shared trip updates are persisted through the authenticated Supabase REST API. The browser attempts private Supabase Realtime broadcast/presence subscriptions on `shared-trip:<UUID>`; if private Realtime is not enabled or available, users can still use manual refresh. Configure the Supabase project to require private channels before enabling live presence. Validate invitation email ownership and two-account RLS behavior before production rollout.
