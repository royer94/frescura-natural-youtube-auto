"""Pruebas básicas para la interfaz web / PWA (FastAPI)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from web_app import app

client = TestClient(app)


def test_pwa_assets_served() -> None:
    assert client.get("/").status_code == 200
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["display"] == "standalone"
    assert client.get("/sw.js").status_code == 200
    assert client.get("/static/icon.svg").status_code == 200


def test_api_status_and_lists() -> None:
    res = client.get("/api/status")
    assert res.status_code == 200
    data = res.json()
    assert data["brand"] == "Frescura Natural Cosméticos"
    assert "pending_count" in data
    assert "uploaded_count" in data

    assert client.get("/api/videos/pending").status_code == 200
    assert client.get("/api/videos/uploaded").status_code == 200
