"""Tests for the AI Travel Companion API."""

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_index_returns_html():
    """GET / returns an HTML page with a form."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "travel" in resp.text.lower()
    assert "<form" in resp.text.lower() or "form" in resp.text.lower()


def test_itinerary_returns_plan():
    """POST /itinerary returns a non-empty itinerary mentioning the destination."""
    resp = client.post(
        "/itinerary",
        json={"destination": "Paris", "days": 3, "interests": "food, history"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "itinerary" in data
    itinerary = data["itinerary"]
    assert len(itinerary) > 0, "Itinerary should not be empty"
    assert "Paris" in itinerary, "Itinerary should mention the destination"


def test_itinerary_has_day_structure():
    """The itinerary should contain day-by-day entries."""
    resp = client.post(
        "/itinerary",
        json={"destination": "Tokyo", "days": 5, "interests": "shopping, nightlife"},
    )
    data = resp.json()
    itinerary = data["itinerary"]
    for day in range(1, 6):
        assert f"Day {day}" in itinerary, f"Missing Day {day}"


def test_itinerary_interests_affect_output():
    """Different interests should produce different itineraries."""
    r1 = client.post(
        "/itinerary",
        json={"destination": "Berlin", "days": 2, "interests": "food"},
    )
    r2 = client.post(
        "/itinerary",
        json={"destination": "Berlin", "days": 2, "interests": "nightlife"},
    )
    # With same seed params they should still differ because interests differ
    assert r1.json()["itinerary"] != r2.json()["itinerary"]


def test_itinerary_single_day():
    """A 1-day trip should still produce a valid itinerary."""
    resp = client.post(
        "/itinerary",
        json={"destination": "Rome", "days": 1, "interests": "history"},
    )
    data = resp.json()
    assert "Day 1" in data["itinerary"]
    assert "Rome" in data["itinerary"]
