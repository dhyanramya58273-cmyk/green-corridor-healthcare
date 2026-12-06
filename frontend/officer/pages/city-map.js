/**
 * City Map Page — Traffic Officer Dashboard (Bengaluru)
 * - Default opening page.
 * - Uses backend-provided road geometry (never straight lines, never pre-activation).
 * - Immediately removes completed and cancelled mission routes.
 * - Keeps independent route layers per ambulance.
 * - Never labels routes as physically cleared or confirmed green signals.
 */

import { BENGALURU_HOSPITALS } from '../../shared/data/hospitals.bengaluru.js';
import { GreenCorridorMapManager } from '../../shared/components/map.manager.js';
import { requestSmartphoneLocation } from '../../shared/services/gps.service.js';
import { icon } from '../../shared/icons/lucide.js';
import { escapeHtml } from '../../shared/utils/dom.js';
import { getMissionStageTone, getJunctionStateTone } from '../../shared/utils/formatters.js';

let cityMap = null;
let missionSearchQuery = '';
let expandedAmbulanceId = null;
let followSelectedAmbulance = false;

export function renderCityMapPage(container, state) {
  container.innerHTML = `
    <div class="off-citymap-wrap">
      <div class="off-citymap-stage">
        <div id="cityMapContainer"></div>

        <div class="off-map-controls">
          <button type="button" class="off-map-icon-btn" id="btnMapFollowAmb" title="Follow selected ambulance" aria-label="Follow selected ambulance">
            ${icon('navigation', 15)}
          </button>
          <button type="button" class="off-map-icon-btn" id="btnMapMyLocation" title="Center on current location" aria-label="Center on current location">
            ${icon('crosshair', 16)}
          </button>
          <button type="button" class="off-map-icon-btn" id="btnMapResetBlr" title="Reset to Bengaluru" aria-label="Reset to Bengaluru">
            ${icon('mapPin', 16)}
          </button>
        </div>

        <div class="off-map-legend" aria-label="Map Legend">
          <div class="off-legend-title">Legend</div>
          <div class="off-legend-item"><span class="off-legend-line"></span><span>Active ambulance route</span></div>
          <div class="off-legend-item"><span style="color:#0F172A;display:inline-flex;">${icon('ambulance', 15)}</span><span>Ambulance</span></div>
          <div class="off-legend-item"><span class="off-legend-h">H</span><span>Hospital</span></div>
        </div>
      </div>

      <aside class="off-inspector-col">
        <div class="off-card">
          <div class="off-card-header" style="margin-bottom:10px;">
            <div class="off-card-title" id="cityMapActiveCount">Active missions (0)</div>
          </div>

          <div class="off-search-wrap">
            <span class="off-search-icon">${icon('search', 15)}</span>
            <input type="search" id="cityMapMissionSearch" class="off-input" style="width:100%;padding-left:32px;" placeholder="Search by ambulance ID" aria-label="Search active missions by ambulance ID">
          </div>

          <div id="cityMapActiveList" style="display:flex;flex-direction:column;gap:8px;"></div>
        </div>

        <div class="off-card">
          <div class="off-card-header" style="margin-bottom:6px;">
            <div class="off-card-title">Junction status</div>
            <span class="off-card-sub">Camera unavailable</span>
          </div>
          <div id="cityMapJunctionList"></div>
        </div>
      </aside>
    </div>
  `;

  cityMap = new GreenCorridorMapManager(document.getElementById('cityMapContainer'), {
    onUserInteract() {
      followSelectedAmbulance = false;
      document.getElementById('btnMapFollowAmb')?.style.removeProperty('border-color');
    }
  });
  cityMap.syncHospitals(BENGALURU_HOSPITALS, null, (hospital) => {
    cityMap.syncHospitals(BENGALURU_HOSPITALS, hospital.id);
  });

  document.getElementById('btnMapFollowAmb')?.addEventListener('click', () => {
    followSelectedAmbulance = !followSelectedAmbulance;
    const btn = document.getElementById('btnMapFollowAmb');
    if (btn) btn.style.borderColor = followSelectedAmbulance ? '#00875A' : '';
    if (followSelectedAmbulance && expandedAmbulanceId) {
      const target = state.ambulances.find((a) => a.id === expandedAmbulanceId);
      if (target && typeof target.lat === 'number' && typeof target.lng === 'number') {
        cityMap?.setView(target.lat, target.lng, 14);
      }
    }
  });

  document.getElementById('btnMapResetBlr')?.addEventListener('click', () => {
    followSelectedAmbulance = false;
    cityMap?.fitBengaluru();
  });

  document.getElementById('btnMapMyLocation')?.addEventListener('click', async () => {
    const res = await requestSmartphoneLocation();
    if (res.ok) {
      cityMap?.setUserLocation(res.lat, res.lng);
    }
  });

  document.getElementById('cityMapMissionSearch')?.addEventListener('input', (e) => {
    missionSearchQuery = e.target.value.trim().toLowerCase();
    renderMissionAccordion(state);
  });

  updateCityMapPage(state);
}

export function onCityMapVisible(state) {
  if (cityMap) {
    cityMap.invalidateSize();
    updateCityMapPage(state);
  }
}

export function updateCityMapPage(state) {
  if (!cityMap || !state) return;

  const ambsWithSelection = state.ambulances.map((a) => ({
    ...a,
    isSelected: a.id === expandedAmbulanceId
  }));
  cityMap.syncAmbulances(ambsWithSelection, (amb) => {
    expandedAmbulanceId = amb.id;
    renderMissionAccordion(state);
  });

  const activeRouteKeys = new Set();
  const activeMissions = state.ambulances.filter((a) => a.missionStatus === 'ACTIVE');

  for (const amb of activeMissions) {
    if (amb.route && Array.isArray(amb.route.coordinates) && amb.route.coordinates.length >= 2) {
      const routeKey = `route-${amb.id}`;
      activeRouteKeys.add(routeKey);
      const isSel = amb.id === expandedAmbulanceId;
      cityMap.setRoute(routeKey, amb.route.coordinates, {
        color: isSel ? '#00875A' : '#10B981',
        weight: isSel ? 6 : 4
      });
    }
  }

  if (followSelectedAmbulance && expandedAmbulanceId) {
    const selAmb = state.ambulances.find((a) => a.id === expandedAmbulanceId);
    if (selAmb && typeof selAmb.lat === 'number' && typeof selAmb.lng === 'number') {
      cityMap.setView(selAmb.lat, selAmb.lng, 14);
    }
  }

  cityMap.clearAllRoutesExcept(activeRouteKeys);
  const activeAdvisories = (state.advisories || []).filter((a) =>
    activeMissions.some((m) => m.missionId === a.mission_id || m.id === a.ambulance_code)
  );
  cityMap.syncJunctionAdvisories(Object.values(state.junctionSummaries || {}).filter((a) =>
    activeMissions.length > 0 && a.state !== 'PASSED'
  ));
  renderMissionAccordion(state);
  renderJunctionSummary(state);
}

function renderMissionAccordion(state) {
  const countEl = document.getElementById('cityMapActiveCount');
  const listEl = document.getElementById('cityMapActiveList');
  if (!listEl || !state) return;

  const activeMissions = state.ambulances.filter((a) => a.missionStatus === 'ACTIVE');
  if (countEl) countEl.textContent = `Active missions (${activeMissions.length})`;

  const filtered = activeMissions.filter((a) =>
    !missionSearchQuery || a.id.toLowerCase().includes(missionSearchQuery)
  );

  if (!filtered.length) {
    listEl.innerHTML = `<div class="off-empty-state" style="padding:12px;">No active ambulance missions.</div>`;
    return;
  }

  if (!expandedAmbulanceId || !filtered.some((a) => a.id === expandedAmbulanceId)) {
    expandedAmbulanceId = filtered[0].id;
  }

  listEl.innerHTML = filtered.map((amb) => {
    const isExpanded = amb.id === expandedAmbulanceId;
    const dotColor = amb.missionStage === 'Transporting patient' ? '#00875A' : amb.missionStage === 'Responding to emergency' ? '#D97706' : '#94A3B8';
    const tone = getMissionStageTone(amb.missionStage);

    return `
      <div class="off-accordion-card ${isExpanded ? 'expanded' : ''}">
        <button type="button" class="off-accordion-head" data-acc-id="${escapeHtml(amb.id)}" aria-expanded="${isExpanded}">
          <span class="off-accordion-left">
            <span class="off-status-dot" style="background:${dotColor};"></span>
            <span>${escapeHtml(amb.id)}</span>
          </span>
          <span style="display:inline-flex;align-items:center;gap:6px;">
            <span class="off-badge ${tone}">${escapeHtml(amb.missionStage)}</span>
            <span style="color:var(--off-text-sec);display:inline-flex;">${isExpanded ? icon('chevronDown', 15) : icon('chevronRight', 15)}</span>
          </span>
        </button>

        ${isExpanded ? `
          <div class="off-accordion-body">
            <div class="off-kv-list">
              <span class="off-kv-label">Vehicle</span>
              <span class="off-kv-val">${escapeHtml(amb.registration)}</span>
              <span class="off-kv-label">Driver</span>
              <span class="off-kv-val">${escapeHtml(amb.driverName)}</span>
              <span class="off-kv-label">Priority</span>
              <span class="off-kv-val">${escapeHtml(amb.priority || '—')}</span>
              <span class="off-kv-label">Speed</span>
              <span class="off-kv-val">${escapeHtml(amb.speedDisplay || 'Speed unavailable')}</span>
              <span class="off-kv-label">GPS Source</span>
              <span class="off-kv-val">${escapeHtml(amb.gpsSource === 'DEDICATED_VEHICLE_GPS' ? (amb.gpsIsSimulated ? 'Vehicle GPS (Simulated)' : 'Vehicle GPS') : 'Phone GPS')} (${escapeHtml(amb.gpsStateLabel || 'UNAVAILABLE')})</span>
              <span class="off-kv-label">Last update</span>
              <span class="off-kv-val">${amb.lastUpdateIso ? escapeHtml(new Date(amb.lastUpdateIso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })) : 'Unavailable'}</span>
              <span class="off-kv-label">Destination</span>
              <span class="off-kv-val">${amb.destinationHospitalName ? escapeHtml(amb.destinationHospitalName) : 'Not selected yet'}</span>
              ${amb.etaMinutes !== null ? `<span class="off-kv-label">Road ETA</span><span class="off-kv-val">${amb.remainingDistanceKm?.toFixed(1)} km &bull; ${amb.etaMinutes} min</span>` : ''}
            </div>
          </div>
        ` : ''}
      </div>
    `;
  }).join('');

  listEl.querySelectorAll('.off-accordion-head').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.dataset.accId;
      expandedAmbulanceId = expandedAmbulanceId === id ? null : id;
      const target = state.ambulances.find((a) => a.id === id);
      if (target && typeof target.lat === 'number' && typeof target.lng === 'number') {
        cityMap?.setView(target.lat, target.lng, 14);
      }
      renderMissionAccordion(state);
    });
  });
}

function renderJunctionSummary(state) {
  const el = document.getElementById('cityMapJunctionList');
  if (!el || !state) return;

  el.innerHTML = state.junctions.slice(0, 4).map((j) => {
    const st = j.advisoryState || (j.cameraConnected ? 'NORMAL' : 'Unavailable');
    const tone = getJunctionStateTone(st);
    const color = tone === 'success' ? 'var(--off-green-dark)' : tone === 'warning' ? '#B45309' : tone === 'critical' ? 'var(--off-critical)' : 'var(--off-text-sec)';
    const subTxt = j.approachingAmbulanceId ? `${j.approachingAmbulanceId} • ${st}` : (j.cameraConnected ? 'Monitoring' : 'Unavailable');
    return `
      <div class="off-junction-row">
        <span style="display:inline-flex;align-items:center;gap:8px;font-weight:600;">
          <span style="color:var(--off-text-sec);display:inline-flex;">${icon('crossroads', 15)}</span>
          <span>${escapeHtml(j.name)}</span>
        </span>
        <span style="display:inline-flex;align-items:center;gap:8px;">
          <span style="font-weight:700;color:${color};">${escapeHtml(subTxt)}</span>
          <span title="${j.cameraConnected ? 'Demo camera active' : 'Camera unavailable'}" style="color:var(--off-text-sec);display:inline-flex;">${icon(j.cameraConnected ? 'video' : 'videoOff', 14)}</span>
        </span>
      </div>
    `;
  }).join('');
}
