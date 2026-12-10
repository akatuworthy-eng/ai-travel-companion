from fastapi.testclient import TestClient

import main


client = TestClient(main.app)


def test_health_endpoint_reports_running_version():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["version"] == main.APP_VERSION


def test_readiness_does_not_expose_secret_values(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "browser-restricted-test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "private-test-secret")
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["maps"] == {"provider": "google", "configured": True}
    assert body["ai"]["configured"] is True
    assert "private-test-secret" not in response.text
    assert "browser-restricted-test-key" not in response.text


def test_maps_config_returns_only_google_browser_key(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "restricted-browser-key")
    response = client.get("/api/maps/config")
    assert response.status_code == 200
    assert response.json() == {"provider": "google", "api_key": "restricted-browser-key"}


def test_maps_config_falls_back_without_key(monkeypatch):
    monkeypatch.delenv("GOOGLE_MAPS_API_KEY", raising=False)
    response = client.get("/api/maps/config")
    assert response.status_code == 200
    assert response.json() == {"provider": "leaflet", "api_key": ""}


def test_itinerary_rejects_invalid_duration():
    response = client.post("/itinerary", json={
        "destination": "Abuja", "days": 0, "interests": "culture"
    })
    assert response.status_code == 422


def test_itinerary_uses_deterministic_fallback_when_ai_key_missing(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    response = client.post("/itinerary", json={
        "destination": "Abuja", "days": 2, "interests": "culture"
    })
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "fallback"
    assert body["destination"] == "Abuja"
    assert "Day 1" in body["itinerary"]
    assert "Day 2" in body["itinerary"]


def test_destination_search_requires_query():
    response = client.get("/api/destinations")
    assert response.status_code == 422


def test_places_endpoint_validates_coordinates():
    response = client.get("/api/places?lat=100&lon=0")
    assert response.status_code == 422


def test_route_requires_at_least_two_waypoints():
    response = client.post("/api/route", json={
        "waypoints": [{"lat": 9.05, "lon": 7.49, "name": "Abuja"}]
    })
    assert response.status_code == 422
