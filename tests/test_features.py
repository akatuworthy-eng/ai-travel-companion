from fastapi import FastAPI
from fastapi.testclient import TestClient

import features

app = FastAPI()
app.include_router(features.router)
client = TestClient(app)


def test_assistant_uses_clear_fallback_without_groq(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_JEY", raising=False)
    response = client.post("/api/assistant", json={
        "destination": "Abuja",
        "question": "How should I organise my days?",
        "days": 3,
        "interests": "food, culture",
        "places": [],
    })
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "fallback"
    assert "Abuja" in body["answer"]
    assert "opening hours" in body["answer"]


def test_assistant_rejects_invalid_payload():
    response = client.post("/api/assistant", json={
        "destination": "A",
        "question": "x",
        "days": 100,
        "interests": "general",
    })
    assert response.status_code == 422


def test_weather_rejects_out_of_range_coordinates():
    response = client.get("/api/weather?lat=120&lon=7.4")
    assert response.status_code == 422
