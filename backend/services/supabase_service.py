"""Supabase Auth & PostgREST Client Wrapper with Connection Pooling & Timing Logs."""

from __future__ import annotations

import asyncio
import logging
import time
import weakref
from typing import Any, Dict, List, Optional
import httpx

from ..core.config import settings
from ..core.exceptions import AppError

logger = logging.getLogger("green_corridor.supabase")

_http_clients: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient]" = weakref.WeakKeyDictionary()


def get_http_client() -> httpx.AsyncClient:
    """Reuse a single pooled AsyncClient per running event loop to avoid repeated TLS handshakes."""
    loop = asyncio.get_running_loop()
    client = _http_clients.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(10.0, connect=5.0, read=10.0, write=5.0, pool=5.0),
            limits=httpx.Limits(max_connections=30, max_keepalive_connections=15),
        )
        _http_clients[loop] = client
    return client


async def close_http_client() -> None:
    for loop, client in list(_http_clients.items()):
        if not client.is_closed:
            await client.aclose()
    _http_clients.clear()


def _anon_headers(user_token: Optional[str] = None) -> Dict[str, str]:
    headers = {
        "apikey": settings.supabase_anon_key,
        "Content-Type": "application/json",
    }
    if user_token:
        headers["Authorization"] = f"Bearer {user_token}"
    else:
        headers["Authorization"] = f"Bearer {settings.supabase_anon_key}"
    return headers


def staff_id_to_auth_email(staff_id: str) -> str:
    """
    Internal mapping from Staff/Driver/Officer ID (string, preserving leading zeros)
    to Supabase Auth email. Never exposed to the browser client.
    """
    clean = str(staff_id).strip().lower().replace(" ", "")
    if "@" in clean:
        return clean
    return f"{clean}@greencorridor.local"


async def sign_in_with_password(staff_id: str, password: str) -> Dict[str, Any]:
    if not settings.supabase_configured:
        logger.error("auth_signin: Supabase URL or key not configured")
        raise AppError(503, "SUPABASE_NOT_CONFIGURED", "Authentication service is not configured.")

    email = staff_id_to_auth_email(staff_id)
    url = f"{settings.supabase_url}/auth/v1/token?grant_type=password"
    client = get_http_client()
    t0 = time.perf_counter()

    try:
        resp = await client.post(
            url,
            headers=_anon_headers(),
            json={"email": email, "password": password},
        )
    except httpx.TimeoutException as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000)
        logger.warning("[auth_timing] stage=supabase_auth staff_id=%s status=TIMEOUT elapsed_ms=%s", staff_id, elapsed_ms)
        raise AppError(504, "AUTH_TIMEOUT", "Authentication request timed out.") from exc
    except httpx.RequestError as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000)
        logger.warning("[auth_timing] stage=supabase_auth staff_id=%s status=UNREACHABLE elapsed_ms=%s", staff_id, elapsed_ms)
        raise AppError(503, "AUTH_UNAVAILABLE", "Authentication service unavailable.") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000)
    logger.info("[auth_timing] stage=supabase_auth staff_id=%s http_status=%s elapsed_ms=%s", staff_id, resp.status_code, elapsed_ms)

    if resp.status_code in (400, 401):
        err_body = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        err_code = str(err_body.get("error_code") or err_body.get("msg") or "").lower()
        if "confirm" in err_code:
            raise AppError(403, "UNCONFIRMED_ACCOUNT", "Account is not confirmed.")
        raise AppError(401, "INVALID_CREDENTIALS", "Invalid credentials.")
    if resp.status_code == 429:
        raise AppError(429, "RATE_LIMITED", "Too many login attempts. Please wait and try again.")
    if resp.status_code >= 500:
        raise AppError(503, "AUTH_UNAVAILABLE", "Authentication service unavailable.")
    if resp.status_code != 200:
        raise AppError(401, "AUTH_FAILED", "Authentication failed.")

    return resp.json()


async def refresh_session(refresh_token: str) -> Dict[str, Any]:
    if not settings.supabase_configured:
        raise AppError(503, "SUPABASE_NOT_CONFIGURED", "Authentication service is not configured.")

    url = f"{settings.supabase_url}/auth/v1/token?grant_type=refresh_token"
    client = get_http_client()
    try:
        resp = await client.post(
            url,
            headers=_anon_headers(),
            json={"refresh_token": refresh_token},
        )
    except httpx.TimeoutException as exc:
        raise AppError(504, "AUTH_TIMEOUT", "Authentication request timed out.") from exc
    except httpx.RequestError as exc:
        raise AppError(503, "AUTH_UNAVAILABLE", "Authentication service unavailable.") from exc

    if resp.status_code != 200:
        raise AppError(401, "SESSION_EXPIRED", "Session expired. Please sign in again.")
    return resp.json()


async def sign_out(access_token: str) -> None:
    if not settings.supabase_configured or not access_token:
        return
    url = f"{settings.supabase_url}/auth/v1/logout"
    try:
        await get_http_client().post(url, headers=_anon_headers(access_token))
    except httpx.RequestError:
        pass


async def get_auth_user(access_token: str) -> Dict[str, Any]:
    if not settings.supabase_configured:
        raise AppError(503, "SUPABASE_NOT_CONFIGURED", "Authentication service is not configured.")

    url = f"{settings.supabase_url}/auth/v1/user"
    client = get_http_client()
    t0 = time.perf_counter()
    try:
        resp = await client.get(url, headers=_anon_headers(access_token))
    except httpx.TimeoutException as exc:
        elapsed_ms = round((time.perf_counter() - t0) * 1000)
        logger.warning("[auth_timing] stage=token_verify status=TIMEOUT elapsed_ms=%s", elapsed_ms)
        raise AppError(504, "AUTH_TIMEOUT", "Authentication request timed out.") from exc
    except httpx.RequestError as exc:
        raise AppError(503, "AUTH_UNAVAILABLE", "Authentication service unavailable.") from exc

    elapsed_ms = round((time.perf_counter() - t0) * 1000)
    logger.info("[auth_timing] stage=token_verify http_status=%s elapsed_ms=%s", resp.status_code, elapsed_ms)

    if resp.status_code != 200:
        raise AppError(401, "INVALID_TOKEN", "Session expired or invalid.")
    return resp.json()


async def fetch_user_profile_and_assignment(
    user_id: str,
    access_token: str,
) -> Dict[str, Any]:
    """
    Fetch profile + active ambulance assignment using pooled HTTP + user RLS token.
    Logs sanitized per-stage timings and separates DB unavailability from missing rows.
    """
    if not settings.supabase_configured:
        raise AppError(503, "DATABASE_UNAVAILABLE", "Database service is not configured.")

    headers = _anon_headers(access_token)
    client = get_http_client()

    t_prof = time.perf_counter()
    try:
        prof_resp = await client.get(
            f"{settings.supabase_url}/rest/v1/profiles?id=eq.{user_id}&select=*",
            headers=headers,
        )
    except httpx.TimeoutException as exc:
        logger.warning("[auth_timing] stage=profile_lookup user_id=%s status=TIMEOUT elapsed_ms=%s", user_id, round((time.perf_counter() - t_prof) * 1000))
        raise AppError(504, "DATABASE_TIMEOUT", "Database request timed out.") from exc
    except httpx.RequestError as exc:
        logger.warning("[auth_timing] stage=profile_lookup user_id=%s status=UNREACHABLE", user_id)
        raise AppError(503, "DATABASE_UNAVAILABLE", "Database unavailable.") from exc

    logger.info(
        "[auth_timing] stage=profile_lookup user_id=%s http_status=%s elapsed_ms=%s",
        user_id, prof_resp.status_code, round((time.perf_counter() - t_prof) * 1000),
    )

    if prof_resp.status_code != 200:
        err_code = ""
        try:
            err_code = str(prof_resp.json().get("code") or "")
        except Exception:
            pass
        logger.error("profile_lookup failed user_id=%s status=%s pg_code=%s", user_id, prof_resp.status_code, err_code)
        raise AppError(503, "DATABASE_UNAVAILABLE", "Database unavailable.")

    profiles = prof_resp.json()
    if not profiles:
        logger.warning("profile_lookup empty user_id=%s", user_id)
        raise AppError(403, "ACCOUNT_NOT_PROVISIONED", "Account is not provisioned.")

    profile = profiles[0]
    assignment = None
    ambulance = None

    if profile.get("role") == "DRIVER":
        t_assign = time.perf_counter()
        try:
            assign_resp = await client.get(
                f"{settings.supabase_url}/rest/v1/ambulance_assignments"
                f"?driver_id=eq.{user_id}&is_active=eq.true&select=id,ambulance_id",
                headers=headers,
            )
        except httpx.TimeoutException as exc:
            logger.warning("[auth_timing] stage=assignment_lookup user_id=%s status=TIMEOUT elapsed_ms=%s", user_id, round((time.perf_counter() - t_assign) * 1000))
            raise AppError(504, "DATABASE_TIMEOUT", "Database request timed out.") from exc
        except httpx.RequestError as exc:
            raise AppError(503, "DATABASE_UNAVAILABLE", "Database unavailable.") from exc

        logger.info(
            "[auth_timing] stage=assignment_lookup user_id=%s http_status=%s elapsed_ms=%s",
            user_id, assign_resp.status_code, round((time.perf_counter() - t_assign) * 1000),
        )

        if assign_resp.status_code != 200:
            err_code = ""
            try:
                err_code = str(assign_resp.json().get("code") or "")
            except Exception:
                pass
            logger.error("assignment_lookup failed user_id=%s status=%s pg_code=%s", user_id, assign_resp.status_code, err_code)
            raise AppError(503, "DATABASE_UNAVAILABLE", "Database unavailable.")

        rows = assign_resp.json()
        if len(rows) > 1:
            logger.error("conflicting_assignments user_id=%s count=%s", user_id, len(rows))
            raise AppError(
                409,
                "CONFLICTING_AMBULANCE_ASSIGNMENT",
                "Conflicting active ambulance assignments detected. Contact an administrator.",
            )

        if rows:
            assignment = rows[0]
            amb_id = assignment.get("ambulance_id")
            if amb_id:
                t_amb = time.perf_counter()
                try:
                    amb_resp = await client.get(
                        f"{settings.supabase_url}/rest/v1/ambulances"
                        f"?id=eq.{amb_id}&select=id,ambulance_code,vehicle_registration,vehicle_name,home_hospital_id,gps_device_id",
                        headers=headers,
                    )
                except httpx.TimeoutException as exc:
                    raise AppError(504, "DATABASE_TIMEOUT", "Database request timed out.") from exc
                except httpx.RequestError as exc:
                    raise AppError(503, "DATABASE_UNAVAILABLE", "Database unavailable.") from exc

                logger.info(
                    "[auth_timing] stage=ambulance_lookup user_id=%s http_status=%s elapsed_ms=%s",
                    user_id, amb_resp.status_code, round((time.perf_counter() - t_amb) * 1000),
                )
                if amb_resp.status_code != 200:
                    raise AppError(503, "DATABASE_UNAVAILABLE", "Unable to load assigned ambulance.")
                amb_rows = amb_resp.json()
                if amb_rows:
                    ambulance = amb_rows[0]
                else:
                    logger.warning("ambulance_lookup empty user_id=%s ambulance_id=%s", user_id, amb_id)
        else:
            logger.warning("assignment_lookup empty user_id=%s staff_id=%s", user_id, profile.get("staff_id"))

    hospital_assignment = None
    if profile.get("role") == "HOSPITAL_STAFF":
        t_hsa = time.perf_counter()
        try:
            hsa_resp = await client.get(
                f"{settings.supabase_url}/rest/v1/hospital_staff_assignments"
                f"?user_id=eq.{user_id}&is_active=eq.true&select=hospital_id",
                headers=headers,
            )
        except httpx.TimeoutException as exc:
            logger.warning(
                "[auth_timing] stage=hospital_assignment_lookup user_id=%s status=TIMEOUT elapsed_ms=%s",
                user_id,
                round((time.perf_counter() - t_hsa) * 1000),
            )
            raise AppError(504, "DATABASE_TIMEOUT", "Database request timed out.") from exc
        except httpx.RequestError as exc:
            raise AppError(503, "DATABASE_UNAVAILABLE", "Database unavailable.") from exc

        logger.info(
            "[auth_timing] stage=hospital_assignment_lookup user_id=%s http_status=%s elapsed_ms=%s",
            user_id,
            hsa_resp.status_code,
            round((time.perf_counter() - t_hsa) * 1000),
        )

        if hsa_resp.status_code != 200:
            err_code = ""
            try:
                err_code = str(hsa_resp.json().get("code") or "")
            except Exception:
                pass
            logger.error(
                "hospital_assignment_lookup failed user_id=%s status=%s pg_code=%s",
                user_id,
                hsa_resp.status_code,
                err_code,
            )
            raise AppError(503, "DATABASE_UNAVAILABLE", "Unable to verify hospital staff assignment.")

        hsa_rows = hsa_resp.json()
        if len(hsa_rows) > 1:
            logger.error("conflicting_hospital_assignments user_id=%s count=%s", user_id, len(hsa_rows))
            raise AppError(
                409,
                "CONFLICTING_HOSPITAL_ASSIGNMENT",
                "Conflicting active hospital assignments detected. Contact an administrator.",
            )
        if hsa_rows:
            hospital_assignment = hsa_rows[0]
        else:
            logger.warning("hospital_assignment_lookup empty user_id=%s staff_id=%s", user_id, profile.get("staff_id"))

    return {
        "profile": profile,
        "assignment": assignment,
        "ambulance": ambulance,
        "hospital_assignment": hospital_assignment,
    }


async def postgrest_select(
    table: str,
    query: str,
    access_token: Optional[str] = None,
) -> Optional[List[Dict[str, Any]]]:
    if not settings.supabase_configured:
        return None
    try:
        resp = await get_http_client().get(
            f"{settings.supabase_url}/rest/v1/{table}?{query}",
            headers=_anon_headers(access_token),
        )
        if resp.status_code == 200:
            return resp.json()
        logger.warning("postgrest_select %s status=%s", table, resp.status_code)
    except httpx.RequestError:
        logger.warning("postgrest_select %s network error", table)
    return None


async def postgrest_insert(
    table: str,
    payload: Dict[str, Any],
    access_token: Optional[str] = None,
    upsert: bool = False,
) -> Optional[List[Dict[str, Any]]]:
    if not settings.supabase_configured:
        return None
    headers = _anon_headers(access_token)
    headers["Prefer"] = "resolution=merge-duplicates,return=representation" if upsert else "return=representation"
    try:
        resp = await get_http_client().post(
            f"{settings.supabase_url}/rest/v1/{table}",
            headers=headers,
            json=payload,
        )
        if resp.status_code in (200, 201):
            return resp.json()
        logger.warning("postgrest_insert %s status=%s", table, resp.status_code)
    except httpx.RequestError:
        logger.warning("postgrest_insert %s network error", table)
    return None


async def postgrest_update(
    table: str,
    match_query: str,
    payload: Dict[str, Any],
    access_token: Optional[str] = None,
) -> Optional[List[Dict[str, Any]]]:
    if not settings.supabase_configured:
        return None
    headers = _anon_headers(access_token)
    headers["Prefer"] = "return=representation"
    try:
        resp = await get_http_client().patch(
            f"{settings.supabase_url}/rest/v1/{table}?{match_query}",
            headers=headers,
            json=payload,
        )
        if resp.status_code == 200:
            return resp.json()
        logger.warning("postgrest_update %s status=%s", table, resp.status_code)
    except httpx.RequestError:
        logger.warning("postgrest_update %s network error", table)
    return None


async def postgrest_rpc(
    fn_name: str,
    payload: Dict[str, Any],
    access_token: Optional[str] = None,
) -> Optional[Any]:
    if not settings.supabase_configured:
        return None
    headers = _anon_headers(access_token)
    try:
        resp = await get_http_client().post(
            f"{settings.supabase_url}/rest/v1/rpc/{fn_name}",
            headers=headers,
            json=payload,
        )
        if resp.status_code in (200, 201):
            return resp.json()
        logger.warning("postgrest_rpc %s status=%s", fn_name, resp.status_code)
    except httpx.RequestError:
        logger.warning("postgrest_rpc %s network error", fn_name)
    return None
