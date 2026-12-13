import asyncio
import hashlib
import hmac

import main
import rate_limit


def test_rate_limit_policy_covers_cost_sensitive_routes():
    assert rate_limit.rate_limit_policy("/api/assistant") == ("ai", 10, 60)
    assert rate_limit.rate_limit_policy("/itinerary") == ("ai", 10, 60)
    assert rate_limit.rate_limit_policy("/api/tiles/2/1/1.png") == ("tiles", 240, 60)
    assert rate_limit.rate_limit_policy("/health") is None


def test_request_subject_uses_render_forwarded_client_ip():
    subject = rate_limit.request_subject(
        {"x-forwarded-for": "203.0.113.9, 10.0.0.1"},
        "127.0.0.1",
    )
    assert subject == "203.0.113.9"


def test_request_subject_falls_back_to_peer_ip():
    subject = rate_limit.request_subject({}, "192.0.2.4")
    assert subject == "192.0.2.4"


def test_rate_limit_signature_is_hmac_signed(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "publishable-test")
    monkeypatch.setenv("ROAM_RATE_LIMIT_SECRET", "a" * 64)
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "allowed": True,
                "limit": 10,
                "remaining": 9,
                "reset_at": "2026-12-13T12:01:00Z",
                "retry_after": 60,
            }

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, url, *, json, headers):
            captured.update({"url": url, "json": json, "headers": headers})
            return FakeResponse()

    monkeypatch.setattr(rate_limit.httpx, "AsyncClient", FakeClient)
    result = asyncio.run(rate_limit.consume_distributed_limit("ai", "203.0.113.9", 10, 60))
    subject_hash = hashlib.sha256(b"203.0.113.9").hexdigest()
    message = f"ai:{subject_hash}:10:60"
    expected = hmac.new(bytes.fromhex("a" * 64), message.encode(), hashlib.sha256).hexdigest()
    assert captured["json"]["p_signature"] == expected
    assert captured["json"]["p_subject_hash"] == subject_hash
    assert captured["headers"]["Authorization"] == "Bearer publishable-test"
    assert result["allowed"] is True


def test_ai_endpoint_returns_429_when_distributed_quota_is_exhausted(monkeypatch):
    async def deny(*args, **kwargs):
        return {
            "allowed": False,
            "limit": 10,
            "remaining": 0,
            "reset_at": "2026-12-13T12:01:00Z",
            "retry_after": 17,
        }

    monkeypatch.setattr(main, "consume_distributed_limit", deny)
    from fastapi.testclient import TestClient

    response = TestClient(main.app).post(
        "/itinerary",
        json={"destination": "Paris", "days": 2, "interests": "culture"},
    )
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "17"
    assert response.headers["RateLimit-Remaining"] == "0"
