# Roam — AI Travel Companion

A FastAPI travel-planning app with real-world destination discovery, a Google Maps destination view when configured, AI-assisted itineraries, and saved journeys.

## Current capabilities

- Destination search through OpenStreetMap Nominatim.
- Nearby place discovery from OpenStreetMap via Overpass, with filters for attractions, food, nature, culture and stays.
- Interactive Leaflet map with category markers, place focus and responsive map controls.
- Photo-enriched place cards and detail drawer using Wikimedia Commons results where available, with visible source/license attribution and graceful fallbacks.
- Reorderable trip stops with drag-and-drop and accessible move controls.
- AI itinerary generation through OpenAI when `OPENAI_API_KEY` is configured.
- Deterministic fallback itinerary when AI is unavailable.
- Save, reopen and delete journeys in the current browser using local storage.
- API health endpoint and automated tests.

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

- `OPENAI_API_KEY` — optional; enables AI itinerary generation.
- `OPENAI_MODEL` — optional; defaults to `gpt-4o-mini`.
- `OPENAI_TIMEOUT_SECONDS` — optional; defaults to 25 seconds.
- `NOMINATIM_URL` and `OVERPASS_URL` — optional provider endpoints, allowing the geodata services to be switched without changing application code.
- `GOOGLE_MAPS_API_KEY` — optional browser-restricted Maps Embed API key. Enable Maps Embed API, restrict the key to your production HTTP referrers and required API, and review billing before enabling.
- `ROAM_TILE_URL` — optional fallback Leaflet tile-layer override.

Never commit API keys or secrets.

## Google Maps setup

Set `GOOGLE_MAPS_API_KEY` in Render. The key is sent to the browser for the Maps Embed API, so it must be restricted by HTTP referrer and API. Google Maps Platform may require billing; review current pricing and quotas before activation. Without a key, the existing Leaflet map remains available. Google Maps displays the selected destination; nearby-place discovery and routing still use their separately configured data providers.

Official setup and security references: [Maps Embed API](https://developers.google.com/maps/documentation/embed/get-started), [API security best practices](https://developers.google.com/maps/api-security-best-practices), [pricing](https://developers.google.com/maps/billing-and-pricing).

## Health and readiness

- `GET /health` — process health.
- `GET /ready` — provider configuration flags without returning secret values.
- `GET /api/maps/config` — map provider and browser-restricted Maps key.

## API

### `GET /api/destinations?q=Kyoto%2C%20Japan`

Searches destination names and returns candidate coordinates and labels. This is an explicit, user-submitted search; the app does not issue autocomplete requests.

### `GET /api/places?lat=35.01&lon=135.76&radius=3500&category=food`

Returns mapped places near the chosen coordinate. Supported categories: `all`, `attractions`, `food`, `nature`, `culture`, `stay`. Radius is limited to 500–8,000 metres.

### `POST /itinerary`

```json
{"destination":"Kyoto, Japan","days":3,"interests":"food, history, nature"}
```

### `GET /health`

Returns service status and application version.

## Data providers and important limitations

- Destination lookup: [Nominatim](https://nominatim.openstreetmap.org/), subject to the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/). The public service permits at most one request per second across the whole application, requires an identifying User-Agent, and does not permit autocomplete. This app uses explicit searches, a server-side throttle and a short-lived in-process cache. The in-process guard is suitable only for the current single-instance deployment; multiple instances require shared rate limiting and caching or a commercial/self-hosted provider.
- Nearby place data: [OpenStreetMap via Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API). Public Overpass servers are shared community infrastructure and may be slow or unavailable. Results depend on local map completeness.
- Map tiles: the default dark basemap is CARTO with OpenStreetMap attribution; `ROAM_TILE_URL` can override it. Review the [CARTO basemap terms](https://carto.com/basemaps/) and the relevant [OpenStreetMap tile usage policy](https://operations.osmfoundation.org/policies/tiles/) for any OSM-hosted tile configuration. Tiles are loaded for normal interactive viewing only; the app does not prefetch or offer offline tile downloads. For significant production traffic, choose a hosted tile provider with an appropriate service plan.
- Place photography: the browser searches [Wikimedia Commons](https://commons.wikimedia.org/) for a matching image. Search coverage and relevance vary by place; images are optional, and the app displays creator/license/source details when an image is returned. Verify the individual file page and license before reusing images outside the app.
- AI-generated suggestions are not live venue verification. Confirm opening hours, prices, availability, access and local conditions directly before travelling.

## Saved journey storage

Saved journeys currently use browser local storage. They remain available in the same browser profile on the same device, but are not synced across devices or user accounts. Clearing browser storage removes them. Cloud-synced journeys require a persistent database, authentication, account controls and a privacy/data-retention design; these are not represented as implemented in this version.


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

- `POST /api/route` — accepts 2–10 ordered waypoints and returns a driving route, GeoJSON geometry, distance, estimated duration and route steps.
- `OSRM_BASE_URL` — optional routing server base URL; defaults to the public OSRM demo endpoint for development/testing.

The default OSRM demo service is best-effort public infrastructure, not a production SLA. It has usage restrictions and may be rate-limited or unavailable. For a commercial or high-traffic deployment, configure a routing provider or self-hosted OSRM instance with an appropriate service commitment. Route estimates do not account for live traffic and must not replace road signs or local travel guidance.

## Tests

```bash
python -m pip install pytest
python -m pytest -q
```

Public Nominatim, Overpass and OSRM endpoints remain best-effort shared/demo infrastructure, not a production SLA. Configure suitable providers, shared caching/rate limiting, monitoring and backups before scaling. Cloud journeys remain disabled until a dedicated Supabase project is configured. AI generation uses the deterministic fallback until an OpenAI key is configured.

## License

MIT
