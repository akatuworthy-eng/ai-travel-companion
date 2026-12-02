"""AI Travel Companion - FastAPI application."""

from __future__ import annotations

import os
import random
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel, Field
from fastapi.responses import HTMLResponse, JSONResponse

load_dotenv()

app = FastAPI(title="AI Travel Companion", version="0.1.0")


class ItineraryRequest(BaseModel):
    """Validated input for itinerary generation."""

    destination: str = Field(min_length=1, max_length=120)
    days: int = Field(default=3, ge=1, le=30)
    interests: str = Field(default="general", min_length=1, max_length=200)

# ---------------------------------------------------------------------------
# Activity bank for deterministic fallback itineraries
# ---------------------------------------------------------------------------
ACTIVITY_BANK: dict[str, list[str]] = {
    "food": [
        "Visit the local morning market and sample street food",
        "Take a guided food tour of the old quarter",
        "Cooking class with a local chef using seasonal ingredients",
        "Dinner at a family-run restaurant with regional specialties",
        "Taste the city's best coffee at an independent roastery",
        "Explore the brewery district and enjoy a tasting flight",
    ],
    "nature": [
        "Hike the scenic trail to the panoramic overlook",
        "Morning birdwatching at the nature reserve",
        "Kayak along the river at sunrise",
        "Visit the botanical gardens and greenhouse",
        "Picnic in the city's largest park",
        "Sunset walk along the coastal path",
    ],
    "history": [
        "Tour the national museum and its archaeology wing",
        "Walk the historic city walls and ancient gates",
        "Visit the UNESCO World Heritage site just outside town",
        "Explore the old castle and its underground chambers",
        "Join a guided walking tour of colonial-era architecture",
        "See the archives and rare manuscripts at the heritage library",
    ],
    "shopping": [
        "Browse the artisan bazaar for handmade crafts and textiles",
        "Visit the vintage market in the arts district",
        "Shop for local ceramics and pottery studios",
        "Explore the design district's independent boutiques",
        "Pick up spices and specialty goods at the central market",
        "Check out the weekend flea market for unique finds",
    ],
    "nightlife": [
        "Rooftop cocktails with panoramic city views",
        "Live jazz at a basement club in the entertainment quarter",
        "Bar crawl through the trendy warehouse district",
        "Catch a performance at the open-air amphitheater",
        "Night market and food trucks along the waterfront",
        "Dance at the city's most popular electronic music venue",
    ],
    "generic": [
        "Explore the main boulevard and soak in the local atmosphere",
        "Visit the iconic landmark and take in the views",
        "Relax at a charming cafe and people-watch",
        "Stroll through the residential neighborhoods",
        "Enjoy a leisurely riverwalk or waterfront promenade",
        "Attend a local cultural event or festival activity",
    ],
}

INTEREST_MAP = {
    "food": ["food", "cuisine", "culinary", "eat", "dining", "restaurant", "cooking", "taste"],
    "nature": ["nature", "hiking", "outdoors", "park", "garden", "beach", "mountain", "wildlife"],
    "history": ["history", "historical", "museum", "culture", "heritage", "ancient", "architecture"],
    "shopping": ["shopping", "markets", "bazaar", "souvenirs", "stores", "boutique", "artisan"],
    "nightlife": ["nightlife", "bars", "clubs", "entertainment", "music", "concert", "drinks"],
}


def _match_interests(interests_str: str) -> list[str]:
    """Map comma-separated interest words to activity bank tags."""
    keywords = [k.strip().lower() for k in interests_str.split(",") if k.strip()]
    tags: list[str] = []
    for tag, synonyms in INTEREST_MAP.items():
        for kw in keywords:
            if any(s in kw for s in synonyms):
                if tag not in tags:
                    tags.append(tag)
                break
    if not tags:
        tags = ["generic"]
    return tags


def _generate_itinerary(destination: str, days: int, interests: str) -> str:
    """Deterministic day-by-day itinerary from the built-in activity bank."""
    tags = _match_interests(interests)
    pool: list[str] = []
    for tag in tags:
        pool.extend(ACTIVITY_BANK.get(tag, []))
    pool.extend(ACTIVITY_BANK["generic"])

    random.seed(hash((destination.lower(), days, interests.lower())))
    random.shuffle(pool)

    lines: list[str] = [f"Travel Itinerary for {destination} ({days} days)\n"]
    for day in range(1, days + 1):
        morning = pool[(day * 2 - 2) % len(pool)]
        afternoon = pool[(day * 2 - 1) % len(pool)]
        evening = pool[(day * 2) % len(pool)]
        lines.append(f"Day {day}")
        lines.append(f"  Morning:   {morning}")
        lines.append(f"  Afternoon: {afternoon}")
        lines.append(f"  Evening:   {evening}")
        lines.append("")
    return "\n".join(lines)


async def _llm_itinerary(
    destination: str, days: int, interests: str
) -> Optional[str]:
    """Call OpenAI to generate an itinerary. Returns None on any failure."""
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        return None
    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        prompt = (
            f"Create a detailed {days}-day travel itinerary for {destination}. "
            f"The traveler is interested in: {interests}. "
            "Return a day-by-day plan with morning, afternoon, and evening activities."
        )
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            max_tokens=1500,
        )
        return response.choices[0].message.content
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

FORM_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AI Travel Companion</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      background: linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #334155 100%);
      color: #e2e8f0; min-height: 100vh; display: flex;
      align-items: center; justify-content: center; padding: 2rem;
    }
    .card {
      background: rgba(30, 41, 59, 0.8); backdrop-filter: blur(12px);
      border: 1px solid rgba(148, 163, 184, 0.15); border-radius: 1rem;
      padding: 2.5rem; width: 100%; max-width: 520px;
      box-shadow: 0 25px 50px rgba(0,0,0,0.3);
    }
    h1 { font-size: 1.6rem; margin-bottom: 0.3rem; color: #38bdf8; }
    .subtitle { color: #94a3b8; font-size: 0.85rem; margin-bottom: 1.5rem; }
    label { display: block; font-size: 0.8rem; color: #94a3b8;
            text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 0.3rem; }
    input, textarea {
      width: 100%; padding: 0.65rem 0.8rem; border-radius: 0.5rem;
      border: 1px solid rgba(148,163,184,0.2); background: rgba(15,23,42,0.6);
      color: #e2e8f0; font-size: 0.95rem; margin-bottom: 1rem; outline: none;
      transition: border-color 0.2s;
    }
    input:focus, textarea:focus { border-color: #38bdf8; }
    button {
      width: 100%; padding: 0.75rem; border: none; border-radius: 0.5rem;
      background: linear-gradient(135deg, #0ea5e9, #6366f1); color: #fff;
      font-size: 1rem; font-weight: 600; cursor: pointer; transition: opacity 0.2s;
    }
    button:hover { opacity: 0.9; }
    #result {
      margin-top: 1.5rem; white-space: pre-wrap; font-size: 0.88rem;
      line-height: 1.55; color: #cbd5e1; max-height: 60vh; overflow-y: auto;
      border-top: 1px solid rgba(148,163,184,0.15); padding-top: 1rem;
    }
    .loading { color: #38bdf8; font-style: italic; }
  </style>
</head>
<body>
  <div class="card">
    <h1>AI Travel Companion</h1>
    <p class="subtitle">Plan your perfect trip in seconds</p>
    <form id="form">
      <label for="destination">Destination</label>
      <input id="destination" name="destination" placeholder="e.g. Kyoto, Japan" required />
      <label for="days">Trip Length (days)</label>
      <input id="days" name="days" type="number" min="1" max="30" value="3" required />
      <label for="interests">Interests</label>
      <input id="interests" name="interests" placeholder="e.g. food, nature, history" required />
      <button type="submit">Generate Itinerary</button>
    </form>
    <div id="result"></div>
  </div>
  <script>
    document.getElementById('form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const result = document.getElementById('result');
      result.innerHTML = '<span class="loading">Generating your itinerary...</span>';
      const payload = {
        destination: document.getElementById('destination').value,
        days: parseInt(document.getElementById('days').value, 10),
        interests: document.getElementById('interests').value,
      };
      try {
        const res = await fetch('/itinerary', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        const data = await res.json();
        result.textContent = data.itinerary || 'No itinerary generated.';
      } catch (err) {
        result.textContent = 'Error: ' + err.message;
      }
    });
  </script>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse)
async def index():
    """Serve the travel planning form."""
    return FORM_HTML


@app.post("/itinerary")
async def itinerary(payload: ItineraryRequest):
    """Generate a day-by-day itinerary from validated input."""
    destination = payload.destination.strip()
    days = payload.days
    interests = payload.interests.strip()

    if not destination or not interests:
        return JSONResponse(
            status_code=422,
            content={"detail": "Destination and interests must not be blank."},
        )

    # Try LLM first; fall back to deterministic generator
    llm_result = await _llm_itinerary(destination, days, interests)
    plan = llm_result if llm_result else _generate_itinerary(destination, days, interests)

    return JSONResponse({"itinerary": plan})
