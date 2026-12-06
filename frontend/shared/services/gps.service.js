/**
 * Managed Smartphone Browser Geolocation Service — Green Corridor (Healthcare)
 * - Uses a single managed geolocation watcher (no duplicate watchers).
 * - Converts m/s to km/h accurately.
 * - Distinguishes missing speed ("Speed unavailable") from stationary (0 km/h).
 * - Tracks freshness & accuracy states: Available, Low accuracy, Stale, Unavailable.
 */

export const GPS_SOURCES = {
  SMARTPHONE_GPS: 'SMARTPHONE_GPS',
  DEDICATED_VEHICLE_GPS: 'DEDICATED_VEHICLE_GPS' // Reserved for Phase 3
};

class ManagedGpsWatcher {
  constructor() {
    this.watchId = null;
    this.latest = null;
    this.listeners = new Set();
    this.staleCheckTimer = null;
  }

  subscribe(cb) {
    this.listeners.add(cb);
    if (this.latest) cb(this.latest);
    return () => this.listeners.delete(cb);
  }

  _emit(stateObj) {
    this.latest = stateObj;
    this.listeners.forEach((cb) => cb(stateObj));
  }

  start() {
    if (this.watchId !== null) return;
    if (!navigator.geolocation) {
      this._emit({
        state: 'UNAVAILABLE',
        label: 'GPS unavailable',
        latitude: null,
        longitude: null,
        speedMps: null,
        speedKmh: null,
        speedDisplay: 'Speed unavailable',
        heading: null,
        accuracyM: null,
        recordedAt: null
      });
      return;
    }

    this.watchId = navigator.geolocation.watchPosition(
      (pos) => {
        const { latitude, longitude, speed, heading, accuracy } = pos.coords;
        const speedMps = typeof speed === 'number' && !Number.isNaN(speed) && speed >= 0 ? speed : null;
        const speedKmh = speedMps !== null ? Math.round(speedMps * 3.6) : null;
        const acc = typeof accuracy === 'number' && !Number.isNaN(accuracy) ? Math.round(accuracy) : null;
        const isLowAcc = acc !== null && acc > 100;

        this._emit({
          state: isLowAcc ? 'LOW_ACCURACY' : 'AVAILABLE',
          label: isLowAcc ? 'Low GPS accuracy' : 'GPS Ready',
          latitude,
          longitude,
          speedMps,
          speedKmh,
          speedDisplay: speedKmh !== null ? `${speedKmh} km/h` : 'Speed unavailable',
          heading: typeof heading === 'number' && !Number.isNaN(heading) ? heading : null,
          accuracyM: acc,
          recordedAt: new Date(pos.timestamp).toISOString()
        });
      },
      (err) => {
        const msg = err?.code === 1 ? 'GPS permission denied' : 'GPS unavailable';
        this._emit({
          state: 'UNAVAILABLE',
          label: msg,
          latitude: null,
          longitude: null,
          speedMps: null,
          speedKmh: null,
          speedDisplay: 'Speed unavailable',
          heading: null,
          accuracyM: null,
          recordedAt: null
        });
      },
      { enableHighAccuracy: true, maximumAge: 5000, timeout: 10000 }
    );

    if (!this.staleCheckTimer) {
      this.staleCheckTimer = setInterval(() => {
        if (!this.latest || !this.latest.recordedAt || this.latest.state === 'UNAVAILABLE') return;
        const ageMs = Date.now() - new Date(this.latest.recordedAt).getTime();
        if (ageMs > 45000 && this.latest.state !== 'STALE') {
          this._emit({ ...this.latest, state: 'STALE', label: 'GPS stale' });
        }
      }, 15000);
    }
  }

  stop() {
    if (this.watchId !== null && navigator.geolocation) {
      navigator.geolocation.clearWatch(this.watchId);
      this.watchId = null;
    }
    if (this.staleCheckTimer) {
      clearInterval(this.staleCheckTimer);
      this.staleCheckTimer = null;
    }
  }

  getLatest() {
    return this.latest;
  }
}

export const gpsWatcher = new ManagedGpsWatcher();

export function requestSmartphoneLocation() {
  return new Promise((resolve) => {
    if (!navigator.geolocation) {
      resolve({ ok: false, error: 'Browser geolocation unavailable' });
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        resolve({
          ok: true,
          lat: pos.coords.latitude,
          lng: pos.coords.longitude
        });
      },
      (err) => {
        resolve({ ok: false, error: err?.message || 'Location unavailable' });
      },
      { enableHighAccuracy: true, timeout: 6000, maximumAge: 15000 }
    );
  });
}
