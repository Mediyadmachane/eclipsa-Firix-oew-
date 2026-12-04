import type {
  AlertLog,
  AlertStats,
  DashboardSummary,
  DecisionLog,
  EmergencyTeam,
  EonetEvent,
  Geofence,
  HealthResponse,
  HeatSource,
  Incident,
  IncidentSnapshot,
  MissionPlanPreview,
  SpreadResponse,
  ThermalDetection,
  Threat,
  UavDepot,
  UavMission,
} from "@/types/oew";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export const WS_BASE =
  process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/api/v1";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return (await res.json()) as T;
}

export const oewApi = {
  health: () => request<HealthResponse>("/health"),
  detections: (limit = 1500) =>
    request<{ total: number; items: ThermalDetection[] }>(`/detections?limit=${limit}`),
  events: (category?: string) =>
    request<{ total: number; items: EonetEvent[] }>(
      `/events?limit=500${category ? `&category=${encodeURIComponent(category)}` : ""}`
    ),
  heatSources: () => request<HeatSource[]>("/heat-sources"),
  incidents: () => request<Incident[]>("/incidents"),
  incidentHistory: (id: number) =>
    request<IncidentSnapshot[]>(`/incidents/${id}/history`),
  incidentSpread: (id: number) => request<SpreadResponse>(`/incidents/${id}/spread`),
  incidentThreats: (id: number) =>
    request<{ incident_id: number; threats: Threat[] }>(`/incidents/${id}/threats`),
  geofences: () => request<Geofence[]>("/geofences"),
  depots: () => request<UavDepot[]>("/depots"),
  alerts: (limit = 100) => request<AlertLog[]>(`/alerts?limit=${limit}`),
  alertStats: () => request<AlertStats>("/alerts/stats"),
  acknowledgeAlert: (id: number) =>
    request<AlertLog>(`/alerts/${id}/acknowledge`, { method: "POST" }),
  resolveAlert: (id: number) =>
    request<AlertLog>(`/alerts/${id}/resolve`, { method: "POST" }),
  evaluateAlerts: () => request<AlertLog[]>("/alerts/evaluate", { method: "POST" }),
  updateLifecycle: (incidentId: number, lifecycle_state: string) =>
    request<Incident>(`/incidents/${incidentId}/lifecycle`, {
      method: "POST",
      body: JSON.stringify({ lifecycle_state }),
    }),
  submitCitizenReport: (incidentId: number, confirms_fire: boolean, note?: string) =>
    request<{
      id: number;
      incident_id: number;
      confirms_fire: boolean;
      citizen_yes_count: number;
      citizen_no_count: number;
      lifecycle_state: string;
    }>(`/incidents/${incidentId}/citizen-report`, {
      method: "POST",
      body: JSON.stringify({ confirms_fire, note }),
    }),
  teams: () => request<EmergencyTeam[]>("/teams"),
  dispatchTeam: (teamId: number, incident_id: number) =>
    request<EmergencyTeam>(`/teams/${teamId}/dispatch`, {
      method: "POST",
      body: JSON.stringify({ incident_id }),
    }),
  updateTeamStatus: (teamId: number, status: string, needs_support?: boolean) =>
    request<EmergencyTeam>(`/teams/${teamId}/status`, {
      method: "POST",
      body: JSON.stringify({ status, needs_support }),
    }),
  dashboardSummary: () => request<DashboardSummary>("/dashboard/summary"),
  runDetectPipeline: () => request<Record<string, number>>("/pipelines/detect", { method: "POST" }),
  planUav: (incident_id: number, depot_id: string) =>
    request<MissionPlanPreview>("/uav/plan", {
      method: "POST",
      body: JSON.stringify({ incident_id, depot_id }),
    }),
  createMission: (incident_id: number, depot_id: string) =>
    request<UavMission>("/uav/missions", {
      method: "POST",
      body: JSON.stringify({ incident_id, depot_id }),
    }),
  missions: () => request<UavMission[]>("/uav/missions"),
  startMission: (id: number) =>
    request<UavMission>(`/uav/missions/${id}/start`, { method: "POST" }),
  abortMission: (id: number) =>
    request<UavMission>(`/uav/missions/${id}/abort`, { method: "POST" }),
  tickMission: (id: number, sim_seconds = 60) =>
    request<UavMission>(`/uav/missions/${id}/tick`, {
      method: "POST",
      body: JSON.stringify({ sim_seconds }),
    }),
  decisions: (missionId?: number) =>
    request<DecisionLog[]>(
      `/uav/decisions${missionId ? `?mission_id=${missionId}` : ""}`
    ),
  injectEvent: (payload: Record<string, unknown>) =>
    request<{
      trigger: string;
      incidents_recomputed: number;
      alerts_sent: number;
      alerts_suppressed: number;
      decisions: DecisionLog[];
    }>("/events/inject", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
};
