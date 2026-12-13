"""HMAC-authenticated distributed rate limiting backed by Supabase Postgres."""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
from typing import Any

import httpx

logger = logging.getLogger("ai_travel_companion.rate_limit")


class RateLimitUnavailable(RuntimeError):
    """The shared rate-limit store could not be reached or validated."""


def _client_ip_from_headers(headers: Any, peer_host: str | None) -> str:
    # Render documents the first X-Forwarded-For entry as the original client IP.
    forwarded = headers.get("x-forwarded-for", "")
    candidate = forwarded.split(",", 1)[0].strip() if forwarded else ""
    if not candidate:
        candidate = headers.get("cf-connecting-ip", "").strip()
    if not candidate:
        candidate = peer_host or "unknown"
    # Never pass raw or malformed address strings to the shared limiter.
    try:
        import ipaddress
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return "unknown"


def rate_limit_policy(path: str) -> tuple[str, int, int] | None:
    """Return (bucket, limit, window_seconds) for cost-sensitive routes."""
    if path in {"/itinerary", "/api/assistant"}:
        return ("ai", 10, 60)
    if path.startswith(("/api/destinations", "/api/places", "/api/route", "/api/weather", "/api/travel")):
        return ("discovery", 90, 60)
    if path.startswith("/api/tiles/"):
        return ("tiles", 240, 60)
    if path.startswith((
        "/api/shared-trips",
        "/api/shared-trip-invitations",
        "/api/travel-data",
        "/api/journeys",
        "/api/account-data",
        "/api/auth/",
    )):
        return ("account", 120, 60)
    return None


async def consume_distributed_limit(
    bucket: str,
    subject: str,
    limit: int,
    window_seconds: int,
) -> dict[str, Any] | None:
    """Consume one request quota from the shared Postgres counter.

    Returns None when the limiter is intentionally not configured. Raises
    RateLimitUnavailable when configured infrastructure cannot be reached.
    """
    base_url = os.getenv("SUPABASE_URL", "").rstrip("/")
    api_key = os.getenv("SUPABASE_PUBLISHABLE_KEY") or os.getenv("SUPABASE_ANON_KEY", "")
    secret = os.getenv("ROAM_RATE_LIMIT_SECRET", "")
    if not (base_url and api_key and secret):
        return None
    if not re.fullmatch(r"[a-f0-9]{64}", secret):
        raise RateLimitUnavailable("Rate-limit signing secret is invalid.")

    subject_hash = hashlib.sha256(subject.encode("utf-8")).hexdigest()
    message = f"{bucket}:{subject_hash}:{limit}:{window_seconds}"
    signature = hmac.new(bytes.fromhex(secret), message.encode("utf-8"), hashlib.sha256).hexdigest()
    payload = {
        "p_bucket": bucket,
        "p_subject_hash": subject_hash,
        "p_limit": limit,
        "p_window_seconds": window_seconds,
        "p_signature": signature,
    }
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.post(
                f"{base_url}/rest/v1/rpc/consume_roam_rate_limit",
                json=payload,
                headers={
                    "apikey": api_key,
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
            )
            response.raise_for_status()
            result = response.json()
        if not isinstance(result, dict) or not isinstance(result.get("allowed"), bool):
            raise ValueError("Unexpected distributed rate-limit response.")
        return result
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        raise RateLimitUnavailable("Distributed rate-limit store unavailable.") from exc


def request_subject(headers: Any, peer_host: str | None) -> str:
    """Resolve the client IP using Render's documented forwarding header."""
    return _client_ip_from_headers(headers, peer_host)
