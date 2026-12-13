"""Geoapify location services and Groq itinerary generation."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any, Literal

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field

load_dotenv()
logger = logging.getLogger("ai_travel_companion.providers")
router = APIRouter(tags=["Provider readiness"])
geo_router = APIRouter(tags=["Geoapify"])
ai_router = APIRouter(tags=["Groq"])

GEOAPIFY_BASE = "https://api.geoapify.com"
GROQ_BASE = "https://api.groq.com/openai/v1"
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
PROVIDER_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
_cache: dict[str, tuple[float, Any]] = {}
_cache_lock = asyncio.Lock()

PLACE_CATEGORIES = {
    "all": ["tourism.attraction", "entertainment.museum", "entertainment.culture", "catering.restaurant", "catering.cafe", "leisure.park", "accommodation.hotel"],
    "attractions": ["tourism.attraction", "entertainment.museum", "entertainment.culture"],
    "food": ["catering.restaurant", "catering.cafe", "catering.food_court"],
    "nature": ["leisure.park", "leisure.garden", "natural"],
    "culture": ["entertainment.museum", "entertainment.culture", "heritage"],
    "stay": ["accommodation.hotel", "accommodation.hostel", "accommodation.guest_house"],
}


class ItineraryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    destination: str = Field(min_length=2, max_length=120)
    days: int = Field(default=3, ge=1, le=30)
    interests: str = Field(default="general", min_length=1, max_length=200)


class Waypoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    name: str = Field(default="", max_length=160)


class RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    waypoints: list[Waypoint] = Field(min_length=2, max_length=10)
    mode: Literal["drive", "walk", "bicycle"] = "drive"


async def _cached(key: str, ttl: int, fetch):
    now = time.monotonic()
    async with _cache_lock:
        cached = _cache.get(key)
        if cached and cached[0] > now:
            return cached[1]
    value = await fetch()
    async with _cache_lock:
        _cache[key] = (time.monotonic() + ttl, value)
        if len(_cache) > 500:
            for old, (expires, _) in list(_cache.items()):
                if expires <= time.monotonic():
                    _cache.pop(old, None)
    return value


async def _geoapify_get(path: str, params: dict[str, Any]) -> dict[str, Any]:
    key = os.getenv("GEOAPIFY_API_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="Geoapify is not configured. Add GEOAPIFY_API_KEY to the server environment.")
    request_params = {**params, "apiKey": key}
    try:
        async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT) as client:
            response = await client.get(f"{GEOAPIFY_BASE}{path}", params=request_params)
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning("Geoapify request failed with HTTP %s", status)
        if status == 429:
            raise HTTPException(status_code=503, detail="Location service is busy. Please try again shortly.")
        raise HTTPException(status_code=503, detail="Location data is temporarily unavailable.")
    except (httpx.HTTPError, ValueError):
        logger.exception("Geoapify request failed")
        raise HTTPException(status_code=503, detail="Location data is temporarily unavailable.")


def _normalise_place(feature: dict[str, Any]) -> dict[str, Any] | None:
    props = feature.get("properties") or {}
    coordinates = (feature.get("geometry") or {}).get("coordinates") or []
    if len(coordinates) < 2:
        return None
    name = props.get("name") or props.get("address_line1") or props.get("formatted")
    if not name:
        return None
    categories = props.get("categories") or []
    datasource = props.get("datasource") or {}
    contact = props.get("contact") or {}
    raw = datasource.get("raw") or {}
    return {
        "id": str(props.get("place_id") or props.get("osm_id") or f"{coordinates[0]}:{coordinates[1]}"),
        "name": str(name),
        "lat": float(coordinates[1]),
        "lon": float(coordinates[0]),
        "category": str(categories[0] if categories else "place").split(".")[-1],
        "address": str(props.get("address_line2") or props.get("formatted") or ""),
        "website": props.get("website") or raw.get("website"),
        "opening_hours": props.get("opening_hours") or raw.get("opening_hours"),
        "phone": contact.get("phone") or raw.get("phone"),
        "wheelchair": raw.get("wheelchair") or props.get("wheelchair"),
        "source": "Geoapify",
    }


@router.get("/ready")
async def readiness() -> dict[str, Any]:
    geo = bool(os.getenv("GEOAPIFY_API_KEY", "").strip())
    groq = bool((os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API_JEY") or "").strip())
    cloud = bool(os.getenv("SUPABASE_URL") and (os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY")))
    return {
        "status": "ready",
        "maps": {"provider": "geoapify" if geo else "leaflet-fallback", "configured": geo},
        "geocoding": {"provider": "geoapify" if geo else "unconfigured", "configured": geo},
        "places": {"provider": "geoapify" if geo else "unconfigured", "configured": geo},
        "routing": {"provider": "geoapify" if geo else "osrm", "configured": geo},
        "ai": {"provider": "groq" if groq else "deterministic-fallback", "configured": groq, "model": GROQ_MODEL if groq else None},
        "cloud": {"configured": cloud},
    }


@geo_router.get("/api/destinations")
async def search_destinations(q: str = Query(min_length=2, max_length=120)) -> dict[str, Any]:
    query = q.strip()
    if len(query) < 2:
        raise HTTPException(status_code=422, detail="Enter at least two characters.")
    async def fetch():
        return await _geoapify_get("/v1/geocode/search", {"text": query, "format": "json", "limit": 5, "lang": "en"})
    payload = await _cached("geocode:" + query.casefold(), 3600, fetch)
    results = []
    for item in payload.get("results", []):
        if item.get("lat") is None or item.get("lon") is None:
            continue
        results.append({
            "name": item.get("name") or item.get("address_line1") or item.get("formatted", "").split(",")[0],
            "label": item.get("formatted", ""),
            "lat": float(item["lat"]),
            "lon": float(item["lon"]),
            "type": item.get("result_type", "place"),
            "country": item.get("country", ""),
        })
    return {"results": results, "source": "Geoapify Geocoding API"}


@geo_router.get("/api/places")
async def search_places(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
    radius: int = Query(default=3500, ge=500, le=8000),
    category: Literal["all", "attractions", "food", "nature", "culture", "stay"] = "all",
) -> dict[str, Any]:
    categories = PLACE_CATEGORIES[category]
    async def fetch():
        return await _geoapify_get("/v2/places", {
            "categories": ",".join(categories),
            "filter": f"circle:{lon},{lat},{radius}",
            "bias": f"proximity:{lon},{lat}",
            "limit": 60,
            "lang": "en",
        })
    payload = await _cached(f"places:{lat:.4f}:{lon:.4f}:{radius}:{category}", 900, fetch)
    results = [place for feature in payload.get("features", []) if (place := _normalise_place(feature))]
    return {"results": results, "count": len(results), "source": "Geoapify Places API"}


@geo_router.post("/api/route")
async def plan_route(payload: RouteRequest) -> dict[str, Any]:
    points = payload.waypoints
    coordinates = "|".join(f"{point.lat:.6f},{point.lon:.6f}" for point in points)
    async def fetch():
        return await _geoapify_get("/v1/routing", {
            "waypoints": coordinates,
            "mode": payload.mode,
            "details": "instruction_details",
            "lang": "en",
            "units": "metric",
        })
    data = await _cached("route:" + coordinates, 300, fetch)
    features = data.get("features") or []
    if not features:
        raise HTTPException(status_code=422, detail="No drivable route was found between these places.")
    feature = features[0]
    props = feature.get("properties") or {}
    geometry = feature.get("geometry")
    if not geometry:
        raise HTTPException(status_code=503, detail="The routing provider returned an incomplete route.")
    steps: list[dict[str, Any]] = []
    for leg in props.get("legs", []):
        for step in leg.get("steps", []):
            instruction = step.get("instruction") or {}
            steps.append({
                "instruction": instruction.get("text", "Continue"),
                "maneuver": instruction.get("type", "continue"),
                "modifier": instruction.get("modifier", ""),
                "distance_m": round(float(step.get("distance", 0))),
                "duration_s": round(float(step.get("time", 0))),
            })
    return {
        "distance_km": round(float(props.get("distance", 0)) / 1000, 2),
        "duration_minutes": round(float(props.get("time", 0)) / 60),
        "geometry": geometry,
        "steps": steps[:100],
        "waypoints": [{"name": point.name, "lat": point.lat, "lon": point.lon} for point in points],
        "source": "Geoapify Routing API",
        "profile": payload.mode,
    }


@ai_router.post("/itinerary")
async def itinerary(payload: ItineraryRequest) -> dict[str, Any]:
    api_key = (os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API_JEY") or "").strip()
    if not api_key:
        return {
            "itinerary": _fallback_itinerary(payload.destination, payload.days, payload.interests),
            "source": "fallback",
            "destination": payload.destination,
            "days": payload.days,
        }
    try:
        async with AsyncOpenAI(
            api_key=api_key,
            base_url=GROQ_BASE,
            timeout=float(os.getenv("GROQ_TIMEOUT_SECONDS", "25")),
            max_retries=1,
        ) as client:
            response = await client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {"role": "system", "content": "You are a careful travel-planning assistant. Create realistic, useful suggestions. Never invent current opening hours, prices, availability, events or safety conditions. Clearly distinguish general suggestions from verified facts. Organize by day with morning, afternoon and evening, and include breaks."},
                    {"role": "user", "content": f"Plan {payload.days} days in {payload.destination}. Interests: {payload.interests}. Keep the pace realistic. Do not claim venues are currently open or events are available unless verified."},
                ],
                temperature=0.5,
                max_tokens=1800,
            )
        content = response.choices[0].message.content
        if content and content.strip():
            return {"itinerary": content.strip(), "source": "ai", "destination": payload.destination, "days": payload.days}
    except Exception:
        logger.exception("Groq itinerary generation failed; using deterministic fallback.")
    return {
        "itinerary": _fallback_itinerary(payload.destination, payload.days, payload.interests),
        "source": "fallback",
        "destination": payload.destination,
        "days": payload.days,
    }


def _fallback_itinerary(destination: str, days: int, interests: str) -> str:
    activities = {
        "food": ["Explore a local market and sample regional food", "Try a local restaurant", "Visit an independent cafe"],
        "nature": ["Visit a public park or garden", "Take a guided nature walk", "Explore a scenic public area"],
        "history": ["Visit a local history museum", "Explore a historic district", "Learn about local heritage"],
        "culture": ["Visit a local art gallery", "Explore a cultural centre", "Discover public art and architecture"],
        "shopping": ["Browse a local craft market", "Explore independent shops", "Look for locally made souvenirs"],
        "general": ["Explore a central neighbourhood", "Visit a public landmark", "Take a break at a local cafe"],
    }
    terms = interests.casefold()
    selected = []
    for key, values in activities.items():
        if key != "general" and key in terms:
            selected.extend(values)
    pool = selected + activities["general"]
    lines = [f"Travel Itinerary for {destination} ({days} days)", ""]
    for day in range(1, days + 1):
        offset = (day - 1) * 3
        lines.extend([f"Day {day}", f"  Morning:   {pool[offset % len(pool)]}", f"  Afternoon: {pool[(offset + 1) % len(pool)]}", f"  Evening:   {pool[(offset + 2) % len(pool)]}", ""])
    lines.append("Planning note: This is a general draft, not verified local advice. Confirm opening hours, availability, transport and local conditions before visiting.")
    return "\n".join(lines)


@geo_router.get("/api/tiles/{z}/{x}/{y}.png")
async def map_tile(z: int, x: int, y: int, scale: int = Query(default=1, ge=1, le=2), style: Literal["positron", "osm-bright", "dark-matter"] = Query(default="positron")) -> Response:
    if z < 0 or z > 20 or x < 0 or y < 0 or x >= 2 ** z or y >= 2 ** z:
        raise HTTPException(status_code=404, detail="Map tile not found.")
    key = os.getenv("GEOAPIFY_API_KEY", "").strip()
    if not key:
        raise HTTPException(status_code=503, detail="Map tiles are not configured.")
    suffix = "@2x" if scale == 2 else ""
    url = f"https://maps.geoapify.com/v1/tile/{style}/{z}/{x}/{y}{suffix}.png"
    try:
        async with httpx.AsyncClient(timeout=PROVIDER_TIMEOUT) as client:
            upstream = await client.get(url, params={"apiKey": key})
            upstream.raise_for_status()
        return Response(
            content=upstream.content,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )
    except httpx.HTTPError:
        logger.exception("Geoapify map tile request failed")
        raise HTTPException(status_code=503, detail="Map tiles are temporarily unavailable.")
