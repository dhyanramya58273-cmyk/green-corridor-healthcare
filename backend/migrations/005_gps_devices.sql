-- =============================================================================
-- Green Corridor (Healthcare) — Phase 3 Incremental Migration 005
-- Dedicated Vehicle GPS Devices Registry & Strict RLS
-- =============================================================================

BEGIN;

CREATE TABLE IF NOT EXISTS public.gps_devices (
    device_id TEXT PRIMARY KEY,
    assigned_ambulance_id UUID NULL UNIQUE REFERENCES public.ambulances(id) ON DELETE RESTRICT,
    device_type TEXT NOT NULL DEFAULT 'ESP32_NEO_M8N',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    registered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_communication_at TIMESTAMPTZ NULL,
    firmware_version TEXT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_gps_devices_updated_at ON public.gps_devices;
CREATE TRIGGER trg_gps_devices_updated_at
    BEFORE UPDATE ON public.gps_devices
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- Enable RLS and lock down privileges (administrators only for writes)
ALTER TABLE public.gps_devices ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.gps_devices FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.gps_devices TO authenticated;

DROP POLICY IF EXISTS gps_devices_select_driver ON public.gps_devices;
CREATE POLICY gps_devices_select_driver ON public.gps_devices
    FOR SELECT TO authenticated
    USING (
        private.is_active_driver()
        AND assigned_ambulance_id IS NOT NULL
        AND private.is_driver_assigned_to_ambulance(assigned_ambulance_id)
    );

DROP POLICY IF EXISTS gps_devices_select_officer ON public.gps_devices;
CREATE POLICY gps_devices_select_officer ON public.gps_devices
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND assigned_ambulance_id IS NOT NULL
        AND private.ambulance_in_current_org(assigned_ambulance_id)
    );

-- Seed permanent GPS device mappings for AMB-BLR-01..04 without overwriting existing records
INSERT INTO public.gps_devices (device_id, assigned_ambulance_id, device_type, is_active)
SELECT v.device_id, a.id, 'ESP32_NEO_M8N', TRUE
FROM (VALUES
    ('GPS-001', 'AMB-BLR-01'),
    ('GPS-002', 'AMB-BLR-02'),
    ('GPS-003', 'AMB-BLR-03'),
    ('GPS-004', 'AMB-BLR-04')
) AS v(device_id, amb_code)
JOIN public.ambulances a ON a.ambulance_code = v.amb_code
ON CONFLICT (device_id) DO NOTHING;

UPDATE public.ambulances a
SET gps_device_id = d.device_id
FROM public.gps_devices d
WHERE d.assigned_ambulance_id = a.id
  AND a.gps_device_id IS NULL;

COMMIT;
