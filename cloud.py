"""Authenticated cloud journeys and real-road route planning for Roam."""
from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timezone
import json
import logging
import os
import time
from typing import Any
from uuid import UUID

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

load_dotenv()
logger = logging.getLogger("ai_travel_companion.cloud")
router = APIRouter(prefix="/api", tags=["cloud journeys and routing"])

SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_PUBLISHABLE_KEY = os.getenv(
    "SUPABASE_PUBLISHABLE_KEY", os.getenv("SUPABASE_ANON_KEY", "")
)
OSRM_BASE_URL = os.getenv("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
OSRM_USER_AGENT = "RoamTravelCompanion/3.0 (https://github.com/akatuworthy-eng/ai-travel-companion)"
_route_lock = asyncio.Lock()
_last_route_request = 0.0
_route_cache: dict[str, tuple[float, dict[str, Any]]] = {}


class JourneyDocument(BaseModel):
    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)
    destination: str = Field(min_length=2, max_length=120)
    days: int = Field(ge=1, le=30)
    interests: str = Field(min_length=1, max_length=200)
    itinerary: str = Field(default="", max_length=30000)
    places: list[dict[str, Any]] = Field(default_factory=list, max_length=80)


class JourneyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(default="", max_length=120)
    journey: JourneyDocument


class TravelDataPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("data")
    @classmethod
    def validate_data_size(cls, value: dict[str, Any]) -> dict[str, Any]:
        allowed = {"journal", "packing", "documents", "reminders", "preferences", "budget"}
        if set(value) - allowed:
            raise ValueError("Unsupported travel data fields.")
        for key in {"journal", "packing", "documents", "reminders"}:
            if key in value and (not isinstance(value[key], list) or len(value[key]) > 500):
                raise ValueError(f"{key} must be a list with at most 500 entries.")
        if "preferences" in value and not isinstance(value["preferences"], dict):
            raise ValueError("preferences must be an object.")
        if "budget" in value and not isinstance(value["budget"], dict):
            raise ValueError("budget must be an object.")
        try:
            encoded = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            raise ValueError("Travel data must be JSON serializable.")
        if len(encoded.encode("utf-8")) > 60000:
            raise ValueError("Travel data is too large to sync.")
        return value


class Waypoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    name: str = Field(default="", max_length=160)


class RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    waypoints: list[Waypoint] = Field(min_length=2, max_length=10)


def _require_supabase_config() -> tuple[str, str]:
    if not SUPABASE_URL or not SUPABASE_PUBLISHABLE_KEY:
        raise HTTPException(
            status_code=503,
            detail="Cloud journeys are not configured yet. Add the Supabase URL and publishable key to the server environment.",
        )
    return SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY


async def _authenticated_user(authorization: str | None) -> tuple[str, str, str, str]:
    base_url, api_key = _require_supabase_config()
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sign in to access cloud journeys.")
    token = authorization.split(" ", 1)[1].strip()
    if not token or len(token) > 8192:
        raise HTTPException(status_code=401, detail="Your session is invalid. Please sign in again.")
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                f"{base_url}/auth/v1/user",
                headers={"apikey": api_key, "Authorization": f"Bearer {token}"},
            )
        if response.status_code in (400, 401, 403):
            raise HTTPException(status_code=401, detail="Your session has expired. Please sign in again.")
        response.raise_for_status()
        user = response.json()
        user_id = str(UUID(user["id"]))
        return base_url, api_key, token, user_id
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        logger.exception("Supabase Auth verification failed")
        raise HTTPException(status_code=503, detail="Authentication is temporarily unavailable.")


async def _db_request(
    base_url: str,
    api_key: str,
    token: str,
    method: str,
    *,
    params: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    prefer: str | None = None,
    table: str = "saved_journeys",
) -> Any:
    headers = {
        "apikey": api_key,
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.request(
                method,
                f"{base_url}/rest/v1/{table}",
                params=params,
                json=payload,
                headers=headers,
            )
        if response.status_code == 404:
            raise HTTPException(status_code=404, detail="Journey not found.")
        if response.status_code in (401, 403):
            raise HTTPException(status_code=403, detail="You do not have access to this journey.")
        response.raise_for_status()
        if response.status_code == 204 or not response.content:
            return []
        return response.json()
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        logger.error("Cloud journey database request failed: %s", exc.response.text[:500])
        raise HTTPException(status_code=503, detail="Cloud storage is temporarily unavailable.")
    except httpx.HTTPError:
        logger.exception("Cloud journey database request failed")
        raise HTTPException(status_code=503, detail="Cloud storage is temporarily unavailable.")


@router.get("/cloud/config")
async def cloud_config() -> dict[str, Any]:
    """Return only browser-safe Supabase project configuration."""
    return {
        "enabled": bool(SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY),
        "url": SUPABASE_URL if SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY else "",
        "publishable_key": SUPABASE_PUBLISHABLE_KEY if SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY else "",
    }


@router.get("/auth/me")
async def auth_me(authorization: str | None = Header(default=None)) -> dict[str, str]:
    base_url, api_key = _require_supabase_config()
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    token = authorization.split(" ", 1)[1].strip()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(
                f"{base_url}/auth/v1/user",
                headers={"apikey": api_key, "Authorization": f"Bearer {token}"},
            )
        if response.status_code in (400, 401, 403):
            raise HTTPException(status_code=401, detail="Your session has expired.")
        response.raise_for_status()
        user = response.json()
        return {"id": str(UUID(user["id"])), "email": str(user.get("email", ""))}
    except HTTPException:
        raise
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        logger.exception("Could not retrieve authenticated user")
        raise HTTPException(status_code=503, detail="Authentication is temporarily unavailable.")


@router.get("/travel-data")
async def get_travel_data(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    base_url, api_key, token, _user_id = await _authenticated_user(authorization)
    rows = await _db_request(
        base_url, api_key, token, "GET",
        params={"select": "data,updated_at", "limit": "1"},
        table="user_travel_data",
    )
    if not rows:
        return {"data": {}, "updated_at": None}
    return rows[0]


@router.put("/travel-data")
async def save_travel_data(
    payload: TravelDataPayload,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    base_url, api_key, token, user_id = await _authenticated_user(authorization)
    rows = await _db_request(
        base_url, api_key, token, "POST",
        params={"on_conflict": "user_id", "select": "data,updated_at"},
        payload={
            "user_id": user_id,
            "data": payload.data,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        },
        prefer="resolution=merge-duplicates,return=representation",
        table="user_travel_data",
    )
    if not rows:
        raise HTTPException(status_code=503, detail="Travel data could not be synced.")
    return rows[0]


@router.get("/account-data/export")
async def export_account_data(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    base_url, api_key, token, _user_id = await _authenticated_user(authorization)
    journeys = await _db_request(
        base_url, api_key, token, "GET",
        params={"select": "id,title,journey,created_at,updated_at", "order": "updated_at.desc"},
    )
    travel_rows = await _db_request(
        base_url, api_key, token, "GET",
        params={"select": "data,updated_at", "limit": "1"},
        table="user_travel_data",
    )
    return {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "journeys": journeys if isinstance(journeys, list) else [],
        "travel_data": travel_rows[0] if travel_rows else {"data": {}, "updated_at": None},
    }


@router.delete("/account-data", status_code=204)
async def delete_account_data(authorization: str | None = Header(default=None)) -> None:
    """Delete cloud journeys and synced personal travel data, but not the auth account."""
    base_url, api_key, token, _user_id = await _authenticated_user(authorization)
    await _db_request(
        base_url, api_key, token, "DELETE",
        params={"select": "id"},
        prefer="return=representation",
    )
    await _db_request(
        base_url, api_key, token, "DELETE",
        params={"select": "user_id"},
        prefer="return=representation",
        table="user_travel_data",
    )
    return None


@router.get("/journeys")
async def list_journeys(authorization: str | None = Header(default=None)) -> list[dict[str, Any]]:
    base_url, api_key, token, _user_id = await _authenticated_user(authorization)
    rows = await _db_request(
        base_url, api_key, token, "GET",
        params={"select": "id,title,journey,created_at,updated_at", "order": "updated_at.desc"},
    )
    return rows if isinstance(rows, list) else []


@router.post("/journeys", status_code=201)
async def create_journey(
    payload: JourneyCreate,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    base_url, api_key, token, user_id = await _authenticated_user(authorization)
    title = payload.title.strip() or payload.journey.destination
    rows = await _db_request(
        base_url, api_key, token, "POST",
        payload={"user_id": user_id, "title": title, "journey": payload.journey.model_dump()},
        params={"select": "id,title,journey,created_at,updated_at"},
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=503, detail="The journey could not be saved.")
    return rows[0]


@router.patch("/journeys/{journey_id}")
async def update_journey(
    journey_id: str,
    payload: JourneyCreate,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    try:
        safe_id = str(UUID(journey_id))
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid journey identifier.")
    base_url, api_key, token, _user_id = await _authenticated_user(authorization)
    rows = await _db_request(
        base_url, api_key, token, "PATCH",
        params={"id": f"eq.{safe_id}", "select": "id,title,journey,created_at,updated_at"},
        payload={"title": payload.title.strip() or payload.journey.destination, "journey": payload.journey.model_dump(), "updated_at": datetime.now(timezone.utc).isoformat()},
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Journey not found.")
    return rows[0]


@router.delete("/journeys/{journey_id}", status_code=204)
async def delete_journey(
    journey_id: str,
    authorization: str | None = Header(default=None),
) -> None:
    try:
        safe_id = str(UUID(journey_id))
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid journey identifier.")
    base_url, api_key, token, _user_id = await _authenticated_user(authorization)
    rows = await _db_request(
        base_url, api_key, token, "DELETE",
        params={"id": f"eq.{safe_id}", "select": "id"},
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Journey not found.")
    return None


def _format_maneuver_instruction(maneuver: dict[str, Any], street_name: str = "") -> str:
    """Turn OSRM maneuver metadata into a concise human-readable instruction."""
    kind = str(maneuver.get("type") or "continue").replace("_", " ").lower()
    modifier = str(maneuver.get("modifier") or "").replace("_", " ").lower()
    direction = {
        "slight left": "slightly left",
        "left": "left",
        "sharp left": "sharply left",
        "straight": "straight",
        "sharp right": "sharply right",
        "right": "right",
        "slight right": "slightly right",
        "uturn": "make a U-turn",
    }.get(modifier, modifier)
    if kind == "turn" and modifier == "uturn":
        instruction = "Make a U-turn"
    elif kind in {"turn", "end of road", "fork", "roundabout turn"}:
        action = {
            "turn": "Turn",
            "end of road": "At the end of the road, turn",
            "fork": "Keep",
            "roundabout turn": "At the roundabout, take",
        }[kind]
        instruction = f"{action} {direction}".strip()
    else:
        instruction = {
            "depart": "Start",
            "arrive": "Arrive at your destination",
            "continue": "Continue",
            "new name": "Continue",
            "merge": "Merge",
            "on ramp": "Take the ramp",
            "off ramp": "Take the exit",
            "roundabout": "Enter the roundabout",
            "rotary": "Enter the rotary",
            "exit roundabout": "Exit the roundabout",
            "notification": "Continue",
        }.get(kind, "Continue")
        if direction and kind in {"merge", "on ramp", "off ramp"}:
            instruction += f" {direction}"
    if street_name and kind != "arrive":
        instruction += f" onto {street_name}"
    return instruction


@router.post("/route")
async def plan_route(payload: RouteRequest) -> dict[str, Any]:
    """Return a drivable route and turn-by-turn steps from OSRM."""
    global _last_route_request
    points = payload.waypoints
    coordinates = ";".join(f"{point.lon:.6f},{point.lat:.6f}" for point in points)
    cache_key = hashlib.sha256(coordinates.encode()).hexdigest()
    cached = _route_cache.get(cache_key)
    now = time.monotonic()
    if cached and cached[0] > now:
        return cached[1]

    async def fetch_route() -> dict[str, Any]:
        global _last_route_request
        async with _route_lock:
            wait = 1.05 - (time.monotonic() - _last_route_request)
            if wait > 0:
                await asyncio.sleep(wait)
            url = f"{OSRM_BASE_URL}/route/v1/driving/{coordinates}"
            try:
                async with httpx.AsyncClient(timeout=20, headers={"User-Agent": OSRM_USER_AGENT}) as client:
                    response = await client.get(
                        url,
                        params={"overview": "full", "geometries": "geojson", "steps": "true", "alternatives": "true"},
                    )
                    _last_route_request = time.monotonic()
                    response.raise_for_status()
                    data = response.json()
            except (httpx.HTTPError, ValueError):
                logger.exception("Routing provider failed")
                raise HTTPException(status_code=503, detail="Route planning is temporarily unavailable.")
            if data.get("code") != "Ok" or not data.get("routes"):
                raise HTTPException(status_code=422, detail="No drivable route was found between these places.")
            route = data["routes"][0]
            steps: list[dict[str, Any]] = []
            for leg in route.get("legs", []):
                for step in leg.get("steps", []):
                    maneuver = step.get("maneuver") or {}
                    steps.append({
                        "instruction": _format_maneuver_instruction(maneuver, str(step.get("name") or "")),
                        "maneuver": maneuver.get("type", "continue"),
                        "modifier": maneuver.get("modifier", ""),
                        "distance_m": round(float(step.get("distance", 0))),
                        "duration_s": round(float(step.get("duration", 0))),
                    })
            return {
                "distance_km": round(float(route.get("distance", 0)) / 1000, 2),
                "duration_minutes": round(float(route.get("duration", 0)) / 60),
                "geometry": route.get("geometry"),
                "steps": steps[:100],
                "waypoints": [{"name": point.name, "lat": point.lat, "lon": point.lon} for point in points],
                "source": "Open Source Routing Machine (OSRM)",
                "profile": "driving",
            }

    result = await fetch_route()
    _route_cache[cache_key] = (time.monotonic() + 300, result)
    if len(_route_cache) > 250:
        for key, (expires, _) in list(_route_cache.items()):
            if expires <= time.monotonic():
                _route_cache.pop(key, None)
    return result
