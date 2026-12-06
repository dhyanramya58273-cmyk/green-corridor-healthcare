# Supabase PostgreSQL Database Schema — Green Corridor (Healthcare)

Version-controlled SQL migrations are located in `backend/migrations/`:

1. `001_initial_schema.sql`
   - `profiles` (linked to `auth.users.id`, `staff_id`, `role` `DRIVER|OFFICER`, `organization_id`, `is_active`)
   - `ambulances` (`ambulance_code`, `vehicle_registration`, `operational_status`, `gps_device_id` reserved for Phase 3)
   - `ambulance_assignments` (partial unique indexes `uniq_active_assignment_per_driver` and `uniq_active_assignment_per_ambulance`)
   - `hospitals` (verified Bengaluru coordinates with bounding checks)
   - `missions` (two-stage lifecycle, partial unique indexes `uniq_active_mission_per_ambulance` and `uniq_active_mission_per_driver`, `chk_transport_requires_hospital`)
   - `vehicle_latest_location`
   - `gps_telemetry`
   - `mission_events`
   - `audit_logs`
2. `002_rls_policies.sql`
   - Enables RLS on all 9 tables.
   - Enforces driver-scoped access (`driver_id = auth.uid()`) and officer-scoped organization access (`current_user_role() = 'OFFICER'`).
   - Blocks drivers from accessing other drivers' missions/telemetry or `audit_logs`.
3. `003_seed_hospitals.sql`
   - Seeds the 12 OpenStreetMap Nominatim-verified Bengaluru hospitals.
