-- =============================================================================
-- Green Corridor (Healthcare) — Incremental Migration 009
-- Phase J: Dynamic Emergency Priority Modification & Immutable Audit History
-- Non-destructive; preserves existing accounts, missions, and strict RLS.
-- =============================================================================

BEGIN;

-- 1. Immutable Priority Change Audit History
CREATE TABLE IF NOT EXISTS public.mission_priority_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mission_id UUID NOT NULL REFERENCES public.missions(id) ON DELETE CASCADE,
    previous_priority TEXT NOT NULL CHECK (previous_priority IN ('P1', 'P2', 'P3')),
    new_priority TEXT NOT NULL CHECK (new_priority IN ('P1', 'P2', 'P3')),
    changed_by_user_id UUID NOT NULL REFERENCES auth.users(id),
    changed_by_staff_id TEXT NOT NULL,
    reason TEXT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_mission_priority_history_mission
    ON public.mission_priority_history(mission_id, changed_at DESC);

ALTER TABLE public.mission_priority_history ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.mission_priority_history FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.mission_priority_history TO authenticated;

DROP POLICY IF EXISTS mph_select_driver ON public.mission_priority_history;
CREATE POLICY mph_select_driver ON public.mission_priority_history
    FOR SELECT TO authenticated
    USING (
        private.is_active_driver()
        AND EXISTS (
            SELECT 1 FROM public.missions m
            WHERE m.id = mission_id AND m.driver_id = auth.uid()
        )
    );

DROP POLICY IF EXISTS mph_select_officer ON public.mission_priority_history;
CREATE POLICY mph_select_officer ON public.mission_priority_history
    FOR SELECT TO authenticated
    USING (
        private.is_active_officer()
        AND EXISTS (
            SELECT 1 FROM public.missions m
            WHERE m.id = mission_id AND m.organization_id = private.current_user_org()
        )
    );

DROP POLICY IF EXISTS mph_select_hospital ON public.mission_priority_history;
CREATE POLICY mph_select_hospital ON public.mission_priority_history
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1 FROM public.missions m
            WHERE m.id = mission_id
              AND m.destination_hospital_id IS NOT NULL
              AND m.destination_hospital_id = private.current_user_hospital_id()
              AND m.mission_stage IN ('TRANSPORTING_PATIENT', 'COMPLETED', 'CANCELLED')
        )
    );

-- 2. Narrowly Scoped SECURITY DEFINER RPC for Active Driver Priority Modification
-- Preserves column-level UPDATE protection on public.missions.emergency_priority
CREATE OR REPLACE FUNCTION public.update_active_mission_priority(
    p_mission_id UUID,
    p_new_priority TEXT,
    p_reason TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_uid UUID := auth.uid();
    v_mission RECORD;
    v_staff_id TEXT;
    v_now TIMESTAMPTZ := NOW();
    v_clean_reason TEXT := NULLIF(BTRIM(COALESCE(p_reason, '')), '');
BEGIN
    IF v_uid IS NULL OR NOT private.is_active_driver() THEN
        RAISE EXCEPTION 'Only active drivers may update mission priority' USING ERRCODE = '42501';
    END IF;

    IF p_new_priority NOT IN ('P1', 'P2', 'P3') THEN
        RAISE EXCEPTION 'Invalid emergency priority: %', p_new_priority USING ERRCODE = '22023';
    END IF;

    SELECT id, driver_id, ambulance_id, status, mission_stage, emergency_priority, revision
    INTO v_mission
    FROM public.missions
    WHERE id = p_mission_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Mission not found' USING ERRCODE = 'P0002';
    END IF;

    IF v_mission.driver_id <> v_uid OR NOT private.is_driver_assigned_to_ambulance(v_mission.ambulance_id) THEN
        RAISE EXCEPTION 'Not authorized to modify this mission' USING ERRCODE = '42501';
    END IF;

    IF v_mission.status <> 'ACTIVE' OR v_mission.mission_stage NOT IN (
        'RESPONDING_TO_EMERGENCY', 'AT_EMERGENCY_LOCATION', 'TRANSPORTING_PATIENT'
    ) THEN
        RAISE EXCEPTION 'Cannot modify priority of completed or cancelled mission' USING ERRCODE = 'P0001';
    END IF;

    SELECT staff_id INTO v_staff_id
    FROM public.profiles
    WHERE id = v_uid
    LIMIT 1;

    UPDATE public.missions
    SET emergency_priority = p_new_priority,
        revision = v_mission.revision + 1,
        updated_at = v_now
    WHERE id = p_mission_id;

    INSERT INTO public.mission_priority_history (
        mission_id,
        previous_priority,
        new_priority,
        changed_by_user_id,
        changed_by_staff_id,
        reason,
        changed_at
    ) VALUES (
        p_mission_id,
        v_mission.emergency_priority,
        p_new_priority,
        v_uid,
        COALESCE(v_staff_id, v_uid::TEXT),
        v_clean_reason,
        v_now
    );

    INSERT INTO public.mission_events (
        mission_id,
        event_type,
        actor_id,
        event_details
    ) VALUES (
        p_mission_id,
        'MISSION_PRIORITY_UPDATED',
        v_uid,
        jsonb_build_object(
            'previous_priority', v_mission.emergency_priority,
            'new_priority', p_new_priority,
            'reason', v_clean_reason,
            'revision', v_mission.revision + 1
        )
    );

    RETURN jsonb_build_object(
        'mission_id', p_mission_id,
        'previous_priority', v_mission.emergency_priority,
        'new_priority', p_new_priority,
        'revision', v_mission.revision + 1,
        'changed_by_staff_id', COALESCE(v_staff_id, v_uid::TEXT),
        'reason', v_clean_reason,
        'changed_at', v_now
    );
END;
$$;

REVOKE ALL ON FUNCTION public.update_active_mission_priority(UUID, TEXT, TEXT) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.update_active_mission_priority(UUID, TEXT, TEXT) TO authenticated;

COMMIT;
