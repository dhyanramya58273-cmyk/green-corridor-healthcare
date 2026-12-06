-- =============================================================================
-- Green Corridor (Healthcare) — Verified Bengaluru Hospital Seed
-- Migration 003: Seed 12 OSM Nominatim-verified Bengaluru Hospitals
-- =============================================================================

INSERT INTO public.hospitals (
    id, hospital_name, short_name, area, address, category, is_specialist, advisory_note,
    latitude, longitude, verification_source, verification_status, is_active
) VALUES
(
    'HOSP-BLR-01', 'Victoria Hospital', 'Victoria Hospital', 'K.R. Market',
    'Fort Road, K.R. Market, Bengaluru 560002', 'General & Trauma', FALSE, NULL,
    12.9635035, 77.5737113, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-02', 'Bowring and Lady Curzon Hospital', 'Bowring Hospital', 'Shivajinagar',
    'Lady Curzon Road, Shivajinagar, Bengaluru 560001', 'General & Trauma', FALSE, NULL,
    12.9833430, 77.6046868, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-03', 'St. John''s Medical College Hospital', 'St. John''s Hospital', 'Koramangala',
    'Sarjapur Road, Koramangala, Bengaluru 560034', 'Multi-Specialty Emergency', FALSE, NULL,
    12.9296784, 77.6183585, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-04', 'Manipal Hospital, Old Airport Road', 'Manipal Old Airport Rd', 'HAL Old Airport Road',
    '98 HAL Old Airport Road, Kodihalli, Bengaluru 560017', 'Multi-Specialty Emergency', FALSE, NULL,
    12.9596781, 77.6492376, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-05', 'NIMHANS', 'NIMHANS', 'Hosur Road / Lakkasandra',
    'Hosur Road, Lakkasandra, Bengaluru 560029', 'Specialist: Neuro & Psychiatry', TRUE,
    'Specialist neurological & psychiatric centre — not for general non-neuro emergencies.',
    12.9374894, 77.5941420, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-06', 'Ramaiah Memorial Hospital', 'Ramaiah Memorial', 'Mathikere',
    'New BEL Road, MSR Nagar, Mathikere, Bengaluru 560054', 'Multi-Specialty Emergency', FALSE, NULL,
    13.0282201, 77.5697318, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-07', 'Aster CMI Hospital', 'Aster CMI Hebbal', 'Hebbal / Sahakar Nagar',
    '43/2 NH-44, Sahakar Nagar, Hebbal, Bengaluru 560092', 'Multi-Specialty Emergency', FALSE, NULL,
    13.0545589, 77.5916468, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-08', 'Fortis Hospital, Bannerghatta Road', 'Fortis Bannerghatta', 'Bannerghatta Road',
    '154/9 Bannerghatta Road, Opp. IIM-B, Bengaluru 560076', 'Multi-Specialty Emergency', FALSE, NULL,
    12.8947508, 77.5986762, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-09', 'Apollo Hospital, Bannerghatta Road', 'Apollo Bannerghatta', 'Bannerghatta Road',
    '154/11 Bannerghatta Road, Arekere, Bengaluru 560076', 'Multi-Specialty Emergency', FALSE, NULL,
    12.8962983, 77.5982851, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-10', 'Sakra World Hospital', 'Sakra World Hospital', 'Bellandur / Outer Ring Road',
    'SY No. 52/2 & 52/3, Devarabeesanahalli, Bellandur, Bengaluru 560103', 'Multi-Specialty Emergency', FALSE, NULL,
    12.9322848, 77.6853287, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-11', 'Narayana Health City', 'Narayana Health City', 'Bommasandra',
    '258/A Bommasandra Industrial Area, Hosur Road, Bengaluru 560099', 'Tertiary Cardiac & Multi-Specialty', TRUE,
    'Tertiary cardiac & oncology campus in Bommasandra; verify travel time for non-cardiac cases.',
    12.8064933, 77.6946443, 'OSM Nominatim', 'VERIFIED', TRUE
),
(
    'HOSP-BLR-12', 'Bangalore Baptist Hospital', 'Bangalore Baptist', 'Hebbal',
    'Bellary Road, Vinayakanagar, Hebbal, Bengaluru 560024', 'General & Emergency', FALSE, NULL,
    13.0357887, 77.5894980, 'OSM Nominatim', 'VERIFIED', TRUE
)
ON CONFLICT (id) DO NOTHING;
