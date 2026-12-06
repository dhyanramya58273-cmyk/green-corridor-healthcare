"""Single-command Server Startup — Green Corridor (Healthcare).

Runs single-worker Uvicorn (`workers=1`) because InMemoryRateLimiter,
camera worker threads, and WebSocket room state are per-process, and disables
Uvicorn's automatic proxy-header rewriting (`proxy_headers=False`) so
`backend.core.security.get_client_ip` enforces explicit TRUSTED_PROXY_IPS.
"""

import uvicorn
from backend.core.config import settings

if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host=settings.app_host,
        port=settings.app_port,
        workers=1,
        proxy_headers=False,
        reload=(settings.app_env == "development"),
    )
