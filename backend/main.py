"""FastAPI Application Entrypoint — Green Corridor (Healthcare)."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .api import auth, cameras, devices, health, hospitals, hospitals_app, missions, officers, routing, telemetry
from .core.config import ROOT_DIR, settings, validate_startup_config
from .core.exceptions import AppError, register_exception_handlers
from .core.security import resolve_user_from_token
from .services.camera_vision_service import camera_vision_service
from .services.supabase_service import close_http_client
from .websocket.connection_manager import ws_manager

FRONTEND_DIR = ROOT_DIR / "frontend"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_startup_config(settings)
    yield
    camera_vision_service.shutdown()
    await close_http_client()


app = FastAPI(
    title="Green Corridor (Healthcare) — Bengaluru API",
    version="2.0.0",
    docs_url="/api/docs" if settings.app_env == "development" else None,
    redoc_url=None,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

register_exception_handlers(app)


@app.middleware("http")
async def no_cache_dev_static(request, call_next):
    response = await call_next(request)
    if settings.app_env == "development" and not request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(hospitals.router)
app.include_router(hospitals_app.router)
app.include_router(routing.router)
app.include_router(telemetry.router)
app.include_router(devices.router)
app.include_router(missions.router)
app.include_router(officers.router)
app.include_router(cameras.router)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    # Security: never accept access tokens in URL query parameters
    if "token" in websocket.query_params or "access_token" in websocket.query_params:
        await websocket.close(code=1008, reason="Token in query string not permitted")
        return

    await websocket.accept()
    user = None
    try:
        # First message must be {"type": "AUTH", "token": "<bearer>"} within 5s
        raw_auth = await asyncio.wait_for(websocket.receive_text(), timeout=5.0)
        msg = json.loads(raw_auth)
        if not isinstance(msg, dict) or msg.get("type") != "AUTH":
            await websocket.close(code=1008, reason="Authentication required")
            return

        user = await resolve_user_from_token(str(msg.get("token") or ""))
        await ws_manager.register_authenticated(websocket, user)
        await websocket.send_text(json.dumps({"event_type": "AUTH_OK", "role": user.role.value}))

        while True:
            text = await websocket.receive_text()
            try:
                data = json.loads(text)
                if isinstance(data, dict) and data.get("type") == "PING":
                    await websocket.send_text(json.dumps({"type": "PONG"}))
            except json.JSONDecodeError:
                pass
    except (asyncio.TimeoutError, AppError, WebSocketDisconnect, Exception):
        try:
            await websocket.close(code=1008)
        except Exception:
            pass
    finally:
        ws_manager.disconnect(websocket, user)


# Serve ONLY frontend directories; never expose .env, backend/, tests/, or docs/
if (FRONTEND_DIR / "shared").exists():
    app.mount("/shared", StaticFiles(directory=str(FRONTEND_DIR / "shared")), name="shared")

if (FRONTEND_DIR / "officer").exists():
    app.mount("/officer", StaticFiles(directory=str(FRONTEND_DIR / "officer"), html=True), name="officer")

if (FRONTEND_DIR / "driver").exists():
    app.mount("/driver", StaticFiles(directory=str(FRONTEND_DIR / "driver"), html=True), name="driver")

if (FRONTEND_DIR / "hospital").exists():
    app.mount("/hospital", StaticFiles(directory=str(FRONTEND_DIR / "hospital"), html=True), name="hospital")


@app.get("/", include_in_schema=False)
async def root_officer() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "officer" / "index.html"))


@app.get("/driver/", include_in_schema=False)
@app.get("/driver", include_in_schema=False)
async def driver_entry() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "driver" / "index.html"))


@app.get("/hospital/", include_in_schema=False)
@app.get("/hospital", include_in_schema=False)
async def hospital_entry() -> FileResponse:
    return FileResponse(str(FRONTEND_DIR / "hospital" / "index.html"))


@app.get("/officer", include_in_schema=False)
async def officer_redirect() -> RedirectResponse:
    return RedirectResponse(url="/")
