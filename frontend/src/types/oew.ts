export interface GeoJsonGeometry {
  type: string;
  coordinates: unknown;
}

export interface ThermalDetection {
  id: number;
  detection_id: string;
  source: string;
  latitude: number;
  longitude: number;
  acq_time: string;
  frp_mw: number | null;
  confidence_raw: string | null;
  confidence_level: string | null;
  confidence_pct: number | null;
  satellite: string | null;
  daynight: string | null;
  is_partial: boolean;
  classification: string | null;
  classification_score: number | null;
  classification_reasons: string[] | null;
  incident_id: number | null;
}

export interface HeatSource {
  id: number;
  source_key: string;
  centroid_lat: number;
  centroid_lon: number;
  detection_count: number;
  distinct_days: number;
  distinct_passes: number;
  mean_frp_mw: number | null;
  frp_cv: number | null;
  first_seen: string;
  last_seen: string;
  reasons: string[];
  geometry: GeoJsonGeometry;
}

export interface EvidenceBreakdown {
  distance?: number;
  time?: number;
  frp?: number;
  confidence?: number;
  history_penalty?: number;
  composite_score?: number;
  industrial_context?: string;
  nearest_heat_source_km?: number | null;
  detection_count?: number;
}

export interface Incident {
  id: number;
  incident_code: string;
  name: string;
  status: string;
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL" | string;
  boundary_status: "estimated" | "verified" | string;
  centroid_lat: number;
  centroid_lon: number;
  area_km2: number;
  detection_count: number;
  total_frp_mw: number;
  max_frp_mw: number;
  first_seen: string;
  last_seen: string;
  eonet_event_id: string | null;
  eonet_match_distance_km: number | null;
  eonet_boundary_status: string | null;
  lifecycle_state: string;
  evidence_breakdown?: EvidenceBreakdown;
  citizen_yes_count: number;
  citizen_no_count: number;
  geometry: GeoJsonGeometry;
}

export interface IncidentSnapshot {
  id: number;
  window_start: string;
  window_end: string;
  centroid_lat: number;
  centroid_lon: number;
  area_km2: number;
  detection_count: number;
  total_frp_mw: number;
  max_frp_mw: number;
  area_delta_pct: number | null;
  centroid_drift_km: number | null;
  frp_delta_pct: number | null;
  trend: string;
  geometry: GeoJsonGeometry;
}

export interface EonetEvent {
  id: number;
  event_id: string;
  title: string;
  category: string;
  event_date: string | null;
  geometry_type: string;
  boundary_status: string;
  geometry: GeoJsonGeometry;
}

export interface SpreadHorizon {
  horizon_hours: number;
  reference_time: string;
  grid_id: string | null;
  wind_speed_kmh: number;
  wind_bearing_deg: number;
  downwind_bearing_deg: number;
  terrain_slope_deg: number;
  fuel_dryness_index: number;
  spread_rate_kmh: number;
  length_to_breadth: number;
  head_distance_km: number;
  backing_distance_km: number;
  area_km2: number;
  boundary_status: string;
  geometry: GeoJsonGeometry;
}

export interface SpreadResponse {
  incident_id: number;
  incident_code: string;
  bearing_convention: string;
  model_disclaimer: string;
  horizons: SpreadHorizon[];
}

export interface Threat {
  zone_id: string;
  zone_name: string;
  priority: string;
  priority_rank: number;
  intersects_now: boolean;
  intersects_1h: boolean;
  intersects_3h: boolean;
  intersects_6h: boolean;
  distance_km: number;
  eti_hours: number | null;
  downwind_bearing_deg: number;
  spread_rate_kmh: number;
  is_at_risk: boolean;
}

export interface Geofence {
  id: number;
  zone_id: string;
  name: string;
  category: string;
  priority: string;
  priority_rank: number;
  geometry: GeoJsonGeometry;
}

export interface UavDepot {
  id: number;
  depot_id: string;
  name: string;
  latitude: number;
  longitude: number;
  uav_model: string;
  max_battery_min: number;
  cruise_airspeed_kmh: number;
  sensor_swath_m: number;
  max_safe_wind_kmh: number;
  mandatory_rtb_reserve_pct: number;
}

export interface AlertLog {
  id: number;
  incident_id: number;
  incident_code: string;
  alert_type: string;
  zone_id: string | null;
  severity: string;
  status: "SENT" | "SUPPRESSED" | string;
  suppression_reason: string | null;
  suppressed_count: number;
  acknowledged: boolean;
  acknowledged_at: string | null;
  resolved: boolean;
  fingerprint: string;
  message: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AlertStats {
  total: number;
  sent: number;
  suppressed: number;
  suppression_rate_pct: number;
  unacknowledged_critical: number;
  by_type: Record<string, { sent: number; suppressed: number }>;
}

export interface Waypoint {
  seq: number;
  lat: number;
  lon: number;
  phase: string;
  distance_from_prev_km: number;
  leg_ground_speed_kmh: number;
  crab_angle_deg: number;
  headwind_kmh: number;
  crosswind_kmh: number;
  battery_at_arrival_pct: number;
  rtb_required_pct: number;
}

export interface MissionPlanPreview {
  incident_id: number;
  depot_id: string;
  feasible: boolean;
  feasibility_status: string;
  coverage_type: string;
  reasons: string[];
  planned_distance_km: number;
  planned_duration_min: number;
  estimated_battery_used_pct: number;
  planned_coverage_pct: number;
  wind_speed_kmh: number;
  downwind_bearing_deg: number;
  waypoints: Waypoint[];
  simulation_disclaimer: string;
}

export interface UavMission {
  id: number;
  mission_code: string;
  incident_id: number;
  depot_id: number;
  depot_code: string;
  status: string;
  feasibility_status: string;
  coverage_type: string;
  reasons: string[];
  waypoints: Waypoint[];
  planned_distance_km: number;
  planned_duration_min: number;
  estimated_battery_used_pct: number;
  planned_coverage_pct: number;
  current_lat: number;
  current_lon: number;
  current_heading_deg: number;
  current_ground_speed_kmh: number;
  current_battery_pct: number;
  current_waypoint_idx: number;
  current_phase: string;
  achieved_coverage_pct: number;
  wind_speed_kmh: number;
  downwind_bearing_deg: number;
  headwind_kmh: number;
  crosswind_kmh: number;
  trail: number[][];
  simulation_disclaimer: string;
}

export interface DecisionLog {
  id: number;
  mission_id: number | null;
  incident_id: number | null;
  decision: string;
  reason: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface EmergencyTeam {
  id: number;
  team_code: string;
  name: string;
  station_lat: number;
  station_lon: number;
  current_lat: number;
  current_lon: number;
  status: string;
  needs_support: boolean;
  assigned_incident_id: number | null;
  assigned_incident_code: string | null;
  eta_min: number | null;
  updated_at: string;
}

export interface DashboardSummary {
  active_incidents: number;
  confirmed_incidents: number;
  false_alarm_incidents: number;
  threatened_zones: number;
  available_drones: number;
  active_drones: number;
  available_teams: number;
  deployed_teams: number;
  unacknowledged_critical_alerts: number;
  total_suppressed_duplicates: number;
}

export interface HealthResponse {
  status: string;
  database: string;
  postgis_enabled: boolean;
  dataset_zip_present: boolean;
  counts: Record<string, number>;
}
