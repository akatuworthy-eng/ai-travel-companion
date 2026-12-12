import pytest
from fastapi.testclient import TestClient

import cloud
import main

client = TestClient(main.app)


def test_cloud_config_does_not_claim_enabled_without_credentials(monkeypatch):
    monkeypatch.setattr(cloud, "SUPABASE_URL", "")
    monkeypatch.setattr(cloud, "SUPABASE_PUBLISHABLE_KEY", "")
    response = client.get("/api/cloud/config")
    assert response.status_code == 200
    assert response.json() == {"enabled": False, "url": "", "publishable_key": ""}


def test_cloud_config_exposes_only_publishable_configuration(monkeypatch):
    monkeypatch.setattr(cloud, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(cloud, "SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    response = client.get("/api/cloud/config")
    assert response.status_code == 200
    assert response.json() == {
        "enabled": True,
        "url": "https://example.supabase.co",
        "publishable_key": "sb_publishable_test",
    }
    assert "service_role" not in response.text


def test_cloud_journeys_require_authentication(monkeypatch):
    monkeypatch.setattr(cloud, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(cloud, "SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    response = client.get("/api/journeys")
    assert response.status_code == 401


def test_route_instruction_formats_turn_direction_and_street():
    assert cloud._format_maneuver_instruction(
        {"type": "turn", "modifier": "left"}, "King Street"
    ) == "Turn left onto King Street"


def test_route_instruction_formats_arrival():
    assert cloud._format_maneuver_instruction(
        {"type": "arrive"}, ""
    ) == "Arrive at your destination"


def test_route_instruction_formats_uturn():
    assert cloud._format_maneuver_instruction(
        {"type": "turn", "modifier": "uturn"}, ""
    ) == "Make a U-turn"


def test_route_endpoint_returns_route_without_account_auth(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "code": "Ok",
                "routes": [{
                    "distance": 10000,
                    "duration": 900,
                    "geometry": {"type": "LineString", "coordinates": [[7.0, 9.0], [7.1, 9.1]]},
                    "legs": [{
                        "steps": [{
                            "name": "King Street",
                            "maneuver": {"type": "turn", "modifier": "left"},
                            "distance": 250,
                            "duration": 30,
                        }]
                    }],
                }],
            }

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr(cloud.httpx, "AsyncClient", FakeAsyncClient)
    monkeypatch.setattr(cloud, "_last_route_request", 0.0)
    cloud._route_cache.clear()
    response = client.post(
        "/api/route",
        json={"waypoints": [
            {"lat": 9.0, "lon": 7.0, "name": "Start"},
            {"lat": 9.1, "lon": 7.1, "name": "Finish"},
        ]},
    )
    assert response.status_code == 200
    assert response.json()["distance_km"] == 10.0
    assert response.json()["steps"][0]["instruction"] == "Turn left onto King Street"


def test_route_requires_at_least_two_waypoints():
    response = client.post(
        "/api/route",
        json={"waypoints": [{"lat": 9.0, "lon": 7.0, "name": "A"}]},
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "waypoints",
    [
        [{"lat": 91, "lon": 7}, {"lat": 9, "lon": 8}],
        [{"lat": 9, "lon": 181}, {"lat": 9, "lon": 8}],
        [{"lat": 9, "lon": 7}] * 11,
    ],
)
def test_route_rejects_invalid_waypoints(waypoints):
    response = client.post("/api/route", json={"waypoints": waypoints})
    assert response.status_code == 422


def test_cloud_static_asset_is_served():
    response = client.get("/static/cloud.js")
    assert response.status_code == 200
    assert "signInWithPassword" in response.text
    assert "Build a road route" in response.text


def test_travel_data_endpoints_require_a_valid_session(monkeypatch):
    monkeypatch.setattr(cloud, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(cloud, "SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    assert client.get("/api/travel-data").status_code == 401
    assert client.put("/api/travel-data", json={"data": {"journal": []}}).status_code == 401


@pytest.mark.parametrize(
    "payload",
    [
        {"data": {"unknown": []}},
        {"data": {"journal": "not-a-list"}},
        {"data": {"budget": "not-an-object"}},
        {"data": {"journal": [{"text": "x" * 61000}]}},
    ],
)
def test_travel_data_rejects_unsupported_or_oversized_payloads(payload):
    response = client.put("/api/travel-data", json=payload)
    assert response.status_code == 422


def test_cloud_data_export_and_deletion_require_authentication(monkeypatch):
    monkeypatch.setattr(cloud, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(cloud, "SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    assert client.get("/api/account-data/export").status_code == 401
    assert client.delete("/api/account-data").status_code == 401


def test_travel_data_upsert_is_scoped_to_verified_user(monkeypatch):
    captured = {}

    async def fake_auth(_authorization):
        return "https://example.supabase.co", "publishable", "user-token", "11111111-1111-4111-8111-111111111111"

    async def fake_db(base_url, api_key, token, method, **kwargs):
        captured.update({"base_url": base_url, "api_key": api_key, "token": token, "method": method, **kwargs})
        return [{"data": {"journal": []}, "updated_at": "2026-12-12T00:00:00Z"}]

    monkeypatch.setattr(cloud, "_authenticated_user", fake_auth)
    monkeypatch.setattr(cloud, "_db_request", fake_db)
    response = client.put(
        "/api/travel-data",
        headers={"Authorization": "Bearer user-token"},
        json={"data": {"journal": [], "packing": [], "documents": [], "reminders": [], "preferences": {}}},
    )
    assert response.status_code == 200
    assert captured["table"] == "user_travel_data"
    assert captured["method"] == "POST"
    assert captured["payload"]["user_id"] == "11111111-1111-4111-8111-111111111111"
    assert captured["prefer"] == "resolution=merge-duplicates,return=representation"


def test_cloud_script_offers_data_export_and_delete_controls():
    response = client.get("/static/cloud.js")
    assert response.status_code == 200
    assert "/api/account-data/export" in response.text
    assert "/api/account-data" in response.text
    assert "does not delete your login" in response.text


def test_cloud_data_deletion_uses_atomic_user_scoped_rpc(monkeypatch):
    captured = {}

    async def fake_auth(_authorization):
        return "https://example.supabase.co", "publishable", "user-token", "11111111-1111-4111-8111-111111111111"

    async def fake_db(base_url, api_key, token, method, **kwargs):
        captured.update({"method": method, **kwargs})
        return []

    monkeypatch.setattr(cloud, "_authenticated_user", fake_auth)
    monkeypatch.setattr(cloud, "_db_request", fake_db)
    response = client.delete("/api/account-data", headers={"Authorization": "Bearer user-token"})
    assert response.status_code == 204
    assert captured["method"] == "POST"
    assert captured["table"] == "rpc/delete_my_roam_data"

def test_shared_trip_endpoints_require_authentication(monkeypatch):
    monkeypatch.setattr(cloud, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(cloud, "SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    assert client.get("/api/shared-trips").status_code == 401
    assert client.post("/api/shared-trips", json={"title": "Trip", "journey": {"destination": "Paris"}}).status_code == 401
    assert client.post("/api/shared-trip-invitations/accept", json={"token": "x" * 40}).status_code == 401


def test_shared_trip_create_scopes_owner_to_verified_user(monkeypatch):
    captured = {}
    async def fake_auth(_authorization):
        return "https://example.supabase.co", "publishable", "user-token", "11111111-1111-4111-8111-111111111111"
    async def fake_db(base_url, api_key, token, method, **kwargs):
        captured.update({"method": method, **kwargs})
        return [{"id": "22222222-2222-4222-8222-222222222222", "owner_id": "11111111-1111-4111-8111-111111111111", "title": "Paris", "journey": {"destination": "Paris"}}]
    monkeypatch.setattr(cloud, "_authenticated_user", fake_auth)
    monkeypatch.setattr(cloud, "_db_request", fake_db)
    response = client.post(
        "/api/shared-trips",
        headers={"Authorization": "Bearer user-token"},
        json={"title": "Paris", "journey": {"destination": "Paris"}},
    )
    assert response.status_code == 201
    assert captured["table"] == "shared_trips"
    assert captured["payload"]["owner_id"] == "11111111-1111-4111-8111-111111111111"


def test_shared_trip_update_rejects_empty_and_invalid_ids():
    assert client.patch(
        "/api/shared-trips/not-a-uuid",
        headers={"Authorization": "Bearer token"},
        json={"title": "Changed"},
    ).status_code == 422
    assert client.patch(
        "/api/shared-trips/22222222-2222-4222-8222-222222222222",
        headers={"Authorization": "Bearer token"},
        json={},
    ).status_code == 422


def test_shared_trip_invitation_stores_only_token_hash(monkeypatch):
    captured = {}
    async def fake_auth(_authorization):
        return "https://example.supabase.co", "publishable", "user-token", "11111111-1111-4111-8111-111111111111"
    async def fake_db(base_url, api_key, token, method, **kwargs):
        captured.update({"method": method, **kwargs})
        return [{
            "id": "33333333-3333-4333-8333-333333333333",
            "trip_id": "22222222-2222-4222-8222-222222222222",
            "invited_email": "friend@example.com",
            "role": "editor",
            "expires_at": "2026-12-20T00:00:00+00:00",
        }]
    monkeypatch.setattr(cloud, "_authenticated_user", fake_auth)
    monkeypatch.setattr(cloud, "_db_request", fake_db)
    response = client.post(
        "/api/shared-trips/22222222-2222-4222-8222-222222222222/invitations",
        headers={"Authorization": "Bearer user-token"},
        json={"email": "Friend@Example.com", "role": "editor", "expires_in_days": 8},
    )
    assert response.status_code == 201
    assert captured["table"] == "shared_trip_invitations"
    assert captured["payload"]["invited_email"] == "friend@example.com"
    assert len(captured["payload"]["token_hash"]) == 64
    assert captured["payload"]["token_hash"] != response.json()["token"]
    assert response.json()["token"] in response.json()["invite_url"]


def test_shared_trip_invite_acceptance_hashes_token_for_rpc(monkeypatch):
    captured = {}
    async def fake_auth(_authorization):
        return "https://example.supabase.co", "publishable", "user-token", "11111111-1111-4111-8111-111111111111"
    async def fake_db(base_url, api_key, token, method, **kwargs):
        captured.update({"method": method, **kwargs})
        return "22222222-2222-4222-8222-222222222222"
    monkeypatch.setattr(cloud, "_authenticated_user", fake_auth)
    monkeypatch.setattr(cloud, "_db_request", fake_db)
    response = client.post(
        "/api/shared-trip-invitations/accept",
        headers={"Authorization": "Bearer user-token"},
        json={"token": "a" * 40},
    )
    assert response.status_code == 200
    assert captured["table"] == "rpc/accept_shared_trip_invite"
    assert captured["payload"]["p_token_hash"] == cloud.hashlib.sha256(("a" * 40).encode()).hexdigest()


def test_shared_trip_rejects_oversized_journey_payload():
    response = client.post(
        "/api/shared-trips",
        headers={"Authorization": "Bearer token"},
        json={"title": "Too large", "journey": {"notes": "x" * 250_000}},
    )
    assert response.status_code == 422
