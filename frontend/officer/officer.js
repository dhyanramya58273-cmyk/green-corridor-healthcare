/**
 * Traffic Officer Dashboard Controller — Phase 2 Backend Integrated
 * - City Map is the first and default opening page.
 * - Authenticated via Supabase Auth + FastAPI RBAC (OFFICER role required).
 * - Uses live backend fleet, missions, and WebSocket events (no mock fleet data).
 */

import { icon } from '../shared/icons/lucide.js';
import { DEMO_JUNCTIONS } from '../shared/data/demo.data.js';
import { BackendApi, RealtimeSocketClient, loadSavedSession, saveSession, registerSessionExpiredHandler } from '../shared/services/api.interface.js';
import { renderOverviewPage, updateOverviewPage } from './pages/overview.js';
import { renderCityMapPage, updateCityMapPage, onCityMapVisible } from './pages/city-map.js';
import { renderFleetPage, updateFleetPage } from './pages/fleet.js';
import { renderJunctionsPage, onJunctionsVisible, onJunctionsHidden } from './pages/junctions.js';
import { renderHospitalsPage, updateHospitalsPage } from './pages/hospitals.js';
import { renderAnalyticsPage, updateAnalyticsPage } from './pages/analytics.js';
import { renderHistoryPage, updateHistoryPage } from './pages/history.js';
import { renderSettingsPage } from './pages/settings.js';

const NAV_ITEMS = [
  { id: 'city-map', label: 'City Map', icon: 'map' },
  { id: 'overview', label: 'Overview', icon: 'layoutDashboard' },
  { id: 'fleet', label: 'Ambulance Fleet', icon: 'ambulance' },
  { id: 'junctions', label: 'Junction Control', icon: 'trafficCone' },
  { id: 'hospitals', label: 'Hospitals', icon: 'mapPin' },
  { id: 'analytics', label: 'AI Analytics', icon: 'barChart' },
  { id: 'history', label: 'Mission History', icon: 'history' },
  { id: 'settings', label: 'Settings', icon: 'settings' }
];

const STAGE_LABELS = {
  RESPONDING_TO_EMERGENCY: 'Responding to emergency',
  AT_EMERGENCY_LOCATION: 'At emergency location',
  TRANSPORTING_PATIENT: 'Transporting patient',
  COMPLETED: 'Arrived',
  CANCELLED: 'Cancelled'
};

const appState = {
  user: null,
  activePage: 'city-map',
  wsStatus: 'Connecting',
  ambulances: [],
  activeMissions: [],
  junctions: DEMO_JUNCTIONS.map((j) => ({
    ...j,
    approachingAmbulanceId: null,
    approachingEtaMin: null,
    approachingEtaSec: null,
    advisoryState: 'NORMAL',
    advisoryReason: null
  })),
  advisories: [],
  junctionSummaries: {},
  aiDecisions: [],
  events: [],
  history: [],
  missionRevisions: new Map()
};

let socketClient = null;
let pagesInitialized = false;
let restRefreshSeq = 0;
let lastWsEventSeq = 0;

function mapFleetItemToView(item) {
  const m = item.active_mission;
  const loc = item.latest_location;
  const gpsState = loc?.gps_state || 'UNAVAILABLE';
  const stageText = m
    ? (STAGE_LABELS[m.mission_stage] || m.mission_stage)
    : (gpsState === 'UNAVAILABLE' ? 'GPS unavailable' : 'Available');

  return {
    id: item.ambulance_code || item.ambulance_id,
    ambulanceUuid: item.ambulance_id,
    registration: item.vehicle_registration,
    driverName: item.driver_name || 'Unassigned',
    driverId: item.driver_id || '—',
    missionId: m?.id || null,
    missionCode: m?.mission_code || null,
    missionStage: stageText,
    missionStatus: m ? 'ACTIVE' : 'STANDBY',
    priority: m?.emergency_priority || null,
    gpsSource: loc?.gps_source || 'SMARTPHONE_GPS',
    gpsIsSimulated: Boolean(loc?.is_simulated),
    gpsStatus: gpsState === 'UNAVAILABLE' ? 'UNAVAILABLE' : 'CONNECTED',
    gpsStateLabel: gpsState,
    speedKmh: loc?.speed_kmh ?? null,
    speedDisplay: loc?.speed_display || 'Speed unavailable',
    heading: loc?.heading ?? null,
    accuracyMeters: loc?.accuracy_m ?? null,
    lastUpdateIso: loc?.recorded_at || null,
    lat: loc?.latitude ?? null,
    lng: loc?.longitude ?? null,
    destinationHospitalId: m?.destination_hospital_id || null,
    destinationHospitalName: m?.destination_hospital_name || null,
    route: m?.route || null,
    etaMinutes: item.eta_minutes ?? null,
    etaLabel: item.eta_label ?? null,
    remainingDistanceKm: item.remaining_distance_km ?? null,
    approachingJunction: null
  };
}

function mapMissionToHistoryRow(m) {
  const startMs = new Date(m.started_at).getTime();
  const emergMs = m.emergency_arrival_at ? new Date(m.emergency_arrival_at).getTime() : null;
  const pickupMs = m.patient_pickup_at ? new Date(m.patient_pickup_at).getTime() : null;
  const hospMs = m.hospital_arrival_at ? new Date(m.hospital_arrival_at).getTime() : null;

  const responseMinutes = emergMs ? Math.max(0.5, Number(((emergMs - startMs) / 60000).toFixed(1))) : null;
  const transportMinutes = (pickupMs && hospMs) ? Math.max(0.5, Number(((hospMs - pickupMs) / 60000).toFixed(1))) : null;

  return {
    missionId: m.mission_code,
    ambulanceId: m.ambulance_code,
    registration: m.vehicle_registration,
    priority: m.emergency_priority,
    dispatchTime: new Date(m.started_at).toLocaleString(),
    startedAtFull: new Date(m.started_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
    emergencyArrivalTime: m.emergency_arrival_at ? new Date(m.emergency_arrival_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : null,
    pickupTime: m.patient_pickup_at ? new Date(m.patient_pickup_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : null,
    arrivalTime: m.hospital_arrival_at ? new Date(m.hospital_arrival_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : null,
    completedAtFull: m.completed_at ? new Date(m.completed_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : null,
    cancelledAtFull: m.cancelled_at ? new Date(m.cancelled_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : null,
    responseMinutes,
    transportMinutes,
    durationText: m.completed_at
      ? `${Math.max(1, Math.round((new Date(m.completed_at) - new Date(m.started_at)) / 60000))} min`
      : 'Active',
    priorityHistory: Array.isArray(m.priority_history) ? m.priority_history : [],
    status: m.status === 'COMPLETED' ? 'Completed' : m.status === 'CANCELLED' ? 'Cancelled' : 'Active',
    hospitalName: m.destination_hospital_name || 'Not selected',
    notes: 'Backend mission record.'
  };
}

async function refreshBackendState() {
  const seqAtStart = ++restRefreshSeq;
  const wsSeqAtStart = lastWsEventSeq;
  try {
    const [fleet, active, history, aiEval, advResp, histResp, hospResp, benchResp] = await Promise.all([
      BackendApi.getOfficerFleet('officer'),
      BackendApi.getOfficerActiveMissions('officer'),
      BackendApi.getOfficerMissionHistory('officer'),
      BackendApi.getAiEvaluation('officer').catch(() => null),
      BackendApi.getCorridorAdvisories('officer').catch(() => null),
      BackendApi.getAdvisoryHistory('officer', 40).catch(() => null),
      BackendApi.getOfficerHospitals('officer').catch(() => []),
      BackendApi.getSimulationBenchmark('officer').catch(() => null)
    ]);
    // Ignore stale REST snapshot if a newer REST call or WS event superseded it
    if (seqAtStart !== restRefreshSeq || lastWsEventSeq > wsSeqAtStart) {
      return;
    }
    appState.ambulances = fleet.map(mapFleetItemToView);
    appState.activeMissions = active;
    appState.history = history.map(mapMissionToHistoryRow);
    appState.aiEvaluation = aiEval?.available ? aiEval : null;
    appState.simulationBenchmark = benchResp?.available ? benchResp : null;
    appState.officerHospitals = Array.isArray(hospResp) ? hospResp : [];
    appState.advisories = advResp?.active_advisories || [];
    appState.junctionSummaries = advResp?.junction_summaries || {};
    appState.junctions = appState.junctions.map((j) => {
      const sum = appState.junctionSummaries[j.id];
      if (!sum) {
        return {
          ...j,
          approachingAmbulanceId: null,
          approachingFrom: null,
          distanceMeters: null,
          approachingEtaMin: null,
          approachingEtaSec: null,
          etaIsPlanningEstimate: false,
          advisoryState: 'NORMAL',
          advisoryReason: null,
          advisoryProvenance: null
        };
      }
      return {
        ...j,
        approachingAmbulanceId: sum.ambulance_code,
        approachingFrom: sum.approach,
        distanceMeters: sum.road_distance_m,
        approachingEtaSec: sum.arrival_eta_sec,
        approachingEtaMin: sum.arrival_eta_sec !== null ? Math.round(sum.arrival_eta_sec / 60) : null,
        etaIsPlanningEstimate: Boolean(sum.eta_is_planning_estimate),
        advisoryState: sum.state,
        advisoryReason: sum.reason,
        advisoryProvenance: sum.data_provenance,
        signalPriorityState: sum.signal_priority_state || sum.state,
        signalPrepCountdownSec: sum.signal_preparation_countdown_sec,
        simulatedSignalPhase: sum.simulated_signal_phase || 'NS_GREEN'
      };
    });
    appState.aiDecisions = (histResp?.decisions || []).map((d) => ({
      id: d.id,
      junction: d.junction_name || d.junction_id,
      ambulance: d.ambulance_code || d.ambulance_id,
      arrivalEta: d.arrival_eta_sec !== null && d.arrival_eta_sec !== undefined ? `${Math.round(d.arrival_eta_sec)} s${d.eta_is_planning_estimate ? ' (Est.)' : ''}` : '—',
      queueClearance: d.queue_prediction_sec !== null && d.queue_prediction_sec !== undefined ? `${d.queue_prediction_sec} s` : '—',
      recommendation: d.recommendation,
      reason: d.reason,
      timestamp: d.timestamp,
      modelVersion: d.model_version || '—',
      dataSource: d.data_provenance || '—'
    }));
    appState.missionRevisions.clear();
    active.forEach((m) => appState.missionRevisions.set(m.id, m.revision));
    renderAllViews();
  } catch {
    // Keep current state on transient fetch error
  }
}

function applyMissionPayloadToState(eventType, ambulanceId, missionId, payload) {
  let target = appState.ambulances.find((a) => a.ambulanceUuid === ambulanceId);
  if (!target && payload) {
    target = {
      id: payload.ambulance_code || ambulanceId,
      ambulanceUuid: ambulanceId,
      registration: payload.vehicle_registration || payload.ambulance_code || '—',
      driverName: payload.driver_name || 'Driver',
      driverId: payload.driver_id || '—',
      missionId: null,
      missionCode: null,
      missionStage: 'Available',
      missionStatus: 'STANDBY',
      priority: null,
      gpsSource: 'SMARTPHONE_GPS',
      gpsStatus: 'UNAVAILABLE',
      gpsStateLabel: 'UNAVAILABLE',
      speedKmh: null,
      speedDisplay: 'Speed unavailable',
      accuracyMeters: null,
      lat: null,
      lng: null,
      destinationHospitalId: null,
      destinationHospitalName: null,
      route: null,
      etaMinutes: null,
      etaLabel: null,
      remainingDistanceKm: null,
      approachingJunction: null
    };
    appState.ambulances.push(target);
  }
  if (!target) return;

  if (eventType === 'MISSION_COMPLETED' || eventType === 'MISSION_CANCELLED') {
    target.missionId = null;
    target.missionCode = null;
    target.missionStatus = 'STANDBY';
    target.priority = null;
    target.destinationHospitalId = null;
    target.destinationHospitalName = null;
    target.route = null;
    target.etaMinutes = null;
    target.etaLabel = null;
    target.remainingDistanceKm = null;
    target.missionStage = target.gpsStatus === 'UNAVAILABLE' ? 'GPS unavailable' : 'Available';
    appState.activeMissions = appState.activeMissions.filter((m) => m.id !== missionId);
    renderAllViews();
    return;
  }

  if (payload) {
    target.missionId = payload.id || missionId;
    target.missionCode = payload.mission_code || target.missionCode;
    target.missionStatus = 'ACTIVE';
    target.priority = payload.emergency_priority || target.priority;
    target.missionStage = STAGE_LABELS[payload.mission_stage] || payload.mission_stage || target.missionStage;
    target.destinationHospitalId = payload.destination_hospital_id || null;
    target.destinationHospitalName = payload.destination_hospital_name || null;
    if (payload.route) {
      target.route = payload.route;
      target.etaMinutes = payload.route.eta_minutes ?? null;
      target.etaLabel = payload.route.eta_label ?? null;
      target.remainingDistanceKm = payload.route.distance_km ?? null;
    } else if (payload.mission_stage !== 'TRANSPORTING_PATIENT') {
      target.route = null;
      target.etaMinutes = null;
      target.remainingDistanceKm = null;
    }
    renderAllViews();
  }
}

function handleRealtimeEvent(msg) {
  if (!msg || !msg.event_type) return;
  const { event_type, ambulance_id, mission_id, revision, payload, event_timestamp } = msg;

  if (mission_id && typeof revision === 'number') {
    const prevRev = appState.missionRevisions.get(mission_id);
    if (typeof prevRev === 'number' && revision < prevRev) {
      return; // Ignore stale out-of-order events
    }
    appState.missionRevisions.set(mission_id, revision);
  }

  lastWsEventSeq += 1;

  if (event_type === 'LOCATION_UPDATED' && payload) {
    const target = appState.ambulances.find((a) => a.ambulanceUuid === ambulance_id);
    if (target) {
      target.lat = payload.latitude;
      target.lng = payload.longitude;
      target.speedKmh = payload.speed_kmh;
      target.speedDisplay = payload.speed_display;
      target.heading = payload.heading ?? target.heading;
      target.gpsSource = payload.gps_source || target.gpsSource;
      target.gpsIsSimulated = Boolean(payload.is_simulated);
      target.gpsStatus = payload.gps_state === 'UNAVAILABLE' ? 'UNAVAILABLE' : 'CONNECTED';
      target.gpsStateLabel = payload.gps_state || 'AVAILABLE';
      target.accuracyMeters = payload.accuracy_m;
      target.lastUpdateIso = payload.recorded_at || target.lastUpdateIso;
      renderAllViews();
    }
    return;
  }

  if (
    event_type === 'MISSION_STARTED' ||
    event_type === 'MISSION_STAGE_UPDATED' ||
    event_type === 'MISSION_PRIORITY_UPDATED' ||
    event_type === 'ROUTE_UPDATED' ||
    event_type === 'MISSION_COMPLETED' ||
    event_type === 'MISSION_CANCELLED'
  ) {
    applyMissionPayloadToState(event_type, ambulance_id, mission_id, payload);
    const pc = payload?.priority_change;
    const labelMap = {
      MISSION_STARTED: 'Emergency activated',
      MISSION_STAGE_UPDATED: `Stage updated: ${STAGE_LABELS[payload?.mission_stage] || payload?.mission_stage || ''}`,
      MISSION_PRIORITY_UPDATED: pc
        ? `Priority changed: ${pc.previous_priority} → ${pc.new_priority}${pc.reason ? ` (${pc.reason})` : ''}`
        : `Priority updated: ${payload?.emergency_priority || ''}`,
      ROUTE_UPDATED: 'Route updated',
      MISSION_COMPLETED: 'Hospital arrival confirmed — mission completed',
      MISSION_CANCELLED: 'Mission cancelled'
    };
    appState.events.unshift({
      id: `${mission_id}-${revision}`,
      time: new Date(event_timestamp || Date.now()).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      ambulanceId: payload?.ambulance_code || ambulance_id,
      priority: payload?.emergency_priority || 'P2',
      message: labelMap[event_type] || event_type
    });
    appState.events = appState.events.slice(0, 12);
    if (
      event_type === 'MISSION_COMPLETED' ||
      event_type === 'MISSION_CANCELLED' ||
      event_type === 'MISSION_PRIORITY_UPDATED'
    ) {
      refreshBackendState();
    }
  }
}

function renderAllViews() {
  if (!pagesInitialized) return;
  updateCityMapPage(appState);
  updateOverviewPage(appState);
  updateFleetPage(appState);
  updateHospitalsPage(appState);
  updateAnalyticsPage(appState);
  updateHistoryPage(appState);
}

function updateConnBadge(status) {
  appState.wsStatus = status;
  const badge = document.getElementById('offConnBadge');
  if (!badge) return;
  badge.textContent = status;
  if (status === 'Connected') {
    badge.style.background = 'var(--off-green-soft)';
    badge.style.color = 'var(--off-green-dark)';
    badge.style.borderColor = 'var(--off-green-border)';
  } else {
    badge.style.background = 'var(--off-warning-soft)';
    badge.style.color = '#B45309';
    badge.style.borderColor = 'var(--off-warning-border)';
  }
}

function initSidebar() {
  const navButtons = document.querySelectorAll('.off-nav-item');
  navButtons.forEach((btn) => {
    const pageId = btn.dataset.page;
    const item = NAV_ITEMS.find((n) => n.id === pageId);
    if (!item) return;
    btn.innerHTML = `${icon(item.icon, 17)}<span>${item.label}</span>`;
    btn.addEventListener('click', () => switchPage(pageId));
  });

  const footer = document.getElementById('offSidebarFooter');
  if (footer) {
    footer.innerHTML = `${icon('layers', 16)}<span>Shadow Stack</span>`;
  }

  const menuBtn = document.getElementById('btnToggleSidebar');
  const sidebar = document.getElementById('offSidebar');
  if (menuBtn && sidebar) {
    menuBtn.innerHTML = icon('menu', 18);
    menuBtn.addEventListener('click', () => sidebar.classList.toggle('open'));
  }
}

function switchPage(pageId) {
  appState.activePage = pageId;
  const item = NAV_ITEMS.find((n) => n.id === pageId);
  const titleEl = document.getElementById('offPageTitle');
  if (titleEl && item) titleEl.textContent = item.label;

  document.querySelectorAll('.off-nav-item').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.page === pageId);
  });

  document.querySelectorAll('.off-page').forEach((sec) => {
    sec.classList.toggle('active', sec.id === `page-${pageId}`);
  });

  const sidebar = document.getElementById('offSidebar');
  if (sidebar) sidebar.classList.remove('open');

  if (pageId !== 'junctions') {
    onJunctionsHidden();
  }

  if (pageId === 'city-map') {
    onCityMapVisible(appState);
  } else if (pageId === 'overview') {
    updateOverviewPage(appState);
  } else if (pageId === 'fleet') {
    updateFleetPage(appState);
  } else if (pageId === 'junctions') {
    onJunctionsVisible(document.getElementById('page-junctions'), appState);
  } else if (pageId === 'hospitals') {
    updateHospitalsPage(appState);
  } else if (pageId === 'history') {
    updateHistoryPage(appState);
  }
}

async function enterDashboard(user) {
  appState.user = user;
  document.getElementById('offAuthGate').style.display = 'none';
  document.getElementById('offShell').style.display = 'flex';

  if (!pagesInitialized) {
    initSidebar();
    document.getElementById('btnOpenDriverApp')?.addEventListener('click', () => {
      window.open(`${window.location.origin}/driver`, '_blank', 'noopener,noreferrer');
    });
    document.getElementById('btnOpenHospitalApp')?.addEventListener('click', () => {
      window.open(`${window.location.origin}/hospital`, '_blank', 'noopener,noreferrer');
    });
    renderCityMapPage(document.getElementById('page-city-map'), appState);
    renderOverviewPage(document.getElementById('page-overview'), appState);
    renderFleetPage(document.getElementById('page-fleet'), appState);
    renderJunctionsPage(document.getElementById('page-junctions'), appState);
    renderHospitalsPage(document.getElementById('page-hospitals'), appState);
    renderAnalyticsPage(document.getElementById('page-analytics'), appState);
    renderHistoryPage(document.getElementById('page-history'), appState);
    renderSettingsPage(document.getElementById('page-settings'), appState, handleOfficerLogout);
    pagesInitialized = true;
  }

  await refreshBackendState();
  onCityMapVisible(appState);

  if (!socketClient) {
    socketClient = new RealtimeSocketClient('officer', {
      onStatusChange: updateConnBadge,
      onEvent: handleRealtimeEvent,
      onReconnectRecovery: refreshBackendState
    });
  }
  socketClient.connect();
}

async function handleOfficerLogout() {
  onJunctionsHidden();
  socketClient?.disconnect();
  await BackendApi.logout('officer');
  appState.user = null;
  document.getElementById('offShell').style.display = 'none';
  document.getElementById('offAuthGate').style.display = 'flex';
}

function setupLoginForm() {
  const form = document.getElementById('offLoginForm');
  const errEl = document.getElementById('offLoginErr');
  const btn = document.getElementById('btnOfficerSignIn');

  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const officerId = document.getElementById('inpOfficerId').value.trim();
    const password = document.getElementById('inpOfficerPass').value;
    errEl.style.display = 'none';
    btn.disabled = true;
    btn.textContent = 'Signing in...';

    try {
      const session = await BackendApi.login(officerId, password, 'officer');
      if (session?.user?.role !== 'OFFICER') {
        await BackendApi.logout('officer');
        errEl.style.display = 'block';
        errEl.textContent = 'This account is not authorized for the Traffic Officer Dashboard.';
        return;
      }
      document.getElementById('inpOfficerPass').value = '';
      await enterDashboard(session.user);
    } catch (err) {
      errEl.style.display = 'block';
      errEl.textContent = err?.message || 'Sign in failed. Check your Officer ID and password.';
    } finally {
      btn.disabled = false;
      btn.textContent = 'Sign In';
    }
  });
}

async function bootstrap() {
  registerSessionExpiredHandler('officer', () => {
    onJunctionsHidden();
    socketClient?.disconnect();
    socketClient = null;
    appState.user = null;
    document.getElementById('offShell').style.display = 'none';
    document.getElementById('offAuthGate').style.display = 'flex';
  });
  setupLoginForm();
  const saved = loadSavedSession('officer');
  if (saved?.access_token) {
    try {
      const user = await BackendApi.getMe('officer');
      if (user.role === 'OFFICER') {
        await enterDashboard(user);
        return;
      }
    } catch {
      saveSession('officer', null);
    }
  }
  document.getElementById('offAuthGate').style.display = 'flex';
  document.getElementById('offShell').style.display = 'none';
}

document.addEventListener('DOMContentLoaded', bootstrap);
