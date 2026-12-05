import type { EmergencyTeam, Incident } from "@/types/oew";

const EARTH_RADIUS_KM = 6371.0;

/** Compute great-circle distance in kilometers between two WGS84 points. */
export function haversineKm(
  lat1: number,
  lon1: number,
  lat2: number,
  lon2: number
): number {
  const toRad = (deg: number) => (deg * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRad(lat1)) *
      Math.cos(toRad(lat2)) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2);
  return 2 * EARTH_RADIUS_KM * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

export interface RankedTeam {
  team: EmergencyTeam;
  distanceKm: number | null;
}

/** Rank emergency teams by distance to the target incident (available nearest first). */
export function sortTeamsByIncidentDistance(
  teams: EmergencyTeam[],
  incident: Incident | null | undefined
): RankedTeam[] {
  if (!incident) {
    return teams.map((team) => ({ team, distanceKm: null }));
  }
  return [...teams]
    .map((team) => ({
      team,
      distanceKm: haversineKm(
        team.current_lat,
        team.current_lon,
        incident.centroid_lat,
        incident.centroid_lon
      ),
    }))
    .sort((a, b) => a.distanceKm - b.distanceKm);
}

/** Pick the closest AVAILABLE team to a given incident, or null if none are free. */
export function pickNearestAvailableTeam(
  teams: EmergencyTeam[],
  incident: Incident | null | undefined
): RankedTeam | null {
  const available = teams.filter((t) => t.status === "AVAILABLE");
  if (available.length === 0) return null;
  if (!incident) {
    return { team: available[0], distanceKm: null };
  }
  const ranked = sortTeamsByIncidentDistance(available, incident);
  return ranked[0] ?? null;
}
