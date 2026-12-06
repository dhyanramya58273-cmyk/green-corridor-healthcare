/**
 * Hospital Staff Application — Green Corridor (Healthcare) | Bengaluru
 * Isolated `hospital` roleScope, authenticated WebSocket, and 3-way sync.
 */

import { BENGALURU_HOSPITALS } from '../shared/data/hospitals.bengaluru.js';
import {
  BackendApi,
  RealtimeSocketClient,
  loadSavedSession,
  registerSessionExpiredHandler,
  saveSession
} from '../shared/services/api.interface.js';
import { escapeHtml } from '../shared/utils/dom.js';

const ROLE_SCOPE = 'hospital';

const state = {
  user: null,
  hospital: null,
  incoming: [],
  history: [],
  availability: null,
  activePage: 'overview',
  wsStatus: 'Connecting'
};

let socketClient = null;
let initialized = false;
let soundMuted = localStorage.getItem('gc_hosp_sound_muted') === '1';
let initialIncomingLoaded = false;
const knownIncomingMissionIds = new Set();
const PRIORITY_RANK = { P1: 1, P2: 2, P3: 3 };

function playHospitalAlertChime(isEscalation = false) {
  if (soundMuted) return;
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    if (ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
    const now = ctx.currentTime;
    const freqs = isEscalation ? [880, 1046.5] : [659.25, 880];
    freqs.forEach((freq, idx) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + idx * 0.14);
      gain.gain.setValueAtTime(0.001, now + idx * 0.14);
      gain.gain.exponentialRampToValueAtTime(0.12, now + idx * 0.14 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.14 + 0.22);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + idx * 0.14);
      osc.stop(now + idx * 0.14 + 0.24);
    });
  } catch {
    // Respect browser audio autoplay restrictions silently
  }
}

function updateSoundToggleBtn() {
  const btn = document.getElementById('btnHospSoundToggle');
  if (!btn) return;
  btn.textContent = soundMuted ? 'Sound: Muted' : 'Sound: On';
}

async function populateHospitalDropdown() {
  const sel = document.getElementById('inpHospitalSelect');
  if (!sel) return;

  let hospitals = BENGALURU_HOSPITALS;
  const saved = loadSavedSession(ROLE_SCOPE);
  if (saved?.access_token) {
    try {
      const apiList = await BackendApi.getHospitals(ROLE_SCOPE);
      if (Array.isArray(apiList) && apiList.length > 0) {
        hospitals = apiList;
      }
    } catch {
      // Fallback to shared BENGALURU_HOSPITALS directory if offline or token expired
    }
  }

  sel.innerHTML = hospitals
    .map((h) => {
      const hospName = h.hospital_name || h.name || h.shortName || h.id;
      const area = h.area ? ` (${h.area})` : '';
      return `<option value="${escapeHtml(h.id)}">${escapeHtml(hospName)}${escapeHtml(area)}</option>`;
    })
    .join('');
}

function fmtTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function readinessTone(status) {
  if (status === 'READY') return 'success';
  if (status === 'LIMITED') return 'warning';
  if (status === 'DIVERTING') return 'critical';
  return 'neutral';
}

function ackBadge(ackStatus) {
  if (ackStatus === 'HANDOVER_CONFIRMED') return `<span class="hosp-badge success">Handover confirmed</span>`;
  if (ackStatus === 'ACKNOWLEDGED') return `<span class="hosp-badge success">Acknowledged</span>`;
  return `<span class="hosp-badge warning">Awaiting acknowledgment</span>`;
}

async function refreshHospitalState() {
  try {
    const [overview, incoming, history, availability] = await Promise.all([
      BackendApi.getHospitalOverview(ROLE_SCOPE),
      BackendApi.getHospitalIncoming(ROLE_SCOPE),
      BackendApi.getHospitalHistory(ROLE_SCOPE),
      BackendApi.getHospitalAvailability(ROLE_SCOPE)
    ]);
    state.hospital = overview?.hospital || state.hospital;
    const nextIncoming = Array.isArray(incoming) ? incoming : [];
    const hasNewIncoming = initialIncomingLoaded && nextIncoming.some((m) => !knownIncomingMissionIds.has(m.mission_id));
    knownIncomingMissionIds.clear();
    nextIncoming.forEach((m) => knownIncomingMissionIds.add(m.mission_id));
    initialIncomingLoaded = true;
    state.incoming = nextIncoming;
    state.history = Array.isArray(history) ? history : [];
    state.availability = availability || null;
    if (hasNewIncoming) {
      playHospitalAlertChime(false);
    }
    renderAllPages();
  } catch {
    // Session expiry handled by registerSessionExpiredHandler
  }
}

function renderAllPages() {
  const name = state.hospital?.hospital_name || state.user?.assigned_hospital_name || 'Assigned Hospital';
  const brandEl = document.getElementById('hospBrandName');
  const hdrEl = document.getElementById('hospHeaderName');
  if (brandEl) brandEl.textContent = name;
  if (hdrEl) hdrEl.textContent = `${name} • Staff ${state.user?.staff_id || ''}`;

  renderOverview();
  renderIncoming();
  renderHistory();
  renderAvailability();
  renderSettings();
}

function renderOverview() {
  const el = document.getElementById('hosp-page-overview');
  if (!el) return;
  const av = state.availability;
  const readiness = av?.readiness_label || 'Not reported';
  const rTone = readinessTone(av?.emergency_readiness);

  el.innerHTML = `
    <div class="hosp-kpi-grid">
      <div class="hosp-card">
        <div class="hosp-kpi-label">Incoming Ambulances</div>
        <div class="hosp-kpi-val" style="color:var(--hosp-green);">${state.incoming.length}</div>
      </div>
      <div class="hosp-card">
        <div class="hosp-kpi-label">Reception Readiness</div>
        <div style="margin-top:8px;"><span class="hosp-badge ${rTone}">${escapeHtml(readiness)}</span></div>
      </div>
      <div class="hosp-card">
        <div class="hosp-kpi-label">Available Beds</div>
        <div class="hosp-kpi-val">${av?.available_beds !== null && av?.available_beds !== undefined ? escapeHtml(String(av.available_beds)) : 'Not reported'}</div>
      </div>
      <div class="hosp-card">
        <div class="hosp-kpi-label">Completed / Past Missions</div>
        <div class="hosp-kpi-val">${state.history.length}</div>
      </div>
    </div>

    <div class="hosp-card">
      <div class="hosp-card-title">Active Incoming Queue</div>
      ${state.incoming.length
        ? state.incoming.map((a) => `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px 0;border-bottom:1px solid var(--hosp-border);flex-wrap:wrap;">
              <div>
                <strong>${escapeHtml(a.ambulance_code)}</strong> (${escapeHtml(a.vehicle_registration)}) &bull;
                <span class="hosp-badge ${a.emergency_priority === 'P1' ? 'critical' : 'warning'}">${escapeHtml(a.emergency_priority)}</span>
                <div style="font-size:12px;color:var(--hosp-text-sec);margin-top:3px;">
                  ETA: ${escapeHtml(a.eta_label || 'Calculating')} &bull; Distance: ${a.remaining_distance_km !== null ? `${a.remaining_distance_km.toFixed(1)} km` : '—'}
                </div>
              </div>
              <div>${ackBadge(a.hospital_ack_status)}</div>
            </div>
          `).join('')
        : `<div style="color:var(--hosp-text-sec);font-size:13px;">No incoming ambulances currently transporting to this hospital.</div>`
      }
    </div>
  `;
}

function renderIncoming() {
  const el = document.getElementById('hosp-page-incoming');
  if (!el) return;

  el.innerHTML = `
    ${state.priorityNotice ? `
      <div class="hosp-card" style="border-left:4px solid var(--hosp-warn);margin-bottom:12px;padding:10px 14px;">
        <strong style="font-size:13px;">Priority Update:</strong>
        <span style="font-size:13px;">${escapeHtml(state.priorityNotice)}</span>
      </div>
    ` : ''}
    <div class="hosp-card">
      <div class="hosp-card-title">Incoming Ambulances (${state.incoming.length})</div>
      ${state.incoming.length
        ? `<div style="display:flex;flex-direction:column;gap:12px;">
            ${state.incoming.map((a) => `
              <div style="padding:12px;border:1px solid var(--hosp-border);border-radius:8px;background:var(--hosp-bg);">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
                  <div>
                    <strong style="font-size:14.5px;">${escapeHtml(a.ambulance_code)}</strong>
                    <span style="color:var(--hosp-text-sec);font-size:12.5px;">(${escapeHtml(a.vehicle_registration)})</span>
                    <span class="hosp-badge ${a.emergency_priority === 'P1' ? 'critical' : 'warning'}" style="margin-left:6px;">${escapeHtml(a.emergency_priority)}</span>
                  </div>
                  ${ackBadge(a.hospital_ack_status)}
                </div>
                <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:8px;margin-top:10px;font-size:12.5px;">
                  <div><strong>Mission:</strong> ${escapeHtml(a.mission_code)}</div>
                  <div><strong>Distance:</strong> ${a.remaining_distance_km !== null ? `${a.remaining_distance_km.toFixed(1)} km` : '—'}</div>
                  <div><strong>Latest ETA:</strong> ${escapeHtml(a.eta_label || 'Calculating')}</div>
                  <div><strong>Transport:</strong> ${escapeHtml(a.mission_stage)}</div>
                </div>
                <div style="display:flex;gap:8px;margin-top:12px;flex-wrap:wrap;">
                  ${a.hospital_ack_status === 'PENDING'
                    ? `<button type="button" class="hosp-btn hosp-btn-primary" data-ack-id="${escapeHtml(a.mission_id)}">Acknowledge Incoming</button>`
                    : ''}
                  ${a.hospital_ack_status !== 'HANDOVER_CONFIRMED'
                    ? `<button type="button" class="hosp-btn hosp-btn-warn" data-handover-id="${escapeHtml(a.mission_id)}">Confirm Patient Handover</button>`
                    : ''}
                </div>
              </div>
            `).join('')}
          </div>`
        : `<div style="color:var(--hosp-text-sec);font-size:13px;">No active incoming ambulances.</div>`
      }
    </div>
  `;

  el.querySelectorAll('[data-ack-id]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        await BackendApi.acknowledgeIncoming(btn.dataset.ackId, null, ROLE_SCOPE);
        await refreshHospitalState();
      } catch {
        btn.disabled = false;
      }
    });
  });

  el.querySelectorAll('[data-handover-id]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        await BackendApi.confirmHandover(btn.dataset.handoverId, ROLE_SCOPE);
        await refreshHospitalState();
      } catch {
        btn.disabled = false;
      }
    });
  });
}

function renderHistory() {
  const el = document.getElementById('hosp-page-history');
  if (!el) return;
  el.innerHTML = `
    <div class="hosp-card">
      <div class="hosp-card-title">Hospital Mission History</div>
      <div class="hosp-table-wrap">
        <table class="hosp-table">
          <thead>
            <tr>
              <th>Mission</th>
              <th>Ambulance</th>
              <th>Priority</th>
              <th>Hospital Arrival</th>
              <th>Handover</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            ${state.history.length
              ? state.history.map((m) => `
                  <tr>
                    <td><strong>${escapeHtml(m.mission_code)}</strong></td>
                    <td>${escapeHtml(m.ambulance_code)} (${escapeHtml(m.vehicle_registration)})</td>
                    <td>${escapeHtml(m.emergency_priority)}${m.priority_history?.length ? `<div style="font-size:11px;color:var(--hosp-text-sec);">${m.priority_history.map((p) => `${escapeHtml(p.previous_priority)}→${escapeHtml(p.new_priority)}`).join(', ')}</div>` : ''}</td>
                    <td>${fmtTime(m.hospital_arrival_at)}</td>
                    <td>${m.patient_handover_at ? fmtTime(m.patient_handover_at) : `<button type="button" class="hosp-btn hosp-btn-warn" data-hist-handover="${escapeHtml(m.mission_id)}">Confirm Handover</button>`}</td>
                    <td><span class="hosp-badge ${m.status === 'COMPLETED' ? 'success' : 'neutral'}">${escapeHtml(m.status)}</span></td>
                  </tr>
                `).join('')
              : `<tr><td colspan="6" style="color:var(--hosp-text-sec);text-align:center;padding:20px;">No completed or cancelled missions for this hospital yet.</td></tr>`
            }
          </tbody>
        </table>
      </div>
    </div>
  `;

  el.querySelectorAll('[data-hist-handover]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        await BackendApi.confirmHandover(btn.dataset.histHandover, ROLE_SCOPE);
        await refreshHospitalState();
      } catch {
        btn.disabled = false;
      }
    });
  });
}

function renderAvailability() {
  const el = document.getElementById('hosp-page-availability');
  if (!el) return;
  const av = state.availability || {};
  const curReadiness = av.emergency_readiness || 'NOT_REPORTED';

  el.innerHTML = `
    <div class="hosp-card" style="max-width:560px;">
      <div class="hosp-card-title">Emergency Reception &amp; Bed Availability</div>
      <div style="font-size:12.5px;color:var(--hosp-text-sec);margin-bottom:12px;">
        Current status: <strong>${escapeHtml(av.readiness_label || 'Not reported')}</strong> &bull;
        Last updated: ${av.updated_at ? escapeHtml(new Date(av.updated_at).toLocaleString()) : 'Not reported'}
      </div>
      <form id="hospAvailForm" class="hosp-form">
        <div>
          <label for="selReadiness" class="hosp-label">Emergency Reception Readiness</label>
          <select id="selReadiness" class="hosp-input">
            <option value="READY" ${curReadiness === 'READY' ? 'selected' : ''}>Ready for Emergency</option>
            <option value="LIMITED" ${curReadiness === 'LIMITED' ? 'selected' : ''}>Limited Capacity</option>
            <option value="DIVERTING" ${curReadiness === 'DIVERTING' ? 'selected' : ''}>Diverting / Full</option>
            <option value="NOT_REPORTED" ${curReadiness === 'NOT_REPORTED' ? 'selected' : ''}>Not reported</option>
          </select>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
          <div>
            <label for="inpAvailBeds" class="hosp-label">Available Emergency Beds</label>
            <input type="number" min="0" max="5000" id="inpAvailBeds" class="hosp-input" placeholder="Not reported" value="${av.available_beds !== null && av.available_beds !== undefined ? escapeHtml(String(av.available_beds)) : ''}">
          </div>
          <div>
            <label for="inpIcuBeds" class="hosp-label">ICU Beds Available</label>
            <input type="number" min="0" max="1000" id="inpIcuBeds" class="hosp-input" placeholder="Not reported" value="${av.icu_beds_available !== null && av.icu_beds_available !== undefined ? escapeHtml(String(av.icu_beds_available)) : ''}">
          </div>
        </div>
        <div>
          <label for="inpAvailNotes" class="hosp-label">Reception Notes</label>
          <input type="text" maxlength="240" id="inpAvailNotes" class="hosp-input" placeholder="Optional capacity note" value="${av.notes ? escapeHtml(av.notes) : ''}">
        </div>
        <div id="hospAvailSaved" style="display:none;color:var(--hosp-green);font-size:12.5px;font-weight:700;">Availability updated.</div>
        <button type="submit" class="hosp-btn hosp-btn-primary">Update Availability</button>
      </form>
    </div>
  `;

  document.getElementById('hospAvailForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const bedsRaw = document.getElementById('inpAvailBeds').value.trim();
    const icuRaw = document.getElementById('inpIcuBeds').value.trim();
    const payload = {
      emergency_readiness: document.getElementById('selReadiness').value,
      available_beds: bedsRaw === '' ? null : Number(bedsRaw),
      icu_beds_available: icuRaw === '' ? null : Number(icuRaw),
      notes: document.getElementById('inpAvailNotes').value.trim() || null
    };
    await BackendApi.updateHospitalAvailability(payload, ROLE_SCOPE);
    await refreshHospitalState();
    const msg = document.getElementById('hospAvailSaved');
    if (msg) msg.style.display = 'block';
  });
}

function renderSettings() {
  const el = document.getElementById('hosp-page-settings');
  if (!el) return;
  el.innerHTML = `
    <div class="hosp-card" style="max-width:520px;">
      <div class="hosp-card-title">Hospital Staff Session</div>
      <div style="font-size:13px;line-height:1.7;">
        <div><strong>Staff ID:</strong> ${escapeHtml(state.user?.staff_id || '—')}</div>
        <div><strong>Name:</strong> ${escapeHtml(state.user?.full_name || '—')}</div>
        <div><strong>Assigned Hospital:</strong> ${escapeHtml(state.hospital?.hospital_name || state.user?.assigned_hospital_name || '—')}</div>
        <div><strong>Role:</strong> ${escapeHtml(state.user?.role || 'HOSPITAL_STAFF')}</div>
      </div>
      <div style="margin-top:16px;">
        <button type="button" id="btnHospSignOut" class="hosp-btn" style="color:var(--hosp-critical);border-color:var(--hosp-critical);">Sign Out</button>
      </div>
    </div>
  `;

  document.getElementById('btnHospSignOut')?.addEventListener('click', async () => {
    socketClient?.disconnect();
    await BackendApi.logout(ROLE_SCOPE);
    state.user = null;
    document.getElementById('hospShell').style.display = 'none';
    document.getElementById('hospAuthGate').style.display = 'flex';
  });
}

function switchPage(pageId) {
  state.activePage = pageId;
  document.querySelectorAll('.hosp-nav-item').forEach((b) => b.classList.toggle('active', b.dataset.page === pageId));
  document.querySelectorAll('.hosp-page').forEach((p) => p.classList.toggle('active', p.id === `hosp-page-${pageId}`));
  const activeBtn = document.querySelector(`.hosp-nav-item[data-page="${pageId}"]`);
  const titleEl = document.getElementById('hospPageTitle');
  if (titleEl && activeBtn) titleEl.textContent = activeBtn.textContent;
  document.getElementById('hospSidebar')?.classList.remove('open');
}

function updateWsBadge(status) {
  state.wsStatus = status;
  const el = document.getElementById('hospWsBadge');
  if (!el) return;
  el.textContent = status;
  el.className = `hosp-badge ${status === 'Connected' ? 'success' : 'warning'}`;
}

async function enterHospitalDashboard(user) {
  state.user = user;
  document.getElementById('hospAuthGate').style.display = 'none';
  document.getElementById('hospShell').style.display = 'flex';

  if (!initialized) {
    document.querySelectorAll('.hosp-nav-item').forEach((btn) => {
      btn.addEventListener('click', () => switchPage(btn.dataset.page));
    });
    document.getElementById('btnHospMenu')?.addEventListener('click', () => {
      document.getElementById('hospSidebar')?.classList.toggle('open');
    });
    updateSoundToggleBtn();
    document.getElementById('btnHospSoundToggle')?.addEventListener('click', () => {
      soundMuted = !soundMuted;
      localStorage.setItem('gc_hosp_sound_muted', soundMuted ? '1' : '0');
      updateSoundToggleBtn();
    });
    initialized = true;
  }

  await refreshHospitalState();

  if (!socketClient) {
    socketClient = new RealtimeSocketClient(ROLE_SCOPE, {
      onStatusChange: updateWsBadge,
      onEvent: (msg) => {
        if (msg?.event_type === 'MISSION_PRIORITY_UPDATED' && msg?.payload?.priority_change) {
          const pc = msg.payload.priority_change;
          state.priorityNotice = `${msg.payload.ambulance_code || 'Ambulance'} changed priority ${pc.previous_priority} → ${pc.new_priority}${pc.reason ? ` (${pc.reason})` : ''}`;
          const prevRank = PRIORITY_RANK[pc.previous_priority] || 9;
          const nextRank = PRIORITY_RANK[pc.new_priority] || 9;
          if (nextRank < prevRank) {
            playHospitalAlertChime(true);
          }
        }
        refreshHospitalState();
      },
      onReconnectRecovery: refreshHospitalState
    });
  }
  socketClient.connect();
}

function setupLogin() {
  populateHospitalDropdown();
  const form = document.getElementById('hospLoginForm');
  const errEl = document.getElementById('hospLoginErr');
  form?.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (errEl) errEl.style.display = 'none';
    const hospitalId = document.getElementById('inpHospitalSelect').value;
    const staffId = document.getElementById('inpHospStaffId').value.trim();
    const pass = document.getElementById('inpHospPass').value;
    try {
      const sess = await BackendApi.login(staffId, pass, ROLE_SCOPE, hospitalId);
      if (sess.user?.role !== 'HOSPITAL_STAFF') {
        saveSession(ROLE_SCOPE, null);
        if (errEl) {
          errEl.textContent = 'Hospital Staff role required for this portal.';
          errEl.style.display = 'block';
        }
        return;
      }
      await enterHospitalDashboard(sess.user);
    } catch (err) {
      if (errEl) {
        errEl.textContent = err?.message || 'Sign in failed.';
        errEl.style.display = 'block';
      }
    }
  });
}

registerSessionExpiredHandler(ROLE_SCOPE, () => {
  socketClient?.disconnect();
  state.user = null;
  document.getElementById('hospShell').style.display = 'none';
  document.getElementById('hospAuthGate').style.display = 'flex';
});

setupLogin();
const saved = loadSavedSession(ROLE_SCOPE);
if (saved?.access_token && saved?.user?.role === 'HOSPITAL_STAFF') {
  enterHospitalDashboard(saved.user);
}
