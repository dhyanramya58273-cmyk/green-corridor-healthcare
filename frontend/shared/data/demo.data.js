/**
 * Demonstration Data — Green Corridor (Healthcare) | Bengaluru
 * Clearly separated from future backend service interfaces.
 * No live municipal signal connection, no fake camera counts, no fabricated AI metrics.
 */

export const DEMO_BANNER_LABEL = 'Demonstration Mode — Local Frontend State (No Live Backend or Municipal Signal Connection)';

export const DEMO_AMBULANCES = [
  {
    id: 'AMB-BLR-01',
    registration: 'KA-01-G-1081',
    driverName: 'Rajesh Kumar',
    driverId: 'DRV-101',
    missionStage: 'Transporting patient',
    missionStatus: 'ACTIVE',
    priority: 'P1',
    gpsSource: 'Dedicated Vehicle GPS',
    gpsStatus: 'CONNECTED',
    speedKmh: 42,
    recentMovingSpeedKmh: 42,
    headingDeg: 145,
    lat: 12.9518,
    lng: 77.6085,
    accuracyMeters: 6,
    lastUpdateIso: '2026-12-05T12:28:10+05:30',
    destinationHospitalId: 'HOSP-BLR-03',
    approachingJunction: 'Dairy Circle Junction'
  },
  {
    id: 'AMB-BLR-02',
    registration: 'KA-01-G-1082',
    driverName: 'Suresh Gowda',
    driverId: 'DRV-102',
    missionStage: 'Responding to emergency',
    missionStatus: 'ACTIVE',
    priority: 'P2',
    gpsSource: 'Dedicated Vehicle GPS',
    gpsStatus: 'CONNECTED',
    speedKmh: 36,
    recentMovingSpeedKmh: 38,
    headingDeg: 90,
    lat: 12.9762,
    lng: 77.5892,
    accuracyMeters: 8,
    lastUpdateIso: '2026-12-05T12:28:14+05:30',
    destinationHospitalId: null,
    approachingJunction: 'Hudson Circle'
  },
  {
    id: 'AMB-BLR-03',
    registration: 'KA-01-G-1083',
    driverName: 'Manjunath N.',
    driverId: 'DRV-103',
    missionStage: 'At emergency location',
    missionStatus: 'ACTIVE',
    priority: 'P1',
    gpsSource: 'Smartphone GPS (Fallback)',
    gpsStatus: 'CONNECTED',
    speedKmh: 0,
    recentMovingSpeedKmh: 34,
    headingDeg: null,
    lat: 12.9612,
    lng: 77.6388,
    accuracyMeters: 14,
    lastUpdateIso: '2026-12-05T12:27:55+05:30',
    destinationHospitalId: null,
    approachingJunction: 'Domlur Flyover Junction'
  },
  {
    id: 'AMB-BLR-04',
    registration: 'KA-01-G-1084',
    driverName: 'Prakash Rao',
    driverId: 'DRV-104',
    missionStage: 'Available',
    missionStatus: 'STANDBY',
    priority: null,
    gpsSource: 'Dedicated Vehicle GPS',
    gpsStatus: 'CONNECTED',
    speedKmh: 0,
    recentMovingSpeedKmh: null,
    headingDeg: null,
    lat: 12.9833,
    lng: 77.6047,
    accuracyMeters: 5,
    lastUpdateIso: '2026-12-05T12:26:40+05:30',
    destinationHospitalId: null,
    approachingJunction: null
  },
  {
    id: 'AMB-BLR-05',
    registration: 'KA-01-G-1085',
    driverName: 'Arun Shetty',
    driverId: 'DRV-105',
    missionStage: 'Arrived',
    missionStatus: 'COMPLETED',
    priority: 'P3',
    gpsSource: 'Dedicated Vehicle GPS',
    gpsStatus: 'CONNECTED',
    speedKmh: 0,
    recentMovingSpeedKmh: 31,
    headingDeg: null,
    lat: 13.0358,
    lng: 77.5895,
    accuracyMeters: 7,
    lastUpdateIso: '2026-12-05T12:19:05+05:30',
    destinationHospitalId: 'HOSP-BLR-12',
    approachingJunction: null
  },
  {
    id: 'AMB-BLR-06',
    registration: 'KA-01-G-1086',
    driverName: 'Kiran Naik',
    driverId: 'DRV-106',
    missionStage: 'GPS unavailable',
    missionStatus: 'STANDBY',
    priority: null,
    gpsSource: 'Dedicated Vehicle GPS',
    gpsStatus: 'UNAVAILABLE',
    speedKmh: null,
    recentMovingSpeedKmh: null,
    headingDeg: null,
    lat: null,
    lng: null,
    accuracyMeters: null,
    lastUpdateIso: null,
    destinationHospitalId: null,
    approachingJunction: null
  }
];

/**
 * Junction Monitoring Placeholders (Bengaluru Arterial Corridors)
 * Camera service is NOT connected in Phase 1: vehicle counts, queues, and
 * occupancy remain null ("Unavailable") rather than fabricating live observations.
 */
export const DEMO_JUNCTIONS = [
  {
    id: 'JNC-BLR-01',
    name: 'Dairy Circle Junction',
    corridor: 'Hosur Road / Bannerghatta Road',
    signalPhase: 'Phase unavailable (No signal controller)',
    cameraStatus: 'Camera unavailable',
    detectedVehicleCount: null,
    estimatedQueue: null,
    downstreamOccupancyPct: null,
    predictedQueueClearanceSec: null,
    approachingAmbulanceId: 'AMB-BLR-01',
    approachingEtaMin: 3,
    preemptionReadiness: 'Preparing',
    visualState: 'Preparing'
  },
  {
    id: 'JNC-BLR-02',
    name: 'Hudson Circle',
    corridor: 'Kasturba Road / Nrupathunga Road',
    signalPhase: 'Phase unavailable (No signal controller)',
    cameraStatus: 'Camera unavailable',
    detectedVehicleCount: null,
    estimatedQueue: null,
    downstreamOccupancyPct: null,
    predictedQueueClearanceSec: null,
    approachingAmbulanceId: 'AMB-BLR-02',
    approachingEtaMin: 5,
    preemptionReadiness: 'Normal',
    visualState: 'Normal'
  },
  {
    id: 'JNC-BLR-03',
    name: 'Domlur Flyover Junction',
    corridor: 'HAL Old Airport Road / IRR',
    signalPhase: 'Phase unavailable (No signal controller)',
    cameraStatus: 'Camera unavailable',
    detectedVehicleCount: null,
    estimatedQueue: null,
    downstreamOccupancyPct: null,
    predictedQueueClearanceSec: null,
    approachingAmbulanceId: 'AMB-BLR-03',
    approachingEtaMin: null,
    preemptionReadiness: 'Clearing traffic',
    visualState: 'Clearing traffic'
  },
  {
    id: 'JNC-BLR-04',
    name: 'Silk Board Junction',
    corridor: 'Outer Ring Road / Hosur Road',
    signalPhase: 'Phase unavailable (No signal controller)',
    cameraStatus: 'Camera unavailable',
    detectedVehicleCount: null,
    estimatedQueue: null,
    downstreamOccupancyPct: null,
    predictedQueueClearanceSec: null,
    approachingAmbulanceId: null,
    approachingEtaMin: null,
    preemptionReadiness: 'Blocked',
    visualState: 'Blocked'
  },
  {
    id: 'JNC-BLR-05',
    name: 'Hebbal Flyover Junction',
    corridor: 'Bellary Road / Outer Ring Road',
    signalPhase: 'Phase unavailable (No signal controller)',
    cameraStatus: 'Camera unavailable',
    detectedVehicleCount: null,
    estimatedQueue: null,
    downstreamOccupancyPct: null,
    predictedQueueClearanceSec: null,
    approachingAmbulanceId: null,
    approachingEtaMin: null,
    preemptionReadiness: 'Recovering',
    visualState: 'Recovering'
  },
  {
    id: 'JNC-BLR-06',
    name: 'Mekhri Circle',
    corridor: 'Bellary Road / Jayamahal Road',
    signalPhase: 'Phase unavailable (No signal controller)',
    cameraStatus: 'Camera unavailable',
    detectedVehicleCount: null,
    estimatedQueue: null,
    downstreamOccupancyPct: null,
    predictedQueueClearanceSec: null,
    approachingAmbulanceId: null,
    approachingEtaMin: null,
    preemptionReadiness: 'Priority active',
    visualState: 'Priority active'
  }
];

export const DEMO_RECENT_EVENTS = [
  {
    id: 'EVT-01',
    time: '12:26',
    ambulanceId: 'AMB-BLR-01',
    priority: 'P1',
    message: 'Patient pickup confirmed; transporting to St. John\'s Medical College Hospital (Demo)'
  },
  {
    id: 'EVT-02',
    time: '12:22',
    ambulanceId: 'AMB-BLR-03',
    priority: 'P1',
    message: 'Arrived at emergency scene near Domlur (Demo)'
  },
  {
    id: 'EVT-03',
    time: '12:19',
    ambulanceId: 'AMB-BLR-05',
    priority: 'P3',
    message: 'Mission completed at Bangalore Baptist Hospital (Demo)'
  },
  {
    id: 'EVT-04',
    time: '12:14',
    ambulanceId: 'AMB-BLR-02',
    priority: 'P2',
    message: 'Dispatched to emergency location without hospital destination (Demo)'
  }
];

export const DEMO_MISSION_HISTORY = [
  {
    missionId: 'DEMO-MSN-201',
    ambulanceId: 'AMB-BLR-05',
    registration: 'KA-01-G-1085',
    priority: 'P3',
    dispatchTime: '2026-12-05 11:58',
    pickupTime: '2026-12-05 12:07',
    arrivalTime: '2026-12-05 12:19',
    durationText: '21 min',
    status: 'Completed',
    hospitalName: 'Bangalore Baptist Hospital',
    notes: 'Demonstration record — no live signal preemption executed.'
  },
  {
    missionId: 'DEMO-MSN-200',
    ambulanceId: 'AMB-BLR-01',
    registration: 'KA-01-G-1081',
    priority: 'P1',
    dispatchTime: '2026-12-05 10:40',
    pickupTime: '2026-12-05 10:48',
    arrivalTime: '2026-12-05 11:02',
    durationText: '22 min',
    status: 'Completed',
    hospitalName: 'Manipal Hospital, Old Airport Road',
    notes: 'Demonstration record — road-following route preview only.'
  },
  {
    missionId: 'DEMO-MSN-199',
    ambulanceId: 'AMB-BLR-04',
    registration: 'KA-01-G-1084',
    priority: 'P2',
    dispatchTime: '2026-12-05 09:15',
    pickupTime: null,
    arrivalTime: null,
    durationText: '6 min',
    status: 'Cancelled',
    hospitalName: 'Not selected',
    notes: 'Demonstration record — cancelled during Stage 1 response.'
  }
];
