/**
 * Formatting helpers for Speed, ETA, Distance, and Mission Badges.
 */

export const PLANNING_SPEED_KMH = 35; // Proposed default within 30-40 km/h range

/**
 * Formats actual vehicle speed according to project rules:
 * - Moving ambulance: actual reliable GPS speed
 * - Stationary ambulance: "0 km/h"
 * - GPS unavailable: "Speed unavailable"
 */
export function formatActualSpeed(speedKmh, gpsStatus) {
  if (gpsStatus === 'UNAVAILABLE' || speedKmh === null || speedKmh === undefined || Number.isNaN(speedKmh)) {
    return 'Speed unavailable';
  }
  const rounded = Math.round(Number(speedKmh));
  return `${Math.max(0, rounded)} km/h`;
}

/**
 * Computes ETA minutes and an honest label:
 * - If stationary (0 km/h) without recent moving speed: uses 35 km/h planning estimate.
 * - If temporarily stopped with recent reliable moving speed: uses recent moving speed.
 * - Never claims live traffic-based ETA without a connected traffic data source.
 */
export function computeEtaDisplay(distanceKm, speedKmh, gpsStatus, recentMovingSpeedKmh = null) {
  if (distanceKm === null || distanceKm === undefined || Number.isNaN(distanceKm)) {
    return { etaText: 'Unavailable', note: 'Distance unavailable' };
  }
  if (gpsStatus === 'UNAVAILABLE') {
    const mins = Math.max(1, Math.round((distanceKm / PLANNING_SPEED_KMH) * 60));
    return {
      etaText: `~${mins} min`,
      note: `Planning estimate (${PLANNING_SPEED_KMH} km/h, GPS unavailable)`
    };
  }
  const actual = Number(speedKmh || 0);
  if (actual > 3) {
    const mins = Math.max(1, Math.round((distanceKm / actual) * 60));
    return {
      etaText: `${mins} min`,
      note: `Based on GPS speed (${Math.round(actual)} km/h)`
    };
  }
  if (recentMovingSpeedKmh && recentMovingSpeedKmh > 5) {
    const mins = Math.max(1, Math.round((distanceKm / recentMovingSpeedKmh) * 60));
    return {
      etaText: `${mins} min`,
      note: `Recent moving speed (${Math.round(recentMovingSpeedKmh)} km/h)`
    };
  }
  const mins = Math.max(1, Math.round((distanceKm / PLANNING_SPEED_KMH) * 60));
  return {
    etaText: `~${mins} min`,
    note: `Stationary planning estimate (${PLANNING_SPEED_KMH} km/h)`
  };
}

export function formatDistanceKm(distanceMeters) {
  if (distanceMeters === null || distanceMeters === undefined || Number.isNaN(distanceMeters)) {
    return 'Unavailable';
  }
  return `${(distanceMeters / 1000).toFixed(1)} km`;
}

export function formatHeading(deg) {
  if (deg === null || deg === undefined || Number.isNaN(deg)) return 'Unavailable';
  const dirs = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  const idx = Math.round(((deg % 360) + 360) % 360 / 45) % 8;
  return `${dirs[idx]} (${Math.round(deg)}°)`;
}

export function getMissionStageTone(stage) {
  switch (stage) {
    case 'Transporting patient':
      return 'critical';
    case 'Responding to emergency':
    case 'At emergency location':
      return 'warning';
    case 'Available':
    case 'Arrived':
      return 'success';
    case 'GPS unavailable':
    default:
      return 'neutral';
  }
}

export function getJunctionStateTone(state) {
  switch (state) {
    case 'Priority active':
      return 'success';
    case 'Preparing':
    case 'Clearing traffic':
      return 'warning';
    case 'Blocked':
      return 'critical';
    case 'Recovering':
      return 'info';
    case 'Normal':
    default:
      return 'neutral';
  }
}
