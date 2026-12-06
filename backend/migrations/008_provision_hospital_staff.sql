-- =============================================================================
-- Green Corridor (Healthcare) — Migration 008
-- Idempotent Provisioning of Hospital Staff Profiles & Assignments
--
-- Prerequisites:
--   1. Migrations 001..007 have been executed.
--   2. Auth users exist in Supabase Authentication -> Users for:
--        hst-001@greencorridor.local .. hst-008@greencorridor.local,
--        hst-010@greencorridor.local, hst-012@greencorridor.local
--
-- Notes:
--   - Fetches actual UUIDs from auth.users (never uses placeholder UUIDs).
--   - Stores NO passwords in SQL and preserves all DRIVER and OFFICER accounts.
--   - Safe to re-run without creating duplicate profiles or assignments.
--   - Explicitly reports any missing auth.users accounts via RAISE NOTICE
--     and the final verification SELECT.
-- =============================================================================

BEGIN;

DO $$
DECLARE
    rec RECORD;
    v_user_id UUID;
    v_hosp_name TEXT;
    v_hosp_active BOOLEAN;
    v_provisioned INT := 0;
    v_missing INT := 0;
BEGIN
    FOR rec IN
        SELECT *
        FROM (VALUES
            ('HST-001', 'hst-001@greencorridor.local', 'HOSP-BLR-01'),
            ('HST-002', 'hst-002@greencorridor.local', 'HOSP-BLR-02'),
            ('HST-003', 'hst-003@greencorridor.local', 'HOSP-BLR-03'),
            ('HST-004', 'hst-004@greencorridor.local', 'HOSP-BLR-04'),
            ('HST-005', 'hst-005@greencorridor.local', 'HOSP-BLR-05'),
            ('HST-006', 'hst-006@greencorridor.local', 'HOSP-BLR-06'),
            ('HST-007', 'hst-007@greencorridor.local', 'HOSP-BLR-07'),
            ('HST-008', 'hst-008@greencorridor.local', 'HOSP-BLR-08'),
            ('HST-010', 'hst-010@greencorridor.local', 'HOSP-BLR-10'),
            ('HST-012', 'hst-012@greencorridor.local', 'HOSP-BLR-12')
        ) AS t(staff_id, auth_email, hospital_id)
    LOOP
        SELECT id
        INTO v_user_id
        FROM auth.users
        WHERE lower(email) = lower(rec.auth_email)
        LIMIT 1;

        IF v_user_id IS NULL THEN
            v_missing := v_missing + 1;
            RAISE NOTICE 'MISSING_AUTH_ACCOUNT: staff_id=% expected_email=% target_hospital=% — create this user in Supabase Authentication first.',
                rec.staff_id, rec.auth_email, rec.hospital_id;
            CONTINUE;
        END IF;

        SELECT hospital_name, is_active
        INTO v_hosp_name, v_hosp_active
        FROM public.hospitals
        WHERE id = rec.hospital_id;

        IF v_hosp_name IS NULL THEN
            RAISE EXCEPTION 'Hospital % not found in public.hospitals. Run 003_seed_hospitals.sql first.', rec.hospital_id;
        END IF;

        IF NOT v_hosp_active THEN
            RAISE NOTICE 'WARNING: Hospital % (%) is currently inactive.', rec.hospital_id, v_hosp_name;
        END IF;

        INSERT INTO public.profiles (
            id,
            staff_id,
            full_name,
            role,
            organization_id,
            is_active
        )
        VALUES (
            v_user_id,
            rec.staff_id,
            v_hosp_name || ' Reception (' || rec.staff_id || ')',
            'HOSPITAL_STAFF',
            'BLR-HEALTH-01',
            TRUE
        )
        ON CONFLICT (id) DO UPDATE
        SET staff_id = EXCLUDED.staff_id,
            full_name = EXCLUDED.full_name,
            role = 'HOSPITAL_STAFF',
            organization_id = 'BLR-HEALTH-01',
            is_active = TRUE,
            updated_at = NOW();

        INSERT INTO public.hospital_staff_assignments (
            user_id,
            hospital_id,
            is_active
        )
        VALUES (
            v_user_id,
            rec.hospital_id,
            TRUE
        )
        ON CONFLICT (user_id) WHERE is_active = TRUE DO UPDATE
        SET hospital_id = EXCLUDED.hospital_id;

        v_provisioned := v_provisioned + 1;
        RAISE NOTICE 'PROVISIONED: staff_id=% user_id=% -> % (%)',
            rec.staff_id, v_user_id, rec.hospital_id, v_hosp_name;
    END LOOP;

    RAISE NOTICE 'SUMMARY: provisioned=% missing_auth_accounts=%', v_provisioned, v_missing;
END $$;

COMMIT;

-- Verification query: inspect provisioned vs missing accounts
WITH expected(staff_id, auth_email, expected_hospital_id) AS (
    VALUES
        ('HST-001', 'hst-001@greencorridor.local', 'HOSP-BLR-01'),
        ('HST-002', 'hst-002@greencorridor.local', 'HOSP-BLR-02'),
        ('HST-003', 'hst-003@greencorridor.local', 'HOSP-BLR-03'),
        ('HST-004', 'hst-004@greencorridor.local', 'HOSP-BLR-04'),
        ('HST-005', 'hst-005@greencorridor.local', 'HOSP-BLR-05'),
        ('HST-006', 'hst-006@greencorridor.local', 'HOSP-BLR-06'),
        ('HST-007', 'hst-007@greencorridor.local', 'HOSP-BLR-07'),
        ('HST-008', 'hst-008@greencorridor.local', 'HOSP-BLR-08'),
        ('HST-010', 'hst-010@greencorridor.local', 'HOSP-BLR-10'),
        ('HST-012', 'hst-012@greencorridor.local', 'HOSP-BLR-12')
)
SELECT
    e.staff_id,
    e.auth_email,
    u.id AS auth_user_uuid,
    CASE WHEN u.id IS NULL THEN 'MISSING_AUTH_ACCOUNT' ELSE 'OK' END AS auth_status,
    p.role,
    hsa.hospital_id AS assigned_hospital_id,
    h.hospital_name
FROM expected e
LEFT JOIN auth.users u ON lower(u.email) = lower(e.auth_email)
LEFT JOIN public.profiles p ON p.id = u.id
LEFT JOIN public.hospital_staff_assignments hsa ON hsa.user_id = u.id AND hsa.is_active = TRUE
LEFT JOIN public.hospitals h ON h.id = hsa.hospital_id
ORDER BY e.staff_id;
