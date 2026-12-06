/**
 * Road-Following Routing Service (OSRM)
 * Strictly uses road-following geometry from OSRM.
 * Never draws straight lines between geographic coordinates.
 */

const OSRM_BASE_URL = 'https://router.project-osrm.org/route/v1/driving';
const routeCache = new Map();

/**
 * Fetch road-following route geometry between two coordinates.
 * @param {{lat: number, lng: number}} origin
 * @param {{lat: number, lng: number}} destination
 * @returns {Promise<{ok: boolean, coordinates?: Array<[number, number]>, distanceMeters?: number, durationSeconds?: number, error?: string}>}
 */
export async function fetchRoadRoute(origin, destination) {
  if (
    !origin || !destination ||
    typeof origin.lat !== 'number' || typeof origin.lng !== 'number' ||
    typeof destination.lat !== 'number' || typeof destination.lng !== 'number'
  ) {
    return { ok: false, error: 'Invalid origin or destination coordinates' };
  }

  const cacheKey = `${origin.lat.toFixed(4)},${origin.lng.toFixed(4)}->${destination.lat.toFixed(4)},${destination.lng.toFixed(4)}`;
  if (routeCache.has(cacheKey)) {
    return routeCache.get(cacheKey);
  }

  const url = `${OSRM_BASE_URL}/${origin.lng},${origin.lat};${destination.lng},${destination.lat}?overview=full&geometries=geojson`;
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 7000);

  try {
    const response = await fetch(url, { signal: controller.signal });
    if (!response.ok) {
      return { ok: false, error: `Road routing HTTP ${response.status}` };
    }
    const data = await response.json();
    const route = data?.routes?.[0];
    const rawCoords = route?.geometry?.coordinates;

    if (!Array.isArray(rawCoords) || rawCoords.length < 2) {
      return { ok: false, error: 'Road geometry unavailable' };
    }

    // Convert GeoJSON [lng, lat] to Leaflet [lat, lng]
    const coordinates = rawCoords.map(([lng, lat]) => [lat, lng]);
    const result = {
      ok: true,
      coordinates,
      distanceMeters: route.distance ?? null,
      durationSeconds: route.duration ?? null
    };
    routeCache.set(cacheKey, result);
    return result;
  } catch (err) {
    const msg = err?.name === 'AbortError' ? 'Road routing request timed out' : 'Road routing service unreachable';
    return { ok: false, error: msg };
  } finally {
    clearTimeout(timeoutId);
  }
}
