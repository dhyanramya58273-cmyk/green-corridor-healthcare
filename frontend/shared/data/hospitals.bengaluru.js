/**
 * Centralized Bengaluru Hospital Directory
 * Coordinates verified via OpenStreetMap Nominatim (WGS-84).
 * Specialist hospitals are explicitly marked so they are not presented as
 * appropriate for every emergency type.
 */

export const BENGALURU_CENTER = {
  lat: 12.9716,
  lng: 77.5946,
  zoom: 12
};

export const ALL_BENGALURU_HOSPITALS = [
  {
    id: 'HOSP-BLR-01',
    name: 'Victoria Hospital',
    shortName: 'Victoria Hospital',
    area: 'K.R. Market',
    address: 'Fort Road, K.R. Market, Bengaluru 560002',
    lat: 12.9635035,
    lng: 77.5737113,
    category: 'General & Trauma',
    isSpecialist: false,
    specialties: ['Emergency & Trauma', 'General Medicine', 'Burns & Surgery'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-02',
    name: 'Bowring and Lady Curzon Hospital',
    shortName: 'Bowring Hospital',
    area: 'Shivajinagar',
    address: 'Lady Curzon Road, Shivajinagar, Bengaluru 560001',
    lat: 12.9833430,
    lng: 77.6046868,
    category: 'General & Trauma',
    isSpecialist: false,
    specialties: ['Emergency Medicine', 'General Surgery', 'Critical Care'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-03',
    name: "St. John's Medical College Hospital",
    shortName: "St. John's Hospital",
    area: 'Koramangala',
    address: 'Sarjapur Road, Koramangala, Bengaluru 560034',
    lat: 12.9296784,
    lng: 77.6183585,
    category: 'Multi-Specialty Emergency',
    isSpecialist: false,
    specialties: ['Level-1 Trauma', 'Cardiac ICU', 'Emergency Medicine'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-04',
    name: 'Manipal Hospital, Old Airport Road',
    shortName: 'Manipal Old Airport Rd',
    area: 'HAL Old Airport Road',
    address: '98 HAL Old Airport Road, Kodihalli, Bengaluru 560017',
    lat: 12.9596781,
    lng: 77.6492376,
    category: 'Multi-Specialty Emergency',
    isSpecialist: false,
    specialties: ['Trauma & Emergency', 'Cardiac Care', 'Stroke Unit'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-05',
    name: 'NIMHANS',
    shortName: 'NIMHANS',
    area: 'Hosur Road / Lakkasandra',
    address: 'Hosur Road, Lakkasandra, Bengaluru 560029',
    lat: 12.9374894,
    lng: 77.5941420,
    category: 'Specialist: Neuro & Psychiatry',
    isSpecialist: true,
    specialties: ['Neuro-Trauma', 'Neurosurgery', 'Psychiatric Emergency'],
    advisoryNote: 'Specialist neurological & psychiatric centre — not for general non-neuro emergencies.',
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-06',
    name: 'Ramaiah Memorial Hospital',
    shortName: 'Ramaiah Memorial',
    area: 'Mathikere',
    address: 'New BEL Road, MSR Nagar, Mathikere, Bengaluru 560054',
    lat: 13.0282201,
    lng: 77.5697318,
    category: 'Multi-Specialty Emergency',
    isSpecialist: false,
    specialties: ['Emergency & Trauma', 'Cardiac Care', 'Critical Care'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-07',
    name: 'Aster CMI Hospital',
    shortName: 'Aster CMI Hebbal',
    area: 'Hebbal / Sahakar Nagar',
    address: '43/2 NH-44, Sahakar Nagar, Hebbal, Bengaluru 560092',
    lat: 13.0545589,
    lng: 77.5916468,
    category: 'Multi-Specialty Emergency',
    isSpecialist: false,
    specialties: ['Trauma & Emergency', 'Cardiac Sciences', 'Neurology'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-08',
    name: 'Fortis Hospital, Bannerghatta Road',
    shortName: 'Fortis Bannerghatta',
    area: 'Bannerghatta Road',
    address: '154/9 Bannerghatta Road, Opp. IIM-B, Bengaluru 560076',
    lat: 12.8947508,
    lng: 77.5986762,
    category: 'Multi-Specialty Emergency',
    isSpecialist: false,
    specialties: ['Emergency & Trauma', 'Cardiac Care', 'Critical Care'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-09',
    name: 'Apollo Hospital, Bannerghatta Road',
    shortName: 'Apollo Bannerghatta',
    area: 'Bannerghatta Road',
    address: '154/11 Bannerghatta Road, Arekere, Bengaluru 560076',
    lat: 12.8962983,
    lng: 77.5982851,
    category: 'Multi-Specialty Emergency',
    isSpecialist: false,
    specialties: ['Emergency & Trauma', 'Cardiac ICU', 'Stroke Care'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified',
    isActive: false
  },
  {
    id: 'HOSP-BLR-10',
    name: 'Sakra World Hospital',
    shortName: 'Sakra World Hospital',
    area: 'Bellandur / Outer Ring Road',
    address: 'SY No. 52/2 & 52/3, Devarabeesanahalli, Bellandur, Bengaluru 560103',
    lat: 12.9322848,
    lng: 77.6853287,
    category: 'Multi-Specialty Emergency',
    isSpecialist: false,
    specialties: ['Emergency & Trauma', 'Cardiac Care', 'Neurosciences'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  },
  {
    id: 'HOSP-BLR-11',
    name: 'Narayana Health City',
    shortName: 'Narayana Health City',
    area: 'Bommasandra',
    address: '258/A Bommasandra Industrial Area, Hosur Road, Bengaluru 560099',
    lat: 12.8064933,
    lng: 77.6946443,
    category: 'Tertiary Cardiac & Multi-Specialty',
    isSpecialist: true,
    specialties: ['Cardiac Emergency', 'Oncology', 'Multi-Organ Trauma'],
    advisoryNote: 'Tertiary cardiac & oncology campus in Bommasandra; verify travel time for non-cardiac cases.',
    coordinateSource: 'OSM Nominatim Verified',
    isActive: false
  },
  {
    id: 'HOSP-BLR-12',
    name: 'Bangalore Baptist Hospital',
    shortName: 'Bangalore Baptist',
    area: 'Hebbal',
    address: 'Bellary Road, Vinayakanagar, Hebbal, Bengaluru 560024',
    lat: 13.0357887,
    lng: 77.5894980,
    category: 'General & Emergency',
    isSpecialist: false,
    specialties: ['Emergency Medicine', 'General Surgery', 'Critical Care'],
    advisoryNote: null,
    coordinateSource: 'OSM Nominatim Verified'
  }
];

export const BENGALURU_HOSPITALS = ALL_BENGALURU_HOSPITALS.filter((h) => h.isActive !== false);

export function getHospitalById(id) {
  return BENGALURU_HOSPITALS.find((h) => h.id === id) || ALL_BENGALURU_HOSPITALS.find((h) => h.id === id) || null;
}
