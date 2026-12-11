"""Supplementary trip-planning features for Roam."""
from __future__ import annotations

import logging
import os
import time
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(tags=["travel assistant and weather"])
logger = logging.getLogger("ai_travel_companion.features")
GROQ_BASE = "https://api.groq.com/openai/v1"
_weather_cache: dict[str, tuple[float, dict[str, Any]]] = {}


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    destination: str = Field(min_length=2, max_length=120)
    question: str = Field(min_length=2, max_length=1200)
    days: int = Field(default=3, ge=1, le=30)
    interests: str = Field(default="general", min_length=1, max_length=200)
    places: list[dict[str, Any]] = Field(default_factory=list, max_length=30)


@router.post("/api/assistant")
async def travel_assistant(payload: AssistantRequest) -> dict[str, str]:
    """Answer a destination-specific travel question without inventing live facts."""
    key = (os.getenv("GROQ_API_KEY") or os.getenv("GROQ_API_JEY") or "").strip()
    if not key:
        return {
            "answer": (
                f"I can help you plan {payload.destination}. For now, use Roam's place "
                "discovery and itinerary tools to build your trip. I can't verify live "
                "opening hours, prices, transport disruptions or safety conditions here."
            ),
            "source": "fallback",
        }
    places = [
        str(item.get("name", ""))[:120]
        for item in payload.places[:20]
        if isinstance(item, dict) and item.get("name")
    ]
    try:
        async with AsyncOpenAI(
            api_key=key,
            base_url=GROQ_BASE,
            timeout=float(os.getenv("GROQ_TIMEOUT_SECONDS", "25")),
            max_retries=1,
        ) as client:
            response = await client.chat.completions.create(
                model=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are Roam's travel-planning assistant. Give practical, concise "
                            "destination guidance. Never invent live prices, opening hours, "
                            "availability, weather, events, traffic or safety conditions. "
                            "Clearly label estimates and general advice. Encourage users to "
                            "check official sources for time-sensitive information. Do not "
                            "claim to make bookings or payments."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Destination: {payload.destination}\nTrip length: {payload.days} days"
                            f"\nInterests: {payload.interests}\nPlaces in this trip: {', '.join(places)}"
                            f"\nQuestion: {payload.question}"
                        ),
                    },
                ],
                temperature=0.35,
                max_tokens=700,
            )
        answer = response.choices[0].message.content
        if answer and answer.strip():
            return {"answer": answer.strip(), "source": "groq"}
    except Exception:
        logger.exception("Roam assistant request failed")
    return {
        "answer": (
            "The AI assistant is temporarily unavailable. Your saved trip and destination "
            "discovery still work; please try again later. Verify live travel details with "
            "official providers before making plans."
        ),
        "source": "fallback",
    }


@router.get("/api/weather")
async def destination_weather(
    lat: float = Query(ge=-90, le=90),
    lon: float = Query(ge=-180, le=180),
) -> dict[str, Any]:
    """Return a short forecast from Open-Meteo; it is not a severe-weather alert service."""
    cache_key = f"{lat:.2f}:{lon:.2f}"
    cached = _weather_cache.get(cache_key)
    now = time.monotonic()
    if cached and cached[0] > now:
        return cached[1]
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                    "forecast_days": 3,
                    "timezone": "auto",
                },
            )
            response.raise_for_status()
            data = response.json()
        result = {
            "current": data.get("current", {}),
            "daily": data.get("daily", {}),
            "timezone": data.get("timezone", "local"),
            "source": "Open-Meteo",
            "notice": "Forecast estimates can change. This is not an emergency or severe-weather alert service.",
        }
        _weather_cache[cache_key] = (now + 900, result)
        if len(_weather_cache) > 250:
            for key, (expires, _) in list(_weather_cache.items()):
                if expires <= now:
                    _weather_cache.pop(key, None)
        return result
    except (httpx.HTTPError, ValueError):
        logger.exception("Open-Meteo forecast request failed")
        raise HTTPException(status_code=503, detail="Destination weather is temporarily unavailable.")
