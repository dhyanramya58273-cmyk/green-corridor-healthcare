# Security Architecture — Green Corridor (Healthcare)

- **Supabase Auth:** Passwords and hashing are managed exclusively by Supabase Auth. No plain-text passwords or universal default PINs exist in the codebase.
- **Role & Identity Derivation:** FastAPI verifies every Bearer token with Supabase `/auth/v1/user` and loads `role` and `assigned_ambulance_id` from `profiles` + `ambulance_assignments` — never trusting client-submitted roles or IDs.
- **Row Level Security (RLS):** Enabled on all 9 PostgreSQL tables (`backend/migrations/002_rls_policies.sql`).
- **Environment & Secret Protection:**
  - `.env` is excluded from Git (`.gitignore`).
  - `SUPABASE_SERVICE_ROLE_KEY` and `DATABASE_URL` are never exposed to the browser, logs, or API responses.
  - Static file serving mounts only `frontend/officer`, `frontend/driver`, and `frontend/shared` — `.env`, `backend/`, `tests/`, and `docs/` return `404`.
- **WebSocket Security:** Access tokens are never transmitted in URL query strings (`/ws?token=...` is rejected); authentication uses the first JSON message (`{"type": "AUTH", "token": "..."}`).
- **Rate Limiting:** Login attempts are rate-limited (`AUTH_RATE_LIMIT_MAX` per `AUTH_RATE_LIMIT_WINDOW_SEC`).
- **Mobile HTTPS:** Browser Geolocation and secure authentication in remote/mobile testing require HTTPS (e.g., local TLS reverse proxy or Cloudflare Tunnel).
