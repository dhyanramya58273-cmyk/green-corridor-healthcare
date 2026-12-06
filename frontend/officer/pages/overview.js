/**
 * Overview Page — Traffic Officer Dashboard (Backend-Derived KPIs)
 */

import { BENGALURU_HOSPITALS } from '../../shared/data/hospitals.bengaluru.js';
import { GreenCorridorMapManager } from '../../shared/components/map.manager.js';
import { escapeHtml } from '../../shared/utils/dom.js';
import { getMissionStageTone } from '../../shared/utils/formatters.js';

let overviewMap = null;

export function renderOverviewPage(container, state) {
  container.innerHTML = `
    <div class="off-kpi-grid" id="ovKpiGrid"></div>

    <div class="off-overview-grid">
      <div class="off-card">
        <div class="off-card-header">
          <div>
            <div class="off-card-title">Bengaluru Operational Overview Map</div>
            <div class="off-card-sub">Live ambulance positions &amp; verified hospitals (no municipal signal connection)</div>
          </div>
        </div>
        <div id="overviewMapBox" class="off-map-box"></div>
      </div>

      <div class="off-overview-side">
        <div class="off-card">
          <div class="off-card-header">
            <div class="off-card-title">Active Ambulance Missions</div>
          </div>
          <div id="ovActiveMissions" style="display:flex;flex-direction:column;gap:8px;"></div>
        </div>

        <div class="off-card">
          <div class="off-card-header">
            <div class="off-card-title">Junction Readiness</div>
            <span class="off-card-sub" id="ovJuncSub">Advisory status</span>
          </div>
          <div id="ovJunctionReadiness" style="display:flex;flex-direction:column;gap:8px;"></div>
        </div>
      </div>
    </div>

    <div class="off-card">
      <div class="off-card-header">
        <div class="off-card-title">Recent Mission Events</div>
      </div>
      <div id="ovRecentEvents" style="display:flex;flex-direction:column;gap:8px;"></div>
    </div>
  `;

  overviewMap = new GreenCorridorMapManager(document.getElementById('overviewMapBox'));
  overviewMap.syncHospitals(BENGALURU_HOSPITALS);
  updateOverviewPage(state);
}

export function updateOverviewPage(state) {
  if (!state) return;

  const activeAmbs = state.ambulances.filter((a) => a.gpsStatus !== 'UNAVAILABLE').length;
  const activeEmergencies = state.ambulances.filter((a) => a.missionStatus === 'ACTIVE').length;
  const completedMissions = state.history.filter((h) => h.status === 'Completed').length;

  const activeAdvisoriesCount = Object.values(state.junctionSummaries || {}).filter(
    (a) => a.state === 'PREPARE' || a.state === 'RECOVERING' || a.state === 'APPROACHING'
  ).length;

  const kpiEl = document.getElementById('ovKpiGrid');
  if (kpiEl) {
    kpiEl.innerHTML = `
      <div class="off-kpi-card">
        <div class="off-kpi-label">Active Ambulances</div>
        <div class="off-kpi-value" style="color:var(--off-green);">${activeAmbs}</div>
        <div class="off-kpi-foot">Online GPS units</div>
      </div>
      <div class="off-kpi-card">
        <div class="off-kpi-label">Active Emergencies</div>
        <div class="off-kpi-value" style="color:var(--off-warning);">${activeEmergencies}</div>
        <div class="off-kpi-foot">Backend active missions</div>
      </div>
      <div class="off-kpi-card">
        <div class="off-kpi-label">Junctions Under Advisory</div>
        <div class="off-kpi-value" style="color:var(--off-text-sec);">${activeAdvisoriesCount}</div>
        <div class="off-kpi-foot">Advisory only (No signal link)</div>
      </div>
      <div class="off-kpi-card">
        <div class="off-kpi-label">Completed Missions</div>
        <div class="off-kpi-value">${completedMissions}</div>
        <div class="off-kpi-foot">Backend mission history</div>
      </div>
    `;
  }

  const missionsEl = document.getElementById('ovActiveMissions');
  if (missionsEl) {
    const activeList = state.ambulances.filter((a) => a.missionStatus === 'ACTIVE');
    missionsEl.innerHTML = activeList.length
      ? activeList.map((a) => {
          const tone = getMissionStageTone(a.missionStage);
          return `
            <div style="padding:10px;border:1px solid var(--off-border);border-radius:6px;background:var(--off-bg);display:flex;justify-content:space-between;align-items:center;gap:8px;">
              <div>
                <div style="font-weight:700;font-size:13px;">${escapeHtml(a.id)} &bull; ${escapeHtml(a.priority || 'P2')}</div>
                <div style="font-size:12px;color:var(--off-text-sec);">${a.destinationHospitalName ? escapeHtml(a.destinationHospitalName) : 'Responding to scene (no hospital yet)'}</div>
              </div>
              <div style="text-align:right;">
                <span class="off-badge ${tone}">${escapeHtml(a.missionStage)}</span>
                <div style="font-size:11px;color:var(--off-text-sec);margin-top:4px;">${escapeHtml(a.speedDisplay || 'Speed unavailable')}</div>
              </div>
            </div>`;
        }).join('')
      : `<div class="off-empty-state">No active emergencies.</div>`;
  }

  const juncEl = document.getElementById('ovJunctionReadiness');
  if (juncEl) {
    juncEl.innerHTML = state.junctions.slice(0, 4).map((j) => {
      const st = j.advisoryState || 'NORMAL';
      const tone = st === 'PREPARE' || st === 'RECOVERING' ? 'success' : st === 'HOLD' || st === 'APPROACHING' ? 'warning' : st === 'BLOCKED' ? 'critical' : 'neutral';
      const sub = j.approachingAmbulanceId ? `${j.approachingAmbulanceId} • ${j.approachingFrom || '—'}` : (j.cameraConnected ? 'Demo camera active' : 'Camera unavailable');
      return `
        <div style="padding:8px 10px;border:1px solid var(--off-border);border-radius:6px;background:var(--off-bg);display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div>
            <div style="font-weight:600;font-size:12.5px;">${escapeHtml(j.name)}</div>
            <div style="font-size:11px;color:var(--off-text-sec);">${escapeHtml(sub)}</div>
          </div>
          <span class="off-badge ${tone}">${escapeHtml(j.approachingAmbulanceId ? st : (j.cameraConnected ? 'Monitoring' : 'Unavailable'))}</span>
        </div>
      `;
    }).join('');
  }

  const eventsEl = document.getElementById('ovRecentEvents');
  if (eventsEl) {
    eventsEl.innerHTML = state.events.length
      ? state.events.map((ev) => `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;padding:8px 10px;border:1px solid var(--off-border);border-radius:6px;background:var(--off-bg);">
            <div style="font-size:12.5px;">
              <strong style="color:var(--off-green);">${escapeHtml(ev.ambulanceId)}</strong>
              <span style="color:var(--off-text-sec);margin:0 6px;">&bull;</span>
              <span>${escapeHtml(ev.message)}</span>
            </div>
            <span style="font-size:11.5px;color:var(--off-text-sec);white-space:nowrap;">${escapeHtml(ev.time)}</span>
          </div>
        `).join('')
      : `<div class="off-empty-state">No mission events recorded in this session yet.</div>`;
  }

  if (overviewMap) {
    overviewMap.invalidateSize();
    overviewMap.syncAmbulances(state.ambulances);
  }
}
