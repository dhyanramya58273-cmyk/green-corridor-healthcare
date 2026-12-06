-- =============================================================================
-- Green Corridor (Healthcare) — Incremental Migration 007
-- Standardize active Bengaluru hospital directory to 10 hospitals matching
-- City Map pins by deactivating HOSP-BLR-09 and HOSP-BLR-11 without deleting
-- historical mission records or breaking existing assignments.
-- =============================================================================

BEGIN;

UPDATE public.hospitals
SET is_active = FALSE
WHERE id IN ('HOSP-BLR-09', 'HOSP-BLR-11');

COMMIT;
