/**
 * Ambulance Fleet Page — Traffic Officer Dashboard (Live Backend State)
 */

import { escapeHtml } from '../../shared/utils/dom.js';
import { getMissionStageTone } from '../../shared/utils/formatters.js';

let searchTerm = '';
let stageFilter = 'ALL';
let selectedAmbulanceId = null;

export function renderFleetPage(container, state) {
  container.innerHTML = `
    <div class="off-card">
      <div class="off-card-header" style="flex-wrap:wrap;">
        <div>
          <div class="off-card-title">Bengaluru Ambulance Fleet</div>
          <div class="off-card-sub">Authorized organization ambulances</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <input type="search" id="fleetSearchInput" class="off-input" placeholder="Search ID, registration, or driver" aria-label="Search ambulances">
          <select id="fleetStageFilter" class="off-select" aria-label="Filter by mission stage">
            <option value="ALL">All Stages</option>
            <option value="Available">Available</option>
            <option value="Responding to emergency">Responding to emergency</option>
            <option value="At emergency location">At emergency location</option>
            <option value="Transporting patient">Transporting patient</option>
            <option value="GPS unavailable">GPS unavailable</option>
          </select>
        </div>
      </div>

      <div class="off-table-wrap">
        <table class="off-table">
          <thead>
            <tr>
              <th>Ambulance ID</th>
              <th>Vehicle Registration</th>
              <th>Driver Name</th>
              <th>Mission Stage</th>
              <th>Priority</th>
              <th>GPS Status</th>
              <th>Speed</th>
              <th>Destination</th>
              <th>Mission Status</th>
            </tr>
          </thead>
          <tbody id="fleetTableBody"></tbody>
        </table>
      </div>
    </div>

    <div class="off-card" id="fleetDetailPanel">
      <div class="off-card-title">Ambulance Telemetry Details</div>
      <div class="off-card-sub" style="margin-top:4px;">Select a row above to inspect GPS source, accuracy, and mission details.</div>
    </div>
  `;

  document.getElementById('fleetSearchInput')?.addEventListener('input', (e) => {
    searchTerm = e.target.value.trim().toLowerCase();
    updateFleetPage(state);
  });

  document.getElementById('fleetStageFilter')?.addEventListener('change', (e) => {
    stageFilter = e.target.value;
    updateFleetPage(state);
  });

  updateFleetPage(state);
}

export function updateFleetPage(state) {
  const tbody = document.getElementById('fleetTableBody');
  if (!tbody || !state) return;

  const filtered = state.ambulances.filter((a) => {
    if (stageFilter !== 'ALL' && a.missionStage !== stageFilter) return false;
    if (!searchTerm) return true;
    return (
      a.id.toLowerCase().includes(searchTerm) ||
      a.registration.toLowerCase().includes(searchTerm) ||
      a.driverName.toLowerCase().includes(searchTerm)
    );
  });

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--off-text-sec);padding:24px;">No active ambulances registered or matching the current filter.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered.map((a) => {
    const tone = getMissionStageTone(a.missionStage);
    const gpsBadge = a.gpsStatus === 'CONNECTED' ? 'success' : 'neutral';
    return `
      <tr data-amb-id="${escapeHtml(a.id)}">
        <td><strong>${escapeHtml(a.id)}</strong></td>
        <td>${escapeHtml(a.registration)}</td>
        <td>${escapeHtml(a.driverName)}</td>
        <td><span class="off-badge ${tone}">${escapeHtml(a.missionStage)}</span></td>
        <td>${a.priority ? `<span class="off-badge ${a.priority === 'P1' ? 'critical' : 'warning'}">${escapeHtml(a.priority)}</span>` : '<span style="color:var(--off-text-sec);">—</span>'}</td>
        <td><span class="off-badge ${gpsBadge}">${escapeHtml(a.gpsStatus === 'CONNECTED' ? a.gpsStateLabel || 'Connected' : 'GPS unavailable')}</span></td>
        <td>${escapeHtml(a.speedDisplay || 'Speed unavailable')}</td>
        <td>${a.destinationHospitalName ? escapeHtml(a.destinationHospitalName) : '<span style="color:var(--off-text-sec);">None</span>'}</td>
        <td>${escapeHtml(a.missionStatus)}</td>
      </tr>
    `;
  }).join('');

  tbody.querySelectorAll('tr[data-amb-id]').forEach((row) => {
    row.addEventListener('click', () => {
      selectedAmbulanceId = row.dataset.ambId;
      renderDetail(state);
    });
  });

  if (selectedAmbulanceId) {
    renderDetail(state);
  }
}

function renderDetail(state) {
  const panel = document.getElementById('fleetDetailPanel');
  if (!panel) return;
  const amb = state.ambulances.find((a) => a.id === selectedAmbulanceId);
  if (!amb) return;

  panel.innerHTML = `
    <div class="off-card-header">
      <div>
        <div class="off-card-title">${escapeHtml(amb.id)} &mdash; ${escapeHtml(amb.registration)}</div>
        <div class="off-card-sub">Driver: ${escapeHtml(amb.driverName)}</div>
      </div>
      <span class="off-badge ${getMissionStageTone(amb.missionStage)}">${escapeHtml(amb.missionStage)}</span>
    </div>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;">
      <div class="off-kv-list">
        <span class="off-kv-label">GPS Source</span><span class="off-kv-val">${escapeHtml(amb.gpsSource === 'DEDICATED_VEHICLE_GPS' ? (amb.gpsIsSimulated ? 'Vehicle GPS (Simulated)' : 'Vehicle GPS') : 'Phone GPS')}</span>
        <span class="off-kv-label">GPS Status</span><span class="off-kv-val">${escapeHtml(amb.gpsStateLabel || amb.gpsStatus)}</span>
        <span class="off-kv-label">Actual Speed</span><span class="off-kv-val">${escapeHtml(amb.speedDisplay || 'Speed unavailable')}</span>
      </div>
      <div class="off-kv-list">
        <span class="off-kv-label">Location Accuracy</span><span class="off-kv-val">${amb.accuracyMeters ? `${amb.accuracyMeters} m` : 'Unavailable'}</span>
        <span class="off-kv-label">Destination</span><span class="off-kv-val">${amb.destinationHospitalName ? escapeHtml(amb.destinationHospitalName) : 'Not selected'}</span>
        <span class="off-kv-label">ETA</span><span class="off-kv-val">${amb.etaMinutes !== null ? `${amb.etaMinutes} min` : 'Unavailable'}</span>
      </div>
    </div>
  `;
}
