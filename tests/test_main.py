import pytest
from fastapi.testclient import TestClient

import main

client = TestClient(main.app)


@pytest.mark.parametrize(
    "payload",
    [
        {"destination": "Kyoto", "days": 0, "interests": "food"},
        {"destination": "Kyoto", "days": 31, "interests": "food"},
        {"destination": "Kyoto", "days": "many", "interests": "food"},
        {"destination": "", "days": 3, "interests": "food"},
        {"destination": "   ", "days": 3, "interests": "food"},
        {"destination": "Kyoto", "days": 3, "interests": ""},
        {"destination": "Kyoto", "days": 3, "interests": "   "},
        {"destination": "Kyoto", "days": 3, "interests": "food", "unexpected": True},
    ],
)
def test_itinerary_rejects_invalid_input(payload):
    assert client.post("/itinerary", json=payload).status_code == 422


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_itinerary_uses_fallback_when_ai_is_unavailable(monkeypatch):
    async def no_ai(*args):
        return None

    monkeypatch.setattr(main, "_llm_itinerary", no_ai)
    response = client.post(
        "/itinerary",
        json={"destination": "Kyoto", "days": 2, "interests": "food"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "fallback"
    assert body["destination"] == "Kyoto"
    assert body["days"] == 2
    assert "Travel Itinerary for Kyoto (2 days)" in body["itinerary"]


def test_fallback_is_repeatable():
    first = main._generate_itinerary("Kyoto", 3, "food, history")
    second = main._generate_itinerary("Kyoto", 3, "food, history")
    assert first == second


def test_fallback_contains_all_requested_days():
    plan = main._generate_itinerary("Lagos", 4, "culture")
    for day in range(1, 5):
        assert f"Day {day}" in plan


def test_ai_response_is_used_when_available(monkeypatch):
    async def ai(*args):
        return "Day 1: Explore Kyoto."

    monkeypatch.setattr(main, "_llm_itinerary", ai)
    response = client.post(
        "/itinerary",
        json={"destination": "Kyoto", "days": 1, "interests": "history"},
    )
    assert response.status_code == 200
    assert response.json()["source"] == "ai"
    assert response.json()["itinerary"] == "Day 1: Explore Kyoto."
