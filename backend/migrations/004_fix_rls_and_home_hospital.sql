-- =============================================================================
-- Green Corridor (Healthcare) — Hardened Migration 004
-- Transactional RLS, Privilege Audit, Private Helper Schema & Assignments
-- Safe to run on existing database without deleting or overwriting user data.
-- =============================================================================

BEGIN;

-- 1. Private, non-exposed schema for internal SECURITY DEFINER RLS helpers
CREATE SCHEMA IF NOT EXISTS private;
REVOKE ALL ON SCHEMA private FROM PUBLIC, anon;
GRANT USAGE ON SCHEMA private TO authenticated;

-- 2. Add home_hospital_id as TEXT (matching public.hospitals.id)
ALTER TABLE public.ambulances
    ADD COLUMN IF NOT EXISTS home_hospital_id TEXT NULL
    REFERENCES public.hospitals(id) ON DELETE RESTRICT;

-- 3. Audit & reset table privileges (remove all inherited grants)
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, anon, authenticated;

GRANT USAGE ON SCHEMA public TO authenticated;
GRANT SELECT ON public.profiles TO authenticated;
GRANT SELECT ON public.hospitals TO authenticated;
GRANT SELECT ON public.ambulances TO authenticated;
GRANT SELECT ON public.ambulance_assignments TO authenticated;
GRANT SELECT, INSERT ON public.missions TO authenticated;
GRANT UPDATE (
    mission_stage,
    destination_hospital_id,
    status,
    revision,
    emergency_arrival_at,
    patient_pickup_at,
    hospital_arrival_at,
    completed_at,
    cancelled_at,
    cancellation_reason,
    updated_at
) ON public.missions TO authenticated;
GRANT SELECT, INSERT, UPDATE ON public.vehicle_latest_location TO authenticated;
GRANT SELECT, INSERT ON public.gps_telemetry TO authenticated;
GRANT SELECT, INSERT ON public.mission_events TO authenticated;
GRANT SELECT ON public.audit_logs TO authenticated;

-- 4. Hardened SECURITY DEFINER helpers in private schema (SET search_path = '')
CREATE OR REPLACE FUNCTION private.current_user_role()
RETURNS TEXT AS $$
    SELECT p.role
    FROM public.profiles p
    WHERE p.id = auth.uid()
      AND p.is_active = TRUE;
$$ LANGUAGE SQL STABLE SECURITY DEFINER SET search_path = '';

CREATE OR REPLACE FUNCTION private.current_user_org()
RETURNS TEXT AS $$
    SELECT p.organization_id
    FROM public.profiles p
    WHERE p.id = auth.uid()
      AND p.is_active = TRUE;
$$ LANGUAGE SQL STABLE SECURITY DEFINER SET search_path = '';

CREATE OR REPLACE FUNCTION private.is_active_driver()
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.profiles p
        WHERE p.id = auth.uid()
          AND p.role = 'DRIVER'
          AND p.is_active = TRUE
    );
$$ LANGUAGE SQL STABLE SECURITY DEFINER SET search_path = '';

CREATE OR REPLACE FUNCTION private.is_active_officer()
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.profiles p
        WHERE p.id = auth.uid()
          AND p.role = 'OFFICER'
          AND p.is_active = TRUE
    );
$$ LANGUAGE SQL STABLE SECURITY DEFINER SET search_path = '';

CREATE OR REPLACE FUNCTION private.is_driver_assigned_to_ambulance(target_ambulance_id UUID)
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.ambulance_assignments aa
        JOIN public.profiles p ON p.id = aa.driver_id
        WHERE aa.ambulance_id = target_ambulance_id
          AND aa.driver_id = auth.uid()
          AND aa.is_active = TRUE
          AND p.role = 'DRIVER'
          AND p.is_active = TRUE
    );
$$ LANGUAGE SQL STABLE SECURITY DEFINER SET search_path = '';

CREATE OR REPLACE FUNCTION private.ambulance_in_current_org(target_ambulance_id UUID)
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.ambulances a
        WHERE a.id = target_ambulance_id
          AND a.organization_id = private.current_user_org()
    );
$$ LANGUAGE SQL STABLE SECURITY DEFINER SET search_path = '';

CREATE OR REPLACE FUNCTION private.mission_belongs_to_current_driver(target_mission_id UUID)
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.missions m
        WHERE m.id = target_mission_id
          AND m.driver_id = auth.uid()
          AND private.is_driver_assigned_to_ambulance(m.ambulance_id)
    );
$$ LANGUAGE SQL STABLE SECURITY DEFINER SET search_path = '';

CREATE OR REPLACE FUNCTION private.mission_in_current_org(target_mission_id UUID)
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.missions m
        WHERE m.id = target_mission_id
          AND m.organization_id = private.current_user_org()
    );
$$ LANGUAGE SQL STABLE SECURITY DEFINER SET search_path = '';

-- Restrict function execution permissions
REVOKE ALL ON FUNCTION private.current_user_role() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.current_user_role() TO authenticated;

REVOKE ALL ON FUNCTION private.current_user_org() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.current_user_org() TO authenticated;

REVOKE ALL ON FUNCTION private.is_active_driver() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.is_active_driver() TO authenticated;

REVOKE ALL ON FUNCTION private.is_active_officer() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.is_active_officer() TO authenticated;

REVOKE ALL ON FUNCTION private.is_driver_assigned_to_ambulance(UUID) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.is_driver_assigned_to_ambulance(UUID) TO authenticated;

REVOKE ALL ON FUNCTION private.ambulance_in_current_org(UUID) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.ambulance_in_current_org(UUID) TO authenticated;

REVOKE ALL ON FUNCTION private.mission_belongs_to_current_driver(UUID) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.mission_belongs_to_current_driver(UUID) TO authenticated;

REVOKE ALL ON FUNCTION private.mission_in_current_org(UUID) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION private.mission_in_current_org(UUID) TO authenticated;

-- 5. Replace all RLS policies with non-recursive, operation-specific policies

-- PROFILES
DROP POLICY IF EXISTS profiles_select_own ON public.profiles;
CREATE POLICY profiles_select_own ON public.profiles
    FOR SELECT TO authenticated
    USING (id = auth.uid() AND is_active = TRUE);

DROP POLICY IF EXISTS profiles_select_officer_org ON public.profiles;
CREATE POLICY profiles_select_officer_org ON public.profiles
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND organization_id = private.current_user_org()
    );

-- HOSPITALS
DROP POLICY IF EXISTS hospitals_select_authenticated ON public.hospitals;
CREATE POLICY hospitals_select_authenticated ON public.hospitals
    FOR SELECT TO authenticated
    USING (is_active = TRUE);

-- AMBULANCES
DROP POLICY IF EXISTS ambulances_select_driver ON public.ambulances;
CREATE POLICY ambulances_select_driver ON public.ambulances
    FOR SELECT TO authenticated
    USING (
        private.is_active_driver()
        AND private.is_driver_assigned_to_ambulance(id)
    );

DROP POLICY IF EXISTS ambulances_select_officer ON public.ambulances;
CREATE POLICY ambulances_select_officer ON public.ambulances
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND organization_id = private.current_user_org()
    );

-- AMBULANCE ASSIGNMENTS
DROP POLICY IF EXISTS assignments_select_driver ON public.ambulance_assignments;
CREATE POLICY assignments_select_driver ON public.ambulance_assignments
    FOR SELECT TO authenticated
    USING (
        private.is_active_driver()
        AND driver_id = auth.uid()
        AND is_active = TRUE
    );

DROP POLICY IF EXISTS assignments_select_officer ON public.ambulance_assignments;
CREATE POLICY assignments_select_officer ON public.ambulance_assignments
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND private.ambulance_in_current_org(ambulance_id)
    );

-- MISSIONS
DROP POLICY IF EXISTS missions_select_driver ON public.missions;
CREATE POLICY missions_select_driver ON public.missions
    FOR SELECT TO authenticated
    USING (
        private.is_active_driver()
        AND driver_id = auth.uid()
    );

DROP POLICY IF EXISTS missions_insert_driver ON public.missions;
CREATE POLICY missions_insert_driver ON public.missions
    FOR INSERT TO authenticated
    WITH CHECK (
        private.is_active_driver()
        AND driver_id = auth.uid()
        AND private.is_driver_assigned_to_ambulance(ambulance_id)
        AND organization_id = private.current_user_org()
    );

DROP POLICY IF EXISTS missions_update_driver ON public.missions;
CREATE POLICY missions_update_driver ON public.missions
    FOR UPDATE TO authenticated
    USING (
        private.is_active_driver()
        AND driver_id = auth.uid()
    )
    WITH CHECK (
        private.is_active_driver()
        AND driver_id = auth.uid()
        AND private.is_driver_assigned_to_ambulance(ambulance_id)
        AND organization_id = private.current_user_org()
    );

DROP POLICY IF EXISTS missions_select_officer ON public.missions;
CREATE POLICY missions_select_officer ON public.missions
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND organization_id = private.current_user_org()
    );

-- VEHICLE LATEST LOCATION (operation-specific, replacing FOR ALL)
DROP POLICY IF EXISTS vll_select_driver ON public.vehicle_latest_location;
CREATE POLICY vll_select_driver ON public.vehicle_latest_location
    FOR SELECT TO authenticated
    USING (
        private.is_active_driver()
        AND private.is_driver_assigned_to_ambulance(ambulance_id)
    );

DROP POLICY IF EXISTS vll_upsert_driver ON public.vehicle_latest_location;
DROP POLICY IF EXISTS vll_insert_driver ON public.vehicle_latest_location;
CREATE POLICY vll_insert_driver ON public.vehicle_latest_location
    FOR INSERT TO authenticated
    WITH CHECK (
        private.is_active_driver()
        AND private.is_driver_assigned_to_ambulance(ambulance_id)
    );

DROP POLICY IF EXISTS vll_update_driver ON public.vehicle_latest_location;
CREATE POLICY vll_update_driver ON public.vehicle_latest_location
    FOR UPDATE TO authenticated
    USING (
        private.is_active_driver()
        AND private.is_driver_assigned_to_ambulance(ambulance_id)
    )
    WITH CHECK (
        private.is_active_driver()
        AND private.is_driver_assigned_to_ambulance(ambulance_id)
    );

DROP POLICY IF EXISTS vll_select_officer ON public.vehicle_latest_location;
CREATE POLICY vll_select_officer ON public.vehicle_latest_location
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND private.ambulance_in_current_org(ambulance_id)
    );

-- GPS TELEMETRY (operation-specific, mission ownership checked when mission_id is set)
DROP POLICY IF EXISTS telemetry_driver ON public.gps_telemetry;
DROP POLICY IF EXISTS telemetry_select_driver ON public.gps_telemetry;
CREATE POLICY telemetry_select_driver ON public.gps_telemetry
    FOR SELECT TO authenticated
    USING (
        private.is_active_driver()
        AND private.is_driver_assigned_to_ambulance(ambulance_id)
    );

DROP POLICY IF EXISTS telemetry_insert_driver ON public.gps_telemetry;
CREATE POLICY telemetry_insert_driver ON public.gps_telemetry
    FOR INSERT TO authenticated
    WITH CHECK (
        private.is_active_driver()
        AND private.is_driver_assigned_to_ambulance(ambulance_id)
        AND (mission_id IS NULL OR private.mission_belongs_to_current_driver(mission_id))
    );

DROP POLICY IF EXISTS telemetry_select_officer ON public.gps_telemetry;
CREATE POLICY telemetry_select_officer ON public.gps_telemetry
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND private.ambulance_in_current_org(ambulance_id)
    );

-- MISSION EVENTS (operation-specific)
DROP POLICY IF EXISTS mission_events_driver ON public.mission_events;
DROP POLICY IF EXISTS mission_events_select_driver ON public.mission_events;
CREATE POLICY mission_events_select_driver ON public.mission_events
    FOR SELECT TO authenticated
    USING (
        private.is_active_driver()
        AND private.mission_belongs_to_current_driver(mission_id)
    );

DROP POLICY IF EXISTS mission_events_insert_driver ON public.mission_events;
CREATE POLICY mission_events_insert_driver ON public.mission_events
    FOR INSERT TO authenticated
    WITH CHECK (
        private.is_active_driver()
        AND actor_id = auth.uid()
        AND private.mission_belongs_to_current_driver(mission_id)
    );

DROP POLICY IF EXISTS mission_events_officer ON public.mission_events;
DROP POLICY IF EXISTS mission_events_select_officer ON public.mission_events;
CREATE POLICY mission_events_select_officer ON public.mission_events
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND private.mission_in_current_org(mission_id)
    );

-- AUDIT LOGS (Officers only)
DROP POLICY IF EXISTS audit_logs_officer_select ON public.audit_logs;
CREATE POLICY audit_logs_officer_select ON public.audit_logs
    FOR SELECT TO authenticated
    USING (private.is_active_officer());

-- Drop old public helper functions now that all policies reference private.*
DROP FUNCTION IF EXISTS public.current_user_role();
DROP FUNCTION IF EXISTS public.current_user_org();

-- 6. Ensure 4 demonstration ambulances exist with verified Bengaluru home hospitals
INSERT INTO public.ambulances (ambulance_code, vehicle_registration, vehicle_name, ambulance_type, home_hospital_id)
SELECT v.ambulance_code, v.vehicle_registration, v.vehicle_name, v.ambulance_type, h.id
FROM (VALUES
    ('AMB-BLR-01', 'KA-01-G-1081', 'Demo Ambulance 01', 'ALS', 'HOSP-BLR-01'), -- Victoria Hospital
    ('AMB-BLR-02', 'KA-01-G-1082', 'Demo Ambulance 02', 'ALS', 'HOSP-BLR-03'), -- St. John's Hospital
    ('AMB-BLR-03', 'KA-01-G-1083', 'Demo Ambulance 03', 'BLS', 'HOSP-BLR-04'), -- Manipal Old Airport Rd
    ('AMB-BLR-04', 'KA-01-G-1084', 'Demo Ambulance 04', 'ALS', 'HOSP-BLR-10')  -- Sakra World Hospital
) AS v(ambulance_code, vehicle_registration, vehicle_name, ambulance_type, home_hospital_id)
JOIN public.hospitals h ON h.id = v.home_hospital_id AND h.is_active = TRUE
ON CONFLICT (ambulance_code) DO UPDATE
SET home_hospital_id = COALESCE(public.ambulances.home_hospital_id, EXCLUDED.home_hospital_id);

-- 7. Ensure drivers 109, 102, 045, 105 each have an independent active ambulance
--    without overwriting any existing active assignment.
DO $$
DECLARE
    mapping RECORD;
    v_driver_id UUID;
    v_amb_id UUID;
BEGIN
    FOR mapping IN
        SELECT * FROM (VALUES
            ('109', 'AMB-BLR-01'),
            ('102', 'AMB-BLR-02'),
            ('045', 'AMB-BLR-03'),
            ('105', 'AMB-BLR-04')
        ) AS m(staff_id, amb_code)
    LOOP
        SELECT id INTO v_driver_id
        FROM public.profiles
        WHERE staff_id = mapping.staff_id AND role = 'DRIVER' AND is_active = TRUE;

        SELECT id INTO v_amb_id
        FROM public.ambulances
        WHERE ambulance_code = mapping.amb_code;

        IF v_driver_id IS NOT NULL AND v_amb_id IS NOT NULL THEN
            IF NOT EXISTS (
                SELECT 1 FROM public.ambulance_assignments
                WHERE driver_id = v_driver_id AND is_active = TRUE
            ) AND NOT EXISTS (
                SELECT 1 FROM public.ambulance_assignments
                WHERE ambulance_id = v_amb_id AND is_active = TRUE
            ) THEN
                INSERT INTO public.ambulance_assignments (driver_id, ambulance_id, is_active)
                VALUES (v_driver_id, v_amb_id, TRUE);
            END IF;
        END IF;
    END LOOP;
END $$;

COMMIT;
