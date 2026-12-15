"""Pruebas unitarias para el backend serverless de Vercel (api/index.py)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.index import app

client = TestClient(app)


def test_cloud_config_endpoint(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("YOUTUBE_WEB_CLIENT_ID", "123.apps.googleusercontent.com")
    monkeypatch.setenv("YOUTUBE_WEB_CLIENT_SECRET", "secret-xyz")
    monkeypatch.delenv("APP_PIN", raising=False)

    res = client.get("/api/cloud/config")
    assert res.status_code == 200
    data = res.json()
    assert data["gemini_configured"] is True
    assert data["gemini_model"] == "gemini-3.5-flash-lite"
    assert data["youtube_client_id"] == "123.apps.googleusercontent.com"
    assert data["persistent_auth_enabled"] is True
    assert data["pin_required"] is False

    tok_res = client.get("/api/cloud/auth/token")
    assert tok_res.status_code == 200
    assert tok_res.json()["connected"] is False

    out_res = client.post("/api/cloud/auth/logout")
    assert out_res.status_code == 200
    assert out_res.json()["connected"] is False


def test_cloud_pin_protection(monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("APP_PIN", "4321")

    res = client.post(
        "/api/cloud/gemini/init",
        json={"filename": "demo.mp4", "mime_type": "video/mp4", "size_bytes": 1024},
    )
    assert res.status_code == 401

    res2 = client.post(
        "/api/cloud/gemini/optimize-existing",
        json={"video_id": "abc123", "current_title": "Test"},
    )
    assert res2.status_code == 401
