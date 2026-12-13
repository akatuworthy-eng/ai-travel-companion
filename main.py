"""AI Travel Companion: destination discovery, map data and itinerary planning."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import time
import uuid
from typing import Literal
from urllib.parse import quote

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from rate_limit import consume_distributed_limit, rate_limit_policy, request_subject, RateLimitUnavailable
from providers import router as providers_router, geo_router, ai_router
from cloud import router as cloud_router
from features import router as features_router
from travel import router as travel_router
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, field_validator

load_dotenv()
logger = logging.getLogger("ai_travel_companion")
APP_VERSION = "3.3.0"
SENTRY_DSN = os.getenv("SENTRY_DSN", "").strip()
if SENTRY_DSN:
    import sentry_sdk

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=os.getenv("SENTRY_ENVIRONMENT", "production"),
        release=os.getenv("RENDER_GIT_COMMIT") or APP_VERSION,
        traces_sample_rate=max(0.0, min(1.0, float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0")))),
        data_collection={
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_headers": {"request": {"mode": "off"}},
            "http_bodies": [],
            "url_query_params": {"mode": "off"},
            "gen_ai": {"inputs": False, "outputs": False},
            "mcp": {"inputs": False, "outputs": False},
            "stack_frame_variables": False,
            "database_query_data": False,
            "queues": False,
        },
    )
AI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
AI_TIMEOUT_SECONDS = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "25"))
OSM_USER_AGENT = "AITravelCompanion/2.0 (https://github.com/akatuworthy-eng/ai-travel-companion)"
NOMINATIM_URL = os.getenv("NOMINATIM_URL", "https://nominatim.openstreetmap.org/search")
OVERPASS_URL = os.getenv("OVERPASS_URL", "https://overpass-api.de/api/interpreter")

app = FastAPI(
    title="AI Travel Companion",
    description="Discover real places, save journeys to your account, and plan road routes.",
    version=APP_VERSION,
)

@app.middleware("http")
async def add_security_headers(request, call_next):
    started = time.perf_counter()
    request_id = request.headers.get("rndr-id") or uuid.uuid4().hex[:16]
    cf_ray = request.headers.get("cf-ray", "")[:80]
    request.state.request_id = request_id
    rate_headers = {}
    rate_degraded = False
    policy = rate_limit_policy(request.url.path)

    try:
        if policy:
            bucket, limit, window_seconds = policy
            subject = request_subject(
                request.headers,
                request.client.host if request.client else None,
            )
            try:
                rate_result = await consume_distributed_limit(
                    bucket, subject, limit, window_seconds
                )
                if rate_result is not None:
                    rate_headers = {
                        "RateLimit-Limit": str(rate_result["limit"]),
                        "RateLimit-Remaining": str(rate_result["remaining"]),
                        "RateLimit-Reset": str(rate_result["reset_at"]),
                    }
                    if not rate_result["allowed"]:
                        retry_after = max(1, int(rate_result.get("retry_after", 1)))
                        response = JSONResponse(
                            {"detail": "Too many requests. Please wait before trying again."},
                            status_code=429,
                            headers={**rate_headers, "Retry-After": str(retry_after)},
                        )
                    else:
                        response = await call_next(request)
                else:
                    rate_degraded = True
                    response = await call_next(request)
            except RateLimitUnavailable:
                # Keep read-only travel discovery available during a Supabase
                # outage, but make the degraded protection visible in logs.
                rate_degraded = True
                logger.exception(
                    "distributed_rate_limit_unavailable request_id=%s cf_ray=%s bucket=%s",
                    request_id,
                    cf_ray,
                    bucket,
                )
                response = await call_next(request)
        else:
            response = await call_next(request)
    except Exception:
        logger.exception(
            "http_request_failed request_id=%s cf_ray=%s method=%s path=%s",
            request_id,
            cf_ray,
            request.method,
            request.url.path,
        )
        raise

    response.headers["X-Request-ID"] = request_id
    if cf_ray:
        response.headers["CF-Ray"] = cf_ray
    response.headers.update(rate_headers)
    if rate_degraded:
        response.headers["X-RateLimit-Degraded"] = "true"
    logger.info(
        "http_request method=%s path=%s status=%s duration_ms=%s request_id=%s cf_ray=%s",
        request.method,
        request.url.path,
        response.status_code,
        round((time.perf_counter() - started) * 1000),
        request_id,
        cf_ray,
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self)")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
    if request.url.scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith(("/api/auth/", "/api/journeys", "/api/travel-data", "/api/account-data", "/api/cloud/config", "/api/shared-trip", "/api/shared-trips")):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    return response


app.include_router(providers_router)
if os.getenv('GEOAPIFY_API_KEY', '').strip():
    app.include_router(geo_router)
if (os.getenv('GROQ_API_KEY') or os.getenv('GROQ_API_JEY') or '').strip():
    app.include_router(ai_router)
app.include_router(cloud_router)
app.include_router(features_router)
app.include_router(travel_router)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")


@app.get("/service-worker.js", include_in_schema=False)
async def service_worker() -> FileResponse:
    return FileResponse(
        os.path.join(os.path.dirname(__file__), "static", "service-worker.js"),
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/"},
    )


class ItineraryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    destination: str = Field(min_length=2, max_length=120)
    days: int = Field(default=3, ge=1, le=30)
    interests: str = Field(default="general", min_length=1, max_length=200)

    @field_validator("destination", "interests")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("This field must not be blank.")
        return value


class ItineraryResponse(BaseModel):
    itinerary: str
    source: Literal["ai", "fallback"]
    destination: str
    days: int


ACTIVITY_BANK = {
    "food": ["Explore a local market and sample regional food", "Join a food walk focused on local specialties", "Try a cooking class with a local instructor", "Choose a restaurant for regional dishes", "Visit an independent cafe or bakery"],
    "nature": ["Walk a well-marked scenic trail", "Visit a nature reserve or botanical garden", "Spend time in a major city park", "Explore a nearby waterfront route", "Take a guided nature walk"],
    "history": ["Visit a local history museum", "Explore a historic district on a guided walk", "Learn about local heritage at a cultural centre", "Visit a landmark or historic place", "Explore architecture from different periods"],
    "shopping": ["Browse a local craft and artisan market", "Explore independent shops in a central district", "Visit a market known for regional products", "Look for locally made souvenirs", "Explore a design or arts district"],
    "culture": ["Visit a local art gallery", "Explore a cultural centre or community museum", "Attend a public cultural performance if available", "Discover a creative neighbourhood", "Explore public art and notable architecture"],
    "generic": ["Explore a central neighbourhood at a relaxed pace", "Visit a major public landmark", "Take a break at a local cafe", "Explore a public park or garden", "Discover a neighbourhood on a self-guided walk"],
}
INTEREST_MAP = {
    "food": ("food", "cuisine", "culinary", "eat", "dining", "restaurant", "cooking"),
    "nature": ("nature", "hiking", "outdoors", "park", "garden", "beach", "mountain", "wildlife"),
    "history": ("history", "historical", "museum", "heritage", "ancient", "architecture"),
    "shopping": ("shopping", "market", "bazaar", "souvenir", "boutique", "artisan"),
    "culture": ("culture", "art", "music", "festival", "theatre", "theater", "local life"),
}


def _match_interests(interests: str) -> list[str]:
    terms = [part.strip().casefold() for part in interests.split(",") if part.strip()]
    tags = [tag for tag, synonyms in INTEREST_MAP.items() if any(term == synonym or synonym in term for term in terms for synonym in synonyms)]
    return tags or ["generic"]


def _generate_itinerary(destination: str, days: int, interests: str) -> str:
    pool: list[str] = []
    for tag in _match_interests(interests):
        pool.extend(ACTIVITY_BANK[tag])
    pool.extend(ACTIVITY_BANK["generic"])
    seed_text = f"{destination.casefold()}|{days}|{interests.casefold()}".encode()
    seed = int.from_bytes(hashlib.sha256(seed_text).digest()[:8], "big")
    random.Random(seed).shuffle(pool)
    lines = [f"Travel Itinerary for {destination} ({days} days)", ""]
    for day in range(1, days + 1):
        offset = (day - 1) * 3
        lines.extend([f"Day {day}", f"  Morning:   {pool[offset % len(pool)]}", f"  Afternoon: {pool[(offset + 1) % len(pool)]}", f"  Evening:   {pool[(offset + 2) % len(pool)]}", ""])
    lines.append("Planning note: This is a general draft, not verified local advice. Confirm opening hours, availability, transport and local conditions before visiting.")
    return "\n".join(lines)


async def _llm_itinerary(destination: str, days: int, interests: str) -> str | None:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        async with AsyncOpenAI(api_key=api_key, timeout=AI_TIMEOUT_SECONDS, max_retries=1) as client:
            response = await client.chat.completions.create(
                model=AI_MODEL,
                messages=[
                    {"role": "system", "content": "You are a careful travel-planning assistant. Create practical suggestions, distinguish suggestions from verified facts, never invent current opening hours, prices, availability or safety conditions. Organize the plan by day with morning, afternoon and evening. Encourage users to verify time-sensitive details."},
                    {"role": "user", "content": f"Plan {days} days in {destination}. Interests: {interests}. Keep the pace realistic, include breaks, and do not claim that venues or events are currently open or available unless verified."},
                ],
                temperature=0.5,
                max_tokens=1800,
            )
        content = response.choices[0].message.content
        return content.strip() if content and content.strip() else None
    except Exception:
        logger.exception("AI itinerary generation failed; using fallback.")
        return None


# Small in-process cache and throttle are deliberate safeguards for the public OSM endpoints.
# For multiple production instances, replace these with shared Redis caching/rate limiting.
_geo_cache: dict[str, tuple[float, object]] = {}
_last_nominatim_request = 0.0
_nominatim_lock = __import__("asyncio").Lock()


async def _cached_json(key: str, ttl: int, fetch):
    cached = _geo_cache.get(key)
    now = time.monotonic()
    if cached and cached[0] > now:
        return cached[1]
    value = await fetch()
    _geo_cache[key] = (now + ttl, value)
    if len(_geo_cache) > 400:
        for old_key, (expires, _) in list(_geo_cache.items()):
            if expires <= now:
                _geo_cache.pop(old_key, None)
    return value


async def _nominatim_search(query: str) -> list[dict]:
    global _last_nominatim_request
    cache_key = "geo:" + query.casefold().strip()

    async def fetch():
        global _last_nominatim_request
        async with _nominatim_lock:
            wait = 1.05 - (time.monotonic() - _last_nominatim_request)
            if wait > 0:
                await __import__("asyncio").sleep(wait)
            async with httpx.AsyncClient(timeout=12, headers={"User-Agent": OSM_USER_AGENT}) as client:
                _last_nominatim_request = time.monotonic()
                response = await client.get(NOMINATIM_URL, params={"q": query, "format": "jsonv2", "addressdetails": 1, "limit": 5})
                response.raise_for_status()
                return response.json()
    try:
        return await _cached_json(cache_key, 3600, fetch)
    except (httpx.HTTPError, ValueError):
        logger.exception("Destination geocoding provider failed")
        raise HTTPException(status_code=503, detail="Destination search is temporarily unavailable. Please try again shortly.")


PLACE_FILTERS = {
    "all": '["tourism"~"attraction|museum|gallery|viewpoint|artwork|zoo|theme_park"]',
    "attractions": '["tourism"~"attraction|museum|gallery|viewpoint|artwork|zoo|theme_park"]',
    "food": '["amenity"~"restaurant|cafe|food_court"]',
    "nature": '["leisure"~"park|garden|nature_reserve"]',
    "culture": '["tourism"~"museum|gallery"]',
    "stay": '["tourism"~"hotel|hostel|guest_house"]',
}


async def _nearby_places(lat: float, lon: float, radius: int, category: str) -> list[dict]:
    cache_key = f"places:{lat:.3f}:{lon:.3f}:{radius}:{category}"

    async def fetch():
        tag_filter = PLACE_FILTERS[category]
        query = f'[out:json][timeout:20];(node(around:{radius},{lat},{lon}){tag_filter};way(around:{radius},{lat},{lon}){tag_filter};relation(around:{radius},{lat},{lon}){tag_filter};);out center tags 60;'
        async with httpx.AsyncClient(timeout=25, headers={"User-Agent": OSM_USER_AGENT}) as client:
            response = await client.post(OVERPASS_URL, data={"data": query})
            response.raise_for_status()
            payload = response.json()
        results = []
        for item in payload.get("elements", []):
            tags = item.get("tags") or {}
            name = tags.get("name") or tags.get("name:en")
            point = item.get("center") or item
            if not name or point.get("lat") is None or point.get("lon") is None:
                continue
            results.append({
                "id": f"osm-{item.get('type')}-{item.get('id')}",
                "name": name,
                "lat": float(point["lat"]),
                "lon": float(point["lon"]),
                "category": tags.get("tourism") or tags.get("amenity") or tags.get("leisure") or "place",
                "address": ", ".join(filter(None, [tags.get("addr:street"), tags.get("addr:city")])),
                "website": tags.get("website"),
                "opening_hours": tags.get("opening_hours"),
                "phone": tags.get("phone"),
                "wheelchair": tags.get("wheelchair"),
                "source": "OpenStreetMap",
            })
        return results
    try:
        return await _cached_json(cache_key, 1200, fetch)
    except (httpx.HTTPError, ValueError):
        logger.exception("Nearby places provider failed")
        raise HTTPException(status_code=503, detail="Live place data is temporarily unavailable. Please try again shortly.")


def _render_roam_page(page: str) -> str:
    tile_url = os.getenv('ROAM_TILE_URL', '').strip()
    if not tile_url and os.getenv('GEOAPIFY_API_KEY', '').strip():
        tile_url = '/api/tiles/{z}/{x}/{y}.png'
    html = FORM_HTML.replace('__ROAM_TILE_URL__', json.dumps(tile_url))
    html = html.replace('<body><div class="app">', f'<body data-page="{page}"><div class="app">')
    html = html.replace('</head>', '<link rel="manifest" href="/static/manifest.webmanifest"><link rel="icon" href="/static/roam-icon.svg" type="image/svg+xml"><link rel="stylesheet" href="/static/roam.css?v=1"><link rel="stylesheet" href="/static/roam-next.css?v=1"><link rel="stylesheet" href="/static/route-planner.css?v=1"><link rel="stylesheet" href="/static/multipage.css?v=1"><link rel="stylesheet" href="/static/product-suite.css?v=1"><link rel="stylesheet" href="/static/destination-guide.css?v=1"><link rel="stylesheet" href="/static/map-experience.css?v=1"></head>')
    return html.replace('</body>', '<script src="/static/cloud.js" defer></script><script src="/static/atlas.js" defer></script><script src="/static/route-planner.js?v=1" defer></script><script src="/static/roam.js?v=1" defer></script><script src="/static/roam-next.js?v=1" defer></script><script src="/static/multipage.js?v=1" defer></script><script src="/static/product-suite.js?v=1" defer></script><script src="/static/destination-guide.js?v=1" defer></script><script src="/static/map-experience.js?v=1" defer></script></body>')


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def index() -> str:
    return _render_roam_page("home")


@app.get("/explore", response_class=HTMLResponse, include_in_schema=False)
async def explore_page() -> str:
    return _render_roam_page("explore")


@app.get("/plan", response_class=HTMLResponse, include_in_schema=False)
async def plan_page() -> str:
    return _render_roam_page("plan")


@app.get("/trips", response_class=HTMLResponse, include_in_schema=False)
async def trips_page() -> str:
    return _render_roam_page("trips")


@app.get("/assistant", response_class=HTMLResponse, include_in_schema=False)
async def assistant_page() -> str:
    return _render_roam_page("assistant")


@app.get("/profile", response_class=HTMLResponse, include_in_schema=False)
async def profile_page() -> str:
    return _render_roam_page("profile")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": APP_VERSION}


@app.get("/health/ready")
async def readiness() -> dict[str, Any]:
    """Report application readiness and optional integration configuration."""
    return {
        "status": "ready",
        "version": APP_VERSION,
        "integrations": {
            "geoapify": bool(os.getenv("GEOAPIFY_API_KEY", "").strip()),
            "groq": bool((os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API_JEY") or "").strip()),
            "supabase": bool(os.getenv("SUPABASE_URL", "").strip() and (os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY") or "").strip()),
            "distributed_rate_limiting": bool(os.getenv("ROAM_RATE_LIMIT_SECRET", "").strip() and os.getenv("SUPABASE_URL", "").strip()), 
            "error_monitoring": bool(os.getenv("SENTRY_DSN", "").strip()),
        },
        "note": "Configured credentials do not prove that external providers are reachable or that credentials are valid.",
    }


@app.get("/api/destinations")
async def search_destinations(q: str = Query(min_length=2, max_length=120)) -> dict:
    results = await _nominatim_search(q)
    return {
        "results": [
            {"name": item.get("name") or item.get("display_name", "").split(",")[0],
             "label": item.get("display_name", ""),
             "lat": float(item["lat"]), "lon": float(item["lon"]),
             "type": item.get("type", "place"),
             "country": (item.get("address") or {}).get("country", "")}
            for item in results if item.get("lat") and item.get("lon")
        ],
        "source": "OpenStreetMap Nominatim",
    }


@app.get("/api/places")
async def search_places(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    radius: int = Query(default=3500, ge=500, le=8000),
    category: Literal["all", "attractions", "food", "nature", "culture", "stay"] = "all",
) -> dict:
    results = await _nearby_places(lat, lon, radius, category)
    return {"results": results, "count": len(results), "source": "OpenStreetMap"}



async def _destination_guide(lat: float, lon: float, name: str) -> dict:
    cache_key = f"destination-guide:{lat:.3f}:{lon:.3f}:{name.casefold()}"
    async def fetch():
        async with httpx.AsyncClient(timeout=12, headers={"User-Agent": OSM_USER_AGENT}) as client:
            geo = await client.get("https://en.wikipedia.org/w/api.php", params={
                "action": "query", "list": "geosearch", "gscoord": f"{lat}|{lon}",
                "gsradius": 10000, "gslimit": 8, "format": "json",
            })
            geo.raise_for_status()
            pages = (geo.json().get("query") or {}).get("geosearch") or []
            if not pages:
                return {"found": False, "source": "Wikimedia Wikipedia"}
            wanted = name.casefold().strip()
            page = next((p for p in pages if str(p.get("title", "")).casefold() == wanted), pages[0])
            title = str(page.get("title") or "")
            if not title:
                return {"found": False, "source": "Wikimedia Wikipedia"}
            response = await client.get("https://en.wikipedia.org/api/rest_v1/page/summary/" + quote(title, safe=""))
            response.raise_for_status()
            summary = response.json()
            return {
                "found": bool(summary.get("extract")),
                "title": summary.get("title") or title,
                "description": summary.get("description") or "",
                "summary": summary.get("extract") or "",
                "image": (summary.get("thumbnail") or {}).get("source"),
                "url": ((summary.get("content_urls") or {}).get("desktop") or {}).get("page"),
                "source": "Wikimedia Wikipedia",
                "notice": "Background information only. Confirm current opening hours, prices, entry rules and local conditions with official sources.",
            }
    return await _cached_json(cache_key, 21600, fetch)


@app.get("/api/destination-guide")
async def destination_guide(
    name: str = Query(min_length=2, max_length=120),
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
) -> dict:
    try:
        return await _destination_guide(lat, lon, name.strip())
    except (httpx.HTTPError, ValueError):
        logger.exception("Destination guide provider failed")
        raise HTTPException(status_code=503, detail="Destination background information is temporarily unavailable.")


@app.post("/itinerary", response_model=ItineraryResponse)
async def itinerary(payload: ItineraryRequest) -> ItineraryResponse:
    destination, interests = payload.destination.strip(), payload.interests.strip()
    ai_plan = await _llm_itinerary(destination, payload.days, interests)
    if ai_plan:
        return ItineraryResponse(itinerary=ai_plan, source="ai", destination=destination, days=payload.days)
    return ItineraryResponse(itinerary=_generate_itinerary(destination, payload.days, interests), source="fallback", destination=destination, days=payload.days)


FORM_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#123f2d"><title>Roam — Find Your Somewhere</title>
<link rel="preconnect" href="https://unpkg.com"><link rel="preconnect" href="https://basemaps.cartocdn.com">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&family=Space+Grotesk:wght@400;500;600;700&display=swap');
:root{color-scheme:dark;--bg:#080d18;--bg2:#0c1423;--panel:rgba(16,27,46,.78);--panel-solid:#101b2e;--panel2:#16243a;--line:rgba(154,181,220,.14);--line-strong:rgba(154,181,220,.24);--text:#f4f7ff;--muted:#91a0b8;--muted2:#6f809b;--mint:#77f2d0;--lime:#c4ff74;--blue:#75a9ff;--violet:#a78bfa;--coral:#ff9c91;--shadow:0 26px 80px #02061188;font-family:'DM Sans',sans-serif}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;background:radial-gradient(ellipse at 12% -10%,#235f8250,transparent 36%),radial-gradient(ellipse at 90% 12%,#6244a32b,transparent 32%),linear-gradient(145deg,#080d18 0%,#0a1220 48%,#0a1020 100%);color:var(--text);min-height:100vh}
body:before{content:"";position:fixed;inset:0;pointer-events:none;opacity:.15;background-image:linear-gradient(rgba(255,255,255,.025) 1px,transparent 1px),linear-gradient(90deg,rgba(255,255,255,.025) 1px,transparent 1px);background-size:44px 44px;mask-image:linear-gradient(to bottom,#000,transparent 80%);z-index:-1}
button,input,select{font:inherit}button{cursor:pointer}button:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid var(--mint);outline-offset:3px}
.app{display:grid;grid-template-columns:258px minmax(0,1fr);min-height:100vh}.sidebar{position:sticky;top:0;height:100vh;border-right:1px solid var(--line);padding:28px 18px 22px;display:flex;flex-direction:column;gap:34px;background:rgba(7,13,25,.76);backdrop-filter:blur(24px);-webkit-backdrop-filter:blur(24px);z-index:200}
.brand{display:flex;align-items:center;gap:12px;padding:0 9px}.brand-mark{width:40px;height:40px;border-radius:14px;background:linear-gradient(140deg,#79f4d2,#baff79 70%);display:grid;place-items:center;color:#0c1c22;font-weight:900;font-size:22px;box-shadow:0 0 30px #83f4ca42}.brand strong{font:800 22px 'Space Grotesk';letter-spacing:-1px}.brand small{display:block;color:#7f93ae;font-size:9px;letter-spacing:2.4px;text-transform:uppercase;margin-top:2px}
.nav-label{color:#5e718d;font-size:9px;font-weight:800;letter-spacing:2px;text-transform:uppercase;padding:0 12px;margin-bottom:10px}.nav{display:grid;gap:7px}.nav button{border:1px solid transparent;background:transparent;color:#91a2bd;text-align:left;padding:13px 14px;border-radius:13px;display:flex;gap:13px;align-items:center;font-weight:600;font-size:13px;transition:.22s}.nav button:hover,.nav button.active{background:linear-gradient(110deg,#173b3caa,#1b2946aa);border-color:#8beed32b;color:#d9fff4;box-shadow:inset 3px 0 0 var(--mint)}.nav-icon{width:19px;text-align:center;font-size:17px;color:var(--mint)}
.sidebar-bottom{margin-top:auto;border:1px solid #8cebd329;border-radius:18px;padding:17px;background:radial-gradient(circle at 100% 0%,#76e7c42b,transparent 45%),linear-gradient(145deg,#172c3b,#111d30);position:relative;overflow:hidden}.sidebar-bottom:after{content:"✦";position:absolute;right:14px;top:10px;color:#b5f9df;font-size:28px;opacity:.45}.sidebar-bottom strong{font:700 13px 'Space Grotesk'}.sidebar-bottom p{font-size:11px;color:#9fb4c7;line-height:1.7;margin:8px 0 0}
main{min-width:0;padding:26px clamp(18px,3.2vw,52px) 54px;max-width:1760px;width:100%;margin:auto}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:36px}.crumb{color:#7486a2;font-size:11px;letter-spacing:.3px}.crumb span{padding:0 8px;color:#465875}.top-actions{display:flex;gap:10px;align-items:center}.pill{border:1px solid var(--line);background:#111d30ad;color:#b8c7dc;padding:9px 14px;border-radius:999px;font-size:11px;backdrop-filter:blur(12px)}.avatar{width:36px;height:36px;border-radius:50%;background:linear-gradient(135deg,#a7a0ff,#79f0d2);color:#10192a;display:grid;place-items:center;font-weight:900;box-shadow:0 0 24px #8eead52b}
.hero{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;margin-bottom:24px}.eyebrow{display:flex;align-items:center;gap:8px;color:var(--mint);text-transform:uppercase;letter-spacing:2.4px;font-size:9px;font-weight:800}.eyebrow:before{content:"";width:18px;height:1px;background:var(--mint);box-shadow:0 0 12px var(--mint)}.hero h1{font:700 clamp(34px,4.3vw,56px)/1.02 'Space Grotesk';letter-spacing:-2.8px;margin:13px 0 10px}.hero h1 span{background:linear-gradient(95deg,#f7fbff 12%,#9af1d7 48%,#a9a1ff 90%);-webkit-background-clip:text;background-clip:text;color:transparent}.hero p{color:#95a5bd;margin:0;font-size:13px;line-height:1.65}.hero-stat{padding:13px 18px;border:1px solid #8debd329;border-radius:16px;background:linear-gradient(140deg,#163d3b88,#15243a99);color:#8fa7b9;font-size:10px;min-width:130px;box-shadow:0 12px 36px #02081766}.hero-stat b{color:var(--mint);font:700 24px 'Space Grotesk';display:block;letter-spacing:-1px}
.search-panel{display:flex;gap:10px;margin-bottom:22px;padding:9px;background:rgba(15,27,46,.78);border:1px solid var(--line-strong);border-radius:18px;box-shadow:0 14px 45px #02081777,inset 0 1px #ffffff0b;backdrop-filter:blur(18px)}.search-panel>span{color:var(--mint);padding:9px 12px;font-size:18px}.search-panel input{min-width:0;flex:1;border:0;background:transparent;color:var(--text);padding:8px 5px;font-size:13px}.search-panel input::placeholder{color:#71829c}.primary{border:1px solid #d5ffe34a;border-radius:12px;padding:12px 18px;background:linear-gradient(115deg,#8df2d5,#c8ff82);color:#10231f;font-weight:800;font-size:11px;white-space:nowrap;box-shadow:0 8px 25px #8beac52a;transition:transform .2s,box-shadow .2s,filter .2s}.primary:hover{filter:brightness(1.06);transform:translateY(-2px);box-shadow:0 12px 32px #8beac54a}.primary:disabled{opacity:.55;cursor:wait;transform:none}
.workspace{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(310px,.84fr);gap:18px;align-items:stretch}.map-card,.panel{background:var(--panel);border:1px solid var(--line);border-radius:22px;overflow:hidden;box-shadow:var(--shadow);backdrop-filter:blur(20px);-webkit-backdrop-filter:blur(20px)}.map-card{position:relative}.map-head{padding:18px 20px;display:flex;align-items:center;justify-content:space-between;gap:12px;background:linear-gradient(100deg,#14243b,#111d30)}.map-head strong,.panel-head strong{font:700 14px 'Space Grotesk';letter-spacing:-.2px}.map-head span{font-size:9px;color:#8fa5bd;letter-spacing:1.5px}.map-head>div>span{display:inline-block;margin-top:5px;font-size:10px;letter-spacing:0;color:#8498b4}.map-stage{position:relative;isolation:isolate}#map{height:530px;background:radial-gradient(circle at center,#21364b,#101b2b)}.leaflet-container{font-family:'DM Sans',sans-serif;background:#111d2b}.leaflet-popup-content-wrapper,.leaflet-popup-tip{background:#132238;color:#edf5ff;border:1px solid #8debd344;box-shadow:0 12px 32px #020817aa}.leaflet-popup-content{font-size:12px;line-height:1.6}.leaflet-popup-content a{color:var(--mint)}.leaflet-control-attribution{font-size:8px!important;background:#0c1726cc!important;color:#90a4bc!important}.leaflet-control-attribution a{color:#a9eedc!important}.leaflet-bar a{background:#14243a!important;color:#d9fff4!important;border-color:#ffffff1a!important}.leaflet-bar a:hover{background:#203957!important}
.map-overlay{position:absolute;z-index:500;top:16px;left:16px;display:flex;gap:8px;pointer-events:none}.map-chip{border:1px solid #ffffff26;border-radius:999px;padding:8px 11px;background:#0b1728c9;color:#d5e5f4;font-size:9px;letter-spacing:.5px;backdrop-filter:blur(14px);box-shadow:0 8px 24px #02081766}.map-chip i{display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--mint);margin-right:6px;box-shadow:0 0 10px var(--mint)}
.map-foot{padding:12px 17px;display:flex;justify-content:space-between;gap:10px;color:#8294ad;font-size:9px;border-top:1px solid var(--line);background:#101b2d}.map-foot a{color:var(--mint)}
.side-stack{display:flex;flex-direction:column;gap:16px;min-width:0}.panel{padding:17px}.panel-head{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:14px}.panel-head button{border:0;background:none;color:var(--mint);font-size:10px}.panel-head>span{font-size:9px!important;color:#8294ad!important;letter-spacing:1px}
.filters{display:flex;gap:6px;overflow:auto;padding-bottom:8px;scrollbar-width:thin;scrollbar-color:#36506b transparent}.filter{border:1px solid var(--line);background:#0d192b;color:#91a4bd;border-radius:999px;padding:7px 10px;font-size:9px;white-space:nowrap;transition:.2s}.filter:hover{border-color:#75f0cf66;color:#d5fff2}.filter.active{background:linear-gradient(110deg,#17443f,#243b3a);border-color:#75f0cf66;color:#baffdf;box-shadow:0 0 18px #6debc51b}
.place-list{display:grid;gap:8px;max-height:265px;overflow:auto;padding-right:3px;scrollbar-width:thin;scrollbar-color:#354c69 transparent}.place{display:flex;gap:10px;padding:10px;border:1px solid #ffffff0b;border-radius:13px;background:linear-gradient(100deg,#ffffff06,#ffffff02);cursor:pointer;transition:.2s}.place:hover{border-color:#7cebd14d;background:#183344;transform:translateX(2px)}.place-pin{width:36px;height:36px;flex:none;border-radius:12px;background:linear-gradient(145deg,#234f4b,#273c61);display:grid;place-items:center;color:var(--mint);font-size:15px;box-shadow:inset 0 1px #ffffff22}.place-info{min-width:0}.place-info strong{display:block;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.place-info small{display:block;color:#8a9cb5;font-size:9px;margin-top:5px}.place-add{margin-left:auto;align-self:center;color:var(--mint);font-size:17px}
.trip-form{display:grid;gap:10px}.field label{display:block;color:#9bacc3;font-size:9px;letter-spacing:1.2px;margin-bottom:7px}.field input,.field select{width:100%;background:#0b1728;border:1px solid var(--line-strong);border-radius:11px;padding:11px;color:var(--text);font-size:11px}.field input:focus,.field select:focus{border-color:#78eed0}.two{display:grid;grid-template-columns:1fr 1fr;gap:9px}
.saved{display:grid;gap:8px;max-height:180px;overflow:auto}.saved-item{display:flex;align-items:center;gap:9px;padding:9px;border:1px solid var(--line);border-radius:12px;background:#ffffff04}.saved-item div{min-width:0;flex:1}.saved-item strong{font-size:10px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.saved-item small{font-size:9px;color:#8294ad}.saved-item button{border:0;background:none;color:var(--mint);font-size:10px}
.results-section{margin-top:26px;padding:20px 22px;border:1px solid var(--line);border-radius:20px;background:linear-gradient(110deg,#13243a99,#111a2c99)}.section-title{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:9px}.section-title h2{font:700 18px 'Space Grotesk';margin:0;letter-spacing:-.5px}.section-title span{font-size:9px;color:var(--mint);letter-spacing:1px}.results-section>p{color:#91a3bb!important;font-size:11px!important;line-height:1.9!important}.results-section a{color:var(--mint)!important}
.trip-output{margin-top:14px;padding:16px;border-radius:14px;background:#0a1526;border:1px solid #8debd329;white-space:pre-wrap;font-size:11px;line-height:1.85;color:#d4e5f3;max-height:300px;overflow:auto}
.toast{position:fixed;bottom:24px;right:24px;background:linear-gradient(110deg,#91f2d6,#c7ff7c);color:#10231e;padding:13px 17px;border-radius:13px;font-size:11px;font-weight:800;box-shadow:0 14px 38px #02081799;z-index:2000;opacity:0;transform:translateY(12px);transition:.25s;pointer-events:none}.toast.show{opacity:1;transform:translateY(0)}
.empty{color:#879ab4;font-size:10px;padding:16px;text-align:center;line-height:1.7}.mobile-brand{display:none}
.roam-marker{width:34px;height:34px;border:2px solid #b8ffe7;border-radius:50% 50% 50% 8px;transform:rotate(-45deg);background:linear-gradient(145deg,#7af0d2,#7b9dff);box-shadow:0 0 0 5px #8af1d126,0 6px 20px #02081799;display:grid;place-items:center}.roam-marker span{transform:rotate(45deg);font-size:14px;line-height:1;color:#10231f}.leaflet-marker-icon{filter:drop-shadow(0 4px 8px #02081799)}
@media(max-width:1180px){.workspace{grid-template-columns:minmax(0,1.25fr) minmax(290px,.9fr)}#map{height:470px}}
@media(max-width:980px){.app{grid-template-columns:78px minmax(0,1fr)}.sidebar{padding:24px 12px;align-items:center}.brand{padding:0}.brand>div:last-child,.sidebar .nav-label{display:none}.nav{width:100%}.nav button{justify-content:center;padding:13px 8px;font-size:0}.nav-icon{font-size:19px}.sidebar-bottom{padding:12px 8px;text-align:center}.sidebar-bottom strong{font-size:0}.sidebar-bottom strong:after{content:"✦";font-size:17px}.sidebar-bottom p{display:none}}
@media(max-width:720px){html{scroll-padding-top:80px}.app{display:block}.sidebar{position:sticky;top:0;z-index:1000;height:auto;flex-direction:row;align-items:center;justify-content:space-between;padding:10px 15px;border-right:0;border-bottom:1px solid var(--line);background:#091322ed}.brand{padding:0}.brand-mark{width:34px;height:34px;border-radius:12px}.brand strong{font-size:19px}.brand>div:last-child{display:block}.brand small{font-size:8px}.sidebar>div:nth-child(2){display:block;position:fixed;bottom:0;left:0;right:0;padding:8px 12px calc(8px + env(safe-area-inset-bottom));background:#091322f5;border-top:1px solid var(--line);backdrop-filter:blur(20px);-webkit-backdrop-filter:blur(20px)}.sidebar .nav-label{display:none}.sidebar .nav{display:flex;justify-content:space-around;gap:6px}.sidebar .nav button{display:flex!important;flex:1;justify-content:center;flex-direction:column;gap:4px;padding:7px 5px;font-size:9px}.sidebar .nav-icon{font-size:16px}.sidebar-bottom{display:none}.mobile-brand{display:block;color:#8294ad;font-size:9px;letter-spacing:1px}main{padding:20px 13px 90px}.topbar{margin-bottom:24px}.crumb{font-size:10px}.top-actions .pill{font-size:9px;padding:8px 10px}.avatar{width:31px;height:31px}.hero{align-items:flex-start;margin-bottom:19px}.hero h1{font-size:38px;letter-spacing:-2px}.hero p{font-size:11px;max-width:290px}.hero-stat{display:none}.search-panel{padding:7px;border-radius:15px;gap:5px}.search-panel>span{padding:8px;font-size:15px}.search-panel input{font-size:11px}.search-panel .primary{padding:10px 11px;font-size:9px}.workspace{display:flex;flex-direction:column;gap:13px}.map-card{border-radius:19px}.map-head{padding:14px 15px}.map-head strong{font-size:12px}.map-head>span{font-size:8px}#map{height:390px}.map-overlay{top:11px;left:11px}.map-chip{font-size:8px;padding:7px 9px}.map-foot{font-size:8px;padding:10px 12px}.side-stack{display:flex;gap:13px}.panel{padding:15px;border-radius:18px}.panel-head strong{font-size:13px}.place-list{max-height:240px}.results-section{padding:16px;margin-top:18px}.section-title{align-items:flex-start;flex-direction:column;gap:5px}.section-title h2{font-size:16px}.two{grid-template-columns:1fr 1fr}.toast{left:13px;right:13px;bottom:78px;text-align:center}
.sidebar:after{content:"";position:fixed;bottom:0;left:0;right:0;height:1px;background:linear-gradient(90deg,transparent,#78efd0aa,transparent)}
}
@media(max-width:380px){.hero h1{font-size:33px}.search-panel .primary{font-size:8px;padding:9px}.top-actions .pill{display:none}#map{height:350px}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{scroll-behavior:auto!important;transition:none!important;animation:none!important}}
</style></head>
<body><div class="app">
<aside class="sidebar"><div class="brand"><div class="brand-mark">r</div><div><strong>roam.</strong><small>your travel space</small></div></div>
<div><div class="nav-label">Workspace</div><nav class="nav" aria-label="Main navigation"><a href="/" data-page-link="home"><span class="nav-icon">⌂</span>Home</a><a href="/explore" data-page-link="explore"><span class="nav-icon">⌖</span>Explore</a><a href="/plan" data-page-link="plan"><span class="nav-icon">✧</span>Plan a trip</a><a href="/trips" data-page-link="trips"><span class="nav-icon">▣</span>My trips</a><a href="/assistant" data-page-link="assistant"><span class="nav-icon">✦</span>AI assistant</a><a href="/profile" data-page-link="profile"><span class="nav-icon">◎</span>Travel profile</a></nav></div>
<div class="sidebar-bottom"><strong>Make room for wonder.</strong><p>Discover real places, shape your route and keep every journey in one place.</p></div></aside>
<main><div class="topbar"><div class="crumb">Workspace <span style="color:#536660">/</span> Explore</div><div class="top-actions"><span class="pill">✦ Your next adventure</span><div class="avatar">R</div></div></div>
<section class="hero"><div><div class="eyebrow">A better way to get away</div><h1>Find your <span>somewhere.</span></h1><p>Curated discoveries, thoughtful itineraries and every little detail of your journey — together in one place.</p></div><div class="hero-stat"><b id="placeCount">—</b>places discovered</div></section>
<form class="search-panel" id="destinationForm"><span style="color:var(--mint);padding:8px">⌕</span><input id="destinationInput" minlength="2" maxlength="120" placeholder="Search a city or destination — e.g. Kyoto, Japan" required><button class="primary" id="searchButton">Explore destination ↗</button></form>
<section class="inspiration" aria-label="Destination inspiration"><div class="inspiration-heading"><div><span class="eyebrow">A little inspiration</span><h2>Somewhere calling your name?</h2><p>Start with a place. We’ll help you explore what’s around it.</p></div><span class="inspiration-note">PICK A PLACE TO EXPLORE ↗</span></div><div class="inspiration-chips"><button type="button" data-destination="Lagos, Nigeria"><span>01</span>Lagos</button><button type="button" data-destination="Cape Town, South Africa"><span>02</span>Cape Town</button><button type="button" data-destination="Marrakech, Morocco"><span>03</span>Marrakech</button><button type="button" data-destination="Kyoto, Japan"><span>04</span>Kyoto</button><button type="button" data-destination="Dubai, United Arab Emirates"><span>05</span>Dubai</button></div></section>
<div class="workspace"><section class="map-card"><div class="map-head"><div><strong id="mapTitle">Your discovery map</strong><br><span id="mapSubtitle">Search for a destination to reveal nearby places</span></div><span>LIVE PLACE DATA</span></div><div class="map-stage"><div class="map-overlay"><span class="map-chip"><i></i>LIVE ATLAS</span><span class="map-chip">EXPLORE THE WORLD</span></div><div id="map" role="application" aria-label="Interactive destination map"></div></div><div class="map-foot"><span>Map data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a> · Styles by Geoapify / CARTO</span><span><a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener" style="color:var(--mint)">Report a map issue</a> · Tap a marker</span></div></section>
<div class="side-stack"><section class="panel"><div class="panel-head"><strong>Discover nearby</strong><button id="refreshPlaces" type="button">Refresh ↻</button></div><div class="filters" id="filters"><button class="filter active" data-category="all">All places</button><button class="filter" data-category="attractions">Attractions</button><button class="filter" data-category="food">Food & cafés</button><button class="filter" data-category="nature">Nature</button><button class="filter" data-category="culture">Culture</button><button class="filter" data-category="stay">Stays</button></div><div class="place-list" id="placeList"><div class="empty">Search for a destination to discover real places on the map.</div></div></section>
<section class="panel" id="planner"><div class="panel-head"><strong>Shape your journey</strong><span style="font-size:10px;color:var(--muted)">AI trip studio</span></div>
<form class="trip-form" id="tripForm"><div class="field"><label for="tripDestination">DESTINATION</label><input id="tripDestination" placeholder="Choose a destination" required maxlength="120"></div><div class="two"><div class="field"><label for="tripDays">DURATION</label><select id="tripDays"><option value="1">1 day</option><option value="2">2 days</option><option value="3" selected>3 days</option><option value="4">4 days</option><option value="5">5 days</option><option value="7">7 days</option><option value="10">10 days</option><option value="14">14 days</option></select></div><div class="field"><label for="tripInterests">YOUR VIBE</label><select id="tripInterests"><option value="food, culture">Food & culture</option><option value="nature, outdoors">Nature</option><option value="history, culture">History</option><option value="shopping, food">Shopping</option><option value="food, nature, history">A bit of everything</option></select></div></div><button class="primary" id="generateButton" type="submit">✧ Create my itinerary</button></form><div id="tripOutput" class="trip-output" hidden></div><button class="primary" id="saveTrip" type="button" style="width:100%;margin-top:10px" hidden>Save this journey ↗</button></section>
<section class="panel" id="savedPanel"><div class="panel-head"><strong>Your saved journeys</strong><span style="font-size:10px;color:var(--muted)" id="savedCount">0 saved</span></div><div class="saved" id="savedList"><div class="empty">Your saved journeys will appear here.</div></div><p style="font-size:9px;color:var(--muted);line-height:1.5;margin:12px 0 0">Saved privately in this browser on this device. Clearing browser data will remove local saves.</p></section></div></div>
<section class="results-section"><div class="section-title"><h2>Travel, with a little more meaning.</h2><span>Discover · Plan · Remember</span></div><p style="max-width:720px;color:var(--muted);font-size:12px;line-height:1.8;margin:0">Explore real-world places using Geoapify location data, then turn your discoveries into a trip that feels like yours. Destination searches are submitted explicitly; the app does not run autocomplete. Map tiles load as you explore; offline tile downloads are not offered. Place details may be incomplete or out of date; confirm directly with venues before visiting.</p></section>
</main></div><div class="toast" id="toast" role="status" aria-live="polite"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
<script>
window.ROAM_TILE_URL=__ROAM_TILE_URL__;
const $=s=>document.querySelector(s),toastEl=$('#toast');
let toastTimer;function toast(message){toastEl.textContent=message;toastEl.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>toastEl.classList.remove('show'),2600)}
const map=L.map('map',{zoomControl:false,scrollWheelZoom:false,preferCanvas:true}).setView([9.08,8.67],5);
L.control.zoom({position:'bottomright'}).addTo(map);
const geoapifyAttribution='Powered by <a href="https://www.geoapify.com/" target="_blank" rel="noopener">Geoapify</a> | &copy; <a href="https://openmaptiles.org/" target="_blank" rel="noopener">OpenMapTiles</a> | &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a>';
const cartoAttribution='&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a> &copy; <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>';
const geoapifyTileUrl=window.ROAM_TILE_URL||'https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png';
let tileLayer=L.tileLayer(geoapifyTileUrl,{maxZoom:20,keepBuffer:3,updateWhenIdle:true,attribution:geoapifyTileUrl.startsWith('/api/tiles/')?geoapifyAttribution:cartoAttribution}).addTo(map);
let tileErrorCount=0,tileFallbackActive=false;
tileLayer.on('tileerror',()=>{
 tileErrorCount++;
 if(!tileFallbackActive&&tileErrorCount>=4){
  tileFallbackActive=true;
  map.removeLayer(tileLayer);
  tileLayer=L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png',{subdomains:'abcd',maxZoom:20,keepBuffer:3,updateWhenIdle:true,attribution:cartoAttribution}).addTo(map);
  toast('Switched to the backup map style while the primary map tiles are unavailable.');
 }
});
map.whenReady(()=>requestAnimationFrame(()=>map.invalidateSize(true)));
window.addEventListener('load',()=>setTimeout(()=>map.invalidateSize(true),180));
window.addEventListener('resize',()=>requestAnimationFrame(()=>map.invalidateSize(true)));
if('ResizeObserver' in window){const mapResizeObserver=new ResizeObserver(()=>map.invalidateSize({pan:false}));mapResizeObserver.observe(document.querySelector('.map-stage'));}
const markerLayer=L.layerGroup().addTo(map);window.markerLayer=markerLayer;
let activeDestination=null,places=[],selectedCategory='all',currentTrip=null;window.map=map;Object.defineProperty(window,'currentTrip',{configurable:true,get:()=>currentTrip,set:value=>{currentTrip=value}});Object.defineProperty(window,'activeDestination',{configurable:true,get:()=>activeDestination,set:value=>{activeDestination=value}});window.places=places;
const iconFor=category=>({restaurant:'🍽',cafe:'☕',museum:'🏛',attraction:'✦',park:'🌿',gallery:'🎨',hotel:'⌂',viewpoint:'◉',marketplace:'◇'}[category]||'⌖');
function safeText(value){return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function safeUrl(value){try{const url=new URL(value,window.location.origin);return ['https:','http:'].includes(url.protocol)?url.href:null}catch{return null}}
function renderPlaces(){const list=$('#placeList');list.innerHTML='';$('#placeCount').textContent=places.length;
if(!places.length){list.innerHTML='<div class="empty">No mapped places found for this filter. Try another category or a wider destination.</div>';return}
places.forEach((place,index)=>{const item=document.createElement('div');item.className='place';item.innerHTML='<div class="place-pin">'+iconFor(place.category)+'</div><div class="place-info"><strong>'+safeText(place.name)+'</strong><small>'+safeText(place.category.replaceAll('_',' '))+(place.address?' · '+safeText(place.address):'')+'</small></div><span class="place-add">＋</span>';
item.addEventListener('click',()=>focusPlace(index));list.appendChild(item)})}
function focusPlace(index){const p=places[index];if(!p)return;map.flyTo([p.lat,p.lon],16,{duration:.8});const marker=markerLayer.getLayers()[index];if(marker)marker.openPopup();currentTrip=currentTrip||{destination:activeDestination?.name||'',days:3,interests:'exploration',itinerary:'',places:[]};if(!currentTrip.places.some(x=>x.id===p.id)){currentTrip.places.push(p);toast('Added '+p.name+' to your journey')}else toast('Already in your journey');$('#tripDestination').value=currentTrip.destination}
function renderMarkers(){markerLayer.clearLayers();places.forEach(p=>{const markerIcon=L.divIcon({className:'',html:'<div class="roam-marker"><span>'+iconFor(p.category)+'</span></div>',iconSize:[34,34],iconAnchor:[17,32],popupAnchor:[0,-30]});const marker=L.marker([p.lat,p.lon],{icon:markerIcon}).addTo(markerLayer);const websiteUrl=safeUrl(p.website);marker.bindPopup('<strong>'+safeText(p.name)+'</strong><br><span>'+safeText(p.category.replaceAll('_',' '))+'</span>'+(websiteUrl?'<br><a href="'+safeText(websiteUrl)+'" target="_blank" rel="noopener">Website ↗</a>':''));marker.on('click',()=>{const index=places.findIndex(x=>x.id===p.id);document.querySelectorAll('.place').forEach((el,i)=>el.style.borderColor=i===index?'#a8efc8':'')})})}
async function loadPlaces(){if(!activeDestination)return;const params=new URLSearchParams({lat:activeDestination.lat,lon:activeDestination.lon,radius:'4500',category:selectedCategory});$('#placeList').innerHTML='<div class="empty">Finding places around you…</div>';try{const response=await fetch('/api/places?'+params);const data=await response.json();if(!response.ok)throw new Error(data.detail||'Place search failed');places=data.results;window.places=places;renderPlaces();renderMarkers();if(places.length){const bounds=L.featureGroup(markerLayer.getLayers()).getBounds();if(bounds.isValid())map.fitBounds(bounds.pad(.18),{maxZoom:14,duration:.8})}}catch(error){$('#placeList').innerHTML='<div class="empty">'+safeText(error.message)+'</div>';toast('Could not load live place data')}}
$('#destinationForm').addEventListener('submit',async e=>{e.preventDefault();const query=$('#destinationInput').value.trim();if(query.length<2)return;const button=$('#searchButton');button.disabled=true;button.textContent='Finding…';try{const response=await fetch('/api/destinations?q='+encodeURIComponent(query));const data=await response.json();if(!response.ok)throw new Error(data.detail||'Destination search failed');if(!data.results.length)throw new Error('No matching destination found. Try adding the country name.');activeDestination=data.results[0];map.flyTo([activeDestination.lat,activeDestination.lon],13,{duration:1.2});$('#mapTitle').textContent=activeDestination.name;$('#mapSubtitle').textContent=activeDestination.label;$('#tripDestination').value=activeDestination.name;$('#tripOutput').hidden=true;$('#saveTrip').hidden=true;await loadPlaces();toast('Exploring '+activeDestination.name)}catch(error){toast(error.message)}finally{button.disabled=false;button.textContent='Explore destination ↗'}});
$('#filters').addEventListener('click',e=>{const button=e.target.closest('[data-category]');if(!button)return;selectedCategory=button.dataset.category;document.querySelectorAll('.filter').forEach(x=>x.classList.toggle('active',x===button));loadPlaces()});
$('#refreshPlaces').addEventListener('click',loadPlaces);
$('#tripForm').addEventListener('submit',async e=>{e.preventDefault();const destination=$('#tripDestination').value.trim();if(!destination)return;const button=$('#generateButton');button.disabled=true;button.textContent='Building your journey…';try{const response=await fetch('/itinerary',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({destination,days:Number($('#tripDays').value),interests:$('#tripInterests').value})});const data=await response.json();if(!response.ok)throw new Error(data.detail?.[0]?.msg||data.detail||'Could not create itinerary');currentTrip={destination,days:data.days,interests:$('#tripInterests').value,itinerary:data.itinerary,source:data.source,places:currentTrip?.destination===destination?(currentTrip.places||[]):[]};$('#tripOutput').textContent=data.itinerary+(data.source==='fallback'?'\n\nGeneral fallback plan — venue details are not verified.':'');$('#tripOutput').hidden=false;$('#saveTrip').hidden=false;toast('Your itinerary is ready')}catch(error){toast(error.message)}finally{button.disabled=false;button.textContent='✧ Create my itinerary'}});
const STORAGE_KEY='roam.savedJourneys.v1';
function getSaved(){try{return JSON.parse(localStorage.getItem(STORAGE_KEY)||'[]')}catch{return []}}
function setSaved(items){localStorage.setItem(STORAGE_KEY,JSON.stringify(items));renderSaved()}
function renderSaved(){const saved=getSaved();$('#savedCount').textContent=saved.length+' saved';const list=$('#savedList');list.innerHTML='';if(!saved.length){list.innerHTML='<div class="empty">Your saved journeys will appear here.</div>';return}saved.forEach(trip=>{const row=document.createElement('div');row.className='saved-item';row.innerHTML='<div><strong>'+safeText(trip.destination)+'</strong><small>'+trip.days+' days · '+(trip.places?.length||0)+' saved places</small></div><button type="button" data-open="'+safeText(trip.id)+'">Open</button><button type="button" data-delete="'+safeText(trip.id)+'" aria-label="Delete saved journey">×</button>';list.appendChild(row)})}
$('#saveTrip').addEventListener('click',()=>{if(!currentTrip)return;const saved=getSaved();const trip={...currentTrip,id:crypto.randomUUID?crypto.randomUUID():String(Date.now()),savedAt:new Date().toISOString()};saved.unshift(trip);setSaved(saved);toast('Journey saved on this device')});
$('#savedList').addEventListener('click',e=>{const open=e.target.closest('[data-open]'),del=e.target.closest('[data-delete]');if(open){const trip=getSaved().find(x=>x.id===open.dataset.open);if(!trip)return;currentTrip=trip;$('#tripDestination').value=trip.destination;$('#tripDays').value=String(trip.days);$('#tripInterests').value=trip.interests;$('#tripOutput').textContent=trip.itinerary||'No itinerary saved.';$('#tripOutput').hidden=false;$('#saveTrip').hidden=false;if(trip.places?.length){places=trip.places;renderPlaces();renderMarkers();const group=L.featureGroup(markerLayer.getLayers());if(group.getLayers().length)map.fitBounds(group.getBounds().pad(.2))}$('#planner').scrollIntoView({behavior:'smooth'});toast('Journey opened')}if(del){setSaved(getSaved().filter(x=>x.id!==del.dataset.delete));toast('Journey removed')}});
$('#savedNav').addEventListener('click',()=>$('#savedPanel').scrollIntoView({behavior:'smooth'}));$('#plannerNav').addEventListener('click',()=>$('#planner').scrollIntoView({behavior:'smooth'}));
renderSaved();
</script></body></html>"""
