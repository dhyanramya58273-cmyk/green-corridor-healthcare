-- =============================================================================
-- Green Corridor (Healthcare) — Phase 2 Supabase PostgreSQL Schema
-- Migration 001: Core Tables, Constraints, Indexes, and Triggers
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. Profiles (linked to auth.users.id)
CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    staff_id TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('DRIVER', 'OFFICER')),
    organization_id TEXT NOT NULL DEFAULT 'BLR-HEALTH-01',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Ambulances
CREATE TABLE IF NOT EXISTS public.ambulances (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ambulance_code TEXT NOT NULL UNIQUE,
    vehicle_registration TEXT NOT NULL UNIQUE,
    vehicle_name TEXT NOT NULL,
    ambulance_type TEXT NOT NULL DEFAULT 'ALS',
    organization_id TEXT NOT NULL DEFAULT 'BLR-HEALTH-01',
    operational_status TEXT NOT NULL DEFAULT 'AVAILABLE'
        CHECK (operational_status IN ('AVAILABLE', 'ON_MISSION', 'MAINTENANCE', 'OFFLINE')),
    gps_device_id TEXT NULL, -- Reserved for Phase 3 dedicated vehicle GPS hardware
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Ambulance Assignments (prevents conflicting active assignments)
CREATE TABLE IF NOT EXISTS public.ambulance_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    driver_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE RESTRICT,
    ambulance_id UUID NOT NULL REFERENCES public.ambulances(id) ON DELETE RESTRICT,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_assignment_per_driver
    ON public.ambulance_assignments(driver_id)
    WHERE is_active = TRUE;

CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_assignment_per_ambulance
    ON public.ambulance_assignments(ambulance_id)
    WHERE is_active = TRUE;

-- 4. Hospitals (Verified Bengaluru Directory)
CREATE TABLE IF NOT EXISTS public.hospitals (
    id TEXT PRIMARY KEY,
    hospital_name TEXT NOT NULL,
    short_name TEXT NOT NULL,
    area TEXT NOT NULL,
    address TEXT NOT NULL,
    category TEXT NOT NULL,
    is_specialist BOOLEAN NOT NULL DEFAULT FALSE,
    advisory_note TEXT NULL,
    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN 12.60 AND 13.30),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN 77.30 AND 77.95),
    verification_source TEXT NOT NULL DEFAULT 'OSM Nominatim',
    verification_status TEXT NOT NULL DEFAULT 'VERIFIED',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. Missions (Two-stage lifecycle, prevents multiple active missions per ambulance)
CREATE TABLE IF NOT EXISTS public.missions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mission_code TEXT NOT NULL UNIQUE,
    ambulance_id UUID NOT NULL REFERENCES public.ambulances(id) ON DELETE RESTRICT,
    driver_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE RESTRICT,
    organization_id TEXT NOT NULL DEFAULT 'BLR-HEALTH-01',
    mission_type TEXT NOT NULL CHECK (mission_type IN ('RESPOND', 'TRANSPORT')),
    emergency_priority TEXT NOT NULL CHECK (emergency_priority IN ('P1', 'P2', 'P3')),
    mission_stage TEXT NOT NULL CHECK (mission_stage IN (
        'RESPONDING_TO_EMERGENCY',
        'AT_EMERGENCY_LOCATION',
        'TRANSPORTING_PATIENT',
        'COMPLETED',
        'CANCELLED'
    )),
    destination_hospital_id TEXT NULL REFERENCES public.hospitals(id) ON DELETE RESTRICT,
    status TEXT NOT NULL CHECK (status IN ('ACTIVE', 'COMPLETED', 'CANCELLED')),
    revision INTEGER NOT NULL DEFAULT 1,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    emergency_arrival_at TIMESTAMPTZ NULL,
    patient_pickup_at TIMESTAMPTZ NULL,
    hospital_arrival_at TIMESTAMPTZ NULL,
    completed_at TIMESTAMPTZ NULL,
    cancelled_at TIMESTAMPTZ NULL,
    cancellation_reason TEXT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_transport_requires_hospital CHECK (
        mission_stage <> 'TRANSPORTING_PATIENT' OR destination_hospital_id IS NOT NULL
    )
);

CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_mission_per_ambulance
    ON public.missions(ambulance_id)
    WHERE status = 'ACTIVE';

CREATE UNIQUE INDEX IF NOT EXISTS uniq_active_mission_per_driver
    ON public.missions(driver_id)
    WHERE status = 'ACTIVE';

CREATE INDEX IF NOT EXISTS idx_missions_org_status
    ON public.missions(organization_id, status, started_at DESC);

-- 6. Vehicle Latest Location (1 row per ambulance)
CREATE TABLE IF NOT EXISTS public.vehicle_latest_location (
    ambulance_id UUID PRIMARY KEY REFERENCES public.ambulances(id) ON DELETE CASCADE,
    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    speed_kmh DOUBLE PRECISION NULL CHECK (speed_kmh IS NULL OR speed_kmh >= 0),
    heading DOUBLE PRECISION NULL CHECK (heading IS NULL OR (heading >= 0 AND heading <= 360)),
    accuracy_m DOUBLE PRECISION NULL CHECK (accuracy_m IS NULL OR accuracy_m >= 0),
    gps_source TEXT NOT NULL DEFAULT 'SMARTPHONE_GPS',
    gps_state TEXT NOT NULL DEFAULT 'AVAILABLE'
        CHECK (gps_state IN ('AVAILABLE', 'LOW_ACCURACY', 'STALE', 'UNAVAILABLE')),
    recorded_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. GPS Telemetry History (subject to configurable retention)
CREATE TABLE IF NOT EXISTS public.gps_telemetry (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ambulance_id UUID NOT NULL REFERENCES public.ambulances(id) ON DELETE CASCADE,
    mission_id UUID NULL REFERENCES public.missions(id) ON DELETE SET NULL,
    latitude DOUBLE PRECISION NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude DOUBLE PRECISION NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    speed_kmh DOUBLE PRECISION NULL CHECK (speed_kmh IS NULL OR speed_kmh >= 0),
    heading DOUBLE PRECISION NULL CHECK (heading IS NULL OR (heading >= 0 AND heading <= 360)),
    accuracy_m DOUBLE PRECISION NULL,
    gps_source TEXT NOT NULL DEFAULT 'SMARTPHONE_GPS',
    recorded_at TIMESTAMPTZ NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_telemetry_amb_time
    ON public.gps_telemetry(ambulance_id, recorded_at DESC);

-- 8. Mission Events
CREATE TABLE IF NOT EXISTS public.mission_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mission_id UUID NOT NULL REFERENCES public.missions(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    actor_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE RESTRICT,
    event_timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    event_details JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_mission_events_mission
    ON public.mission_events(mission_id, event_timestamp DESC);

-- 9. Audit Logs (sanitized, officer/admin only)
CREATE TABLE IF NOT EXISTS public.audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id UUID NULL REFERENCES public.profiles(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('SUCCESS', 'DENIED', 'ERROR')),
    timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sanitized_details JSONB NOT NULL DEFAULT '{}'::jsonb
);

-- Updated-at trigger helper
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_profiles_updated_at ON public.profiles;
CREATE TRIGGER trg_profiles_updated_at
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_ambulances_updated_at ON public.ambulances;
CREATE TRIGGER trg_ambulances_updated_at
    BEFORE UPDATE ON public.ambulances
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

DROP TRIGGER IF EXISTS trg_missions_updated_at ON public.missions;
CREATE TRIGGER trg_missions_updated_at
    BEFORE UPDATE ON public.missions
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();
