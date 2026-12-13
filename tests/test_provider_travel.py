from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from main import app
from travel import FlightSearch, StaySearch


def test_flight_search_normalises_iata_codes():
    payload = FlightSearch(
        origin="los",
        destination="lhr",
        departure_date=date.today() + timedelta(days=10),
    )
    assert payload.origin == "LOS"
    assert payload.destination == "LHR"


def test_flight_search_rejects_invalid_airport_code():
    with pytest.raises(ValueError):
        FlightSearch(
            origin="Lagos",
            destination="LHR",
            departure_date=date.today() + timedelta(days=10),
        )


def test_flight_search_rejects_return_before_departure():
    departure = date.today() + timedelta(days=10)
    with pytest.raises(ValueError):
        FlightSearch(
            origin="LOS",
            destination="LHR",
            departure_date=departure,
            return_date=departure,
        )


def test_stay_search_requires_checkout_after_checkin():
    check_in = date.today() + timedelta(days=10)
    with pytest.raises(ValueError):
        StaySearch(
            latitude=6.45,
            longitude=3.39,
            check_in_date=check_in,
            check_out_date=check_in,
            guests=1,
            rooms=1,
        )


def test_flight_search_is_disabled_without_provider_token(monkeypatch):
    monkeypatch.delenv("DUFFEL_ACCESS_TOKEN", raising=False)
    response = TestClient(app).post(
        "/api/travel/flights/search",
        json={
            "origin": "LOS",
            "destination": "LHR",
            "departure_date": (date.today() + timedelta(days=10)).isoformat(),
            "passengers": 1,
            "cabin_class": "economy",
        },
    )
    assert response.status_code == 503
    assert "DUFFEL_ACCESS_TOKEN" in response.json()["detail"]


def test_stay_search_is_disabled_without_provider_token(monkeypatch):
    monkeypatch.delenv("DUFFEL_ACCESS_TOKEN", raising=False)
    check_in = date.today() + timedelta(days=10)
    response = TestClient(app).post(
        "/api/travel/stays/search",
        json={
            "latitude": 6.45,
            "longitude": 3.39,
            "check_in_date": check_in.isoformat(),
            "check_out_date": (check_in + timedelta(days=3)).isoformat(),
            "guests": 1,
            "rooms": 1,
            "radius_km": 5,
        },
    )
    assert response.status_code == 503
    assert "DUFFEL_ACCESS_TOKEN" in response.json()["detail"]
