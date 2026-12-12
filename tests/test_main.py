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
    assert main._generate_itinerary("Kyoto", 3, "food, history") == main._generate_itinerary("Kyoto", 3, "food, history")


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


def test_destination_search_returns_geocoded_results(monkeypatch):
    async def fake_search(query):
        assert query == "Kyoto, Japan"
        return [{"name": "Kyoto", "display_name": "Kyoto, Japan", "lat": "35.0116", "lon": "135.7681", "type": "city", "address": {"country": "Japan"}}]

    monkeypatch.setattr(main, "_nominatim_search", fake_search)
    response = client.get("/api/destinations", params={"q": "Kyoto, Japan"})
    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["name"] == "Kyoto"
    assert result["country"] == "Japan"
    assert result["lat"] == pytest.approx(35.0116)


def test_destination_search_rejects_short_query():
    assert client.get("/api/destinations", params={"q": "K"}).status_code == 422


def test_nearby_places_returns_real_place_fields(monkeypatch):
    async def fake_places(lat, lon, radius, category):
        assert lat == pytest.approx(35.0)
        assert lon == pytest.approx(135.0)
        assert radius == 3500
        assert category == "food"
        return [{"id": "osm-node-1", "name": "Example Cafe", "lat": 35.01, "lon": 135.01, "category": "cafe", "address": "", "website": None, "opening_hours": None, "phone": None, "source": "OpenStreetMap"}]

    monkeypatch.setattr(main, "_nearby_places", fake_places)
    response = client.get("/api/places", params={"lat": 35, "lon": 135, "category": "food"})
    assert response.status_code == 200
    assert response.json()["count"] == 1
    assert response.json()["results"][0]["name"] == "Example Cafe"


def test_nearby_places_validates_coordinates_and_category():
    assert client.get("/api/places", params={"lat": 120, "lon": 0}).status_code == 422
    assert client.get("/api/places", params={"lat": 0, "lon": 0, "category": "invalid"}).status_code == 422


def test_homepage_includes_interactive_map_and_saved_journeys():
    response = client.get("/")
    assert response.status_code == 200
    assert "leaflet" in response.text.lower()
    assert "Your saved journeys" in response.text
    assert "Geoapify location data" in response.text



@pytest.mark.parametrize(
    "path,page",
    [
        ("/", "home"),
        ("/explore", "explore"),
        ("/plan", "plan"),
        ("/trips", "trips"),
        ("/assistant", "assistant"),
        ("/profile", "profile"),
    ],
)
def test_roam_pages_render_with_correct_page_identity(path, page):
    response = client.get(path)
    assert response.status_code == 200
    assert f'<body data-page="{page}">' in response.text
    assert 'href="/explore" data-page-link="explore"' in response.text
    assert 'href="/plan" data-page-link="plan"' in response.text
    assert 'href="/trips" data-page-link="trips"' in response.text
    assert 'href="/assistant" data-page-link="assistant"' in response.text
    assert 'href="/profile" data-page-link="profile"' in response.text
    assert '/static/multipage.js?v=1' in response.text


def test_roam_pages_include_product_suite_and_install_manifest():
    response = client.get("/trips")
    assert response.status_code == 200
    assert '/static/product-suite.js?v=1' in response.text
    assert '/static/product-suite.css?v=1' in response.text
    assert '/static/manifest.webmanifest' in response.text


def test_service_worker_is_available_with_root_scope():
    response = client.get("/service-worker.js")
    assert response.status_code == 200
    assert response.headers.get("service-worker-allowed") == "/"
    assert "roam-shell-v3" in response.text
    assert "publicCacheable" in response.text
    assert "/static/destination-guide.js?v=1" in response.text
    assert "'/api/journeys'" not in response.text


def test_destination_guide_returns_reference_payload(monkeypatch):
    async def fake_guide(lat, lon, name):
        assert lat == pytest.approx(9.05)
        assert lon == pytest.approx(7.49)
        assert name == "Abuja"
        return {"found": True, "title": "Abuja", "summary": "A planned city in Nigeria.", "source": "Wikimedia Wikipedia"}

    monkeypatch.setattr(main, "_destination_guide", fake_guide)
    response = client.get("/api/destination-guide", params={"name": "Abuja", "lat": 9.05, "lon": 7.49})
    assert response.status_code == 200
    assert response.json()["found"] is True
    assert response.json()["source"] == "Wikimedia Wikipedia"


def test_destination_guide_validates_coordinates_and_name():
    assert client.get("/api/destination-guide", params={"name": "A", "lat": 9, "lon": 7}).status_code == 422
    assert client.get("/api/destination-guide", params={"name": "Abuja", "lat": 91, "lon": 7}).status_code == 422


def test_security_headers_are_present_on_app_responses():
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=(self)"


def test_private_cloud_responses_are_not_cacheable():
    response = client.get("/api/cloud/config")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["pragma"] == "no-cache"


def test_readiness_reports_integrations_without_exposing_credentials(monkeypatch):
    monkeypatch.setenv("GEOAPIFY_API_KEY", "test-secret")
    monkeypatch.setenv("GROQ_API_KEY", "test-secret")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    response = client.get("/health/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["integrations"]["geoapify"] is True
    assert body["integrations"]["groq"] is True
    assert body["integrations"]["supabase"] is False
    assert "test-secret" not in response.text


def test_request_id_is_returned_for_support_diagnostics():
    response = client.get("/health")
    assert response.status_code == 200
    assert len(response.headers["x-request-id"]) == 16


def test_manifest_has_install_icon():
    response = client.get("/static/manifest.webmanifest")
    assert response.status_code == 200
    manifest = response.json()
    assert manifest["display"] == "standalone"
    assert any(icon["src"] == "/static/roam-icon.svg" for icon in manifest["icons"])


def test_roam_icon_is_served():
    response = client.get("/static/roam-icon.svg")
    assert response.status_code == 200
    assert "<svg" in response.text


def test_trip_schedule_backup_and_share_assets_are_wired():
    product_suite = client.get("/static/product-suite.js").text
    atlas = client.get("/static/atlas.js").text
    share = client.get("/static/roam-next.js").text
    assert "function exportBackup" in product_suite
    assert "function importBackup" in product_suite
    assert "function checkDueReminders" in product_suite
    assert "function renderScheduleWarnings" in atlas
    assert "startTime:p.startTime" in share
    assert "safe(p.startTime)" in share
