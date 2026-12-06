/**
 * Driver Home Screen ("New mission") — Phase 2 Corrected Workflow
 * - Mission priority at top: Critical P1, Urgent P2, Routine P3
 * - Two mission types: Respond to emergency | Transport patient
 * - Respond to emergency: hides hospital section, clears selected hospital/preview
 * - Transport patient: shows 2-column scrollable Bengaluru hospital directory
 * - Selecting a hospital calculates Road distance & Estimated time below the list
 *   WITHOUT opening the map, WITHOUT activating an emergency, and WITHOUT publishing
 *   anything to the officer dashboard.
 */

import { BENGALURU_HOSPITALS, getHospitalById } from '../../shared/data/hospitals.bengaluru.js';
import { BackendApi } from '../../shared/services/api.interface.js';
import { icon } from '../../shared/icons/lucide.js';
import { escapeHtml } from '../../shared/utils/dom.js';

let hospitalSearchQuery = '';
let previewAbortCtrl = null;

export function resetHomeSetupState() {
  hospitalSearchQuery = '';
  if (previewAbortCtrl) {
    previewAbortCtrl.abort();
    previewAbortCtrl = null;
  }
  const searchEl = document.getElementById('drvHospitalSearch');
  if (searchEl) searchEl.value = '';
  const summaryEl = document.getElementById('drvRouteSummaryBox');
  if (summaryEl) {
    summaryEl.style.display = 'none';
    summaryEl.innerHTML = '';
  }
  const bannerEl = document.getElementById('drvCompletionBanner');
  if (bannerEl) bannerEl.innerHTML = '';
}

export function renderHomeScreen(container, state, handlers) {
  container.innerHTML = `
    <div id="drvCompletionBanner"></div>

    <h1 class="drv-section-title">New mission</h1>

    <div>
      <div class="drv-sub-label">Mission priority</div>
      <div class="drv-prio-grid" id="drvPrioGrid">
        <button type="button" class="drv-prio-btn" data-prio="P1">${icon('siren', 15)}<span>Critical P1</span></button>
        <button type="button" class="drv-prio-btn" data-prio="P2">${icon('alertCircle', 15)}<span>Urgent P2</span></button>
        <button type="button" class="drv-prio-btn" data-prio="P3">${icon('calendar', 15)}<span>Routine P3</span></button>
      </div>
    </div>

    <div>
      <div class="drv-sub-label">Mission type</div>
      <div class="drv-type-grid" id="drvTypeGrid">
        <button type="button" class="drv-type-card" data-type="RESPOND">
          ${icon('ambulance', 24)}
          <span class="drv-type-label">Respond to<br>emergency</span>
          <span class="drv-radio" id="radioRespond"></span>
        </button>
        <button type="button" class="drv-type-card" data-type="TRANSPORT">
          ${icon('stretcher', 24)}
          <span class="drv-type-label">Transport<br>patient</span>
          <span class="drv-radio" id="radioTransport"></span>
        </button>
      </div>
    </div>

    <div id="drvHospitalSection" style="display:none;">
      <div class="drv-sub-label">Destination hospital</div>
      <div class="drv-search-wrap">
        <span class="drv-search-icon">${icon('search', 16)}</span>
        <input type="search" id="drvHospitalSearch" class="drv-input drv-search-input" placeholder="Search hospital" aria-label="Search Bengaluru hospitals">
      </div>

      <div class="drv-hosp-scroll" role="listbox" aria-label="Bengaluru Hospitals">
        <div class="drv-hosp-grid" id="drvHospitalList"></div>
      </div>

      <div id="drvRouteSummaryBox" class="drv-card" style="margin-top:10px;display:none;background:var(--drv-bg);"></div>
    </div>

    <div id="drvActivateErr" style="display:none;color:var(--drv-critical);font-size:12.5px;font-weight:600;"></div>

    <button type="button" class="drv-btn drv-btn-primary" id="btnActivateEmergency">
      ${icon('send', 17)} <span>Activate emergency</span>
    </button>
  `;

  document.getElementById('drvPrioGrid')?.querySelectorAll('.drv-prio-btn').forEach((btn) => {
    btn.addEventListener('click', () => handlers.onSelectPriority(btn.dataset.prio));
  });

  document.getElementById('drvTypeGrid')?.querySelectorAll('.drv-type-card').forEach((card) => {
    card.addEventListener('click', () => handlers.onSelectMissionType(card.dataset.type));
  });

  document.getElementById('drvHospitalSearch')?.addEventListener('input', (e) => {
    hospitalSearchQuery = e.target.value.trim().toLowerCase();
    renderHospitalGrid(state, handlers);
  });

  document.getElementById('btnActivateEmergency')?.addEventListener('click', () => {
    handlers.onActivateEmergency();
  });

  updateHomeScreen(state, handlers);
}

function renderHospitalGrid(state, handlers) {
  const listEl = document.getElementById('drvHospitalList');
  if (!listEl) return;

  const filtered = BENGALURU_HOSPITALS.filter((h) => {
    if (!hospitalSearchQuery) return true;
    return (
      h.name.toLowerCase().includes(hospitalSearchQuery) ||
      h.shortName.toLowerCase().includes(hospitalSearchQuery) ||
      h.area.toLowerCase().includes(hospitalSearchQuery) ||
      h.category.toLowerCase().includes(hospitalSearchQuery)
    );
  });

  if (!filtered.length) {
    listEl.innerHTML = `<div style="grid-column:1/-1;padding:14px;text-align:center;color:var(--drv-text-sec);font-size:12.5px;">No hospitals match your search.</div>`;
    return;
  }

  listEl.innerHTML = filtered.map((h) => {
    const isSelected = state.selectedHospitalId === h.id;
    return `
      <button type="button" class="drv-hosp-card ${isSelected ? 'selected' : ''}" data-hosp-id="${escapeHtml(h.id)}" role="option" aria-selected="${isSelected}">
        <span class="drv-radio ${isSelected ? 'checked' : ''}" style="margin-top:2px;"></span>
        <div style="min-width:0;">
          <div class="drv-hosp-name">${escapeHtml(h.shortName)}</div>
          <div class="drv-hosp-meta">${escapeHtml(h.area)}</div>
          ${h.isSpecialist ? `<div class="drv-hosp-spec">${escapeHtml(h.category)}</div>` : ''}
        </div>
      </button>
    `;
  }).join('');

  listEl.querySelectorAll('.drv-hosp-card').forEach((btn) => {
    btn.addEventListener('click', () => {
      handlers.onSelectHospitalForSetup(btn.dataset.hospId);
    });
  });
}

export async function refreshSetupRouteSummary(state) {
  const box = document.getElementById('drvRouteSummaryBox');
  if (!box) return;

  if (previewAbortCtrl) {
    previewAbortCtrl.abort();
    previewAbortCtrl = null;
  }

  if (state.missionType !== 'TRANSPORT' || !state.selectedHospitalId) {
    box.style.display = 'none';
    box.innerHTML = '';
    return;
  }

  const hosp = getHospitalById(state.selectedHospitalId);
  if (!hosp) return;

  const gps = state.gps;
  if (!gps || gps.state === 'UNAVAILABLE' || typeof gps.latitude !== 'number' || typeof gps.longitude !== 'number') {
    box.style.display = 'block';
    box.innerHTML = `
      <div style="font-weight:700;font-size:13px;color:var(--drv-text);margin-bottom:4px;">${escapeHtml(hosp.name)}</div>
      <div style="font-size:12.5px;color:var(--drv-warning);font-weight:600;">Road distance: Unavailable (GPS unavailable)</div>
      <div style="font-size:12.5px;color:var(--drv-warning);font-weight:600;">Estimated time: Unavailable</div>
    `;
    return;
  }

  box.style.display = 'block';
  box.innerHTML = `
    <div style="font-weight:700;font-size:13px;color:var(--drv-text);margin-bottom:4px;">${escapeHtml(hosp.name)}</div>
    <div style="font-size:12.5px;color:var(--drv-text-sec);">Calculating road distance and ETA...</div>
  `;

  previewAbortCtrl = new AbortController();
  const capturedHospitalId = state.selectedHospitalId;
  try {
    const res = await BackendApi.previewRoute(
      gps.latitude,
      gps.longitude,
      capturedHospitalId,
      previewAbortCtrl.signal,
      'driver'
    );
    if (state.selectedHospitalId !== capturedHospitalId || state.missionType !== 'TRANSPORT') return;
    box.innerHTML = `
      <div style="font-weight:700;font-size:13px;color:var(--drv-text);margin-bottom:4px;">${escapeHtml(res.hospital_name)}</div>
      <div style="font-size:13px;font-weight:700;color:var(--drv-text);">Road distance: ${res.distance_km.toFixed(1)} km</div>
      <div style="font-size:13px;font-weight:700;color:var(--drv-green-dark);">Estimated time: ${res.eta_minutes} min</div>
      <div style="font-size:11px;color:var(--drv-text-sec);margin-top:3px;">${escapeHtml(res.eta_label)}</div>
    `;
  } catch (err) {
    if (err?.code === 'TIMEOUT' || err?.name === 'AbortError') return;
    box.innerHTML = `
      <div style="font-weight:700;font-size:13px;color:var(--drv-text);margin-bottom:4px;">${escapeHtml(hosp.name)}</div>
      <div style="font-size:12.5px;color:var(--drv-critical);font-weight:600;">Road distance: Route unavailable</div>
      <div style="font-size:12.5px;color:var(--drv-critical);font-weight:600;">Estimated time: Unavailable</div>
    `;
  }
}

export function updateHomeScreen(state, handlers) {
  const summaryEl = document.getElementById('drvCompletionBanner');
  if (summaryEl) {
    if (state.lastSummary) {
      summaryEl.innerHTML = `
        <div class="drv-card" style="background:var(--drv-green-soft);border-color:#A7F3D0;">
          <div style="font-weight:700;color:var(--drv-green-dark);margin-bottom:4px;">Mission Completed (${escapeHtml(state.lastSummary.missionCode)})</div>
          <div style="font-size:12.5px;color:var(--drv-text);">
            Arrived at ${escapeHtml(state.lastSummary.hospitalName || 'Hospital')} at ${escapeHtml(state.lastSummary.completedAt)}.
          </div>
        </div>
      `;
    } else {
      summaryEl.innerHTML = '';
    }
  }

  document.getElementById('drvPrioGrid')?.querySelectorAll('.drv-prio-btn').forEach((btn) => {
    const p = btn.dataset.prio;
    btn.className = 'drv-prio-btn';
    if (state.priority === p) {
      btn.classList.add(`selected-${p.toLowerCase()}`);
    }
  });

  const missionType = state.missionType || 'RESPOND';
  document.getElementById('drvTypeGrid')?.querySelectorAll('.drv-type-card').forEach((card) => {
    card.classList.toggle('selected', card.dataset.type === missionType);
  });
  document.getElementById('radioRespond')?.classList.toggle('checked', missionType === 'RESPOND');
  document.getElementById('radioTransport')?.classList.toggle('checked', missionType === 'TRANSPORT');

  const hospSection = document.getElementById('drvHospitalSection');
  if (hospSection) {
    hospSection.style.display = missionType === 'TRANSPORT' ? 'block' : 'none';
  }

  if (missionType === 'TRANSPORT') {
    renderHospitalGrid(state, handlers);
  }

  const activateBtn = document.getElementById('btnActivateEmergency');
  if (activateBtn) {
    activateBtn.disabled = !!state.isSubmitting;
  }

  const errEl = document.getElementById('drvActivateErr');
  if (errEl) {
    errEl.style.display = state.activateError ? 'block' : 'none';
    errEl.textContent = state.activateError || '';
  }
}
