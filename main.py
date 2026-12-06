"""AI Travel Companion API and lightweight web client."""
from __future__ import annotations

import hashlib
import logging
import os
import random
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, Field, field_validator

load_dotenv()
logger = logging.getLogger("ai_travel_companion")

APP_VERSION = "1.0.0"
AI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
AI_TIMEOUT_SECONDS = float(os.getenv("OPENAI_TIMEOUT_SECONDS", "25"))

app = FastAPI(
    title="AI Travel Companion",
    description="Personalized, day-by-day travel itinerary planning.",
    version=APP_VERSION,
)


class ItineraryRequest(BaseModel):
    """Validated user preferences for an itinerary."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    destination: str = Field(min_length=2, max_length=120)
    days: int = Field(default=3, ge=1, le=30)
    interests: str = Field(default="general", min_length=1, max_length=200)

    @field_validator("destination")
    @classmethod
    def destination_must_contain_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Destination must not be blank.")
        return value

    @field_validator("interests")
    @classmethod
    def interests_must_contain_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Interests must not be blank.")
        return value


class ItineraryResponse(BaseModel):
    itinerary: str
    source: Literal["ai", "fallback"]
    destination: str
    days: int


ACTIVITY_BANK: dict[str, list[str]] = {
    "food": [
        "Explore a local market and sample regional food",
        "Join a food walk focused on local specialties",
        "Try a cooking class with a local instructor",
        "Choose a well-reviewed restaurant for regional dishes",
        "Visit an independent cafe or bakery",
        "Discover a neighborhood known for its food scene",
    ],
    "nature": [
        "Walk a well-marked scenic trail",
        "Visit a nature reserve or botanical garden",
        "Spend time in a major city park",
        "Explore a nearby waterfront or riverside route",
        "Take a guided nature walk",
        "Visit a local viewpoint during daylight hours",
    ],
    "history": [
        "Visit the city's principal history museum",
        "Explore a historic district on a guided walk",
        "Learn about local heritage at a cultural centre",
        "Visit a landmark or historic place of interest",
        "Explore architecture from different periods",
        "Visit a gallery or archive open to the public",
    ],
    "shopping": [
        "Browse a local craft and artisan market",
        "Explore independent shops in a central district",
        "Visit a market known for regional products",
        "Look for locally made textiles and souvenirs",
        "Explore a design or arts district",
        "Visit a weekend market if one is operating",
    ],
    "culture": [
        "Visit a local art gallery",
        "Explore a cultural centre or community museum",
        "Attend a public cultural performance if available",
        "Discover a neighborhood known for its creative scene",
        "Try a locally popular cafe",
        "Explore public art and notable architecture",
    ],
    "generic": [
        "Explore a central neighborhood at a relaxed pace",
        "Visit a major public landmark",
        "Take a break at a local cafe",
        "Explore a public park or garden",
        "Discover a neighborhood on a self-guided walk",
        "Look for a local event taking place during your visit",
    ],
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
    tags = [
        tag for tag, synonyms in INTEREST_MAP.items()
        if any(term == synonym or synonym in term for term in terms for synonym in synonyms)
    ]
    return tags or ["generic"]


def _generate_itinerary(destination: str, days: int, interests: str) -> str:
    """Create a repeatable fallback plan; it is inspiration, not live travel data."""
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
        lines.extend([
            f"Day {day}",
            f"  Morning:   {pool[offset % len(pool)]}",
            f"  Afternoon: {pool[(offset + 1) % len(pool)]}",
            f"  Evening:   {pool[(offset + 2) % len(pool)]}",
            "",
        ])
    lines.append("Note: This is a general planning draft. Verify opening hours, availability, transport, and local conditions before travelling.")
    return "\n".join(lines)


async def _llm_itinerary(destination: str, days: int, interests: str) -> str | None:
    """Generate a plan with OpenAI; return None to activate the safe fallback."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None

    try:
        async with AsyncOpenAI(
            api_key=api_key,
            timeout=AI_TIMEOUT_SECONDS,
            max_retries=1,
        ) as client:
            response = await client.chat.completions.create(
                model=AI_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a careful travel-planning assistant. Create practical "
                            "suggestions, distinguish suggestions from verified facts, never "
                            "invent current opening hours, prices, availability, or safety "
                            "conditions, and tell the traveler to verify time-sensitive details. "
                            "Organize the plan by day with morning, afternoon, and evening."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Plan {days} days in {destination}. Interests: {interests}. "
                            "Keep the pace realistic, include breaks, and avoid claiming that "
                            "venues or events are currently open or available unless verified."
                        ),
                    },
                ],
                temperature=0.5,
                max_tokens=1800,
            )
        content = response.choices[0].message.content
        return content.strip() if content and content.strip() else None
    except Exception:
        logger.exception("AI itinerary generation failed; using fallback.")
        return None


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def index() -> str:
    return FORM_HTML


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": APP_VERSION}


@app.post("/itinerary", response_model=ItineraryResponse)
async def itinerary(payload: ItineraryRequest) -> ItineraryResponse:
    destination = payload.destination.strip()
    interests = payload.interests.strip()
    ai_plan = await _llm_itinerary(destination, payload.days, interests)
    if ai_plan:
        return ItineraryResponse(
            itinerary=ai_plan, source="ai", destination=destination, days=payload.days
        )
    return ItineraryResponse(
        itinerary=_generate_itinerary(destination, payload.days, interests),
        source="fallback",
        destination=destination,
        days=payload.days,
    )


FORM_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#101827"><title>AI Travel Companion</title>
<style>
:root{color-scheme:dark;font-family:Inter,ui-sans-serif,system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(ellipse at 20% 0%,#17435a 0,transparent 45%),#0b1220;color:#edf4ff;display:grid;place-items:center;padding:24px}
main{width:min(100%,680px);padding:clamp(24px,5vw,48px);border:1px solid #ffffff20;border-radius:24px;background:#ffffff0b;backdrop-filter:blur(18px);box-shadow:0 24px 80px #0006}
.eyebrow{color:#70d6cf;text-transform:uppercase;letter-spacing:.16em;font-size:.72rem;font-weight:700}
h1{font-size:clamp(2rem,6vw,3.5rem);line-height:1.04;margin:12px 0}p{color:#aab8cc;line-height:1.6}
label{display:block;margin:18px 0 7px;font-size:.88rem;color:#d7e4f5}
input{width:100%;padding:14px 15px;border-radius:12px;border:1px solid #ffffff25;background:#0b1424;color:#fff;font:inherit}
input:focus{outline:2px solid #70d6cf;outline-offset:2px}
button{margin-top:22px;width:100%;padding:15px;border:0;border-radius:12px;background:linear-gradient(110deg,#70d6cf,#8db8ff);color:#081522;font-weight:800;font-size:1rem;cursor:pointer}
button:disabled{opacity:.6;cursor:wait}#result{white-space:pre-wrap;line-height:1.7;margin-top:24px;color:#d8e4f2}.error{color:#ffaaa7}
</style></head>
<body><main><div class="eyebrow">Travel, thoughtfully planned</div>
<h1>Your next journey starts here.</h1><p>Build a trip outline around the places and experiences you care about.</p>
<form id="form">
<label for="destination">Where do you want to go?</label><input id="destination" name="destination" maxlength="120" placeholder="e.g. Kyoto, Japan" required>
<label for="days">How many days?</label><input id="days" name="days" type="number" min="1" max="30" value="3" required>
<label for="interests">What are you interested in?</label><input id="interests" name="interests" maxlength="200" placeholder="e.g. food, nature, history" required>
<button id="submit" type="submit">Create my itinerary</button></form><div id="result" role="status" aria-live="polite"></div>
</main><script>
const form=document.querySelector('#form'),result=document.querySelector('#result'),button=document.querySelector('#submit');
form.addEventListener('submit',async event=>{event.preventDefault();button.disabled=true;result.className='';result.textContent='Creating your travel plan…';
try{const response=await fetch('/itinerary',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({destination:form.destination.value,days:Number(form.days.value),interests:form.interests.value})});
const data=await response.json();if(!response.ok)throw new Error(data.detail?.[0]?.msg||data.detail||'Unable to create itinerary.');
result.textContent=data.itinerary+(data.source==='fallback'?'\n\nAI is temporarily unavailable; this is a general fallback plan.':'');
}catch(error){result.className='error';result.textContent=error.message;}finally{button.disabled=false;}});
</script></body></html>"""
