/**
 * Reusable Leaflet Map Manager — Green Corridor (Healthcare)
 * - Initializes Leaflet map only once per mounted container.
 * - Reuses existing markers and route polylines.
 * - Displays Bengaluru OpenStreetMap tiles.
 * - Uses road-following OSRM geometry only (never straight lines).
 */

import { BENGALURU_CENTER } from '../data/hospitals.bengaluru.js';
import { escapeHtml } from '../utils/dom.js';

export class GreenCorridorMapManager {
  constructor(containerEl, options = {}) {
    this.containerEl = containerEl;
    this.options = options;
    this.map = null;
    this.hospitalMarkers = new Map();
    this.ambulanceMarkers = new Map();
    this.routeLayers = new Map();
    this.travelledLayers = new Map();
    this.advisoryMarkers = new Map();
    this.userLocationMarker = null;
    this.onUserInteract = options.onUserInteract || null;
    this.init();
  }

  init() {
    if (this.map || !this.containerEl || typeof window.L === 'undefined') return;

    const center = this.options.center || [BENGALURU_CENTER.lat, BENGALURU_CENTER.lng];
    const zoom = this.options.zoom || BENGALURU_CENTER.zoom;

    this.map = window.L.map(this.containerEl, {
      zoomControl: true,
      attributionControl: true
    }).setView(center, zoom);

    const tileLayer = window.L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors'
    }).addTo(this.map);

    tileLayer.on('tileerror', () => {
      if (this.containerEl && !this.containerEl.querySelector('.gc-tile-err')) {
        const note = document.createElement('div');
        note.className = 'gc-tile-err';
        note.style.cssText = 'position:absolute;bottom:8px;right:8px;z-index:500;background:rgba(15,23,42,0.85);color:#fff;padding:4px 8px;border-radius:4px;font-size:11px;';
        note.textContent = 'Map tiles unavailable';
        this.containerEl.appendChild(note);
      }
    });

    if (this.onUserInteract) {
      this.map.on('dragstart', () => this.onUserInteract());
    }
  }

  invalidateSize() {
    if (this.map) {
      setTimeout(() => {
        if (this.map) this.map.invalidateSize();
      }, 80);
    }
  }

  setView(lat, lng, zoom = 14) {
    if (this.map && typeof lat === 'number' && typeof lng === 'number') {
      this.map.setView([lat, lng], zoom, { animate: true });
    }
  }

  fitBengaluru() {
    this.setView(BENGALURU_CENTER.lat, BENGALURU_CENTER.lng, BENGALURU_CENTER.zoom);
  }

  setUserLocation(lat, lng) {
    if (!this.map) return;
    if (this.userLocationMarker) {
      this.userLocationMarker.setLatLng([lat, lng]);
    } else {
      const iconHtml = `<div style="width:14px;height:14px;border-radius:50%;background:#2563EB;border:3px solid #FFFFFF;box-shadow:0 1px 4px rgba(0,0,0,0.4);"></div>`;
      const divIcon = window.L.divIcon({ className: 'gc-map-marker', html: iconHtml, iconSize: [14, 14], iconAnchor: [7, 7] });
      this.userLocationMarker = window.L.marker([lat, lng], { icon: divIcon }).addTo(this.map);
      this.userLocationMarker.bindPopup('<strong>Current Location</strong>');
    }
    this.setView(lat, lng, 14);
  }

  _buildHospitalIcon(isSelected, isSpecialist) {
    const bg = isSelected ? '#00875A' : isSpecialist ? '#D97706' : '#2563EB';
    const ring = isSelected ? 'box-shadow:0 0 0 3px rgba(0,135,90,0.28);' : 'box-shadow:0 1px 4px rgba(15,23,42,0.25);';
    const html = `
      <div style="width:26px;height:26px;border-radius:6px;background:${bg};color:#FFFFFF;display:flex;align-items:center;justify-content:center;border:2px solid #FFFFFF;${ring}font-weight:800;font-size:13px;line-height:1;">
        H
      </div>`;
    return window.L.divIcon({
      className: 'gc-map-marker',
      html,
      iconSize: [26, 26],
      iconAnchor: [13, 13]
    });
  }

  _buildAmbulanceIcon(amb) {
    const isTransporting = amb.missionStage === 'Transporting patient';
    const isActive = amb.missionStatus === 'ACTIVE';
    const bg = isTransporting ? '#00875A' : isActive ? '#FFFFFF' : '#F8FAFC';
    const fg = isTransporting ? '#FFFFFF' : '#0F172A';
    const border = amb.isSelected ? '#2563EB' : isTransporting ? '#FFFFFF' : '#CBD5E1';
    const ring = amb.isSelected ? 'box-shadow:0 0 0 3px rgba(37,99,235,0.35);' : 'box-shadow:0 2px 6px rgba(15,23,42,0.22);';
    const headingArrow = typeof amb.heading === 'number' && !Number.isNaN(amb.heading)
      ? `<span style="display:inline-flex;transform:rotate(${Math.round(amb.heading)}deg);margin-left:2px;" title="Heading ${Math.round(amb.heading)}°">&#9650;</span>`
      : '';
    const html = `
      <div style="padding:4px 9px;border-radius:999px;background:${bg};color:${fg};border:1.5px solid ${border};font-size:11px;font-weight:700;white-space:nowrap;${ring}display:inline-flex;align-items:center;gap:5px;">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M10 10H6"/><path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M19 18h2a1 1 0 0 0 1-1v-3.28a1 1 0 0 0-.684-.948l-1.923-.641a1 1 0 0 1-.578-.502l-1.539-3.076A1 1 0 0 0 16.382 8H14"/><circle cx="17" cy="18" r="2"/><circle cx="7" cy="18" r="2"/></svg>
        <span>${escapeHtml(amb.id)}</span>${headingArrow}
      </div>`;
    return window.L.divIcon({
      className: 'gc-map-marker',
      html,
      iconSize: [104, 26],
      iconAnchor: [52, 13]
    });
  }

  syncHospitals(hospitals, selectedHospitalId = null, onSelectHospital = null) {
    if (!this.map) return;
    const seen = new Set();

    hospitals.forEach((h) => {
      seen.add(h.id);
      const isSelected = h.id === selectedHospitalId;
      const icon = this._buildHospitalIcon(isSelected, h.isSpecialist);
      const popupHtml = `
        <div style="min-width:190px;font-family:Inter,sans-serif;">
          <div style="font-weight:700;font-size:13px;color:#0F172A;">${escapeHtml(h.name)}</div>
          <div style="font-size:11px;color:#475569;margin-top:2px;">${escapeHtml(h.area)} &bull; ${escapeHtml(h.category)}</div>
          ${h.advisoryNote ? `<div style="font-size:11px;color:#B45309;margin-top:4px;">${escapeHtml(h.advisoryNote)}</div>` : ''}
          <div style="font-size:11px;color:#64748B;margin-top:4px;">Bed availability: Unavailable</div>
        </div>`;

      if (this.hospitalMarkers.has(h.id)) {
        const marker = this.hospitalMarkers.get(h.id);
        marker.setIcon(icon);
        marker.setPopupContent(popupHtml);
      } else {
        const marker = window.L.marker([h.lat, h.lng], { icon }).addTo(this.map);
        marker.bindPopup(popupHtml);
        if (onSelectHospital) {
          marker.on('click', () => onSelectHospital(h));
        }
        this.hospitalMarkers.set(h.id, marker);
      }
    });

    for (const [id, marker] of this.hospitalMarkers.entries()) {
      if (!seen.has(id)) {
        this.map.removeLayer(marker);
        this.hospitalMarkers.delete(id);
      }
    }
  }

  syncAmbulances(ambulances, onSelectAmbulance = null) {
    if (!this.map) return;
    const seen = new Set();

    ambulances.forEach((amb) => {
      if (typeof amb.lat !== 'number' || typeof amb.lng !== 'number' || amb.gpsStatus === 'UNAVAILABLE') {
        return;
      }
      seen.add(amb.id);
      const icon = this._buildAmbulanceIcon(amb);
      const popupHtml = `
        <div style="min-width:180px;font-family:Inter,sans-serif;">
          <div style="font-weight:700;font-size:13px;color:#0F172A;">${escapeHtml(amb.id)} (${escapeHtml(amb.registration)})</div>
          <div style="font-size:11px;color:#475569;margin-top:2px;">Stage: ${escapeHtml(amb.missionStage)}</div>
          <div style="font-size:11px;color:#475569;">Speed: ${amb.speedKmh !== null ? `${Math.round(amb.speedKmh)} km/h` : 'Speed unavailable'}</div>
          <div style="font-size:11px;color:#64748B;">Source: ${escapeHtml(amb.gpsSource)}</div>
        </div>`;

      if (this.ambulanceMarkers.has(amb.id)) {
        const marker = this.ambulanceMarkers.get(amb.id);
        marker.setLatLng([amb.lat, amb.lng]);
        marker.setIcon(icon);
        marker.setPopupContent(popupHtml);
      } else {
        const marker = window.L.marker([amb.lat, amb.lng], { icon }).addTo(this.map);
        marker.bindPopup(popupHtml);
        if (onSelectAmbulance) {
          marker.on('click', () => onSelectAmbulance(amb));
        }
        this.ambulanceMarkers.set(amb.id, marker);
      }
    });

    for (const [id, marker] of this.ambulanceMarkers.entries()) {
      if (!seen.has(id)) {
        this.map.removeLayer(marker);
        this.ambulanceMarkers.delete(id);
      }
    }
  }

  setRoute(routeKey, coordinates, options = {}) {
    if (!this.map || !Array.isArray(coordinates) || coordinates.length < 2) return;
    const color = options.color || '#00875A';
    const dashArray = options.dashed ? '6, 8' : null;
    const weight = options.weight || 5;

    if (this.routeLayers.has(routeKey)) {
      const layer = this.routeLayers.get(routeKey);
      layer.setLatLngs(coordinates);
      layer.setStyle({ color, weight, dashArray, opacity: 0.92 });
    } else {
      const polyline = window.L.polyline(coordinates, {
        color,
        weight,
        opacity: 0.92,
        dashArray,
        lineJoin: 'round'
      }).addTo(this.map);
      this.routeLayers.set(routeKey, polyline);
    }

    if (options.fitBounds) {
      this.map.fitBounds(this.routeLayers.get(routeKey).getBounds(), { padding: [32, 32] });
    }
  }

  setRouteProgress(routeKey, coordinates, progressIdx = 0, options = {}) {
    if (!this.map || !Array.isArray(coordinates) || coordinates.length < 2) return;
    const idx = Math.max(0, Math.min(progressIdx, coordinates.length - 2));
    const travelled = idx > 0 ? coordinates.slice(0, idx + 1) : [];
    const remaining = coordinates.slice(idx);

    if (travelled.length >= 2) {
      if (this.travelledLayers.has(routeKey)) {
        this.travelledLayers.get(routeKey).setLatLngs(travelled);
      } else {
        const tPoly = window.L.polyline(travelled, {
          color: '#94A3B8',
          weight: 4,
          opacity: 0.55,
          dashArray: '4, 6',
          lineJoin: 'round'
        }).addTo(this.map);
        this.travelledLayers.set(routeKey, tPoly);
      }
    } else if (this.travelledLayers.has(routeKey)) {
      this.map.removeLayer(this.travelledLayers.get(routeKey));
      this.travelledLayers.delete(routeKey);
    }

    this.setRoute(routeKey, remaining, options);
  }

  removeRoute(routeKey) {
    if (!this.map) return;
    if (this.routeLayers.has(routeKey)) {
      this.map.removeLayer(this.routeLayers.get(routeKey));
      this.routeLayers.delete(routeKey);
    }
    if (this.travelledLayers.has(routeKey)) {
      this.map.removeLayer(this.travelledLayers.get(routeKey));
      this.travelledLayers.delete(routeKey);
    }
  }

  clearAllRoutesExcept(activeKeysSet) {
    if (!this.map) return;
    for (const [key, layer] of this.routeLayers.entries()) {
      if (!activeKeysSet.has(key)) {
        this.map.removeLayer(layer);
        this.routeLayers.delete(key);
      }
    }
    for (const [key, layer] of this.travelledLayers.entries()) {
      if (!activeKeysSet.has(key)) {
        this.map.removeLayer(layer);
        this.travelledLayers.delete(key);
      }
    }
  }

  syncJunctionAdvisories(advisories = []) {
    if (!this.map || typeof window.L === 'undefined') return;
    const seen = new Set();

    advisories.forEach((adv) => {
      if (typeof adv.junction_lat !== 'number' || typeof adv.junction_lng !== 'number') return;
      const key = `${adv.junction_id}`;
      seen.add(key);

      const st = adv.state || 'NORMAL';
      const bg =
        st === 'PREPARE' || st === 'RECOVERING'
          ? '#00875A'
          : st === 'HOLD' || st === 'APPROACHING'
            ? '#D97706'
            : st === 'BLOCKED'
              ? '#DC2626'
              : '#475569';
      const html = `<div style="padding:3px 7px;border-radius:999px;background:${bg};color:#FFFFFF;border:2px solid #FFFFFF;box-shadow:0 2px 6px rgba(0,0,0,0.35);font-family:Inter,sans-serif;font-size:10.5px;font-weight:700;white-space:nowrap;">${escapeHtml(adv.junction_id.replace('JNC-BLR-', 'J'))}: ${escapeHtml(st)}</div>`;
      const icon = window.L.divIcon({
        className: 'gc-map-marker',
        html,
        iconSize: [120, 22],
        iconAnchor: [60, 11]
      });
      const etaTxt = adv.arrival_eta_sec !== null && adv.arrival_eta_sec !== undefined ? `${Math.round(adv.arrival_eta_sec)}s` : '—';
      const qTxt = adv.predicted_queue_clearance_sec !== null && adv.predicted_queue_clearance_sec !== undefined ? `${adv.predicted_queue_clearance_sec}s` : '—';
      const popupHtml = `
        <div style="font-family:Inter,sans-serif;min-width:190px;">
          <div style="font-weight:700;font-size:12.5px;">${escapeHtml(adv.junction_name)}</div>
          <div style="font-size:11.5px;margin-top:3px;"><strong>${escapeHtml(adv.ambulance_code)}</strong> (${escapeHtml(adv.approach)} approach)</div>
          <div style="font-size:11.5px;color:#334155;margin-top:2px;">State: <strong>${escapeHtml(st)}</strong> &bull; ETA: ${escapeHtml(etaTxt)} &bull; Queue: ${escapeHtml(qTxt)}</div>
          <div style="font-size:11px;color:#64748B;margin-top:4px;">${escapeHtml(adv.reason || '')}</div>
          <div style="font-size:10.5px;color:#B45309;margin-top:4px;">Advisory only — municipal signals not connected</div>
        </div>`;

      if (this.advisoryMarkers.has(key)) {
        const m = this.advisoryMarkers.get(key);
        m.setLatLng([adv.junction_lat, adv.junction_lng]);
        m.setIcon(icon);
        m.setPopupContent(popupHtml);
      } else {
        const m = window.L.marker([adv.junction_lat, adv.junction_lng], { icon }).addTo(this.map);
        m.bindPopup(popupHtml);
        this.advisoryMarkers.set(key, m);
      }
    });

    for (const [key, marker] of this.advisoryMarkers.entries()) {
      if (!seen.has(key)) {
        this.map.removeLayer(marker);
        this.advisoryMarkers.delete(key);
      }
    }
  }

  destroy() {
    if (this.map) {
      this.map.remove();
      this.map = null;
    }
    this.hospitalMarkers.clear();
    this.ambulanceMarkers.clear();
    this.routeLayers.clear();
    this.travelledLayers.clear();
    this.advisoryMarkers.clear();
    this.userLocationMarker = null;
  }
}
