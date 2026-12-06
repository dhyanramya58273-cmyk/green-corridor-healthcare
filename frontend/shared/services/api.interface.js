/**
 * Backend REST & WebSocket Client — Green Corridor (Healthcare) Phase 2
 * - Handles JWT Bearer auth, session persistence, token refresh, and clean errors.
 * - Separates Backend, WebSocket, GPS, and Routing status cleanly.
 * - Never transmits access tokens in WebSocket URL query strings.
 */

const SESSION_KEY_PREFIX = 'gc_healthcare_session_v2';
const sessionExpiredCallbacks = new Map();

export function registerSessionExpiredHandler(roleScope, cb) {
  sessionExpiredCallbacks.set(roleScope || 'default', cb);
}

function notifySessionExpired(roleScope) {
  saveSession(roleScope, null);
  const cb = sessionExpiredCallbacks.get(roleScope || 'default');
  if (cb) cb();
}

function storageKey(roleScope) {
  return `${SESSION_KEY_PREFIX}_${roleScope || 'default'}`;
}

export function loadSavedSession(roleScope) {
  try {
    const raw = sessionStorage.getItem(storageKey(roleScope));
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveSession(roleScope, session) {
  try {
    if (!session) {
      sessionStorage.removeItem(storageKey(roleScope));
    } else {
      sessionStorage.setItem(storageKey(roleScope), JSON.stringify(session));
    }
  } catch {
    // Ignore storage errors
  }
}

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function requestJson(url, options = {}, roleScope = 'default', timeoutMs = 8000) {
  const session = loadSavedSession(roleScope);
  const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
  if (session?.access_token && !options.skipAuth) {
    headers.Authorization = `Bearer ${session.access_token}`;
  }

  const ctrl = new AbortController();
  const externalSignal = options.signal;
  if (externalSignal) {
    if (externalSignal.aborted) ctrl.abort();
    else externalSignal.addEventListener('abort', () => ctrl.abort(), { once: true });
  }
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);

  try {
    const resp = await fetch(url, {
      method: options.method || 'GET',
      headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
      signal: ctrl.signal
    });

    if (resp.status === 401 && !options.skipAuth && !options._retried && session?.refresh_token) {
      const refreshed = await tryRefreshSession(roleScope, session.refresh_token);
      if (refreshed) {
        return requestJson(url, { ...options, _retried: true }, roleScope, timeoutMs);
      }
      notifySessionExpired(roleScope);
      throw new ApiError(401, 'SESSION_EXPIRED', 'Session expired. Please sign in again.');
    }

    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      const msg = data?.error?.message || `Request failed (${resp.status})`;
      const code = data?.error?.code || `HTTP_${resp.status}`;
      if (resp.status === 401 && !options.skipAuth) {
        notifySessionExpired(roleScope);
      }
      throw new ApiError(resp.status, code, msg);
    }
    return data;
  } catch (err) {
    if (err instanceof ApiError) throw err;
    if (err?.name === 'AbortError') {
      throw new ApiError(408, 'TIMEOUT', 'Request timed out.');
    }
    throw new ApiError(0, 'NETWORK_ERROR', 'Unable to reach backend server.');
  } finally {
    clearTimeout(timer);
  }
}

async function tryRefreshSession(roleScope, refreshToken) {
  try {
    const resp = await fetch('/api/v1/auth/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: refreshToken })
    });
    if (!resp.ok) return false;
    const data = await resp.json();
    if (data?.access_token) {
      saveSession(roleScope, data);
      return true;
    }
    return false;
  } catch {
    return false;
  }
}

let loginInFlight = false;

export const BackendApi = {
  async login(staffId, password, roleScope, hospitalId = null) {
    if (loginInFlight) {
      throw new ApiError(429, 'LOGIN_IN_PROGRESS', 'Sign in is already in progress.');
    }
    loginInFlight = true;
    try {
      saveSession(roleScope, null);
      const bodyPayload = { staff_id: String(staffId), password };
      if (hospitalId) bodyPayload.hospital_id = hospitalId;
      const data = await requestJson(
        '/api/v1/auth/login',
        { method: 'POST', body: bodyPayload, skipAuth: true },
        roleScope,
        15000
      );
      saveSession(roleScope, data);
      return data;
    } finally {
      loginInFlight = false;
    }
  },

  async logout(roleScope) {
    try {
      await requestJson('/api/v1/auth/logout', { method: 'POST' }, roleScope, 3000);
    } catch {
      // Ignore logout network errors
    } finally {
      saveSession(roleScope, null);
    }
  },

  getMe(roleScope) {
    return requestJson('/api/v1/auth/me', {}, roleScope);
  },

  getHospitals(roleScope) {
    return requestJson('/api/v1/hospitals', {}, roleScope);
  },

  previewRoute(originLat, originLng, hospitalId, signal, roleScope = 'driver') {
    return requestJson(
      '/api/v1/routing/preview',
      {
        method: 'POST',
        body: { origin_lat: originLat, origin_lng: originLng, hospital_id: hospitalId },
        signal
      },
      roleScope
    );
  },

  sendGpsTelemetry(payload, roleScope = 'driver') {
    return requestJson('/api/v1/telemetry/gps', { method: 'POST', body: payload }, roleScope);
  },

  getMyGpsStatus(roleScope = 'driver') {
    return requestJson('/api/v1/telemetry/gps/status', {}, roleScope);
  },

  getMyActiveMission(roleScope = 'driver') {
    return requestJson('/api/v1/missions/active/me', {}, roleScope);
  },

  activateMission(payload, roleScope = 'driver') {
    return requestJson('/api/v1/missions/activate', { method: 'POST', body: payload }, roleScope);
  },

  markEmergencyArrived(missionId, roleScope = 'driver') {
    return requestJson(`/api/v1/missions/${encodeURIComponent(missionId)}/emergency-arrived`, { method: 'POST' }, roleScope);
  },

  startPatientTransport(missionId, hospitalId, roleScope = 'driver') {
    return requestJson(
      `/api/v1/missions/${encodeURIComponent(missionId)}/start-transport`,
      { method: 'POST', body: { destination_hospital_id: hospitalId } },
      roleScope
    );
  },

  completeMission(missionId, roleScope = 'driver') {
    return requestJson(`/api/v1/missions/${encodeURIComponent(missionId)}/complete`, { method: 'POST' }, roleScope);
  },

  cancelMission(missionId, reason, roleScope = 'driver') {
    return requestJson(
      `/api/v1/missions/${encodeURIComponent(missionId)}/cancel`,
      { method: 'POST', body: { reason: reason || 'Driver cancelled' } },
      roleScope
    );
  },

  updateMissionPriority(missionId, emergencyPriority, reason, roleScope = 'driver') {
    return requestJson(
      `/api/v1/missions/${encodeURIComponent(missionId)}/priority`,
      { method: 'PATCH', body: { emergency_priority: emergencyPriority, reason: reason || null } },
      roleScope
    );
  },

  getOfficerFleet(roleScope = 'officer') {
    return requestJson('/api/v1/officers/fleet', {}, roleScope);
  },

  getOfficerActiveMissions(roleScope = 'officer') {
    return requestJson('/api/v1/officers/missions/active', {}, roleScope);
  },

  getOfficerMissionHistory(roleScope = 'officer') {
    return requestJson('/api/v1/officers/missions/history', {}, roleScope);
  },

  getAiEvaluation(roleScope = 'officer') {
    return requestJson('/api/v1/officers/ai-evaluation', {}, roleScope);
  },

  getSimulationBenchmark(roleScope = 'officer') {
    return requestJson('/api/v1/officers/simulation-benchmark', {}, roleScope);
  },

  getDriverAdvisory(roleScope = 'driver') {
    return requestJson('/api/v1/missions/advisory/me', {}, roleScope);
  },

  getCorridorAdvisories(roleScope = 'officer') {
    return requestJson('/api/v1/officers/advisories', {}, roleScope);
  },

  getAdvisoryHistory(roleScope = 'officer', limit = 50) {
    return requestJson(`/api/v1/officers/advisories/history?limit=${encodeURIComponent(limit)}`, {}, roleScope);
  },

  getOfficerHospitals(roleScope = 'officer') {
    return requestJson('/api/v1/officers/hospitals', {}, roleScope);
  },

  changeMissionDestination(missionId, hospitalId, roleScope = 'driver') {
    return requestJson(
      `/api/v1/missions/${encodeURIComponent(missionId)}/change-destination`,
      { method: 'POST', body: { destination_hospital_id: hospitalId } },
      roleScope
    );
  },

  getHospitalOverview(roleScope = 'hospital') {
    return requestJson('/api/v1/hospital/overview', {}, roleScope);
  },

  getHospitalIncoming(roleScope = 'hospital') {
    return requestJson('/api/v1/hospital/incoming', {}, roleScope);
  },

  getHospitalHistory(roleScope = 'hospital') {
    return requestJson('/api/v1/hospital/history', {}, roleScope);
  },

  acknowledgeIncoming(missionId, note = null, roleScope = 'hospital') {
    return requestJson(
      `/api/v1/hospital/missions/${encodeURIComponent(missionId)}/acknowledge`,
      { method: 'POST', body: note ? { note } : {} },
      roleScope
    );
  },

  confirmHandover(missionId, roleScope = 'hospital') {
    return requestJson(
      `/api/v1/hospital/missions/${encodeURIComponent(missionId)}/handover`,
      { method: 'POST', body: {} },
      roleScope
    );
  },

  getHospitalAvailability(roleScope = 'hospital') {
    return requestJson('/api/v1/hospital/availability', {}, roleScope);
  },

  updateHospitalAvailability(payload, roleScope = 'hospital') {
    return requestJson(
      '/api/v1/hospital/availability',
      { method: 'PUT', body: payload },
      roleScope
    );
  },

  getCameraVideos(roleScope = 'officer') {
    return requestJson('/api/v1/cameras/videos', {}, roleScope);
  },

  getJunctionCameras(roleScope = 'officer') {
    return requestJson('/api/v1/cameras/junctions', {}, roleScope);
  },

  assignJunctionCamera(junctionId, payload, roleScope = 'officer') {
    return requestJson(
      `/api/v1/cameras/junctions/${encodeURIComponent(junctionId)}/assign`,
      {
        method: 'POST',
        body: payload
      },
      roleScope
    );
  },

  async fetchCameraFrameBlobUrl(junctionId, approach, roleScope = 'officer') {
    const sess = loadSavedSession(roleScope);
    if (!sess?.access_token) return null;
    try {
      const resp = await fetch(
        `/api/v1/cameras/frame/${encodeURIComponent(junctionId)}/${encodeURIComponent(approach)}`,
        {
          headers: { Authorization: `Bearer ${sess.access_token}` },
          cache: 'no-store'
        }
      );
      if (resp.status === 204 || !resp.ok) return null;
      const blob = await resp.blob();
      return URL.createObjectURL(blob);
    } catch {
      return null;
    }
  }
};

/**
 * Managed Authenticated WebSocket Client
 * - Single-socket guard (no duplicate connections)
 * - Bounded exponential reconnect backoff (2s..30s)
 * - First-message authentication (never puts token in URL query string)
 */
export class RealtimeSocketClient {
  constructor(roleScope, { onEvent, onStatusChange, onReconnectRecovery }) {
    this.roleScope = roleScope;
    this.onEvent = onEvent;
    this.onStatusChange = onStatusChange;
    this.onReconnectRecovery = onReconnectRecovery;
    this.ws = null;
    this.reconnectTimer = null;
    this.heartbeatTimer = null;
    this.backoffMs = 2000;
    this.closedIntentionally = false;
    this.hasConnectedOnce = false;
    this._bfcacheBound = false;
    this._onPageHide = () => {
      if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
        this._pausedForBfcache = true;
        this.ws.close(1000, 'pagehide');
      }
    };
    this._onPageShow = (e) => {
      if (e.persisted && this._pausedForBfcache && !this.closedIntentionally) {
        this._pausedForBfcache = false;
        this.connect();
      }
    };
  }

  connect() {
    if (!this._bfcacheBound) {
      window.addEventListener('pagehide', this._onPageHide);
      window.addEventListener('pageshow', this._onPageShow);
      this._bfcacheBound = true;
    }
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const session = loadSavedSession(this.roleScope);
    if (!session?.access_token) return;

    this.closedIntentionally = false;
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${proto}//${window.location.host}/ws`;

    try {
      this.ws = new WebSocket(wsUrl);
    } catch {
      this._scheduleReconnect();
      return;
    }

    this.ws.onopen = () => {
      const current = loadSavedSession(this.roleScope);
      if (!current?.access_token) {
        this.disconnect();
        return;
      }
      this.ws.send(JSON.stringify({ type: 'AUTH', token: current.access_token }));
    };

    this.ws.onmessage = (evt) => {
      let msg;
      try {
        msg = JSON.parse(evt.data);
      } catch {
        return;
      }
      if (msg.event_type === 'AUTH_OK') {
        const wasReconnect = this.hasConnectedOnce;
        this.hasConnectedOnce = true;
        this.backoffMs = 2000;
        this.onStatusChange?.('Connected');
        this._startHeartbeat();
        if (wasReconnect) {
          this.onReconnectRecovery?.();
        }
        return;
      }
      if (msg.type === 'PONG') return;
      this.onEvent?.(msg);
    };

    this.ws.onclose = () => {
      this._stopHeartbeat();
      this.ws = null;
      if (!this.closedIntentionally) {
        this.onStatusChange?.('Reconnecting');
        this._scheduleReconnect();
      }
    };

    this.ws.onerror = () => {
      // onclose handles bounded reconnect
    };
  }

  _startHeartbeat() {
    this._stopHeartbeat();
    this.heartbeatTimer = setInterval(() => {
      if (this.ws && this.ws.readyState === WebSocket.OPEN) {
        this.ws.send(JSON.stringify({ type: 'PING' }));
      }
    }, 20000);
  }

  _stopHeartbeat() {
    if (this.heartbeatTimer) {
      clearInterval(this.heartbeatTimer);
      this.heartbeatTimer = null;
    }
  }

  _scheduleReconnect() {
    if (this.reconnectTimer || this.closedIntentionally) return;
    if (!loadSavedSession(this.roleScope)?.access_token) return;

    const delay = this.backoffMs;
    this.backoffMs = Math.min(30000, this.backoffMs * 2);
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }

  disconnect() {
    this.closedIntentionally = true;
    this._stopHeartbeat();
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }
}
