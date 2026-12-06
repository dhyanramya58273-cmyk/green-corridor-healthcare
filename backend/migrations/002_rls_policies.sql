-- =============================================================================
-- Green Corridor (Healthcare) — Phase 2 Row Level Security (RLS) Policies
-- Migration 002: Strict Driver Isolation & Officer Organization Access
-- =============================================================================

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ambulances ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ambulance_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hospitals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.missions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.vehicle_latest_location ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.gps_telemetry ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.mission_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

-- Helper functions to read current user's role & org safely
CREATE OR REPLACE FUNCTION public.current_user_role()
RETURNS TEXT AS $$
    SELECT role FROM public.profiles WHERE id = auth.uid() AND is_active = TRUE;
$$ LANGUAGE SQL STABLE SECURITY DEFINER;

CREATE OR REPLACE FUNCTION public.current_user_org()
RETURNS TEXT AS $$
    SELECT organization_id FROM public.profiles WHERE id = auth.uid() AND is_active = TRUE;
$$ LANGUAGE SQL STABLE SECURITY DEFINER;

-- 1. PROFILES: Users read own profile; Officers read profiles in their organization
CREATE POLICY profiles_select_own ON public.profiles
    FOR SELECT USING (id = auth.uid());

CREATE POLICY profiles_select_officer_org ON public.profiles
    FOR SELECT USING (
        public.current_user_role() = 'OFFICER'
        AND organization_id = public.current_user_org()
    );

-- 2. HOSPITALS: Authenticated users can read active verified hospitals
CREATE POLICY hospitals_select_authenticated ON public.hospitals
    FOR SELECT TO authenticated
    USING (is_active = TRUE);

-- 3. AMBULANCES: Drivers see only their assigned active ambulance; Officers see org fleet
CREATE POLICY ambulances_select_driver ON public.ambulances
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM public.ambulance_assignments aa
            WHERE aa.ambulance_id = ambulances.id
              AND aa.driver_id = auth.uid()
              AND aa.is_active = TRUE
        )
    );

CREATE POLICY ambulances_select_officer ON public.ambulances
    FOR SELECT USING (
        public.current_user_role() = 'OFFICER'
        AND organization_id = public.current_user_org()
    );

-- 4. AMBULANCE ASSIGNMENTS: Drivers see own active assignment; Officers see org assignments
CREATE POLICY assignments_select_driver ON public.ambulance_assignments
    FOR SELECT USING (driver_id = auth.uid() AND is_active = TRUE);

CREATE POLICY assignments_select_officer ON public.ambulance_assignments
    FOR SELECT USING (
        public.current_user_role() = 'OFFICER'
        AND EXISTS (
            SELECT 1 FROM public.ambulances a
            WHERE a.id = ambulance_assignments.ambulance_id
              AND a.organization_id = public.current_user_org()
        )
    );

-- 5. MISSIONS: Drivers access only their own missions; Officers access org missions
CREATE POLICY missions_select_driver ON public.missions
    FOR SELECT USING (driver_id = auth.uid());

CREATE POLICY missions_insert_driver ON public.missions
    FOR INSERT WITH CHECK (
        driver_id = auth.uid()
        AND public.current_user_role() = 'DRIVER'
    );

CREATE POLICY missions_update_driver ON public.missions
    FOR UPDATE USING (driver_id = auth.uid())
    WITH CHECK (driver_id = auth.uid());

CREATE POLICY missions_select_officer ON public.missions
    FOR SELECT USING (
        public.current_user_role() = 'OFFICER'
        AND organization_id = public.current_user_org()
    );

-- 6. VEHICLE LATEST LOCATION: Drivers see/update only their assigned ambulance; Officers see org fleet
CREATE POLICY vll_select_driver ON public.vehicle_latest_location
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM public.ambulance_assignments aa
            WHERE aa.ambulance_id = vehicle_latest_location.ambulance_id
              AND aa.driver_id = auth.uid()
              AND aa.is_active = TRUE
        )
    );

CREATE POLICY vll_upsert_driver ON public.vehicle_latest_location
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.ambulance_assignments aa
            WHERE aa.ambulance_id = vehicle_latest_location.ambulance_id
              AND aa.driver_id = auth.uid()
              AND aa.is_active = TRUE
        )
    );

CREATE POLICY vll_select_officer ON public.vehicle_latest_location
    FOR SELECT USING (
        public.current_user_role() = 'OFFICER'
        AND EXISTS (
            SELECT 1 FROM public.ambulances a
            WHERE a.id = vehicle_latest_location.ambulance_id
              AND a.organization_id = public.current_user_org()
        )
    );

-- 7. GPS TELEMETRY: Drivers insert/read own assigned ambulance; Officers read org fleet
CREATE POLICY telemetry_driver ON public.gps_telemetry
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.ambulance_assignments aa
            WHERE aa.ambulance_id = gps_telemetry.ambulance_id
              AND aa.driver_id = auth.uid()
              AND aa.is_active = TRUE
        )
    );

CREATE POLICY telemetry_select_officer ON public.gps_telemetry
    FOR SELECT USING (
        public.current_user_role() = 'OFFICER'
        AND EXISTS (
            SELECT 1 FROM public.ambulances a
            WHERE a.id = gps_telemetry.ambulance_id
              AND a.organization_id = public.current_user_org()
        )
    );

-- 8. MISSION EVENTS: Drivers read/insert own mission events; Officers read org events
CREATE POLICY mission_events_driver ON public.mission_events
    FOR ALL USING (
        EXISTS (
            SELECT 1 FROM public.missions m
            WHERE m.id = mission_events.mission_id
              AND m.driver_id = auth.uid()
        )
    );

CREATE POLICY mission_events_officer ON public.mission_events
    FOR SELECT USING (
        public.current_user_role() = 'OFFICER'
        AND EXISTS (
            SELECT 1 FROM public.missions m
            WHERE m.id = mission_events.mission_id
              AND m.organization_id = public.current_user_org()
        )
    );

-- 9. AUDIT LOGS: Officers only (drivers never access audit logs)
CREATE POLICY audit_logs_officer_select ON public.audit_logs
    FOR SELECT USING (public.current_user_role() = 'OFFICER');
