"""
Phase M.1 — Independent Review Corrections Regression Tests
Green Corridor (Healthcare) — Bengaluru
"""

from __future__ import annotations

from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient

from backend.core import security
from backend.core.exceptions import AppError
from backend.main import app
from backend.services.camera_vision_service import camera_vision_service
from backend.services.routing_service import _parse_geojson_coordinates


@pytest.fixture()
def client():
    return TestClient(app)


def test_health_reports_real_camera_state_without_starting_workers(client: TestClient, monkeypatch):
    camera_vision_service.shutdown()
    # Empty videos -> no_footage_configured, 0 workers started
    monkeypatch.setattr(camera_vision_service, "discover_videos", lambda: [])
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["details"]["camera_service"] == "no_footage_configured"
    assert body["details"]["camera_workers_active"] == 0
    assert "supabase_service_role_key" not in str(body)

    # Discovered videos but 0 workers -> idle
    monkeypatch.setattr(camera_vision_service, "discover_videos", lambda: [SimpleNamespace(filename="demo.mp4")])
    r2 = client.get("/api/v1/health")
    assert r2.status_code == 200
    assert r2.json()["details"]["camera_service"] == "idle"
    assert r2.json()["details"]["camera_discovered_videos"] == 1


def test_route_geojson_coordinate_validation():
    # 2D GeoJSON [lng, lat] -> [lat, lng]
    c2 = _parse_geojson_coordinates([[77.5800, 12.9600], [77.5900, 12.9700]])
    assert c2 == [[12.96, 77.58], [12.97, 77.59]]

    # 3D GeoJSON [lng, lat, alt] -> [lat, lng]
    c3 = _parse_geojson_coordinates([[77.5800, 12.9600, 920.5], [77.5900, 12.9700, 925.0]])
    assert c3 == [[12.96, 77.58], [12.97, 77.59]]

    # Empty or single-point geometry rejected
    for bad in ([], [[77.58, 12.96]], None):
        with pytest.raises(AppError):
            _parse_geojson_coordinates(bad)

    # Malformed element at index 1 (even though index 0 is valid!) rejected
    with pytest.raises(AppError):
        _parse_geojson_coordinates([[77.58, 12.96], [77.59]])

    # Non-numeric, NaN/Inf, and out-of-range coordinates rejected
    for bad_pt in (["bad", 12.96], [float("nan"), 12.96], [float("inf"), 12.96], [77.58, 95.0], [181.0, 12.96]):
        with pytest.raises(AppError):
            _parse_geojson_coordinates([[77.58, 12.96], bad_pt])


def test_client_ip_trust_and_rate_limit_spoof_protection(monkeypatch):
    from dataclasses import replace as dc_replace
    monkeypatch.setattr(security, "settings", dc_replace(security.settings, trusted_proxy_ips=["127.0.0.1", "::1"]))

    def _req(peer_ip: str, xff: str = "", cf: str = ""):
        headers = {}
        if xff:
            headers["x-forwarded-for"] = xff
        if cf:
            headers["cf-connecting-ip"] = cf
        return SimpleNamespace(client=SimpleNamespace(host=peer_ip), headers=headers)

    # Untrusted peer spoofing X-Forwarded-For & CF-Connecting-IP -> headers ignored!
    assert security.get_client_ip(_req("203.0.113.50", xff="198.51.100.1", cf="198.51.100.2")) == "203.0.113.50"

    # Spoofed X-Forwarded-For rotation cannot bypass rate limiter
    limiter = security.InMemoryRateLimiter(max_attempts=2, window_sec=60)
    for spoof in ("10.0.0.1", "10.0.0.2"):
        ip = security.get_client_ip(_req("203.0.113.99", xff=spoof))
        limiter.check(f"{ip}:off-001")
    with pytest.raises(AppError) as exc:
        ip3 = security.get_client_ip(_req("203.0.113.99", xff="10.0.0.3"))
        limiter.check(f"{ip3}:off-001")
    assert exc.value.status_code == 429

    # Trusted local proxy (cloudflared on 127.0.0.1) honors CF-Connecting-IP / X-Forwarded-For
    assert security.get_client_ip(_req("127.0.0.1", cf="198.51.100.77")) == "198.51.100.77"
    assert security.get_client_ip(_req("::1", xff="198.51.100.88, 127.0.0.1")) == "198.51.100.88"
