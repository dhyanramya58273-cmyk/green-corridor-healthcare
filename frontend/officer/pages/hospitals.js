/**
 * Hospitals Directory & Reception Readiness Page — Traffic Officer Dashboard
 */

import { escapeHtml } from '../../shared/utils/dom.js';

export function renderHospitalsPage(container, state) {
  container.innerHTML = `<div id="offHospitalsRoot" style="display:flex;flex-direction:column;gap:14px;"></div>`;
  updateHospitalsPage(state);
}

export function updateHospitalsPage(state) {
  const root = document.getElementById('offHospitalsRoot');
  if (!root) return;

  const list = state?.officerHospitals || [];
  if (!list.length) {
    root.innerHTML = `<div class="off-card"><div class="off-empty-state">Loading Bengaluru hospital directory...</div></div>`;
    return;
  }

  root.innerHTML = `
    <div class="off-card">
      <div class="off-card-header">
        <div>
          <div class="off-card-title">Bengaluru Verified Hospitals (${list.length})</div>
          <div class="off-card-sub">Live incoming ambulance counts and staff-reported reception readiness</div>
        </div>
      </div>

      <div class="off-table-wrap">
        <table class="off-table">
          <thead>
            <tr>
              <th>Hospital</th>
              <th>Location</th>
              <th>Incoming</th>
              <th>Reception Readiness</th>
              <th>Available Beds</th>
              <th>Last Updated</th>
            </tr>
          </thead>
          <tbody>
            ${list.map((h) => {
              const av = h.availability || {};
              const readiness = av.readiness_label || 'Not reported';
              const tone = av.emergency_readiness === 'READY'
                ? 'success'
                : av.emergency_readiness === 'LIMITED'
                  ? 'warning'
                  : av.emergency_readiness === 'DIVERTING'
                    ? 'critical'
                    : 'neutral';
              const bedsTxt = av.available_beds !== null && av.available_beds !== undefined
                ? `${av.available_beds}${av.icu_beds_available !== null && av.icu_beds_available !== undefined ? ` (${av.icu_beds_available} ICU)` : ''}`
                : 'Not reported';
              const updatedTxt = av.updated_at ? new Date(av.updated_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : 'Not reported';
              return `
                <tr>
                  <td>
                    <strong>${escapeHtml(h.hospital_name)}</strong>
                    <div style="font-size:11.5px;color:var(--off-text-sec);">${escapeHtml(h.category)}</div>
                  </td>
                  <td>
                    <div>${escapeHtml(h.area)}</div>
                    <div style="font-size:11px;color:var(--off-text-sec);">${h.latitude.toFixed(4)}, ${h.longitude.toFixed(4)}</div>
                  </td>
                  <td><strong>${h.incoming_ambulance_count}</strong></td>
                  <td><span class="off-badge ${tone}">${escapeHtml(readiness)}</span></td>
                  <td>${escapeHtml(String(bedsTxt))}</td>
                  <td style="font-size:12px;color:var(--off-text-sec);">${escapeHtml(updatedTxt)}</td>
                </tr>
              `;
            }).join('')}
          </tbody>
        </table>
      </div>
    </div>
  `;
}
