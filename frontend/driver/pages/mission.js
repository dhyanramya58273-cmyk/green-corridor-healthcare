/**
 * Two-Stage Emergency Mission Screen — Restored Navigation Features (Phase 3.1)
 * - Mode A (RESPONDING_TO_EMERGENCY): GPS location, heading, speed, map, no imaginary route.
 * - Pickup (AT_EMERGENCY_LOCATION): Hospital selection + distance/ETA + Start Patient Transport (same mission ID).
 * - Mode B (TRANSPORTING_PATIENT): Turn-by-turn navigation header, progressive route shortening,
 *   follow-vehicle + recenter controls, optional Web Speech voice guidance, 3 compact metrics,
 *   and honest junction/corridor unavailable placeholders.
 * - Cancel / Complete: stops speech, destroys Leaflet map instance, aborts pending requests.
 */

import { BENGALURU_HOSPITALS, getHospitalById } from '../../shared/data/hospitals.bengaluru.js';
import { GreenCorridorMapManager } from '../../shared/components/map.manager.js';
import { BackendApi } from '../../shared/services/api.interface.js';
import { icon } from '../../shared/icons/lucide.js';
import { escapeHtml } from '../../shared/utils/dom.js';
import { formatHeading } from '../../shared/utils/formatters.js';

let missionMap = null;
let followVehicle = true;
let voiceEnabled = false;
let lastSpokenKey = null;
let stage2SearchQuery = '';
let stage2SelectedHospitalId = null;
let stage2PreviewAbort = null;
let missionEpoch = 0;

function stopVoice() {
  if ('speechSynthesis' in window) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // Ignore speech errors
    }
  }
  lastSpokenKey = null;
}

export function destroyDriverMissionMap() {
  missionEpoch += 1;
  stopVoice();
  followVehicle = true;
  if (stage2PreviewAbort) {
    stage2PreviewAbort.abort();
    stage2PreviewAbort = null;
  }
  stage2SelectedHospitalId = null;
  if (missionMap) {
    missionMap.destroy();
    missionMap = null;
  }
  const mapEl = document.getElementById('drvMissionMap');
  if (mapEl) mapEl.innerHTML = '';
  const mapEl1 = document.getElementById('drvStage1Map');
  if (mapEl1) mapEl1.innerHTML = '';
}

function haversineMeters(lat1, lng1, lat2, lng2) {
  const R = 6371000;
  const toRad = (d) => (d * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLng = toRad(lng2 - lng1);
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function formatStepDistance(meters) {
  if (meters === null || meters === undefined || Number.isNaN(meters)) return '';
  if (meters >= 1000) return `${(meters / 1000).toFixed(1)} km`;
  const rounded = Math.max(10, Math.round(meters / 10) * 10);
  return `${rounded} m`;
}

function getManeuverIconName(step) {
  if (!step) return 'arrowUp';
  const mType = (step.maneuver_type || '').toLowerCase();
  const mod = (step.modifier || '').toLowerCase();
  if (mType === 'arrive') return 'flag';
  if (mod === 'uturn') return 'rotateCcw';
  if (mod.includes('left')) return 'cornerUpLeft';
  if (mod.includes('right')) return 'cornerUpRight';
  return 'arrowUp';
}

function computeProgressAndStep(gps, route) {
  const coords = route?.coordinates || [];
  let progressIdx = 0;
  if (gps && typeof gps.latitude === 'number' && coords.length >= 2) {
    let bestD = Infinity;
    for (let i = 0; i < coords.length; i++) {
      const d = haversineMeters(gps.latitude, gps.longitude, coords[i][0], coords[i][1]);
      if (d < bestD) {
        bestD = d;
        progressIdx = i;
      }
    }
  }

  const steps = route?.steps || [];
  if (!steps.length) {
    return { progressIdx, nextStep: null, distToTurnM: null };
  }

  // Find next upcoming step ahead of current GPS (skip initial "depart" once moving along route)
  let nextStep = steps[0];
  let distToTurnM = steps[0]?.distance_m ?? null;

  if (gps && typeof gps.latitude === 'number' && steps.length > 1) {
    for (let i = 0; i < steps.length; i++) {
      const st = steps[i];
      if (i === 0 && st.maneuver_type === 'depart' && progressIdx > 2) continue;
      if (typeof st.lat === 'number' && typeof st.lng === 'number') {
        const d = haversineMeters(gps.latitude, gps.longitude, st.lat, st.lng);
        if (d > 25 || i === steps.length - 1) {
          nextStep = st;
          distToTurnM = d;
          break;
        }
      } else {
        nextStep = st;
        distToTurnM = st.distance_m;
        break;
      }
    }
  }

  return { progressIdx, nextStep, distToTurnM };
}

function maybeSpeakInstruction(nextStep, distToTurnM, missionId) {
  if (!voiceEnabled || !('speechSynthesis' in window) || !nextStep) return;
  const distRounded = distToTurnM !== null ? Math.round(distToTurnM / 50) * 50 : null;
  const spokenKey = `${missionId}:${nextStep.instruction}:${nextStep.road_name}:${distRounded !== null && distRounded <= 300 ? distRounded : 'far'}`;
  if (spokenKey === lastSpokenKey) return;

  lastSpokenKey = spokenKey;
  let text = nextStep.instruction;
  if (nextStep.maneuver_type !== 'arrive' && distToTurnM !== null) {
    if (distToTurnM <= 35) {
      text = nextStep.instruction;
    } else if (distToTurnM <= 500) {
      text = `In ${Math.round(distToTurnM / 10) * 10} metres, ${nextStep.instruction.toLowerCase()}`;
    } else {
      text = `${nextStep.instruction} in ${formatStepDistance(distToTurnM)}`;
    }
  }

  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.rate = 1.0;
    window.speechSynthesis.speak(utter);
  } catch {
    // Ignore browser speech restriction errors
  }
}

export function renderMissionScreen(container, state, handlers) {
  container.innerHTML = `
    <div class="drv-card" id="drvMissionHeaderCard"></div>
    <div id="drvMissionStageBody" style="display:flex;flex-direction:column;gap:12px;"></div>
    <button type="button" class="drv-btn drv-btn-danger-outline" id="btnCancelEmergency">
      Cancel Emergency
    </button>
  `;

  document.getElementById('btnCancelEmergency')?.addEventListener('click', () => {
    handlers.onOpenCancelModal();
  });

  updateMissionScreen(state, handlers);
}

export function updateMissionScreen(state, handlers) {
  const mission = state.activeMission;
  if (!mission) {
    destroyDriverMissionMap();
    return;
  }

  const hdrCard = document.getElementById('drvMissionHeaderCard');
  const bodyEl = document.getElementById('drvMissionStageBody');
  if (!hdrCard || !bodyEl) return;

  const prioColor =
    mission.emergency_priority === 'P1'
      ? 'var(--drv-critical)'
      : mission.emergency_priority === 'P2'
        ? 'var(--drv-warning)'
        : 'var(--drv-green)';

  const stageLabelMap = {
    RESPONDING_TO_EMERGENCY: 'Responding to emergency',
    AT_EMERGENCY_LOCATION: 'At emergency location',
    TRANSPORTING_PATIENT: 'Transporting patient'
  };

  hdrCard.innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
      <div>
        <div style="font-size:12px;font-weight:700;color:${prioColor};">${escapeHtml(mission.emergency_priority)} &bull; ${escapeHtml(mission.mission_code)}</div>
        <div style="font-size:15.5px;font-weight:800;color:var(--drv-text);">${escapeHtml(stageLabelMap[mission.mission_stage] || mission.mission_stage)}</div>
      </div>
      <div style="display:flex;align-items:center;gap:6px;">
        <button type="button" id="btnOpenPriorityModal" class="drv-ctrl-btn" style="padding:5px 9px;font-size:11.5px;font-weight:700;min-height:30px;">
          Change Mission Priority
        </button>
        <span class="drv-chip ok">Active Mission</span>
      </div>
    </div>
  `;

  document.getElementById('btnOpenPriorityModal')?.addEventListener('click', () => {
    openDriverPriorityModal(mission, handlers);
  });

  const gps = state.gps;
  const latText = gps && typeof gps.latitude === 'number' ? gps.latitude.toFixed(5) : 'Unavailable';
  const lngText = gps && typeof gps.longitude === 'number' ? gps.longitude.toFixed(5) : 'Unavailable';
  const speedText = gps ? gps.speedDisplay : 'Speed unavailable';
  const headingText = gps ? formatHeading(gps.heading) : 'Unavailable';

  // MODE A / STAGE 1: Responding to emergency location (destination-free)
  if (mission.mission_stage === 'RESPONDING_TO_EMERGENCY') {
    if (!document.getElementById('drvStage1Map')) {
      destroyDriverMissionMap();
      bodyEl.innerHTML = `
        <div class="drv-card">
          <div class="drv-metric-grid" style="margin-bottom:10px;">
            <div class="drv-metric-box">
              <div class="drv-metric-label">GPS Location</div>
              <div class="drv-metric-val" id="drvS1Loc" style="font-size:12.5px;">${latText}, ${lngText}</div>
            </div>
            <div class="drv-metric-box">
              <div class="drv-metric-label">Current Speed</div>
              <div class="drv-metric-val" id="drvS1Speed">${escapeHtml(speedText)}</div>
            </div>
            <div class="drv-metric-box">
              <div class="drv-metric-label">Direction</div>
              <div class="drv-metric-val" id="drvS1Heading">${escapeHtml(headingText)}</div>
            </div>
            <div class="drv-metric-box">
              <div class="drv-metric-label">Next Junction</div>
              <div class="drv-metric-val" style="font-size:12.5px;color:var(--drv-text-sec);">Unavailable</div>
            </div>
          </div>

          <div id="drvStage1Map" class="drv-map-wrap"></div>

          <div class="drv-nav-controls" style="margin-top:10px;">
            <button type="button" class="drv-ctrl-btn ${followVehicle ? 'active' : ''}" id="btnS1Follow">
              ${icon('crosshair', 15)} <span>${followVehicle ? 'Following' : 'Recenter'}</span>
            </button>
            <div class="drv-metric-box" style="padding:8px 10px;display:flex;align-items:center;justify-content:space-between;">
              <span class="drv-metric-label">Corridor</span>
              <span style="font-size:11.5px;font-weight:700;color:var(--drv-text-sec);">Unavailable</span>
            </div>
          </div>
        </div>

        <button type="button" class="drv-btn drv-btn-primary" id="btnReachedLocation">
          ${icon('checkCircle', 18)} <span>Reached Emergency Location</span>
        </button>
      `;

      document.getElementById('btnReachedLocation')?.addEventListener('click', () => {
        handlers.onReachedEmergencyLocation();
      });

      missionMap = new GreenCorridorMapManager(document.getElementById('drvStage1Map'), {
        onUserInteract() {
          followVehicle = false;
          const fb = document.getElementById('btnS1Follow');
          if (fb) {
            fb.classList.remove('active');
            fb.querySelector('span').textContent = 'Recenter';
          }
        }
      });
      requestAnimationFrame(() => missionMap?.invalidateSize());

      document.getElementById('btnS1Follow')?.addEventListener('click', () => {
        followVehicle = true;
        const fb = document.getElementById('btnS1Follow');
        if (fb) {
          fb.classList.add('active');
          fb.querySelector('span').textContent = 'Following';
        }
        if (missionMap && gps && typeof gps.latitude === 'number') {
          missionMap.setView(gps.latitude, gps.longitude, 15);
        }
      });
    } else {
      const locEl = document.getElementById('drvS1Loc');
      const spdEl = document.getElementById('drvS1Speed');
      const hdgEl = document.getElementById('drvS1Heading');
      if (locEl) locEl.textContent = `${latText}, ${lngText}`;
      if (spdEl) spdEl.textContent = speedText;
      if (hdgEl) hdgEl.textContent = headingText;
    }

    if (missionMap && gps && typeof gps.latitude === 'number' && typeof gps.longitude === 'number') {
      missionMap.invalidateSize();
      missionMap.syncAmbulances([{
        id: mission.ambulance_code,
        registration: mission.vehicle_registration,
        missionStage: 'Responding to emergency',
        missionStatus: 'ACTIVE',
        priority: mission.emergency_priority,
        gpsSource: state.gpsStatusInfo?.active_gps_source || 'SMARTPHONE_GPS',
        gpsStatus: 'CONNECTED',
        speedKmh: gps.speedKmh,
        heading: gps.heading,
        lat: gps.latitude,
        lng: gps.longitude
      }]);
      if (followVehicle) {
        missionMap.setView(gps.latitude, gps.longitude, 15);
      }
    }
    return;
  }

  // STAGE 1B: At emergency location -> Select Hospital -> Start Patient Transport
  if (mission.mission_stage === 'AT_EMERGENCY_LOCATION') {
    if (!document.getElementById('drvStage2HospSearch')) {
      destroyDriverMissionMap();
      bodyEl.innerHTML = `
        <div class="drv-card">
          <div class="drv-card-title">Select Destination Hospital</div>
          <div class="drv-search-wrap">
            <span class="drv-search-icon">${icon('search', 16)}</span>
            <input type="search" id="drvStage2HospSearch" class="drv-input drv-search-input" placeholder="Search hospital" value="${escapeHtml(stage2SearchQuery)}" aria-label="Search destination hospital">
          </div>
          <div class="drv-hosp-scroll">
            <div class="drv-hosp-grid" id="drvStage2HospList"></div>
          </div>
          <div id="drvStage2SummaryBox" class="drv-card" style="margin-top:10px;display:none;background:var(--drv-bg);"></div>
        </div>

        <button type="button" class="drv-btn drv-btn-primary" id="btnStartPatientTransport" disabled>
          ${icon('send', 17)} <span>Start Patient Transport</span>
        </button>
      `;

      document.getElementById('drvStage2HospSearch')?.addEventListener('input', (e) => {
        stage2SearchQuery = e.target.value.trim().toLowerCase();
        renderStage2HospitalOptions(state);
      });

      document.getElementById('btnStartPatientTransport')?.addEventListener('click', () => {
        if (stage2SelectedHospitalId) {
          handlers.onStartPatientTransport(stage2SelectedHospitalId);
        }
      });
    }
    renderStage2HospitalOptions(state);
    return;
  }

  // MODE B / STAGE 2: Transporting patient with full turn-by-turn navigation
  if (mission.mission_stage === 'TRANSPORTING_PATIENT') {
    const hosp = getHospitalById(mission.destination_hospital_id);
    const destName = mission.destination_hospital_name || hosp?.name || 'Hospital';
    const speechSupported = 'speechSynthesis' in window;

    if (!document.getElementById('drvMissionMap')) {
      destroyDriverMissionMap();
      bodyEl.innerHTML = `
        <div class="drv-nav-banner" id="drvNavBanner">
          <div class="drv-nav-arrow" id="drvNavArrow">${icon('arrowUp', 22)}</div>
          <div style="min-width:0;flex:1;">
            <div class="drv-nav-main" id="drvNavMain">Navigation instructions unavailable</div>
            <div class="drv-nav-sub" id="drvNavSub">Waiting for active road route</div>
            <div class="drv-nav-dest">Destination: ${escapeHtml(destName)}</div>
          </div>
        </div>

        <div class="drv-card" style="padding:10px;">
          <div id="drvMissionMap" class="drv-map-wrap"></div>

          <div class="drv-metric-row-3" style="margin-top:10px;">
            <div class="drv-metric-box">
              <div class="drv-metric-label">Current speed</div>
              <div class="drv-metric-val" id="drvStage2Speed" style="font-size:13.5px;">${escapeHtml(speedText)}</div>
            </div>
            <div class="drv-metric-box">
              <div class="drv-metric-label">Estimated time</div>
              <div class="drv-metric-val" id="drvStage2Eta" style="font-size:13.5px;">—</div>
            </div>
            <div class="drv-metric-box">
              <div class="drv-metric-label">Remaining</div>
              <div class="drv-metric-val" id="drvStage2Dist" style="font-size:13.5px;">—</div>
            </div>
          </div>

          <div id="drvStage2EtaNote" style="font-size:11px;color:var(--drv-text-sec);margin-top:6px;"></div>

          <div class="drv-nav-controls" style="margin-top:10px;">
            <button type="button" class="drv-ctrl-btn ${voiceEnabled ? 'active' : ''}" id="btnToggleVoice" ${speechSupported ? '' : 'disabled'}>
              ${icon(voiceEnabled ? 'volume2' : 'volumeX', 16)}
              <span>${speechSupported ? (voiceEnabled ? 'Voice On' : 'Voice Off') : 'Voice Unavailable'}</span>
            </button>
            <button type="button" class="drv-ctrl-btn ${followVehicle ? 'active' : ''}" id="btnRecenterMap">
              ${icon('crosshair', 16)}
              <span>${followVehicle ? 'Following' : 'Recenter'}</span>
            </button>
          </div>

          <div class="drv-metric-grid" style="margin-top:8px;">
            <div class="drv-metric-box" style="padding:7px 10px;">
              <div class="drv-metric-label">Hospital Reception</div>
              <div id="drvHospAckStatus" style="font-size:12px;font-weight:700;color:${
                mission.hospital_ack_status === 'HANDOVER_CONFIRMED' || mission.hospital_ack_status === 'ACKNOWLEDGED'
                  ? 'var(--drv-green)'
                  : 'var(--drv-warning)'
              };">${
                mission.hospital_ack_status === 'HANDOVER_CONFIRMED'
                  ? 'Handover confirmed'
                  : mission.hospital_ack_status === 'ACKNOWLEDGED'
                    ? 'Notified • Acknowledged'
                    : 'Notified • Awaiting ack'
              }</div>
            </div>
            <div class="drv-metric-box" style="padding:7px 10px;">
              <div class="drv-metric-label">Corridor Advisory</div>
              <div id="drvCorridorStatus" style="font-size:12px;font-weight:700;color:var(--drv-text-sec);">
                ${escapeHtml(
                  state.driverAdvisory?.next_junction
                    ? `${state.driverAdvisory.next_junction} (${Math.round(state.driverAdvisory.road_distance_m || 0)} m) • ${state.driverAdvisory.simulated_corridor_status || 'NORMAL'}`
                    : (state.driverAdvisory?.simulated_corridor_status || 'Advisory only')
                )}
              </div>
              <div style="font-size:10px;color:var(--drv-text-sec);margin-top:2px;">Simulated only — obey physical signals</div>
            </div>
          </div>
        </div>

        <button type="button" class="drv-btn drv-btn-primary" id="btnConfirmArrival">
          ${icon('checkCircle', 18)} <span>Confirm Hospital Arrival</span>
        </button>
      `;

      document.getElementById('btnConfirmArrival')?.addEventListener('click', () => {
        stopVoice();
        handlers.onConfirmHospitalArrival();
      });

      document.getElementById('btnToggleVoice')?.addEventListener('click', () => {
        if (!speechSupported) return;
        voiceEnabled = !voiceEnabled;
        if (!voiceEnabled) stopVoice();
        const btn = document.getElementById('btnToggleVoice');
        if (btn) {
          btn.classList.toggle('active', voiceEnabled);
          btn.innerHTML = `${icon(voiceEnabled ? 'volume2' : 'volumeX', 16)}<span>${voiceEnabled ? 'Voice On' : 'Voice Off'}</span>`;
        }
      });

      missionMap = new GreenCorridorMapManager(document.getElementById('drvMissionMap'), {
        onUserInteract() {
          followVehicle = false;
          const rb = document.getElementById('btnRecenterMap');
          if (rb) {
            rb.classList.remove('active');
            rb.querySelector('span').textContent = 'Recenter';
          }
        }
      });
      requestAnimationFrame(() => missionMap?.invalidateSize());

      document.getElementById('btnRecenterMap')?.addEventListener('click', () => {
        followVehicle = true;
        const rb = document.getElementById('btnRecenterMap');
        if (rb) {
          rb.classList.add('active');
          rb.querySelector('span').textContent = 'Following';
        }
        if (missionMap && gps && typeof gps.latitude === 'number') {
          missionMap.setView(gps.latitude, gps.longitude, 15);
        }
      });
    }

    const spdEl = document.getElementById('drvStage2Speed');
    if (spdEl) spdEl.textContent = speedText;

    const distEl = document.getElementById('drvStage2Dist');
    const etaEl = document.getElementById('drvStage2Eta');
    const noteEl = document.getElementById('drvStage2EtaNote');
    const mainEl = document.getElementById('drvNavMain');
    const subEl = document.getElementById('drvNavSub');
    const arrowEl = document.getElementById('drvNavArrow');

    if (mission.route) {
      if (distEl) distEl.textContent = `${mission.route.distance_km.toFixed(1)} km`;
      if (etaEl) etaEl.textContent = `${mission.route.eta_minutes} min`;
      if (noteEl) noteEl.textContent = mission.route.eta_label;

      const { progressIdx, nextStep, distToTurnM } = computeProgressAndStep(gps, mission.route);
      if (typeof missionMap?.setRouteProgress === 'function') {
        missionMap.setRouteProgress('driver-active', mission.route.coordinates, progressIdx, {
          color: '#00875A',
          fitBounds: false
        });
      } else {
        missionMap?.setRoute('driver-active', mission.route.coordinates, { color: '#00875A', fitBounds: false });
      }

      const gpsUnreliable = !gps || gps.state === 'LOW_ACCURACY' || gps.state === 'STALE' || gps.state === 'UNAVAILABLE';
      if (gpsUnreliable) {
        if (mainEl) mainEl.textContent = 'Navigation guidance unavailable';
        if (subEl) subEl.textContent = gps?.label || 'GPS signal unreliable';
      } else if (nextStep) {
        const distTxt = distToTurnM !== null ? formatStepDistance(distToTurnM) : '';
        if (mainEl) {
          mainEl.textContent =
            nextStep.maneuver_type === 'arrive' || !distTxt
              ? nextStep.instruction
              : `${nextStep.instruction} in ${distTxt}`;
        }
        if (subEl) {
          subEl.textContent = nextStep.road_name ? nextStep.road_name : '';
          subEl.style.display = nextStep.road_name ? 'block' : 'none';
        }
        if (arrowEl) {
          arrowEl.innerHTML = icon(getManeuverIconName(nextStep), 22);
        }
        maybeSpeakInstruction(nextStep, distToTurnM, mission.id);
      } else {
        if (mainEl) mainEl.textContent = 'Navigation instructions unavailable';
        if (subEl) {
          subEl.textContent = '';
          subEl.style.display = 'none';
        }
      }
    } else {
      if (distEl) distEl.textContent = 'Unavailable';
      if (etaEl) etaEl.textContent = 'Unavailable';
      if (noteEl) noteEl.textContent = 'Waiting for reliable GPS or road routing.';
      if (mainEl) mainEl.textContent = 'Navigation instructions unavailable';
      if (subEl) subEl.textContent = 'Waiting for road route';
    }

    if (missionMap) {
      missionMap.invalidateSize();
      if (hosp) missionMap.syncHospitals([hosp], hosp.id);
      if (gps && typeof gps.latitude === 'number' && typeof gps.longitude === 'number') {
        missionMap.syncAmbulances([{
          id: mission.ambulance_code,
          registration: mission.vehicle_registration,
          missionStage: 'Transporting patient',
          missionStatus: 'ACTIVE',
          priority: mission.emergency_priority,
          gpsSource: state.gpsStatusInfo?.active_gps_source || 'SMARTPHONE_GPS',
          gpsStatus: 'CONNECTED',
          speedKmh: gps.speedKmh,
          heading: gps.heading,
          lat: gps.latitude,
          lng: gps.longitude
        }]);
        if (followVehicle) {
          missionMap.setView(gps.latitude, gps.longitude, 15);
        }
      }
    }
  }
}

function renderStage2HospitalOptions(state) {
  const listEl = document.getElementById('drvStage2HospList');
  const startBtn = document.getElementById('btnStartPatientTransport');
  if (!listEl) return;

  const filtered = BENGALURU_HOSPITALS.filter((h) => {
    if (!stage2SearchQuery) return true;
    return (
      h.name.toLowerCase().includes(stage2SearchQuery) ||
      h.shortName.toLowerCase().includes(stage2SearchQuery) ||
      h.area.toLowerCase().includes(stage2SearchQuery)
    );
  });

  listEl.innerHTML = filtered.map((h) => {
    const isSel = stage2SelectedHospitalId === h.id;
    return `
      <button type="button" class="drv-hosp-card ${isSel ? 'selected' : ''}" data-hosp-id="${escapeHtml(h.id)}">
        <span class="drv-radio ${isSel ? 'checked' : ''}" style="margin-top:2px;"></span>
        <div style="min-width:0;">
          <div class="drv-hosp-name">${escapeHtml(h.name)} (${escapeHtml(h.area)})</div>
          <div class="drv-hosp-meta">${escapeHtml(h.shortName)} &bull; ${escapeHtml(h.area)}</div>
          ${h.isSpecialist ? `<div class="drv-hosp-spec">${escapeHtml(h.category)}</div>` : ''}
        </div>
      </button>
    `;
  }).join('');

  listEl.querySelectorAll('.drv-hosp-card').forEach((btn) => {
    btn.addEventListener('click', () => {
      stage2SelectedHospitalId = btn.dataset.hospId;
      if (startBtn) startBtn.disabled = false;
      renderStage2HospitalOptions(state);
      computeStage2Preview(state);
    });
  });
}

async function computeStage2Preview(state) {
  const box = document.getElementById('drvStage2SummaryBox');
  if (!box || !stage2SelectedHospitalId) return;

  const hosp = getHospitalById(stage2SelectedHospitalId);
  if (!hosp) return;

  if (stage2PreviewAbort) stage2PreviewAbort.abort();
  const gps = state.gps;
  if (!gps || gps.state === 'UNAVAILABLE' || typeof gps.latitude !== 'number') {
    box.style.display = 'block';
    box.innerHTML = `
      <div style="font-weight:700;font-size:13px;">${escapeHtml(hosp.name)}</div>
      <div style="font-size:12.5px;color:var(--drv-warning);">Road distance: Unavailable (GPS unavailable)</div>
    `;
    return;
  }

  const epochAtCall = missionEpoch;
  stage2PreviewAbort = new AbortController();
  box.style.display = 'block';
  box.innerHTML = `<div style="font-size:12.5px;color:var(--drv-text-sec);">Calculating road distance and ETA...</div>`;

  try {
    const res = await BackendApi.previewRoute(
      gps.latitude,
      gps.longitude,
      stage2SelectedHospitalId,
      stage2PreviewAbort.signal,
      'driver'
    );
    if (epochAtCall !== missionEpoch) return;
    box.innerHTML = `
      <div style="font-weight:700;font-size:13px;">${escapeHtml(res.hospital_name)}</div>
      <div style="font-size:13px;font-weight:700;">Road distance: ${res.distance_km.toFixed(1)} km</div>
      <div style="font-size:13px;font-weight:700;color:var(--drv-green-dark);">Estimated time: ${res.eta_minutes} min</div>
    `;
  } catch (err) {
    if (err?.code === 'TIMEOUT' || err?.name === 'AbortError' || epochAtCall !== missionEpoch) return;
    box.innerHTML = `<div style="font-size:12.5px;color:var(--drv-critical);">Route unavailable</div>`;
  }
}

function openDriverPriorityModal(mission, handlers) {
  let modal = document.getElementById('drvPriorityModal');
  if (!modal) {
    modal = document.createElement('div');
    modal.id = 'drvPriorityModal';
    modal.className = 'drv-modal-backdrop';
    modal.style.zIndex = '9999';
    document.body.appendChild(modal);
  }
  let chosen = mission.emergency_priority || 'P1';
  const options = [
    ['P1', 'P1 — Critical'],
    ['P2', 'P2 — Urgent'],
    ['P3', 'P3 — Routine']
  ];

  const renderModal = () => {
    modal.innerHTML = `
      <div class="drv-modal-card" style="max-width:340px;width:92%;">
        <div style="font-size:15px;font-weight:800;color:var(--drv-text);margin-bottom:4px;">Change Mission Priority</div>
        <div style="font-size:12.5px;color:var(--drv-text-sec);margin-bottom:10px;">
          Current priority: <strong>${escapeHtml(mission.emergency_priority)}</strong>. Confirm medical crew assessment before applying.
        </div>
        <div style="display:flex;flex-direction:column;gap:6px;margin-bottom:10px;">
          ${options.map(([val, lbl]) => `
            <button type="button" data-prio-opt="${val}" class="drv-ctrl-btn ${chosen === val ? 'active' : ''}" style="justify-content:flex-start;padding:9px 12px;font-weight:700;">
              ${escapeHtml(lbl)}
            </button>
          `).join('')}
        </div>
        <input type="text" id="drvPrioReason" class="drv-input" maxlength="160" placeholder="Optional clinical reason" style="margin-bottom:10px;" />
        <div id="drvPrioErr" style="font-size:12px;color:var(--drv-critical);margin-bottom:8px;display:none;"></div>
        <div style="display:flex;gap:8px;">
          <button type="button" id="btnCancelPrioModal" class="drv-btn drv-btn-secondary" style="flex:1;">Cancel</button>
          <button type="button" id="btnConfirmPrioModal" class="drv-btn drv-btn-primary" style="flex:1;" ${chosen === mission.emergency_priority ? 'disabled' : ''}>Confirm Change</button>
        </div>
      </div>
    `;
    modal.querySelectorAll('[data-prio-opt]').forEach((btn) => {
      btn.addEventListener('click', () => {
        chosen = btn.dataset.prioOpt;
        renderModal();
      });
    });
    modal.querySelector('#btnCancelPrioModal')?.addEventListener('click', () => {
      modal.style.display = 'none';
    });
    modal.querySelector('#btnConfirmPrioModal')?.addEventListener('click', async () => {
      const reason = modal.querySelector('#drvPrioReason')?.value?.trim() || null;
      const confirmBtn = modal.querySelector('#btnConfirmPrioModal');
      const errEl = modal.querySelector('#drvPrioErr');
      if (confirmBtn) confirmBtn.disabled = true;
      try {
        await handlers.onChangeMissionPriority(chosen, reason);
        modal.style.display = 'none';
      } catch (e) {
        if (errEl) {
          errEl.textContent = e?.message || 'Unable to update priority.';
          errEl.style.display = 'block';
        }
        if (confirmBtn) confirmBtn.disabled = false;
      }
    });
  };

  renderModal();
  modal.style.display = 'flex';
}
