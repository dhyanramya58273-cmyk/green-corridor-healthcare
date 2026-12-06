/**
 * Ambulance Driver Application Controller — Phase 2 Backend Integrated
 */

import { icon } from '../shared/icons/lucide.js';
import { BackendApi, RealtimeSocketClient, loadSavedSession, saveSession, registerSessionExpiredHandler } from '../shared/services/api.interface.js';
import { gpsWatcher } from '../shared/services/gps.service.js';
import { escapeHtml } from '../shared/utils/dom.js';
import { renderLoginScreen } from './pages/login.js';
import { renderHomeScreen, updateHomeScreen, refreshSetupRouteSummary, resetHomeSetupState } from './pages/home.js';
import { renderMissionScreen, updateMissionScreen, destroyDriverMissionMap } from './pages/mission.js';

const state = {
  user: null,
  activeMission: null,
  priority: 'P1',
  missionType: 'RESPOND',
  selectedHospitalId: null,
  gps: null,
  gpsStatusInfo: null,
  wsStatus: 'Connecting',
  isSubmitting: false,
  activateError: null,
  lastSummary: null
};

let socketClient = null;
let lastGpsSentAt = 0;
let lastPreviewGpsAt = 0;
let gpsStatusTimer = null;

function updateHeader() {
  const hdr = document.getElementById('drvHeader');
  if (!hdr) return;
  hdr.style.display = state.user ? 'flex' : 'none';

  const regEl = document.getElementById('hdrRegText');
  if (regEl) regEl.textContent = state.user?.assigned_registration || 'Unassigned';

  const connChip = document.getElementById('hdrConnChip');
  if (connChip) {
    connChip.className = state.wsStatus === 'Connected' ? 'drv-chip ok' : 'drv-chip warn';
    connChip.textContent = state.wsStatus;
  }

  const gpsChip = document.getElementById('hdrGpsChip');
  if (gpsChip) {
    const info = state.gpsStatusInfo;
    const gState = info?.gps_state || state.gps?.state || 'UNAVAILABLE';
    const label = info?.status_label || (state.gps?.state === 'AVAILABLE' ? 'Phone GPS' : state.gps?.label || 'GPS unavailable');
    gpsChip.className = gState === 'AVAILABLE' ? 'drv-chip ok' : gState === 'UNAVAILABLE' ? 'drv-chip err' : 'drv-chip warn';
    gpsChip.textContent = label;
  }
}

function showScreen(screenId) {
  document.querySelectorAll('.drv-screen').forEach((s) => {
    s.classList.toggle('active', s.id === `screen-${screenId}`);
  });
}

function syncUI() {
  updateHeader();
  if (!state.user) {
    destroyDriverMissionMap();
    showScreen('login');
    return;
  }

  if (state.activeMission && state.activeMission.status === 'ACTIVE') {
    showScreen('mission');
    updateMissionScreen(state, handlers);
  } else {
    destroyDriverMissionMap();
    showScreen('home');
    updateHomeScreen(state, handlers);
  }
}

function startRealtime() {
  if (!socketClient) {
    socketClient = new RealtimeSocketClient('driver', {
      onStatusChange(status) {
        state.wsStatus = status;
        updateHeader();
      },
      onEvent(msg) {
        const m = msg?.payload;
        if (!m || !state.activeMission || m.id !== state.activeMission.id) return;
        if (typeof msg.revision === 'number' && msg.revision < state.activeMission.revision) return;

        if (msg.event_type === 'MISSION_COMPLETED' || msg.event_type === 'MISSION_CANCELLED') {
          state.activeMission = null;
          state.driverAdvisory = null;
          destroyDriverMissionMap();
          syncUI();
        } else if (
          msg.event_type === 'MISSION_STAGE_UPDATED' ||
          msg.event_type === 'MISSION_PRIORITY_UPDATED' ||
          msg.event_type === 'ROUTE_UPDATED' ||
          msg.event_type === 'HOSPITAL_ACK_UPDATED' ||
          msg.event_type === 'HOSPITAL_HANDOVER_CONFIRMED'
        ) {
          state.activeMission = m;
          BackendApi.getDriverAdvisory('driver').then((adv) => { state.driverAdvisory = adv; }).catch(() => {});
          syncUI();
        }
      },
      async onReconnectRecovery() {
        try {
          const active = await BackendApi.getMyActiveMission('driver');
          state.activeMission = active || null;
          syncUI();
        } catch {
          // Ignore transient recovery failure
        }
      }
    });
  }
  socketClient.connect();
}

async function restoreSessionIfPresent() {
  const saved = loadSavedSession('driver');
  if (!saved?.access_token) {
    syncUI();
    return;
  }
  try {
    const user = await BackendApi.getMe('driver');
    if (user.role !== 'DRIVER' || !user.assigned_ambulance_id) {
      saveSession('driver', null);
      syncUI();
      return;
    }
    state.user = user;
    state.activeMission = await BackendApi.getMyActiveMission('driver');
    gpsWatcher.start();
    startRealtime();
    startGpsStatusPolling();
    syncUI();
  } catch {
    saveSession('driver', null);
    syncUI();
  }
}

async function syncAuthoritativeGpsStatus() {
  if (!state.user) return;
  try {
    const info = await BackendApi.getMyGpsStatus('driver');
    state.gpsStatusInfo = info;
    if (info?.active_gps_source === 'DEDICATED_VEHICLE_GPS' && info.latest_location) {
      const loc = info.latest_location;
      state.gps = {
        state: info.gps_state,
        label: info.status_label,
        latitude: loc.latitude,
        longitude: loc.longitude,
        speedMps: loc.speed_kmh !== null && loc.speed_kmh !== undefined ? loc.speed_kmh / 3.6 : null,
        speedKmh: loc.speed_kmh,
        speedDisplay: loc.speed_display || 'Speed unavailable',
        heading: loc.heading,
        accuracyM: loc.accuracy_m,
        recordedAt: loc.recorded_at
      };
      if (state.activeMission && state.activeMission.status === 'ACTIVE') {
        updateMissionScreen(state, handlers);
      }
    }
    updateHeader();
  } catch {
    // Keep last known status
  }
}

function startGpsStatusPolling() {
  if (gpsStatusTimer) return;
  syncAuthoritativeGpsStatus();
  gpsStatusTimer = setInterval(syncAuthoritativeGpsStatus, 5000);
}

function stopGpsStatusPolling() {
  if (gpsStatusTimer) {
    clearInterval(gpsStatusTimer);
    gpsStatusTimer = null;
  }
}

function resetDriverSessionState() {
  stopGpsStatusPolling();
  socketClient?.disconnect();
  socketClient = null;
  gpsWatcher.stop();
  destroyDriverMissionMap();
  resetHomeSetupState();
  state.user = null;
  state.activeMission = null;
  state.priority = 'P1';
  state.missionType = 'RESPOND';
  state.selectedHospitalId = null;
  state.gps = null;
  state.gpsStatusInfo = null;
  state.wsStatus = 'Connecting';
  state.isSubmitting = false;
  state.activateError = null;
  state.lastSummary = null;
  lastGpsSentAt = 0;
  try {
    localStorage.removeItem('gc_healthcare_demo_mission_v1');
  } catch {
    // Ignore storage errors
  }
}

const handlers = {
  async onLoginSuccess(session) {
    resetDriverSessionState();
    state.user = session.user;
    try {
      state.activeMission = await BackendApi.getMyActiveMission('driver');
    } catch {
      state.activeMission = null;
    }
    gpsWatcher.start();
    startRealtime();
    startGpsStatusPolling();
    syncUI();
  },

  onSelectPriority(priority) {
    state.priority = priority;
    syncUI();
  },

  onSelectMissionType(type) {
    state.missionType = type;
    state.activateError = null;
    if (type === 'RESPOND') {
      state.selectedHospitalId = null;
    }
    syncUI();
    refreshSetupRouteSummary(state);
  },

  onSelectHospitalForSetup(hospitalId) {
    state.selectedHospitalId = state.selectedHospitalId === hospitalId ? null : hospitalId;
    state.activateError = null;
    syncUI();
    refreshSetupRouteSummary(state);
  },

  async onActivateEmergency() {
    if (state.isSubmitting) return;
    state.activateError = null;

    if (state.missionType === 'TRANSPORT' && !state.selectedHospitalId) {
      state.activateError = 'Please select a destination hospital before activating patient transport.';
      syncUI();
      return;
    }

    state.isSubmitting = true;
    syncUI();

    try {
      const payload = {
        mission_type: state.missionType,
        emergency_priority: state.priority,
        destination_hospital_id: state.missionType === 'TRANSPORT' ? state.selectedHospitalId : null,
        origin_lat: state.gps?.latitude ?? null,
        origin_lng: state.gps?.longitude ?? null
      };
      const mission = await BackendApi.activateMission(payload, 'driver');
      state.activeMission = mission;
      state.lastSummary = null;
      syncUI();
    } catch (err) {
      state.activateError = err?.message || 'Could not activate emergency mission.';
      syncUI();
    } finally {
      state.isSubmitting = false;
      syncUI();
    }
  },

  async onReachedEmergencyLocation() {
    if (!state.activeMission || state.isSubmitting) return;
    state.isSubmitting = true;
    try {
      state.activeMission = await BackendApi.markEmergencyArrived(state.activeMission.id, 'driver');
      syncUI();
    } finally {
      state.isSubmitting = false;
    }
  },

  async onStartPatientTransport(hospitalId) {
    if (!state.activeMission || state.isSubmitting) return;
    state.isSubmitting = true;
    try {
      state.activeMission = await BackendApi.startPatientTransport(state.activeMission.id, hospitalId, 'driver');
      syncUI();
    } finally {
      state.isSubmitting = false;
    }
  },

  async onConfirmHospitalArrival() {
    if (!state.activeMission || state.isSubmitting) return;
    state.isSubmitting = true;
    try {
      const completed = await BackendApi.completeMission(state.activeMission.id, 'driver');
      state.lastSummary = {
        missionCode: completed.mission_code,
        hospitalName: completed.destination_hospital_name,
        completedAt: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
      };
      state.activeMission = null;
      state.selectedHospitalId = null;
      state.missionType = 'RESPOND';
      destroyDriverMissionMap();
      syncUI();
    } finally {
      state.isSubmitting = false;
    }
  },

  async onChangeMissionPriority(newPriority, reason) {
    if (!state.activeMission || state.isSubmitting) return;
    if (newPriority === state.activeMission.emergency_priority) return;
    state.isSubmitting = true;
    try {
      const updated = await BackendApi.updateMissionPriority(
        state.activeMission.id,
        newPriority,
        reason,
        'driver'
      );
      state.activeMission = updated;
      BackendApi.getDriverAdvisory('driver').then((adv) => { state.driverAdvisory = adv; }).catch(() => {});
      syncUI();
    } finally {
      state.isSubmitting = false;
    }
  },

  onOpenCancelModal() {
    const modal = document.getElementById('drvCancelModal');
    if (modal) modal.style.display = 'flex';
  },

  async onConfirmCancelEmergency() {
    const modal = document.getElementById('drvCancelModal');
    if (modal) modal.style.display = 'none';
    if (!state.activeMission) return;

    try {
      await BackendApi.cancelMission(state.activeMission.id, 'Driver cancelled', 'driver');
    } catch {
      // Clear local active view even if already cancelled on server
    }
    state.activeMission = null;
    state.selectedHospitalId = null;
    state.missionType = 'RESPOND';
    destroyDriverMissionMap();
    syncUI();
  }
};

function renderSettingsContent() {
  const body = document.getElementById('drvSettingsBody');
  if (!body || !state.user) return;
  const g = state.gps;
  const info = state.gpsStatusInfo;
  const srcLabel = info?.active_gps_source === 'DEDICATED_VEHICLE_GPS'
    ? (info?.is_simulated ? 'Vehicle GPS (Simulated)' : 'Vehicle GPS')
    : info?.active_gps_source === 'SMARTPHONE_GPS'
      ? 'Phone GPS'
      : 'Unavailable';
  const devId = info?.assigned_device_id || state.user.assigned_gps_device_id || 'Not registered';
  const connLabel = info?.device_connected ? 'Connected' : (info?.assigned_device_id ? 'Disconnected (Phone fallback)' : 'Not connected');
  const lastUpd = info?.last_device_communication_at || info?.last_phone_communication_at;
  const lastUpdText = lastUpd ? new Date(lastUpd).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : 'Unavailable';

  body.innerHTML = `
    <div style="display:flex;flex-direction:column;gap:10px;font-size:13px;">
      <div style="display:flex;justify-content:space-between;">
        <span style="color:var(--drv-text-sec);">Driver</span>
        <strong>${escapeHtml(state.user.full_name)} (${escapeHtml(state.user.staff_id)})</strong>
      </div>
      <div style="display:flex;justify-content:space-between;">
        <span style="color:var(--drv-text-sec);">Assigned Vehicle</span>
        <strong>${escapeHtml(state.user.assigned_registration || 'Unassigned')}</strong>
      </div>
      <div style="border-top:1px solid #E2E8F0;padding-top:8px;font-weight:700;font-size:12px;color:var(--drv-text-sec);">GPS Information</div>
      <div style="display:flex;justify-content:space-between;">
        <span style="color:var(--drv-text-sec);">GPS source</span>
        <strong>${escapeHtml(srcLabel)}</strong>
      </div>
      <div style="display:flex;justify-content:space-between;">
        <span style="color:var(--drv-text-sec);">Device ID</span>
        <strong>${escapeHtml(devId)}</strong>
      </div>
      <div style="display:flex;justify-content:space-between;">
        <span style="color:var(--drv-text-sec);">Connection status</span>
        <strong>${escapeHtml(connLabel)}</strong>
      </div>
      <div style="display:flex;justify-content:space-between;">
        <span style="color:var(--drv-text-sec);">Last update</span>
        <strong>${escapeHtml(lastUpdText)}</strong>
      </div>
      <div style="display:flex;justify-content:space-between;">
        <span style="color:var(--drv-text-sec);">Signal quality</span>
        <strong>${escapeHtml(info?.signal_quality || (g?.accuracyM ? `±${g.accuracyM} m` : 'Unavailable'))}</strong>
      </div>
      <div style="display:flex;justify-content:space-between;">
        <span style="color:var(--drv-text-sec);">Current Speed</span>
        <strong>${escapeHtml(g?.speedDisplay || 'Speed unavailable')}</strong>
      </div>
      <div style="padding:8px 10px;border-radius:8px;background:#F8FAFC;border:1px solid #E2E8F0;font-size:12px;color:var(--drv-text-sec);">
        <strong>Mobile PWA:</strong> ${
          window.matchMedia('(display-mode: standalone)').matches
            ? 'Installed (Standalone Mode). Keep screen active during GPS missions; background GPS stops if locked/closed.'
            : 'Add to Home Screen in Chrome/Safari for standalone mode. Live GPS requires active foreground session and network connectivity.'
        }
      </div>
      ${deferredInstallPrompt ? `<button type="button" class="drv-btn drv-btn-primary" id="btnInstallPwa">Install Driver App (PWA)</button>` : ''}
      <button type="button" class="drv-btn drv-btn-danger-outline" id="btnDriverLogout" style="margin-top:8px;">
        ${icon('logOut', 16)} <span>Sign Out</span>
      </button>
    </div>
  `;

  document.getElementById('btnInstallPwa')?.addEventListener('click', async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    await deferredInstallPrompt.userChoice;
    deferredInstallPrompt = null;
    renderSettingsContent();
  });

  document.getElementById('btnDriverLogout')?.addEventListener('click', async () => {
    document.getElementById('drvSettingsModal').style.display = 'none';
    resetDriverSessionState();
    await BackendApi.logout('driver');
    syncUI();
  });
}

let deferredInstallPrompt = null;

function bootstrap() {
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/driver/sw.js', { scope: '/driver/' }).catch(() => {});
  }
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
  });
  window.addEventListener('offline', () => {
    state.wsStatus = 'Offline (No sync)';
    updateHeaderChips();
  });
  window.addEventListener('online', () => {
    state.wsStatus = 'Reconnecting';
    updateHeaderChips();
  });
  registerSessionExpiredHandler('driver', () => {
    resetDriverSessionState();
    syncUI();
    const errBox = document.getElementById('loginErrBox');
    if (errBox) {
      errBox.style.display = 'block';
      errBox.textContent = 'Session expired. Please sign in again.';
    }
  });

  gpsWatcher.subscribe(async (gps) => {
    state.gps = gps;
    updateHeader();

    if (state.user && loadSavedSession('driver')?.access_token && gps.state !== 'UNAVAILABLE' && typeof gps.latitude === 'number') {
      const now = Date.now();
      if (now - lastGpsSentAt >= 3000) {
        lastGpsSentAt = now;
        BackendApi.sendGpsTelemetry({
          latitude: gps.latitude,
          longitude: gps.longitude,
          speed_mps: gps.speedMps,
          heading: gps.heading,
          accuracy_m: gps.accuracyM,
          gps_source: 'SMARTPHONE_GPS',
          recorded_at: gps.recordedAt
        }, 'driver').catch(() => {});
      }
    }

    if (state.activeMission && state.activeMission.status === 'ACTIVE') {
      updateMissionScreen(state, handlers);
    } else if (
      state.user &&
      state.missionType === 'TRANSPORT' &&
      state.selectedHospitalId &&
      gps.state !== 'UNAVAILABLE' &&
      typeof gps.latitude === 'number'
    ) {
      const now = Date.now();
      if (now - lastPreviewGpsAt >= 5000) {
        lastPreviewGpsAt = now;
        refreshSetupRouteSummary(state);
      }
    }
  });

  const settingsBtn = document.getElementById('btnDriverSettings');
  const closeSettingsBtn = document.getElementById('btnCloseSettings');
  if (settingsBtn) {
    settingsBtn.innerHTML = icon('settings', 20);
    settingsBtn.addEventListener('click', () => {
      renderSettingsContent();
      document.getElementById('drvSettingsModal').style.display = 'flex';
    });
  }
  if (closeSettingsBtn) {
    closeSettingsBtn.innerHTML = icon('x', 18);
    closeSettingsBtn.addEventListener('click', () => {
      document.getElementById('drvSettingsModal').style.display = 'none';
    });
  }

  document.getElementById('btnKeepEmergency')?.addEventListener('click', () => {
    document.getElementById('drvCancelModal').style.display = 'none';
  });
  document.getElementById('btnConfirmCancel')?.addEventListener('click', handlers.onConfirmCancelEmergency);

  renderLoginScreen(document.getElementById('screen-login'), handlers);
  renderHomeScreen(document.getElementById('screen-home'), state, handlers);
  renderMissionScreen(document.getElementById('screen-mission'), state, handlers);
  restoreSessionIfPresent();
}

document.addEventListener('DOMContentLoaded', bootstrap);
