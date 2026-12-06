# Security Policy — Green Corridor (Healthcare)

## 1. Secret & Credential Rules
- Never commit `.env`, `hardware/secrets.h`, private keys (`*.pem`, `*.key`), Supabase `service_role` keys, database passwords, or device HMAC secrets.
- Use `.env.example` and `hardware/secrets.h.example` as templates only.
- All Supabase tables enforce Row Level Security (RLS) with `SECURITY DEFINER` helpers (`SET search_path = ''`). Never disable RLS to bypass authorization checks.

## 2. Reporting a Vulnerability
If you discover a security issue (authentication bypass, RLS gap, exposed secret, or injection vector):
1. **Do not** open a public GitHub Issue containing credentials, exploit payloads, or private tokens.
2. Contact **Team Shadow Stack** privately through repository maintainers with:
   - Affected file path or endpoint
   - Steps to reproduce using sanitized placeholder inputs
   - Potential impact
3. Rotate any affected Supabase keys, database passwords, or `GPS_DEVICE_SECRETS` immediately if exposure is suspected.
