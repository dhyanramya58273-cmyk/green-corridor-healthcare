# Mobile Driver PWA Installation & Usage Guide

**Driver App URL:** `https://<your-domain>/driver` (or `http://127.0.0.1:8000/driver`)

## 1. Installation on Mobile Browsers
- **Android (Chrome / Edge):**
  1. Open `/driver` over HTTPS (e.g., via Cloudflare Tunnel).
  2. Tap the browser menu (`⋮`) -> **Install app** / **Add to Home screen**, or use the **Install Driver App (PWA)** button in Driver **Settings**.
- **iOS (Safari):**
  1. Open `/driver` over HTTPS.
  2. Tap **Share** -> **Add to Home Screen**.

## 2. Caching & Security Boundaries
- [manifest.webmanifest](../frontend/driver/manifest.webmanifest) configures `display: "standalone"`, `start_url: "/driver"`, and `scope: "/driver"`.
- [sw.js](../frontend/driver/sw.js) (`gc-driver-static-v1`) caches **only** static UI shell assets (`/driver/*` and `/shared/*`).
- `/api/*`, `/ws`, auth tokens, GPS telemetry, and mission payloads are **never** cached.

## 3. Connectivity & GPS Limitations
- Active GPS tracking and WebSocket synchronization require an active foreground browser/PWA session and network connectivity.
- Locking the phone, closing the PWA, or losing network connectivity pauses smartphone GPS updates; the UI explicitly displays `Offline (No sync)` rather than pretending tracking continues.
- Refreshing or reopening the PWA restores the active mission from the backend (`/api/v1/missions/active/me`).
