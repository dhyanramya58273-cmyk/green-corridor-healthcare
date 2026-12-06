# Hospital Module Setup & Supabase Provisioning Guide

**App URL:** `http://127.0.0.1:8000/hospital` (or `https://<your-tunnel>/hospital`)

## 1. Run Incremental Migrations `006` & `007`
Execute in **Supabase Dashboard -> SQL Editor** in order:
1. [006_hospital_staff_and_sync.sql](../backend/migrations/006_hospital_staff_and_sync.sql): Adds `HOSPITAL_STAFF` role, `public.hospital_staff_assignments`, `public.hospital_availability`, hospital acknowledgment/handover columns on `public.missions`, and `private.current_user_hospital_id()` RLS policies.
2. [007_deactivate_two_hospitals.sql](../backend/migrations/007_deactivate_two_hospitals.sql): Standardizes the active directory to the **10 Bengaluru hospitals** pinned on the City Map (`HOSP-BLR-01`..`08`, `10`, `12`) by setting `is_active = FALSE` on `HOSP-BLR-09` and `HOSP-BLR-11` without deleting historical mission data.

## 2. Provision a Hospital Staff Account (Safe UUID Method)
1. In **Supabase Dashboard -> Authentication -> Users**, create a user (e.g., `hsp-01@greencorridor.local`) with a strong password and copy the generated Auth UUID (`<AUTH_USER_UUID>`).
2. In **SQL Editor**, insert the profile and permanent hospital assignment:
```sql
INSERT INTO public.profiles (id, staff_id, full_name, role, organization_id, is_active)
VALUES (
    '<AUTH_USER_UUID>'::uuid,
    'HSP-01',
    'Victoria Reception Desk',
    'HOSPITAL_STAFF',
    'BLR-HEALTH-01',
    TRUE
)
ON CONFLICT (id) DO UPDATE
SET role = 'HOSPITAL_STAFF', is_active = TRUE;

INSERT INTO public.hospital_staff_assignments (user_id, hospital_id, is_active)
VALUES ('<AUTH_USER_UUID>'::uuid, 'HOSP-BLR-01', TRUE)
ON CONFLICT (user_id) WHERE is_active = TRUE DO UPDATE
SET hospital_id = EXCLUDED.hospital_id;
```
3. On `/hospital`, select **Victoria Hospital** (`HOSP-BLR-01`), enter `HSP-01` and the password, and sign in. Selecting any other hospital returns `403 HOSPITAL_MISMATCH`.
