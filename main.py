"""AI Travel Companion: destination discovery, map data and itinerary planning."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import random
import time
from typing import Literal

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from cloud import router as cloud_router
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, field_validator

load_dotenv()
logger = logging.getLogger("ai_travel_companion")
APP_VERSION = "3.0.0"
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
app.include_router(cloud_router)
app.mount("/static", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")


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
                "source": "OpenStreetMap",
            })
        return results
    try:
        return await _cached_json(cache_key, 1200, fetch)
    except (httpx.HTTPError, ValueError):
        logger.exception("Nearby places provider failed")
        raise HTTPException(status_code=503, detail="Live place data is temporarily unavailable. Please try again shortly.")


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def index() -> str:
    return FORM_HTML.replace('__ROAM_TILE_URL__', json.dumps(os.getenv('ROAM_TILE_URL', ''))).replace('</body>', '<script src="/static/cloud.js" defer></script></body>')


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": APP_VERSION}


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
<meta name="theme-color" content="#0a1015"><title>Roam — AI Travel Companion</title>
<link rel="preconnect" href="https://unpkg.com"><link rel="preconnect" href="https://tile.openstreetmap.org">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="">
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@400;500;600;700;800&display=swap');
:root{color-scheme:dark;--bg:#0a1015;--panel:#101a20;--panel2:#142129;--line:#26363d;--text:#edf5f2;--muted:#8fa29f;--mint:#a8efc8;--lime:#d6f27b;--orange:#ffb783;--shadow:0 24px 70px #0006;font-family:'DM Sans',sans-serif}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 78% -12%,#1b4a3b55,transparent 38%),var(--bg);color:var(--text);min-height:100vh}
button,input{font:inherit}button{cursor:pointer}button:focus-visible,input:focus-visible{outline:2px solid var(--mint);outline-offset:3px}
.app{display:grid;grid-template-columns:248px minmax(0,1fr);min-height:100vh}.sidebar{border-right:1px solid var(--line);padding:26px 18px;display:flex;flex-direction:column;gap:28px;background:#0c1419e8}
.brand{display:flex;align-items:center;gap:11px;padding:0 9px}.brand-mark{width:35px;height:35px;border-radius:12px;background:linear-gradient(135deg,var(--mint),var(--lime));display:grid;place-items:center;color:#10241a;font-weight:900;font-size:20px}.brand strong{font:800 20px Manrope;letter-spacing:-.8px}.brand small{display:block;color:var(--muted);font-size:10px;letter-spacing:2px;text-transform:uppercase;margin-top:2px}
.nav-label{color:#60716e;font-size:10px;font-weight:700;letter-spacing:1.8px;text-transform:uppercase;padding:0 12px;margin-bottom:8px}.nav{display:grid;gap:5px}.nav button{border:0;background:transparent;color:#9aadaa;text-align:left;padding:12px;border-radius:12px;display:flex;gap:12px;align-items:center;font-weight:600}.nav button:hover,.nav button.active{background:#1a2a2b;color:var(--mint)}.nav-icon{width:18px;text-align:center;font-size:16px}
.sidebar-bottom{margin-top:auto;border:1px solid var(--line);border-radius:16px;padding:15px;background:linear-gradient(145deg,#1c342d,#15231f)}.sidebar-bottom strong{font:700 13px Manrope}.sidebar-bottom p{font-size:12px;color:#a6bcb2;line-height:1.5;margin:7px 0 0}
main{min-width:0;padding:28px clamp(18px,3.2vw,48px) 48px;max-width:1700px;width:100%;margin:auto}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:30px}.crumb{color:var(--muted);font-size:12px}.top-actions{display:flex;gap:10px;align-items:center}.pill{border:1px solid var(--line);background:#111c22;color:#c9d7d2;padding:9px 13px;border-radius:999px;font-size:12px}.avatar{width:34px;height:34px;border-radius:50%;background:linear-gradient(135deg,#d6f27b,#a8efc8);color:#17231b;display:grid;place-items:center;font-weight:800}
.hero{display:flex;align-items:flex-end;justify-content:space-between;gap:20px;margin-bottom:26px}.eyebrow{color:var(--mint);text-transform:uppercase;letter-spacing:2.2px;font-size:10px;font-weight:800}.hero h1{font:800 clamp(30px,4vw,48px)/1.08 Manrope;letter-spacing:-2px;margin:10px 0 9px}.hero p{color:var(--muted);margin:0;font-size:14px}.hero-stat{padding:12px 16px;border:1px solid var(--line);border-radius:14px;background:#ffffff05;color:var(--muted);font-size:11px;white-space:nowrap}.hero-stat b{color:var(--mint);font-size:18px;display:block}
.search-panel{display:flex;gap:10px;margin-bottom:20px;padding:10px;background:#111d22;border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow)}.search-panel input{min-width:0;flex:1;border:0;background:transparent;color:var(--text);padding:8px 10px;font-size:14px}.search-panel input::placeholder{color:#6f827e}.primary{border:0;border-radius:11px;padding:12px 18px;background:linear-gradient(120deg,var(--mint),var(--lime));color:#10221a;font-weight:800;font-size:12px;white-space:nowrap}.primary:hover{filter:brightness(1.06);transform:translateY(-1px)}
.workspace{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(290px,.85fr);gap:18px;align-items:stretch}.map-card,.panel{background:var(--panel);border:1px solid var(--line);border-radius:20px;overflow:hidden;box-shadow:var(--shadow)}.map-head{padding:17px 18px;display:flex;align-items:center;justify-content:space-between;gap:12px}.map-head strong,.panel-head strong{font:700 14px Manrope}.map-head span{font-size:11px;color:var(--muted)}#map{height:490px;background:#172b2c}.leaflet-container{font-family:'DM Sans',sans-serif;background:#14242a}.leaflet-popup-content-wrapper,.leaflet-popup-tip{background:#142129;color:#edf5f2}.leaflet-popup-content{font-size:12px}.leaflet-control-attribution{font-size:9px!important}
.map-foot{padding:12px 16px;display:flex;justify-content:space-between;gap:10px;color:var(--muted);font-size:10px;border-top:1px solid var(--line)}.map-foot a{color:var(--mint)}
.side-stack{display:flex;flex-direction:column;gap:16px;min-width:0}.panel{padding:17px}.panel-head{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:13px}.panel-head button{border:0;background:none;color:var(--mint);font-size:11px}
.filters{display:flex;gap:6px;overflow:auto;padding-bottom:5px}.filter{border:1px solid var(--line);background:#101a20;color:#9db0ab;border-radius:999px;padding:7px 10px;font-size:10px;white-space:nowrap}.filter.active{background:#203a31;border-color:#476e58;color:var(--mint)}
.place-list{display:grid;gap:8px;max-height:265px;overflow:auto}.place{display:flex;gap:10px;padding:10px;border:1px solid #ffffff0b;border-radius:12px;background:#ffffff03;cursor:pointer;transition:.2s}.place:hover{border-color:#527a67;background:#1a2a29}.place-pin{width:34px;height:34px;flex:none;border-radius:10px;background:#20372e;display:grid;place-items:center;color:var(--mint)}.place-info{min-width:0}.place-info strong{display:block;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.place-info small{display:block;color:var(--muted);font-size:10px;margin-top:4px}.place-add{margin-left:auto;align-self:center;color:var(--mint);font-size:18px}
.trip-form{display:grid;gap:10px}.field label{display:block;color:#9eafaa;font-size:10px;margin-bottom:6px}.field input,.field select{width:100%;background:#0b1419;border:1px solid var(--line);border-radius:10px;padding:11px;color:var(--text);font-size:12px}.two{display:grid;grid-template-columns:1fr 1fr;gap:9px}
.saved{display:grid;gap:8px;max-height:180px;overflow:auto}.saved-item{display:flex;align-items:center;gap:9px;padding:9px;border:1px solid var(--line);border-radius:11px}.saved-item div{min-width:0;flex:1}.saved-item strong{font-size:11px;display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.saved-item small{font-size:10px;color:var(--muted)}.saved-item button{border:0;background:none;color:var(--mint);font-size:11px}
.results-section{margin-top:24px}.section-title{display:flex;align-items:center;justify-content:space-between;margin-bottom:12px}.section-title h2{font:700 17px Manrope;margin:0}.section-title span{font-size:11px;color:var(--muted)}
.trip-output{margin-top:16px;padding:16px;border-radius:14px;background:#0b1519;border:1px solid var(--line);white-space:pre-wrap;font-size:12px;line-height:1.75;color:#d2e1da;max-height:280px;overflow:auto}
.toast{position:fixed;bottom:22px;right:22px;background:#d6f27b;color:#132018;padding:12px 16px;border-radius:12px;font-size:12px;font-weight:700;box-shadow:var(--shadow);z-index:2000;opacity:0;transform:translateY(10px);transition:.25s;pointer-events:none}.toast.show{opacity:1;transform:translateY(0)}
.empty{color:var(--muted);font-size:11px;padding:12px;text-align:center}.mobile-brand{display:none}
@media(max-width:1100px){.workspace{grid-template-columns:1fr}.side-stack{display:grid;grid-template-columns:1fr 1fr}.side-stack .panel:last-child{grid-column:1/-1}#map{height:420px}}
@media(max-width:720px){.app{display:block}.sidebar{position:sticky;top:0;z-index:100;flex-direction:row;align-items:center;justify-content:space-between;padding:12px 16px;border-right:0;border-bottom:1px solid var(--line)}.brand{padding:0}.brand-mark{width:31px;height:31px}.brand strong{font-size:17px}.sidebar .nav-label,.sidebar .nav,.sidebar-bottom{display:none}.mobile-brand{display:block;color:var(--muted);font-size:10px}main{padding:20px 14px 35px}.topbar{margin-bottom:22px}.hero{align-items:flex-start}.hero-stat{display:none}.hero h1{letter-spacing:-1.4px}.workspace{display:flex;flex-direction:column}.side-stack{display:flex}.side-stack .panel:last-child{grid-column:auto}#map{height:350px}.search-panel{padding:7px}.search-panel .primary{padding:10px 12px}.map-foot{font-size:9px}.two{grid-template-columns:1fr 1fr}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{scroll-behavior:auto!important;transition:none!important}}
</style></head>
<body><div class="app">
<aside class="sidebar"><div class="brand"><div class="brand-mark">r</div><div><strong>roam.</strong><small>your travel space</small></div></div>
<div><div class="nav-label">Workspace</div><nav class="nav"><button class="active" type="button"><span class="nav-icon">⌖</span>Explore</button><button type="button" id="savedNav"><span class="nav-icon">▣</span>Saved journeys</button><button type="button" id="plannerNav"><span class="nav-icon">✧</span>Trip planner</button></nav></div>
<div class="sidebar-bottom"><strong>Make room for wonder.</strong><p>Discover real places, shape your route and keep every journey in one place.</p></div></aside>
<main><div class="topbar"><div class="crumb">Workspace <span style="color:#536660">/</span> Explore</div><div class="top-actions"><span class="pill">✦ Your next adventure</span><div class="avatar">R</div></div></div>
<section class="hero"><div><div class="eyebrow">Discover somewhere new</div><h1>Where to next?</h1><p>Find the places worth wandering for. Your journey starts with a destination.</p></div><div class="hero-stat"><b id="placeCount">—</b>places discovered</div></section>
<form class="search-panel" id="destinationForm"><span style="color:var(--mint);padding:8px">⌕</span><input id="destinationInput" minlength="2" maxlength="120" placeholder="Search a city or destination — e.g. Kyoto, Japan" required><button class="primary" id="searchButton">Explore destination ↗</button></form>
<div class="workspace"><section class="map-card"><div class="map-head"><div><strong id="mapTitle">Your discovery map</strong><br><span id="mapSubtitle">Search for a destination to reveal nearby places</span></div><span>LIVE PLACE DATA</span></div><div id="map" role="application" aria-label="Interactive destination map"></div><div class="map-foot"><span>Map data © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a></span><span><a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener" style="color:var(--mint)">Report a map issue</a> · Tap a marker</span></div></section>
<div class="side-stack"><section class="panel"><div class="panel-head"><strong>Discover nearby</strong><button id="refreshPlaces" type="button">Refresh ↻</button></div><div class="filters" id="filters"><button class="filter active" data-category="all">All places</button><button class="filter" data-category="attractions">Attractions</button><button class="filter" data-category="food">Food & cafés</button><button class="filter" data-category="nature">Nature</button><button class="filter" data-category="culture">Culture</button><button class="filter" data-category="stay">Stays</button></div><div class="place-list" id="placeList"><div class="empty">Search for a destination to discover real places on the map.</div></div></section>
<section class="panel" id="planner"><div class="panel-head"><strong>Shape your journey</strong><span style="font-size:10px;color:var(--muted)">AI trip studio</span></div>
<form class="trip-form" id="tripForm"><div class="field"><label for="tripDestination">DESTINATION</label><input id="tripDestination" placeholder="Choose a destination" required maxlength="120"></div><div class="two"><div class="field"><label for="tripDays">DURATION</label><select id="tripDays"><option value="1">1 day</option><option value="2">2 days</option><option value="3" selected>3 days</option><option value="4">4 days</option><option value="5">5 days</option><option value="7">7 days</option><option value="10">10 days</option><option value="14">14 days</option></select></div><div class="field"><label for="tripInterests">YOUR VIBE</label><select id="tripInterests"><option value="food, culture">Food & culture</option><option value="nature, outdoors">Nature</option><option value="history, culture">History</option><option value="shopping, food">Shopping</option><option value="food, nature, history">A bit of everything</option></select></div></div><button class="primary" id="generateButton" type="submit">✧ Create my itinerary</button></form><div id="tripOutput" class="trip-output" hidden></div><button class="primary" id="saveTrip" type="button" style="width:100%;margin-top:10px" hidden>Save this journey ↗</button></section>
<section class="panel" id="savedPanel"><div class="panel-head"><strong>Your saved journeys</strong><span style="font-size:10px;color:var(--muted)" id="savedCount">0 saved</span></div><div class="saved" id="savedList"><div class="empty">Your saved journeys will appear here.</div></div><p style="font-size:9px;color:var(--muted);line-height:1.5;margin:12px 0 0">Saved privately in this browser on this device. Clearing browser data will remove local saves.</p></section></div></div>
<section class="results-section"><div class="section-title"><h2>Travel, with a little more meaning.</h2><span>Discover · Plan · Remember</span></div><p style="max-width:720px;color:var(--muted);font-size:12px;line-height:1.8;margin:0">Explore real-world places mapped from OpenStreetMap data, then turn your discoveries into a trip that feels like yours. Destination lookup uses public Nominatim only after you submit a search (no autocomplete), with a maximum of one request per second across the app. Read the <a href="https://operations.osmfoundation.org/policies/nominatim/" target="_blank" rel="noopener" style="color:var(--mint)">Nominatim usage policy</a>. Map tiles are requested only for the visible map area; offline tile downloads are not offered. Place details may be incomplete or out of date; confirm directly with venues before visiting.</p></section>
</main></div><div class="toast" id="toast" role="status" aria-live="polite"></div>
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js" integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin=""></script>
<script>
window.ROAM_TILE_URL=__ROAM_TILE_URL__;
const $=s=>document.querySelector(s),toastEl=$('#toast');
let toastTimer;function toast(message){toastEl.textContent=message;toastEl.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>toastEl.classList.remove('show'),2600)}
const map=L.map('map',{zoomControl:false}).setView([9.0765,7.3986],5);
L.control.zoom({position:'bottomright'}).addTo(map);
L.tileLayer(window.ROAM_TILE_URL||'https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(map);
const markerLayer=L.layerGroup().addTo(map);
let activeDestination=null,places=[],selectedCategory='all',currentTrip=null;
const iconFor=category=>({restaurant:'🍽',cafe:'☕',museum:'🏛',attraction:'✦',park:'🌿',gallery:'🎨',hotel:'⌂',viewpoint:'◉',marketplace:'◇'}[category]||'⌖');
function safeText(value){return String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function safeUrl(value){try{const url=new URL(value,window.location.origin);return ['https:','http:'].includes(url.protocol)?url.href:null}catch{return null}}
function renderPlaces(){const list=$('#placeList');list.innerHTML='';$('#placeCount').textContent=places.length;
if(!places.length){list.innerHTML='<div class="empty">No mapped places found for this filter. Try another category or a wider destination.</div>';return}
places.forEach((place,index)=>{const item=document.createElement('div');item.className='place';item.innerHTML='<div class="place-pin">'+iconFor(place.category)+'</div><div class="place-info"><strong>'+safeText(place.name)+'</strong><small>'+safeText(place.category.replaceAll('_',' '))+(place.address?' · '+safeText(place.address):'')+'</small></div><span class="place-add">＋</span>';
item.addEventListener('click',()=>focusPlace(index));list.appendChild(item)})}
function focusPlace(index){const p=places[index];if(!p)return;map.flyTo([p.lat,p.lon],16,{duration:.8});const marker=markerLayer.getLayers()[index];if(marker)marker.openPopup();currentTrip=currentTrip||{destination:activeDestination?.name||'',days:3,interests:'exploration',itinerary:'',places:[]};if(!currentTrip.places.some(x=>x.id===p.id)){currentTrip.places.push(p);toast('Added '+p.name+' to your journey')}else toast('Already in your journey');$('#tripDestination').value=currentTrip.destination}
function renderMarkers(){markerLayer.clearLayers();places.forEach(p=>{const marker=L.marker([p.lat,p.lon]).addTo(markerLayer);const websiteUrl=safeUrl(p.website);marker.bindPopup('<strong>'+safeText(p.name)+'</strong><br><span>'+safeText(p.category.replaceAll('_',' '))+'</span>'+(websiteUrl?'<br><a href="'+safeText(websiteUrl)+'" target="_blank" rel="noopener">Website ↗</a>':''));marker.on('click',()=>{const index=places.findIndex(x=>x.id===p.id);document.querySelectorAll('.place').forEach((el,i)=>el.style.borderColor=i===index?'#a8efc8':'')})})}
async function loadPlaces(){if(!activeDestination)return;const params=new URLSearchParams({lat:activeDestination.lat,lon:activeDestination.lon,radius:'4500',category:selectedCategory});$('#placeList').innerHTML='<div class="empty">Finding places around you…</div>';try{const response=await fetch('/api/places?'+params);const data=await response.json();if(!response.ok)throw new Error(data.detail||'Place search failed');places=data.results;renderPlaces();renderMarkers()}catch(error){$('#placeList').innerHTML='<div class="empty">'+safeText(error.message)+'</div>';toast('Could not load live place data')}}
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
