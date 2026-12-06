"""Centralized Environment Configuration — Green Corridor (Healthcare)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
ENV_PATH = ROOT_DIR / ".env"

if ENV_PATH.exists():
    load_dotenv(ENV_PATH, override=False)


@dataclass(frozen=True)
class Settings:
    supabase_url: str
    supabase_anon_key: str
    supabase_service_role_key: str
    database_url: str
    app_env: str
    app_host: str
    app_port: int
    allowed_origins: List[str]
    osrm_base_url: str
    eta_planning_speed_kmh: float
    telemetry_retention_hours: int
    auth_rate_limit_max: int
    auth_rate_limit_window_sec: int
    gps_device_secrets: Dict[str, str]
    dedicated_gps_stale_sec: float
    smartphone_gps_stale_sec: float
    dedicated_gps_recovery_fixes: int
    trusted_proxy_ips: List[str]

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_anon_key)

    @property
    def admin_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def database_configured(self) -> bool:
        return bool(self.database_url)


def _parse_device_secrets(raw: str) -> Dict[str, str]:
    text = raw.strip()
    if not text:
        return {}
    if text.startswith("{"):
        try:
            parsed = json.loads(text)
            return {str(k).strip(): str(v).strip() for k, v in parsed.items() if k and v}
        except Exception:
            return {}
    out: Dict[str, str] = {}
    for pair in text.split(","):
        if ":" in pair:
            k, v = pair.split(":", 1)
            if k.strip() and v.strip():
                out[k.strip()] = v.strip()
    return out


def load_settings() -> Settings:
    origins_raw = os.getenv("ALLOWED_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000")
    origins = [o.strip() for o in origins_raw.split(",") if o.strip()]

    return Settings(
        supabase_url=os.getenv("SUPABASE_URL", "").strip().rstrip("/"),
        supabase_anon_key=os.getenv("SUPABASE_ANON_KEY", "").strip(),
        supabase_service_role_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        app_env=os.getenv("APP_ENV", "development").strip(),
        app_host=os.getenv("APP_HOST", "127.0.0.1").strip(),
        app_port=int(os.getenv("APP_PORT", "8000")),
        allowed_origins=origins,
        osrm_base_url=os.getenv(
            "OSRM_BASE_URL", "https://router.project-osrm.org/route/v1/driving"
        ).strip().rstrip("/"),
        eta_planning_speed_kmh=float(os.getenv("ETA_PLANNING_SPEED_KMH", "35")),
        telemetry_retention_hours=int(os.getenv("TELEMETRY_RETENTION_HOURS", "24")),
        auth_rate_limit_max=int(os.getenv("AUTH_RATE_LIMIT_MAX", "10")),
        auth_rate_limit_window_sec=int(os.getenv("AUTH_RATE_LIMIT_WINDOW_SEC", "60")),
        gps_device_secrets=_parse_device_secrets(os.getenv("GPS_DEVICE_SECRETS", "")),
        dedicated_gps_stale_sec=float(os.getenv("DEDICATED_GPS_STALE_SEC", "20")),
        smartphone_gps_stale_sec=float(os.getenv("SMARTPHONE_GPS_STALE_SEC", "45")),
        dedicated_gps_recovery_fixes=int(os.getenv("DEDICATED_GPS_RECOVERY_FIXES", "2")),
        trusted_proxy_ips=[
            ip.strip()
            for ip in os.getenv("TRUSTED_PROXY_IPS", "127.0.0.1,::1").split(",")
            if ip.strip()
        ],
    )


settings = load_settings()


def validate_startup_config(cfg: Settings = settings) -> dict:
    """Validate configuration at startup without exposing private keys."""
    if cfg.eta_planning_speed_kmh < 10 or cfg.eta_planning_speed_kmh > 80:
        raise ValueError("ETA_PLANNING_SPEED_KMH must be between 10 and 80")
    return {
        "app_env": cfg.app_env,
        "supabase_configured": cfg.supabase_configured,
        "admin_configured": cfg.admin_configured,
        "database_configured": cfg.database_configured,
        "osrm_configured": bool(cfg.osrm_base_url),
        "eta_planning_speed_kmh": cfg.eta_planning_speed_kmh,
    }
