-- =============================================================================
-- Green Corridor (Healthcare) — Incremental Migration 006
-- Phase H: HOSPITAL_STAFF Role, Permanent Hospital Assignments,
-- Hospital Availability & Three-Way Acknowledgment / Handover Sync
-- Safe to run on existing database without deleting any users or missions.
-- =============================================================================

BEGIN;

-- 1. Allow HOSPITAL_STAFF in public.profiles.role
DO $$
DECLARE
    c_name TEXT;
BEGIN
    SELECT conname INTO c_name
    FROM pg_constraint
    WHERE conrelid = 'public.profiles'::regclass
      AND contype = 'c'
      AND pg_get_constraintdef(oid) ILIKE '%role%';
    IF c_name IS NOT NULL THEN
        EXECUTE format('ALTER TABLE public.profiles DROP CONSTRAINT %I', c_name);
    END IF;
END $$;

ALTER TABLE public.profiles
    ADD CONSTRAINT profiles_role_check
    CHECK (role IN ('DRIVER', 'OFFICER', 'HOSPITAL_STAFF'));

-- 2. Permanent Hospital Staff Assignments
CREATE TABLE IF NOT EXISTS public.hospital_staff_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    hospital_id TEXT NOT NULL REFERENCES public.hospitals(id) ON DELETE RESTRICT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_hospital_staff_active_user
    ON public.hospital_staff_assignments(user_id)
    WHERE is_active = TRUE;

-- 3. Hospital Availability (Manually reported by authorized hospital staff)
CREATE TABLE IF NOT EXISTS public.hospital_availability (
    hospital_id TEXT PRIMARY KEY REFERENCES public.hospitals(id) ON DELETE CASCADE,
    emergency_readiness TEXT NOT NULL DEFAULT 'NOT_REPORTED'
        CHECK (emergency_readiness IN ('NOT_REPORTED', 'READY', 'LIMITED', 'DIVERTING')),
    available_beds INTEGER NULL CHECK (available_beds IS NULL OR available_beds >= 0),
    icu_beds_available INTEGER NULL CHECK (icu_beds_available IS NULL OR icu_beds_available >= 0),
    notes TEXT NULL,
    updated_by_staff_id TEXT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Hospital Acknowledgment & Patient Handover columns on public.missions
ALTER TABLE public.missions
    ADD COLUMN IF NOT EXISTS hospital_ack_status TEXT NULL
        CHECK (hospital_ack_status IS NULL OR hospital_ack_status IN ('PENDING', 'ACKNOWLEDGED', 'HANDOVER_CONFIRMED')),
    ADD COLUMN IF NOT EXISTS hospital_ack_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS hospital_ack_by UUID NULL,
    ADD COLUMN IF NOT EXISTS patient_handover_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS patient_handover_by UUID NULL;

-- 5. Private helper returning the authenticated user's active hospital_id
CREATE OR REPLACE FUNCTION private.current_user_hospital_id()
RETURNS TEXT
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
    SELECT hsa.hospital_id
    FROM public.hospital_staff_assignments hsa
    JOIN public.profiles p ON p.id = hsa.user_id
    WHERE hsa.user_id = auth.uid()
      AND hsa.is_active = TRUE
      AND p.is_active = TRUE
      AND p.role = 'HOSPITAL_STAFF'
    LIMIT 1;
$$;

REVOKE ALL ON FUNCTION private.current_user_hospital_id() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.current_user_hospital_id() TO authenticated;

-- 6. Table Grants & RLS Policies
GRANT SELECT ON public.hospital_staff_assignments TO authenticated;
GRANT SELECT, INSERT, UPDATE ON public.hospital_availability TO authenticated;
GRANT UPDATE (
    hospital_ack_status,
    hospital_ack_at,
    hospital_ack_by,
    patient_handover_at,
    patient_handover_by
) ON public.missions TO authenticated;

ALTER TABLE public.hospital_staff_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hospital_availability ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS hospital_staff_assignments_self_select ON public.hospital_staff_assignments;
CREATE POLICY hospital_staff_assignments_self_select ON public.hospital_staff_assignments
    FOR SELECT TO authenticated
    USING (user_id = auth.uid() OR private.is_active_officer());

DROP POLICY IF EXISTS hospital_availability_select ON public.hospital_availability;
CREATE POLICY hospital_availability_select ON public.hospital_availability
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        OR hospital_id = private.current_user_hospital_id()
    );

DROP POLICY IF EXISTS hospital_availability_upsert ON public.hospital_availability;
CREATE POLICY hospital_availability_upsert ON public.hospital_availability
    FOR INSERT TO authenticated
    WITH CHECK (hospital_id = private.current_user_hospital_id());

DROP POLICY IF EXISTS hospital_availability_update ON public.hospital_availability;
CREATE POLICY hospital_availability_update ON public.hospital_availability
    FOR UPDATE TO authenticated
    USING (hospital_id = private.current_user_hospital_id())
    WITH CHECK (hospital_id = private.current_user_hospital_id());

-- Hospital staff can read ONLY missions committed to their assigned hospital in Stage 2+
DROP POLICY IF EXISTS missions_hospital_staff_select ON public.missions;
CREATE POLICY missions_hospital_staff_select ON public.missions
    FOR SELECT TO authenticated
    USING (
        destination_hospital_id IS NOT NULL
        AND destination_hospital_id = private.current_user_hospital_id()
        AND mission_stage IN ('TRANSPORTING_PATIENT', 'COMPLETED', 'CANCELLED')
    );

DROP POLICY IF EXISTS missions_hospital_staff_ack_update ON public.missions;
CREATE POLICY missions_hospital_staff_ack_update ON public.missions
    FOR UPDATE TO authenticated
    USING (
        destination_hospital_id IS NOT NULL
        AND destination_hospital_id = private.current_user_hospital_id()
        AND mission_stage IN ('TRANSPORTING_PATIENT', 'COMPLETED')
    )
    WITH CHECK (
        destination_hospital_id IS NOT NULL
        AND destination_hospital_id = private.current_user_hospital_id()
    );

COMMIT;
