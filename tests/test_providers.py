from fastapi import FastAPI
from fastapi.testclient import TestClient

import providers


provider_app = FastAPI()
provider_app.include_router(providers.router)
provider_app.include_router(providers.geo_router)
provider_app.include_router(providers.ai_router)
client = TestClient(provider_app)


def test_readiness_reports_configured_providers_without_secrets(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "geo-test-secret")
    monkeypatch.setenv("GROQ_API_JEY", "groq-test-secret")
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["maps"] == {"provider": "geoapify", "configured": True}
    assert body["ai"]["provider"] == "groq"
    assert "geo-test-secret" not in response.text
    assert "groq-test-secret" not in response.text


def test_readiness_reports_fallback_when_keys_are_missing(monkeypatch):
    monkeypatch.delenv("GEOAPIFY_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_JEY", raising=False)
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["maps"]["configured"] is False
    assert response.json()["ai"]["provider"] == "deterministic-fallback"


def test_destination_search_normalises_geoapify_results(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "test-key")
    providers._cache.clear()

    async def fake_get(path, params):
        assert path == "/v1/geocode/search"
        assert params["text"] == "Abuja"
        return {"results": [{
            "name": "Abuja",
            "formatted": "Abuja, Federal Capital Territory, Nigeria",
            "lat": 9.0579,
            "lon": 7.4951,
            "result_type": "city",
            "country": "Nigeria",
        }]}

    monkeypatch.setattr(providers, "_geoapify_get", fake_get)
    response = client.get("/api/destinations?q=Abuja")
    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["name"] == "Abuja"
    assert result["lat"] == 9.0579
    assert result["lon"] == 7.4951
    assert response.json()["source"] == "Geoapify Geocoding API"


def test_places_search_normalises_geoapify_features(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "test-key")
    providers._cache.clear()

    async def fake_get(path, params):
        assert path == "/v2/places"
        assert params["filter"].startswith("circle:")
        return {"features": [{
            "geometry": {"coordinates": [7.4951, 9.0579]},
            "properties": {
                "place_id": "sample-place",
                "name": "Example Cafe",
                "categories": ["catering.cafe"],
                "formatted": "Example Cafe, Abuja, Nigeria",
                "website": "https://example.test",
                "wheelchair": "yes",
            },
        }]}

    monkeypatch.setattr(providers, "_geoapify_get", fake_get)
    response = client.get("/api/places?lat=9.0579&lon=7.4951&category=food")
    assert response.status_code == 200
    place = response.json()["results"][0]
    assert place["name"] == "Example Cafe"
    assert place["category"] == "cafe"
    assert place["source"] == "Geoapify"
    assert place["wheelchair"] == "yes"


def test_route_uses_geoapify_geometry_and_directions(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "test-key")
    providers._cache.clear()

    async def fake_get(path, params):
        assert path == "/v1/routing"
        assert params["mode"] == "drive"
        return {"features": [{
            "geometry": {"type": "MultiLineString", "coordinates": [[[7.4, 9.0], [7.5, 9.1]]]},
            "properties": {
                "distance": 12000,
                "time": 900,
                "legs": [{"steps": [{
                    "instruction": {"text": "Turn right", "type": "turn", "modifier": "right"},
                    "distance": 120,
                    "time": 15,
                }]}],
            },
        }]}

    monkeypatch.setattr(providers, "_geoapify_get", fake_get)
    response = client.post("/api/route", json={"waypoints": [
        {"lat": 9.0, "lon": 7.4, "name": "Start"},
        {"lat": 9.1, "lon": 7.5, "name": "Finish"},
    ]})
    assert response.status_code == 200
    body = response.json()
    assert body["distance_km"] == 12
    assert body["duration_minutes"] == 15
    assert body["steps"][0]["instruction"] == "Turn right"
    assert body["source"] == "Geoapify Routing API"


def test_itinerary_uses_deterministic_fallback_without_groq_key(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_JEY", raising=False)
    response = client.post("/itinerary", json={
        "destination": "Abuja", "days": 2, "interests": "culture"
    })
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "fallback"
    assert "Day 1" in body["itinerary"]
    assert "Day 2" in body["itinerary"]


def test_invalid_route_waypoint_count_is_rejected():
    response = client.post("/api/route", json={"waypoints": [
        {"lat": 9.0, "lon": 7.4}
    ]})
    assert response.status_code == 422


def test_geoapify_key_is_never_returned_by_readiness(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "private-geo-key")
    monkeypatch.setenv("GROQ_API_KEY", "private-groq-key")
    response = client.get("/ready")
    assert "private-geo-key" not in response.text
    assert "private-groq-key" not in response.text



def test_route_accepts_walking_mode_and_forwards_it_to_geoapify(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "test-key")
    providers._cache.clear()

    async def fake_get(path, params):
        assert path == "/v1/routing"
        assert params["mode"] == "walk"
        return {"features": [{
            "geometry": {"type": "LineString", "coordinates": [[7.4, 9.0], [7.5, 9.1]]},
            "properties": {"distance": 2400, "time": 1800, "legs": []},
        }]}

    monkeypatch.setattr(providers, "_geoapify_get", fake_get)
    response = client.post("/api/route", json={
        "mode": "walk",
        "waypoints": [
            {"lat": 9.0, "lon": 7.4, "name": "Start"},
            {"lat": 9.1, "lon": 7.5, "name": "Finish"},
        ],
    })
    assert response.status_code == 200
    assert response.json()["profile"] == "walk"
    assert response.json()["distance_km"] == 2.4


def test_route_rejects_unsupported_travel_mode():
    response = client.post("/api/route", json={
        "mode": "scooter",
        "waypoints": [
            {"lat": 9.0, "lon": 7.4},
            {"lat": 9.1, "lon": 7.5},
        ],
    })
    assert response.status_code == 422
