"""Search-only Duffel integration for flights and stays.

This module deliberately does not create orders, bookings, or payments.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import date
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

logger = logging.getLogger("ai_travel_companion.travel")
router = APIRouter(prefix="/api/travel", tags=["Travel search"])
DUFFEL_BASE = "https://api.duffel.com"
TIMEOUT = httpx.Timeout(25.0, connect=5.0)


class FlightSearch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    origin: str = Field(min_length=3, max_length=3)
    destination: str = Field(min_length=3, max_length=3)
    departure_date: date
    return_date: date | None = None
    passengers: int = Field(default=1, ge=1, le=8)
    cabin_class: str = Field(default="economy", pattern="^(economy|premium_economy|business|first)$")

    @field_validator("origin", "destination")
    @classmethod
    def airport_code(cls, value: str) -> str:
        value = value.upper()
        if not re.fullmatch(r"[A-Z]{3}", value):
            raise ValueError("Use a three-letter IATA airport code.")
        return value

    @model_validator(mode="after")
    def validate_dates(self):
        if self.departure_date < date.today():
            raise ValueError("Departure date must be today or later.")
        if self.return_date and self.return_date <= self.departure_date:
            raise ValueError("Return date must be after departure.")
        return self


class StaySearch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    check_in_date: date
    check_out_date: date
    guests: int = Field(default=1, ge=1, le=8)
    rooms: int = Field(default=1, ge=1, le=5)
    radius_km: int = Field(default=5, ge=1, le=25)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.check_in_date < date.today():
            raise ValueError("Check-in date must be today or later.")
        if self.check_out_date <= self.check_in_date:
            raise ValueError("Check-out date must be after check-in.")
        if self.guests < self.rooms:
            raise ValueError("At least one adult guest is required per room.")
        return self


def _token() -> str:
    token = os.getenv("DUFFEL_ACCESS_TOKEN", "").strip()
    if not token:
        raise HTTPException(
            status_code=503,
            detail="Live travel search is not configured yet. Add DUFFEL_ACCESS_TOKEN to the server environment.",
        )
    return token


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {_token()}",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Duffel-Version": "v2",
    }


async def _post(path: str, body: dict[str, Any]) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.post(f"{DUFFEL_BASE}{path}", json=body, headers=_headers())
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Unexpected provider response.")
            return payload
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning("Duffel search failed with HTTP %s", status)
        if status == 401 or status == 403:
            raise HTTPException(status_code=503, detail="The travel provider credentials are not authorised for this search.")
        if status == 429:
            raise HTTPException(status_code=503, detail="The travel provider is busy. Please try again shortly.")
        raise HTTPException(status_code=502, detail="The travel provider could not complete this search.")
    except (httpx.HTTPError, ValueError):
        logger.exception("Duffel search request failed")
        raise HTTPException(status_code=502, detail="Travel search is temporarily unavailable.")


@router.get("/providers")
async def travel_provider_status() -> dict[str, Any]:
    configured = bool(os.getenv("DUFFEL_ACCESS_TOKEN", "").strip())
    return {
        "flights": {"provider": "Duffel", "configured": configured, "mode": "search_only"},
        "stays": {"provider": "Duffel Stays", "configured": configured, "mode": "search_only"},
        "booking_enabled": False,
        "payments_enabled": False,
    }


@router.post("/flights/search")
async def search_flights(payload: FlightSearch) -> dict[str, Any]:
    slices = [{
        "origin": payload.origin,
        "destination": payload.destination,
        "departure_date": payload.departure_date.isoformat(),
    }]
    if payload.return_date:
        slices.append({
            "origin": payload.destination,
            "destination": payload.origin,
            "departure_date": payload.return_date.isoformat(),
        })
    request_body = {
        "data": {
            "cabin_class": payload.cabin_class,
            "slices": slices,
            "passengers": [{"type": "adult"} for _ in range(payload.passengers)],
        }
    }
    result = await _post("/air/offer_requests?return_offers=true", request_body)
    data = result.get("data") or {}
    offers = data.get("offers") or result.get("offers") or []
    normalised = []
    for offer in offers[:30]:
        owner = offer.get("owner") or {}
        segments = []
        for slice_item in offer.get("slices") or []:
            for segment in slice_item.get("segments") or []:
                origin = segment.get("origin") or {}
                destination = segment.get("destination") or {}
                segments.append({
                    "from": origin.get("iata_code") or origin.get("name"),
                    "to": destination.get("iata_code") or destination.get("name"),
                    "departure": segment.get("departing_at"),
                    "arrival": segment.get("arriving_at"),
                    "carrier": (segment.get("marketing_carrier") or {}).get("name"),
                    "flight_number": segment.get("marketing_carrier_flight_number"),
                })
        normalised.append({
            "id": offer.get("id"),
            "airline": owner.get("name") or "Airline",
            "price": offer.get("total_amount"),
            "currency": offer.get("total_currency"),
            "expires_at": offer.get("expires_at"),
            "segments": segments,
        })
    return {
        "provider": "Duffel",
        "mode": "test" if _token().startswith("duffel_test_") else "live",
        "request_id": data.get("id"),
        "count": len(normalised),
        "offers": normalised,
        "notice": "Search results are indicative and can change. Roam does not create bookings or collect payments.",
    }


@router.post("/stays/search")
async def search_stays(payload: StaySearch) -> dict[str, Any]:
    request_body = {
        "data": {
            "check_in_date": payload.check_in_date.isoformat(),
            "check_out_date": payload.check_out_date.isoformat(),
            "guests": [{"type": "adult"} for _ in range(payload.guests)],
            "rooms": payload.rooms,
            "location": {
                "geographic_coordinates": {
                    "latitude": payload.latitude,
                    "longitude": payload.longitude,
                },
                "radius": payload.radius_km,
            },
            "accommodation_type_includes": ["hotel", "apartment", "hostel", "guest_house"],
        }
    }
    result = await _post("/stays/search", request_body)
    data = result.get("data") or {}
    search_results = data.get("results") or []
    normalised = []
    for item in search_results[:30]:
        accommodation = item.get("accommodation") or {}
        location = accommodation.get("location") or {}
        coords = location.get("geographic_coordinates") or {}
        address = location.get("address") or {}
        normalised.append({
            "id": item.get("id"),
            "accommodation_id": accommodation.get("id"),
            "name": accommodation.get("name") or "Accommodation",
            "type": accommodation.get("type"),
            "rating": accommodation.get("rating"),
            "review_score": accommodation.get("review_score"),
            "review_count": accommodation.get("review_count"),
            "price": item.get("cheapest_rate_total_amount"),
            "currency": item.get("cheapest_rate_currency"),
            "latitude": coords.get("latitude"),
            "longitude": coords.get("longitude"),
            "city": address.get("city_name"),
            "country": address.get("country_code"),
            "photos": [photo.get("url") for photo in (accommodation.get("photos") or [])[:3] if photo.get("url")],
        })
    return {
        "provider": "Duffel Stays",
        "mode": "test" if _token().startswith("duffel_test_") else "live",
        "count": len(normalised),
        "stays": normalised,
        "notice": "Prices and room availability can change. Roam does not create bookings or collect payments.",
    }
