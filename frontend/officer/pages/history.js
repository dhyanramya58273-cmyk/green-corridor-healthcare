/**
 * Mission History Page — Traffic Officer Dashboard
 */

import { escapeHtml } from '../../shared/utils/dom.js';

let statusFilter = 'ALL';
let selectedMissionId = null;

export function renderHistoryPage(container, state) {
  container.innerHTML = `
    <div class="off-card">
      <div class="off-card-header" style="flex-wrap:wrap;">
        <div>
          <div class="off-card-title">Ambulance Mission History</div>
          <div class="off-card-sub">Backend mission records</div>
        </div>
        <select id="historyStatusFilter" class="off-select" aria-label="Filter mission history by status">
          <option value="ALL">All Statuses</option>
          <option value="Completed">Completed</option>
          <option value="Cancelled">Cancelled</option>
          <option value="Active">Active</option>
        </select>
      </div>

      <div class="off-table-wrap">
        <table class="off-table">
          <thead>
            <tr>
              <th>Mission ID</th>
              <th>Ambulance ID</th>
              <th>Priority</th>
              <th>Dispatch Time</th>
              <th>Patient Pickup Time</th>
              <th>Hospital Arrival Time</th>
              <th>Duration</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody id="historyTableBody"></tbody>
        </table>
      </div>
    </div>

    <div class="off-card" id="historyDetailPanel">
      <div class="off-card-title">Mission Details</div>
      <div class="off-card-sub" style="margin-top:4px;">Select a mission row above to inspect its timeline and destination.</div>
    </div>
  `;

  document.getElementById('historyStatusFilter')?.addEventListener('change', (e) => {
    statusFilter = e.target.value;
    updateHistoryPage(state);
  });

  updateHistoryPage(state);
}

export function updateHistoryPage(state) {
  const tbody = document.getElementById('historyTableBody');
  if (!tbody || !state) return;

  const list = state.history.filter((m) => statusFilter === 'ALL' || m.status === statusFilter);
  if (!list.length) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--off-text-sec);padding:20px;">No mission records available.</td></tr>`;
    return;
  }

  tbody.innerHTML = list.map((m) => {
    const badgeTone = m.status === 'Completed' ? 'success' : m.status === 'Active' ? 'warning' : 'neutral';
    return `
      <tr data-mission-id="${escapeHtml(m.missionId)}">
        <td><strong>${escapeHtml(m.missionId)}</strong></td>
        <td>${escapeHtml(m.ambulanceId)}</td>
        <td><span class="off-badge ${m.priority === 'P1' ? 'critical' : 'warning'}">${escapeHtml(m.priority)}</span></td>
        <td>${escapeHtml(m.dispatchTime)}</td>
        <td>${m.pickupTime ? escapeHtml(m.pickupTime) : '—'}</td>
        <td>${m.arrivalTime ? escapeHtml(m.arrivalTime) : '—'}</td>
        <td>${escapeHtml(m.durationText)}</td>
        <td><span class="off-badge ${badgeTone}">${escapeHtml(m.status)}</span></td>
      </tr>
    `;
  }).join('');

  tbody.querySelectorAll('tr[data-mission-id]').forEach((row) => {
    row.addEventListener('click', () => {
      selectedMissionId = row.dataset.missionId;
      const item = state.history.find((h) => h.missionId === selectedMissionId);
      const panel = document.getElementById('historyDetailPanel');
      if (panel && item) {
        panel.innerHTML = `
          <div class="off-card-header">
            <div>
              <div class="off-card-title">${escapeHtml(item.missionId)} &mdash; ${escapeHtml(item.ambulanceId)} (${escapeHtml(item.registration)})</div>
              <div class="off-card-sub">Destination: ${escapeHtml(item.hospitalName)}</div>
            </div>
            <span class="off-badge ${item.status === 'Completed' ? 'success' : item.status === 'Active' ? 'warning' : 'neutral'}">${escapeHtml(item.status)}</span>
          </div>
          <div class="off-kv-list" style="max-width:460px;">
            <span class="off-kv-label">Mission Activation</span><span class="off-kv-val">${escapeHtml(item.startedAtFull || item.dispatchTime)}</span>
            <span class="off-kv-label">Emergency Location Arrival</span><span class="off-kv-val">${item.emergencyArrivalTime ? escapeHtml(item.emergencyArrivalTime) : '—'}</span>
            <span class="off-kv-label">Patient Pickup / Transport Start</span><span class="off-kv-val">${item.pickupTime ? escapeHtml(item.pickupTime) : '—'}</span>
            <span class="off-kv-label">Hospital Arrival</span><span class="off-kv-val">${item.arrivalTime ? escapeHtml(item.arrivalTime) : '—'}</span>
            <span class="off-kv-label">Terminal Event (${escapeHtml(item.status)})</span><span class="off-kv-val">${escapeHtml(item.completedAtFull || item.cancelledAtFull || 'Active')}</span>
          </div>
          ${item.priorityHistory?.length ? `
            <div style="margin-top:12px;padding-top:10px;border-top:1px solid var(--off-border);">
              <div style="font-size:12px;font-weight:700;margin-bottom:6px;">Priority Audit History</div>
              ${item.priorityHistory.map((p) => `
                <div style="font-size:12px;color:var(--off-text-sec);margin-bottom:3px;">
                  <strong>${escapeHtml(p.previous_priority)} &rarr; ${escapeHtml(p.new_priority)}</strong>
                  by ${escapeHtml(p.changed_by)} at ${escapeHtml(new Date(p.changed_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }))}
                  ${p.reason ? `&bull; ${escapeHtml(p.reason)}` : ''}
                </div>
              `).join('')}
            </div>
          ` : ''}
        `;
      }
    });
  });
}
