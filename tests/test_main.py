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
        {"destination": "Kyoto", "days": 3, "interests": ""},
    ],
)
def test_itinerary_rejects_invalid_input(payload):
    response = client.post("/itinerary", json=payload)

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_itinerary_uses_fallback_when_ai_is_unavailable(monkeypatch):
    async def no_ai(*args):
        return None

    monkeypatch.setattr(main, "_llm_itinerary", no_ai)
    response = client.post(
        "/itinerary",
        json={"destination": "Kyoto", "days": 2, "interests": "food"},
    )

    assert response.status_code == 200
    assert "Travel Itinerary for Kyoto (2 days)" in response.json()["itinerary"]
