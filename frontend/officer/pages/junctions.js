/**
 * Junction Control Page — Direction-Wise Traffic Intelligence (Phase D)
 * Preserves the approved Junction Control layout while connecting real YOLO
 * vehicle detection, ByteTrack tracking, annotated demo footage, and approach
 * video assignment.
 *
 * Data Honesty:
 * - Recorded demo footage is always clearly labeled as demo footage, not live CCTV.
 * - Individual approach counts, unsupported classes (Auto-rickshaws on yolo11n),
 *   and unconfigured downstream regions display "—" instead of fabricated values.
 */

import { icon } from '../../shared/icons/lucide.js';
import { escapeHtml } from '../../shared/utils/dom.js';
import { BackendApi, loadSavedSession } from '../../shared/services/api.interface.js';

const APPROACHES = ['North', 'South', 'East', 'West'];
const VEHICLE_TYPES = ['Cars', 'Two-wheelers', 'Auto-rickshaws', 'Buses', 'Trucks'];

let selectedJunctionId = null;
let selectedCameraApproach = 'South';
let discoveredVideos = [];
let pollTimer = null;
let currentBlobUrl = null;
let lastContainer = null;
let lastState = null;

function revokeCurrentBlobUrl() {
  if (currentBlobUrl) {
    URL.revokeObjectURL(currentBlobUrl);
    currentBlobUrl = null;
  }
}

function mergeCameraJunctionsIntoState(state, cameraJunctions) {
  if (!state?.junctions || !Array.isArray(cameraJunctions)) return;
  const byId = new Map(cameraJunctions.map((cj) => [cj.id, cj]));
  state.junctions = state.junctions.map((j) => {
    const cam = byId.get(j.id);
    if (!cam) return j;
    return {
      ...j,
      cameraConnected: Boolean(cam.camera_connected),
      detectedVehicleCount: cam.detected_vehicle_count,
      estimatedQueue: cam.estimated_queue,
      downstreamOccupancyPct: cam.downstream_occupancy_pct,
      predictedQueueClearanceSec: cam.predicted_queue_clearance_sec ?? null,
      queueClearancePrediction: cam.queue_clearance_prediction || null,
      approaches: cam.approaches || {},
      footageLabel: cam.footage_label || 'Recorded Demo Footage (Not Live CCTV)',
      modelName: cam.model_name || 'yolo11n.pt',
      unsupportedClasses: cam.unsupported_classes || ['Auto-rickshaws'],
    };
  });
}

async function refreshCameraDataAndFrame(container, state) {
  if (!container || !state) return;
  const sess = loadSavedSession('officer');
  if (!sess?.access_token) {
    onJunctionsHidden();
    return;
  }
  try {
    if (!discoveredVideos.length) {
      const vidResp = await BackendApi.getCameraVideos('officer');
      discoveredVideos = vidResp?.videos || [];
    }
    const camResp = await BackendApi.getJunctionCameras('officer');
    if (camResp?.junctions) {
      mergeCameraJunctionsIntoState(state, camResp.junctions);
    }
  } catch {
    // Keep existing UI state cleanly if backend is temporarily unreachable
  }

  renderJunctionsPage(container, state);

  const j = state.junctions.find((item) => item.id === selectedJunctionId);
  const appInfo = j?.approaches?.[selectedCameraApproach];
  if (appInfo?.available && appInfo?.video_filename) {
    const blobUrl = await BackendApi.fetchCameraFrameBlobUrl(j.id, selectedCameraApproach, 'officer');
    const imgEl = container.querySelector('#camStreamImg');
    const placeholderEl = container.querySelector('#camUnavailableBox');
    if (blobUrl && imgEl) {
      revokeCurrentBlobUrl();
      currentBlobUrl = blobUrl;
      imgEl.src = blobUrl;
      imgEl.style.display = 'block';
      if (placeholderEl) placeholderEl.style.display = 'none';
    }
  } else {
    revokeCurrentBlobUrl();
  }
}

export function onJunctionsVisible(container, state) {
  lastContainer = container;
  lastState = state;
  onJunctionsHidden();
  refreshCameraDataAndFrame(container, state);
  pollTimer = setInterval(() => {
    if (document.getElementById('page-junctions')?.classList.contains('active')) {
      refreshCameraDataAndFrame(lastContainer, lastState);
    }
  }, 2000);
}

export function onJunctionsHidden() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

export function renderJunctionsPage(container, state) {
  lastContainer = container;
  lastState = state;

  if (!state?.junctions?.length) {
    container.innerHTML = `<div class="off-empty-state">No monitored junctions configured.</div>`;
    return;
  }

  if (!selectedJunctionId || !state.junctions.some((j) => j.id === selectedJunctionId)) {
    selectedJunctionId = state.junctions[0].id;
  }

  const j = state.junctions.find((item) => item.id === selectedJunctionId);
  const camConnected = Boolean(j.cameraConnected);
  const dash = '—';

  const totalVehicles = camConnected && j.detectedVehicleCount !== null ? j.detectedVehicleCount : dash;
  const stoppedVehicles = camConnected && j.estimatedQueue !== null ? j.estimatedQueue : dash;
  const approachingAmbs = j.approachingAmbulanceId ? '1' : '0';

  const approachData = j.approaches || {};
  const selectedAppInfo = approachData[selectedCameraApproach] || {};
  const assignedVideo = selectedAppInfo.video_filename || '';

  container.innerHTML = `
    <!-- Top: Compact Junction Statistics -->
    <div class="off-card" style="padding:14px 16px;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px;">
        <div>
          <div style="font-size:16px;font-weight:800;color:var(--off-text);">${escapeHtml(j.name)}</div>
          <div class="off-card-sub">Bengaluru &bull; ${escapeHtml(j.corridor)} &bull; Physical traffic signals are not connected</div>
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          ${camConnected ? `<span class="off-badge warning">Demo footage (not live CCTV)</span>` : ''}
          <span class="off-badge ${camConnected ? 'success' : 'neutral'}">${camConnected ? 'Camera connected' : 'Camera unavailable'}</span>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;">
        <div style="padding:10px 12px;border:1px solid var(--off-border);border-radius:8px;background:var(--off-panel-subtle);">
          <div class="off-kpi-label">Total vehicles</div>
          <div class="off-kpi-value" style="margin-top:4px;">${escapeHtml(String(totalVehicles))}</div>
        </div>
        <div style="padding:10px 12px;border:1px solid var(--off-border);border-radius:8px;background:var(--off-panel-subtle);">
          <div class="off-kpi-label">Stopped vehicles</div>
          <div class="off-kpi-value" style="margin-top:4px;color:var(--off-warning);">${escapeHtml(String(stoppedVehicles))}</div>
        </div>
        <div style="padding:10px 12px;border:1px solid var(--off-border);border-radius:8px;background:var(--off-panel-subtle);">
          <div class="off-kpi-label">Approaching ambulances</div>
          <div class="off-kpi-value" style="margin-top:4px;color:var(--off-green);">${escapeHtml(approachingAmbs)}</div>
        </div>
      </div>
    </div>

    <!-- Middle Grid: Left (Select Junction) | Centre (Direction-wise Counts & Density) | Right (AI Priority Assessment) -->
    <div style="display:grid;grid-template-columns:230px 1.35fr 1fr;gap:14px;align-items:start;">
      <!-- Left: Select Junction -->
      <div class="off-card" style="padding:12px;">
        <div class="off-card-title" style="margin-bottom:10px;">Select junction</div>
        <div style="display:flex;flex-direction:column;gap:6px;" id="juncSelectorList">
          ${state.junctions.map((item) => {
            const active = item.id === selectedJunctionId;
            return `
              <button type="button" data-junc-id="${escapeHtml(item.id)}" style="width:100%;text-align:left;padding:9px 10px;border-radius:6px;border:1px solid ${active ? 'var(--off-green)' : 'var(--off-border)'};background:${active ? 'var(--off-green-soft)' : 'var(--off-panel)'};color:var(--off-text);font-size:12.5px;font-weight:${active ? '700' : '600'};cursor:pointer;">
                <div>${escapeHtml(item.name)}</div>
                <div style="font-size:11px;color:var(--off-text-sec);margin-top:2px;">${item.cameraConnected ? 'Demo camera active' : 'Camera unavailable'}</div>
              </button>
            `;
          }).join('')}
        </div>
      </div>

      <!-- Centre: Direction-wise Monitoring + Classification + Density -->
      <div style="display:flex;flex-direction:column;gap:14px;">
        <div class="off-card">
          <div class="off-card-header" style="margin-bottom:10px;">
            <div class="off-card-title">Direction-wise traffic monitoring</div>
            <span class="off-card-sub">${camConnected ? 'YOLO + ByteTrack (Demo footage)' : 'Camera coverage unavailable'}</span>
          </div>

          <div style="display:flex;flex-direction:column;gap:8px;">
            ${APPROACHES.map((dir) => {
              const d = approachData[dir] || {};
              const hasCov = Boolean(d.available) && typeof d.total === 'number';
              const totalTxt = hasCov ? `${d.total} vehicles` : dash;
              const stoppedTxt = hasCov && typeof d.stopped === 'number' ? `${d.stopped} stopped` : dash;
              const pct = hasCov && d.total > 0 ? Math.min(100, Math.round((d.stopped / d.total) * 100)) : 0;
              const isAmbDir = j.approachingFrom === dir && j.approachingAmbulanceId;
              const barColor = pct >= 70 ? 'var(--off-critical)' : pct >= 45 ? 'var(--off-warning)' : 'var(--off-green)';

              return `
                <div style="padding:9px 11px;border:1px solid var(--off-border);border-radius:7px;background:var(--off-panel-subtle);">
                  <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:4px;">
                    <span style="font-weight:700;font-size:12.5px;">${escapeHtml(dir)} approach</span>
                    ${isAmbDir ? `<span class="off-badge warning">Ambulance approaching</span>` : ''}
                  </div>
                  <div style="display:flex;justify-content:space-between;font-size:12px;color:var(--off-text-sec);margin-bottom:6px;">
                    <span>${escapeHtml(totalTxt)}</span>
                    <span>${escapeHtml(stoppedTxt)}</span>
                  </div>
                  <div style="height:6px;border-radius:999px;background:var(--off-border);overflow:hidden;">
                    <div style="height:100%;width:${pct}%;background:${barColor};"></div>
                  </div>
                </div>
              `;
            }).join('')}
          </div>
        </div>

        <!-- Direction-wise Vehicle Classification -->
        <div class="off-card">
          <div class="off-card-header" style="margin-bottom:8px;">
            <div class="off-card-title">Direction-wise vehicle classification</div>
            <span class="off-card-sub">${camConnected ? 'yolo11n.pt (Auto-rickshaw unsupported)' : 'Awaiting camera detection'}</span>
          </div>
          <div class="off-table-wrap">
            <table class="off-table">
              <thead>
                <tr>
                  <th>Vehicle type</th>
                  <th>North</th>
                  <th>South</th>
                  <th>East</th>
                  <th>West</th>
                </tr>
              </thead>
              <tbody>
                ${VEHICLE_TYPES.map((vt) => `
                  <tr>
                    <td>${escapeHtml(vt)}</td>
                    ${APPROACHES.map((dir) => {
                      const d = approachData[dir];
                      const raw = d?.available && d?.classes ? d.classes[vt] : undefined;
                      const val = typeof raw === 'number' ? raw : dash;
                      return `<td>${escapeHtml(String(val))}</td>`;
                    }).join('')}
                  </tr>
                `).join('')}
                <tr style="font-weight:700;background:var(--off-panel-subtle);">
                  <td>Total</td>
                  ${APPROACHES.map((dir) => {
                    const d = approachData[dir];
                    const tot = d?.available && typeof d?.total === 'number' ? d.total : dash;
                    return `<td>${escapeHtml(String(tot))}</td>`;
                  }).join('')}
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <!-- Traffic Density Comparison -->
        <div class="off-card">
          <div class="off-card-header" style="margin-bottom:8px;">
            <div class="off-card-title">Traffic density comparison</div>
            <span class="off-card-sub">Moving vs Stopped</span>
          </div>
          ${camConnected ? `
            <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;align-items:end;height:120px;padding-top:10px;">
              ${APPROACHES.map((dir) => {
                const d = approachData[dir] || {};
                const hasCov = Boolean(d.available) && typeof d.total === 'number';
                const moving = hasCov ? Math.max(0, (d.total || 0) - (d.stopped || 0)) : 0;
                const stopped = hasCov ? (d.stopped || 0) : 0;
                const mH = Math.min(90, moving * 5);
                const sH = Math.min(90, stopped * 5);
                return `
                  <div style="display:flex;flex-direction:column;align-items:center;gap:4px;">
                    <div style="display:flex;align-items:flex-end;gap:4px;height:90px;">
                      <div style="width:14px;height:${mH}px;background:var(--off-info);border-radius:3px 3px 0 0;" title="Moving: ${hasCov ? moving : dash}"></div>
                      <div style="width:14px;height:${sH}px;background:var(--off-green);border-radius:3px 3px 0 0;" title="Stopped: ${hasCov ? stopped : dash}"></div>
                    </div>
                    <span style="font-size:11.5px;font-weight:600;">${escapeHtml(dir)}</span>
                  </div>
                `;
              }).join('')}
            </div>
          ` : `<div class="off-empty-state">Camera coverage unavailable — moving and stopped vehicle comparison will populate once demo footage detection is connected.</div>`}
        </div>
      </div>

      <!-- Right: Ambulance Arrival & AI Priority Assessment -->
      <div class="off-card">
        <div class="off-card-header" style="margin-bottom:10px;">
          <div class="off-card-title">AI Priority Assessment</div>
          <span class="off-badge ${
            j.advisoryState === 'PREPARE' || j.advisoryState === 'RECOVERING'
              ? 'success'
              : j.advisoryState === 'HOLD' || j.advisoryState === 'APPROACHING'
                ? 'warning'
                : j.advisoryState === 'BLOCKED'
                  ? 'critical'
                  : 'neutral'
          }">${escapeHtml(j.advisoryState || 'NORMAL')} &bull; Advisory only</span>
        </div>
        <div class="off-kv-list">
          <span class="off-kv-label">Ambulance</span>
          <span class="off-kv-val">${j.approachingAmbulanceId ? escapeHtml(j.approachingAmbulanceId) : dash}</span>

          <span class="off-kv-label">Approaching from</span>
          <span class="off-kv-val">${j.approachingFrom ? escapeHtml(j.approachingFrom) : dash}</span>

          <span class="off-kv-label">Distance to junction</span>
          <span class="off-kv-val">${j.distanceMeters !== null && j.distanceMeters !== undefined ? `${Math.round(j.distanceMeters)} m` : dash}</span>

          <span class="off-kv-label">Estimated arrival</span>
          <span class="off-kv-val">${
            j.approachingEtaSec !== null && j.approachingEtaSec !== undefined
              ? `${Math.round(j.approachingEtaSec)} sec${j.etaIsPlanningEstimate ? ' (Planning est.)' : ''}`
              : (j.approachingEtaMin !== null && j.approachingEtaMin !== undefined ? `${j.approachingEtaMin} min` : dash)
          }</span>

          <span class="off-kv-label">Predicted queue clearance</span>
          <span class="off-kv-val">${
            j.queueClearancePrediction?.available
              ? `${escapeHtml(String(j.queueClearancePrediction.predicted_sec))} sec${
                  j.queueClearancePrediction.uncertainty_low_sec !== null && j.queueClearancePrediction.uncertainty_high_sec !== null
                    ? ` <span style="font-size:11px;color:var(--off-text-sec);">(${escapeHtml(String(j.queueClearancePrediction.uncertainty_low_sec))}–${escapeHtml(String(j.queueClearancePrediction.uncertainty_high_sec))} s)</span>`
                    : ''
                }`
              : dash
          }</span>

          <span class="off-kv-label">Downstream condition</span>
          <span class="off-kv-val">${j.downstreamOccupancyPct !== null && j.downstreamOccupancyPct !== undefined ? `${j.downstreamOccupancyPct}%` : dash}</span>

          <span class="off-kv-label">Simulated signal phase</span>
          <span class="off-kv-val">${escapeHtml(j.simulatedSignalPhase || 'NS_GREEN (Simulated)')}</span>

          <span class="off-kv-label">Signal prep countdown</span>
          <span class="off-kv-val">${j.signalPrepCountdownSec !== null && j.signalPrepCountdownSec !== undefined ? `${j.signalPrepCountdownSec} sec` : dash}</span>

          <span class="off-kv-label">Simulated priority state</span>
          <span class="off-kv-val">${escapeHtml(j.signalPriorityState || j.advisoryState || 'NORMAL')}</span>
        </div>
        <div class="off-empty-state" style="margin-top:12px;text-align:left;padding:10px 12px;">
          ${
            j.advisoryReason
              ? `<strong>${escapeHtml(j.advisoryState || 'ADVISORY')}:</strong> ${escapeHtml(j.advisoryReason)}${
                  j.advisoryProvenance ? `<div style="font-size:11px;color:var(--off-text-sec);margin-top:4px;">${escapeHtml(j.advisoryProvenance)}</div>` : ''
                }`
              : (j.queueClearancePrediction?.available
                  ? `Model: <strong>${escapeHtml(j.queueClearancePrediction.model_version)}</strong> &bull; Source: ${escapeHtml(j.queueClearancePrediction.prediction_source)} (${escapeHtml(j.queueClearancePrediction.data_source)}). Advisory estimate only; physical signals not connected.`
                  : `Prediction unavailable: ${escapeHtml(j.queueClearancePrediction?.unavailable_reason || 'Awaiting valid camera observation')}.`)
          }
        </div>
      </div>
    </div>

    <!-- Bottom Row: Bottom Left (Traffic Camera Monitoring) | Bottom Right (AI Decision Reasoning & Recent Events) -->
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;">
      <div class="off-card">
        <div class="off-card-header" style="margin-bottom:8px;flex-wrap:wrap;gap:8px;">
          <div class="off-card-title">Traffic Camera Monitoring</div>
          <div style="display:flex;gap:4px;" id="camApproachBtns">
            ${APPROACHES.map((dir) => {
              const active = dir === selectedCameraApproach;
              return `<button type="button" data-cam-dir="${escapeHtml(dir)}" class="off-btn" style="padding:4px 9px;font-size:11.5px;${active ? 'background:var(--off-green);color:#fff;border-color:var(--off-green);' : ''}">${escapeHtml(dir)}</button>`;
            }).join('')}
          </div>
        </div>
        <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px;flex-wrap:wrap;">
          <label for="camVideoSelect" style="font-size:11.5px;color:var(--off-text-sec);font-weight:600;">
            Demo video (${escapeHtml(selectedCameraApproach)}):
          </label>
          <select id="camVideoSelect" style="flex:1;min-width:180px;padding:5px 8px;border-radius:6px;border:1px solid var(--off-border);background:var(--off-panel);color:var(--off-text);font-size:12px;">
            <option value="">Unassigned (Camera unavailable)</option>
            ${discoveredVideos.map((v) => {
              const sel = v.filename === assignedVideo ? 'selected' : '';
              return `<option value="${escapeHtml(v.filename)}" ${sel}>${escapeHtml(v.filename)} (${v.width}x${v.height})</option>`;
            }).join('')}
          </select>
        </div>
        <div class="off-camera-box" style="min-height:170px;position:relative;overflow:hidden;padding:0;">
          <img id="camStreamImg" alt="Annotated demo traffic detection stream" style="width:100%;max-height:240px;object-fit:contain;display:${currentBlobUrl && assignedVideo ? 'block' : 'none'};background:#0f172a;" ${currentBlobUrl && assignedVideo ? `src="${currentBlobUrl}"` : ''} />
          <div id="camUnavailableBox" style="display:${currentBlobUrl && assignedVideo ? 'none' : 'flex'};flex-direction:column;align-items:center;justify-content:center;gap:6px;padding:24px 12px;width:100%;">
            ${icon('videoOff', 24)}
            <span style="font-weight:700;color:var(--off-text);">
              ${assignedVideo ? `Loading demo footage (${escapeHtml(selectedCameraApproach)} approach)...` : (!discoveredVideos.length ? 'No camera footage configured' : `No camera footage configured (${escapeHtml(selectedCameraApproach)} approach)`)}
            </span>
            <span style="font-size:11.5px;">
              ${assignedVideo ? 'Recorded demo footage — YOLO + ByteTrack detection starting' : 'Assign a discovered traffic video above to start YOLO detection'}
            </span>
          </div>
        </div>
      </div>

      <div class="off-card">
        <div class="off-card-header" style="margin-bottom:8px;">
          <div class="off-card-title">AI Decision Reasoning &amp; Recent Events</div>
          <span class="off-badge ${(state.aiDecisions || []).length ? 'success' : 'neutral'}">${(state.aiDecisions || []).length ? 'Advisory Engine Active' : 'No Active Advisories'}</span>
        </div>
        ${
          (state.aiDecisions || []).length
            ? `<div style="display:flex;flex-direction:column;gap:8px;max-height:220px;overflow-y:auto;">
                ${(state.aiDecisions || []).slice(0, 6).map((d) => `
                  <div style="padding:8px 10px;border:1px solid var(--off-border);border-radius:6px;background:var(--off-panel-subtle);font-size:12px;">
                    <div style="display:flex;justify-content:space-between;gap:8px;">
                      <strong>${escapeHtml(d.junction)} &bull; ${escapeHtml(d.ambulance)}</strong>
                      <span class="off-badge ${d.recommendation === 'PREPARE' || d.recommendation === 'RECOVERING' ? 'success' : d.recommendation === 'HOLD' ? 'warning' : d.recommendation === 'BLOCKED' ? 'critical' : 'neutral'}">${escapeHtml(d.recommendation)}</span>
                    </div>
                    <div style="color:var(--off-text-sec);margin-top:3px;">${escapeHtml(d.reason || '')}</div>
                  </div>
                `).join('')}
              </div>`
            : `<div class="off-empty-state" style="padding:26px 16px;">No active corridor advisories recorded yet. Activate an ambulance mission to generate predictive advisories.</div>`
        }
      </div>
    </div>
  `;

  container.querySelectorAll('[data-junc-id]').forEach((btn) => {
    btn.addEventListener('click', () => {
      selectedJunctionId = btn.dataset.juncId;
      revokeCurrentBlobUrl();
      refreshCameraDataAndFrame(container, state);
    });
  });

  container.querySelectorAll('[data-cam-dir]').forEach((btn) => {
    btn.addEventListener('click', () => {
      selectedCameraApproach = btn.dataset.camDir;
      revokeCurrentBlobUrl();
      refreshCameraDataAndFrame(container, state);
    });
  });

  const videoSelect = container.querySelector('#camVideoSelect');
  if (videoSelect) {
    videoSelect.addEventListener('change', async () => {
      const nextFile = videoSelect.value || null;
      revokeCurrentBlobUrl();
      try {
        await BackendApi.assignJunctionCamera(
          selectedJunctionId,
          { approach: selectedCameraApproach, video_filename: nextFile },
          'officer'
        );
      } catch {
        // Handled cleanly on next refresh
      }
      refreshCameraDataAndFrame(container, state);
    });
  }
}
