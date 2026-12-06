# Roam — AI Travel Companion

A FastAPI travel-planning app with real-world destination discovery, an interactive OpenStreetMap view, AI-assisted itineraries, and browser-local saved journeys.

## Current capabilities

- Destination search through OpenStreetMap Nominatim.
- Nearby place discovery from OpenStreetMap via Overpass, with filters for attractions, food, nature, culture and stays.
- Interactive Leaflet map with place markers and popups.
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
- `ROAM_TILE_URL` — optional browser configuration override for the Leaflet tile layer (defaults to the standard OpenStreetMap tile endpoint).

Never commit API keys or secrets.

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
- Map tiles: [OpenStreetMap standard tiles](https://operations.osmfoundation.org/policies/tiles/). Attribution is displayed on the map. Tiles are loaded for normal interactive viewing only; the app does not prefetch or offer offline tile downloads. For significant production traffic, choose a hosted tile provider with an appropriate service plan.
- AI-generated suggestions are not live venue verification. Confirm opening hours, prices, availability, access and local conditions directly before travelling.

## Saved journey storage

Saved journeys currently use browser local storage. They remain available in the same browser profile on the same device, but are not synced across devices or user accounts. Clearing browser storage removes them. Cloud-synced journeys require a persistent database, authentication, account controls and a privacy/data-retention design; these are not represented as implemented in this version.

## Tests

```bash
python -m pip install pytest
python -m pytest -q
```

## License

MIT
