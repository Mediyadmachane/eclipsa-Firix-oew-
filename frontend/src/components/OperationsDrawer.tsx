"use client";

import { useEffect, useState } from "react";
import {
  AlertTriangle,
  Battery,
  Bell,
  Check,
  CheckCircle2,
  Compass,
  Cpu,
  FastForward,
  LocateFixed,
  Navigation,
  PanelRightClose,
  Plane,
  Play,
  RotateCcw,
  Sliders,
  Users,
  Wind,
  XCircle,
  Zap,
} from "lucide-react";
import GlassSelect from "@/components/shared/GlassSelect";
import { oewApi } from "@/lib/api";
import { pickNearestAvailableTeam, sortTeamsByIncidentDistance } from "@/lib/geo";
import type {
  AlertLog,
  AlertStats,
  DecisionLog,
  EmergencyTeam,
  Incident,
  MLIncidentFeaturesOut,
  MLPredictResponse,
  MLStatusOut,
  MissionPlanPreview,
  UavDepot,
  UavMission,
} from "@/types/oew";

interface OperationsDrawerProps {
  selectedIncident: Incident | null;
  incidents: Incident[];
  depots: UavDepot[];
  selectedDepotId: string;
  onSelectDepotId: (id: string) => void;
  planPreview: MissionPlanPreview | null;
  activeMission: UavMission | null;
  missionsForIncident: UavMission[];
  decisions: DecisionLog[];
  alerts: AlertLog[];
  alertStats: AlertStats | null;
  teams: EmergencyTeam[];
  busy: boolean;
  onPreviewPlan: () => void;
  onLaunchSimulation: () => Promise<void>;
  onStartMission: (missionId: number) => Promise<void>;
  onTickMission: (missionId: number, simSeconds?: number) => Promise<void>;
  onAbortMission: (missionId: number) => Promise<void>;
  onSelectMission: (missionId: number) => void;
  onInjectEvent: (payload: Record<string, unknown>) => Promise<void>;
  onAcknowledgeAlert: (alertId: number) => Promise<void>;
  onResolveAlert: (alertId: number) => Promise<void>;
  onLocateIncident: (incidentId: number) => Promise<void>;
  onDispatchTeam: (teamId: number, incidentId: number) => Promise<void>;
  onDispatchNearest?: (incidentId: number) => Promise<void>;
  onUpdateTeamStatus: (teamId: number, status: string, needsSupport?: boolean) => Promise<void>;
  onCollapse?: () => void;
}

function approxDistKm(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const r = 6371;
  const p1 = (lat1 * Math.PI) / 180;
  const p2 = (lat2 * Math.PI) / 180;
  const dp = ((lat2 - lat1) * Math.PI) / 180;
  const dl = ((lon2 - lon1) * Math.PI) / 180;
  const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return r * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

export default function OperationsDrawer({
  selectedIncident,
  incidents,
  depots,
  selectedDepotId,
  onSelectDepotId,
  planPreview,
  activeMission,
  missionsForIncident,
  decisions,
  alerts,
  alertStats,
  teams,
  busy,
  onPreviewPlan,
  onLaunchSimulation,
  onStartMission,
  onTickMission,
  onAbortMission,
  onSelectMission,
  onInjectEvent,
  onAcknowledgeAlert,
  onResolveAlert,
  onLocateIncident,
  onDispatchTeam,
  onDispatchNearest,
  onUpdateTeamStatus,
  onCollapse,
}: OperationsDrawerProps) {
  const [tab, setTab] = useState<"uav" | "alerts" | "teams" | "ml" | "inject">("uav");
  const [showSuppressed, setShowSuppressed] = useState(false);

  const [mlStatus, setMlStatus] = useState<MLStatusOut | null>(null);
  const [mlFeatures, setMlFeatures] = useState<MLIncidentFeaturesOut | null>(null);
  const [mlLastPredict, setMlLastPredict] = useState<MLPredictResponse | null>(null);
  const [mlLoading, setMlLoading] = useState(false);
  const [mlError, setMlError] = useState<string | null>(null);

  const loadMlAudit = async (incId: number) => {
    setMlLoading(true);
    setMlError(null);
    try {
      const [st, feat] = await Promise.all([
        oewApi.mlStatus(),
        oewApi.mlIncidentFeatures(incId),
      ]);
      setMlStatus(st);
      setMlFeatures(feat);
    } catch (err) {
      setMlError(err instanceof Error ? err.message : "Failed to load ML diagnostics");
    } finally {
      setMlLoading(false);
    }
  };

  useEffect(() => {
    setMlLastPredict(null);
    if (tab === "ml" && selectedIncident) {
      void loadMlAudit(selectedIncident.id);
    }
  }, [tab, selectedIncident]);

  const handleRunMlPredict = async () => {
    if (!selectedIncident) return;
    setMlLoading(true);
    setMlError(null);
    try {
      const res = await oewApi.mlPredict({
        incident_id: selectedIncident.id,
        stage: selectedIncident.status === "ACTIVE" ? "provisional" : "closed",
        persist: true,
      });
      setMlLastPredict(res);
    } catch (err) {
      setMlError(err instanceof Error ? err.message : "Failed running ML prediction");
    } finally {
      setMlLoading(false);
    }
  };

  const activeDepot = depots.find((d) => d.depot_id === selectedDepotId);

  const [windSpeed, setWindSpeed] = useState("28");
  const [windBearing, setWindBearing] = useState("240");
  const [rtbReserve, setRtbReserve] = useState("20");
  const [maxWind, setMaxWind] = useState("42");
  const [injectStatus, setInjectStatus] = useState<string | null>(null);

  const visibleAlerts = showSuppressed
    ? alerts
    : alerts.filter((a) => a.status === "SENT");

  const handleInjectFlareUp = async () => {
    const baseLat = selectedIncident?.centroid_lat ?? 36.66;
    const baseLon = selectedIncident?.centroid_lon ?? 4.24;
    setInjectStatus("Injecting synthetic flare-up...");
    await onInjectEvent({
      synthetic_detections: [
        { lat: baseLat + 0.015, lon: baseLon + 0.015, frp_mw: 155 },
        { lat: baseLat + 0.02, lon: baseLon + 0.018, frp_mw: 180 },
        { lat: baseLat - 0.012, lon: baseLon + 0.016, frp_mw: 130 },
      ],
    });
    setInjectStatus("Flare-up injected & pipeline adapted.");
  };

  const handleInjectWind = async (spd: number, brg: number) => {
    setInjectStatus(`Applying wind override (${spd} km/h @ ${brg}°)...`);
    await onInjectEvent({
      wind_override: {
        lat: selectedIncident?.centroid_lat ?? 36.66,
        lon: selectedIncident?.centroid_lon ?? 4.24,
        wind_speed_kmh: spd,
        wind_bearing_deg: brg,
      },
    });
    setInjectStatus(`Wind override (${spd} km/h) applied & missions re-evaluated.`);
  };

  const handleUpdateDepot = async () => {
    if (!selectedDepotId) return;
    setInjectStatus("Updating depot limits...");
    await onInjectEvent({
      depot_update: {
        depot_id: selectedDepotId,
        max_safe_wind_kmh: Number(maxWind),
        mandatory_rtb_reserve_pct: Number(rtbReserve),
      },
    });
    setInjectStatus("Depot limits updated & missions re-evaluated.");
  };

  return (
    <aside className="w-96 h-full oew-glass-card rounded-2xl flex flex-col overflow-hidden pointer-events-auto text-slate-900 dark:text-white">
      {/* Segmented Tab Bar + Collapse Button */}
      <div className="p-2 border-b border-slate-200/80 dark:border-white/10 flex items-center gap-1.5">
        {onCollapse && (
          <button
            type="button"
            onClick={onCollapse}
            title="Hide right panel"
            className="px-2 py-1.5 rounded-lg text-[11px] font-semibold text-slate-600 hover:bg-slate-200/70 dark:text-slate-200 dark:hover:bg-white/10 shrink-0 flex items-center gap-1"
          >
            <PanelRightClose className="w-3.5 h-3.5" />
            Hide
          </button>
        )}
        <div className="flex-1 grid grid-cols-5 gap-1 rounded-xl bg-slate-100/80 dark:bg-white/5 p-1 text-[10px] font-semibold">
          <button
            onClick={() => setTab("uav")}
            className={`py-1.5 rounded-lg flex items-center justify-center gap-1 transition ${
              tab === "uav"
                ? "bg-slate-900 text-white dark:bg-white dark:text-slate-950 shadow-sm"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            }`}
          >
            <Plane className="w-3 h-3" /> UAV
          </button>
          <button
            onClick={() => setTab("alerts")}
            className={`py-1.5 rounded-lg flex items-center justify-center gap-1 transition ${
              tab === "alerts"
                ? "bg-slate-900 text-white dark:bg-white dark:text-slate-950 shadow-sm"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            }`}
          >
            <Bell className="w-3 h-3" /> {alertStats?.sent ?? 0}
          </button>
          <button
            onClick={() => setTab("teams")}
            className={`py-1.5 rounded-lg flex items-center justify-center gap-1 transition ${
              tab === "teams"
                ? "bg-slate-900 text-white dark:bg-white dark:text-slate-950 shadow-sm"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            }`}
          >
            <Users className="w-3 h-3" /> {teams.length}
          </button>
          <button
            onClick={() => setTab("ml")}
            className={`py-1.5 rounded-lg flex items-center justify-center gap-1 transition ${
              tab === "ml"
                ? "bg-slate-900 text-white dark:bg-white dark:text-slate-950 shadow-sm"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            }`}
          >
            <Cpu className="w-3 h-3" /> ML
          </button>
          <button
            onClick={() => setTab("inject")}
            className={`py-1.5 rounded-lg flex items-center justify-center gap-1 transition ${
              tab === "inject"
                ? "bg-slate-900 text-white dark:bg-white dark:text-slate-950 shadow-sm"
                : "text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
            }`}
          >
            <Zap className="w-3 h-3" /> Sim
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto oew-no-scrollbar">
        {/* Tab 1: UAV Flight Planning & Live Simulation */}
        {tab === "uav" && (
          <div className="p-4 space-y-3 text-xs">
          <div className="oew-glass-sub rounded-xl px-3 py-2 text-[11px] text-slate-600 dark:text-slate-300 flex items-center justify-between gap-2">
            <span>UAV RECON (SIMULATED) — Wind triangle, RTB reserve &amp; live telemetry.</span>
          </div>

          <div className="space-y-1.5">
            <label className="block text-[11px] text-slate-500 dark:text-slate-400">
              Launch Depot
            </label>
            <GlassSelect
              value={selectedDepotId}
              onChange={onSelectDepotId}
              aria-label="Launch Depot"
              className="w-full rounded-xl"
              options={depots.map((d) => {
                const dist = selectedIncident
                  ? ` (${approxDistKm(d.latitude, d.longitude, selectedIncident.centroid_lat, selectedIncident.centroid_lon).toFixed(0)} km)`
                  : "";
                return {
                  value: d.depot_id,
                  label: `${d.depot_id} — ${d.name}${dist}`,
                };
              })}
            />
          </div>

          {activeDepot && (
            <div className="grid grid-cols-3 gap-1.5 text-[10px]">
              <div className="oew-glass-sub rounded-xl px-2.5 py-1.5">
                <div className="text-slate-500 dark:text-slate-400">Max Wind</div>
                <div className="font-semibold text-slate-900 dark:text-white">
                  {activeDepot.max_safe_wind_kmh} km/h
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl px-2.5 py-1.5">
                <div className="text-slate-500 dark:text-slate-400">Battery</div>
                <div className="font-semibold text-slate-900 dark:text-white">
                  {activeDepot.max_battery_min} min
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl px-2.5 py-1.5">
                <div className="text-slate-500 dark:text-slate-400">RTB Reserve</div>
                <div className="font-semibold text-slate-900 dark:text-white">
                  {activeDepot.mandatory_rtb_reserve_pct}%
                </div>
              </div>
            </div>
          )}

          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              disabled={!selectedIncident || !selectedDepotId || busy}
              onClick={onPreviewPlan}
              className="px-2.5 py-2 rounded-xl oew-glass-sub hover:bg-white/80 dark:hover:bg-white/15 disabled:opacity-40 font-semibold flex items-center justify-center gap-1.5"
            >
              <Navigation className="w-3.5 h-3.5" /> Check Plan
            </button>
            <button
              type="button"
              disabled={!selectedIncident || !selectedDepotId || busy}
              onClick={() => void onLaunchSimulation()}
              className="px-2.5 py-2 rounded-xl bg-slate-900 text-white dark:bg-white dark:text-slate-950 hover:opacity-90 disabled:opacity-40 font-semibold flex items-center justify-center gap-1.5"
            >
              <Play className="w-3.5 h-3.5" /> Launch Flight
            </button>
          </div>

          {planPreview && (
            <div
              className={`p-3 rounded-xl border space-y-2 ${
                planPreview.feasible
                  ? "bg-emerald-500/10 border-emerald-500/30"
                  : "bg-red-500/10 border-red-500/30"
              }`}
            >
              <div className="flex items-center justify-between gap-2 font-bold">
                <span
                  className={`flex items-center gap-1.5 ${
                    planPreview.feasible
                      ? "text-emerald-700 dark:text-emerald-300"
                      : "text-red-700 dark:text-red-300"
                  }`}
                >
                  {planPreview.feasible ? (
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                  ) : (
                    <XCircle className="w-4 h-4 shrink-0" />
                  )}
                  {planPreview.feasible ? "Flight Possible" : "Flight Not Possible"}
                </span>
                <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-900 text-white dark:bg-white dark:text-slate-950">
                  {planPreview.feasibility_status}
                </span>
              </div>

              <div className="text-[11px] text-slate-600 dark:text-slate-300">
                {planPreview.reasons.join(" ")}
              </div>

              {planPreview.feasible && (
                <>
                  <div className="grid grid-cols-3 gap-2 pt-1 border-t border-emerald-500/20 text-[11px]">
                    <div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Distance
                      </div>
                      <div className="font-semibold text-slate-900 dark:text-white">
                        {planPreview.planned_distance_km.toFixed(1)} km
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Duration
                      </div>
                      <div className="font-semibold text-slate-900 dark:text-white">
                        {planPreview.planned_duration_min.toFixed(1)} min
                      </div>
                    </div>
                    <div>
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Coverage
                      </div>
                      <div className="font-semibold text-slate-900 dark:text-white">
                        {planPreview.planned_coverage_pct.toFixed(0)}%
                      </div>
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void onLaunchSimulation()}
                    className="w-full py-1.5 rounded-xl bg-emerald-600 text-white hover:bg-emerald-500 disabled:opacity-40 font-semibold flex items-center justify-center gap-1.5"
                  >
                    <Play className="w-3.5 h-3.5" /> Start Simulated Mission
                  </button>
                </>
              )}
            </div>
          )}

          {missionsForIncident.length > 1 && (
            <div className="space-y-1">
              <label className="block text-[10px] text-slate-500 dark:text-slate-400">
                Mission History ({missionsForIncident.length})
              </label>
              <GlassSelect
                value={activeMission ? String(activeMission.id) : ""}
                onChange={(val) => onSelectMission(Number(val))}
                aria-label="Select UAV Mission"
                className="w-full rounded-xl"
                options={missionsForIncident.map((m) => ({
                  value: String(m.id),
                  label: `${m.mission_code} — ${m.status} (${m.current_battery_pct.toFixed(0)}%)`,
                }))}
              />
            </div>
          )}

          {activeMission ? (
            <div className="oew-glass-sub rounded-xl p-3 space-y-2.5 border border-sky-500/30">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <div className="font-bold text-slate-900 dark:text-white">
                    {activeMission.mission_code}
                  </div>
                  <div className="text-[10px] text-slate-500 dark:text-slate-400">
                    {activeMission.depot_code} &bull; {activeMission.coverage_type} ({activeMission.waypoints.length} wps)
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  <span className="px-1.5 py-0.5 rounded-full text-[9px] font-semibold bg-sky-500/15 text-sky-700 dark:text-sky-300">
                    SIMULATED
                  </span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                      activeMission.status === "ACTIVE"
                        ? "bg-emerald-600 text-white"
                        : activeMission.status === "RETURNING"
                          ? "bg-amber-600 text-white"
                          : activeMission.status === "NO_GO" || activeMission.status === "GROUNDED"
                            ? "bg-red-600 text-white"
                            : "bg-slate-900 text-white dark:bg-white dark:text-slate-950"
                    }`}
                  >
                    {activeMission.status}
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                <div className="rounded-lg bg-white/50 dark:bg-black/25 px-2 py-1.5">
                  <div className="text-[10px] text-slate-500 dark:text-slate-400">Phase</div>
                  <div className="font-semibold">{activeMission.current_phase}</div>
                </div>
                <div className="rounded-lg bg-white/50 dark:bg-black/25 px-2 py-1.5">
                  <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
                    <Battery className="w-3 h-3" /> Battery
                  </div>
                  <div
                    className={`font-semibold ${
                      activeMission.current_battery_pct <= 28
                        ? "text-amber-600 dark:text-amber-300"
                        : "text-emerald-700 dark:text-emerald-300"
                    }`}
                  >
                    {activeMission.current_battery_pct.toFixed(1)}%
                  </div>
                </div>
                <div className="rounded-lg bg-white/50 dark:bg-black/25 px-2 py-1.5">
                  <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
                    <Compass className="w-3 h-3" /> Speed / Hdg
                  </div>
                  <div className="font-semibold">
                    {activeMission.current_ground_speed_kmh.toFixed(1)} km/h &bull;{" "}
                    {activeMission.current_heading_deg.toFixed(0)}°
                  </div>
                </div>
                <div className="rounded-lg bg-white/50 dark:bg-black/25 px-2 py-1.5">
                  <div className="text-[10px] text-slate-500 dark:text-slate-400">
                    Scan Coverage
                  </div>
                  <div className="font-semibold">
                    {activeMission.achieved_coverage_pct.toFixed(0)}% /{" "}
                    {activeMission.planned_coverage_pct.toFixed(0)}%
                  </div>
                </div>
              </div>

              <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center justify-between">
                <span>
                  Wind: {activeMission.wind_speed_kmh.toFixed(1)} km/h (Head{" "}
                  {activeMission.headwind_kmh.toFixed(1)} / Cross{" "}
                  {activeMission.crosswind_kmh.toFixed(1)})
                </span>
                <span>
                  WP {Math.min(activeMission.current_waypoint_idx, activeMission.waypoints.length)}/
                  {activeMission.waypoints.length}
                </span>
              </div>

              {activeMission.status === "PLANNED" && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void onStartMission(activeMission.id)}
                  className="w-full py-1.5 rounded-xl bg-emerald-600 text-white hover:bg-emerald-500 disabled:opacity-40 font-semibold flex items-center justify-center gap-1.5"
                >
                  <Play className="w-3.5 h-3.5" /> Start Simulation
                </button>
              )}

              {(activeMission.status === "ACTIVE" || activeMission.status === "RETURNING") && (
                <div className="space-y-1.5">
                  <div className="text-[10px] text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5 font-medium">
                    <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
                    Live telemetry advancing every 2s (60x sim speed)
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onTickMission(activeMission.id, 120)}
                      className="py-1.5 px-2 rounded-xl bg-sky-600 text-white hover:bg-sky-500 disabled:opacity-40 font-semibold flex items-center justify-center gap-1"
                    >
                      <FastForward className="w-3.5 h-3.5" /> Step +2m
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void onAbortMission(activeMission.id)}
                      className="py-1.5 px-2 rounded-xl bg-red-600 text-white hover:bg-red-500 disabled:opacity-40 font-semibold flex items-center justify-center gap-1"
                    >
                      <RotateCcw className="w-3.5 h-3.5" /> Abort / RTB
                    </button>
                  </div>
                </div>
              )}

              {activeMission.reasons.length > 0 && (
                <div className="text-[10px] text-slate-600 dark:text-slate-300 border-t border-slate-200/70 dark:border-white/10 pt-1.5">
                  {activeMission.reasons.join(" ")}
                </div>
              )}
            </div>
          ) : (
            <div className="oew-glass-sub rounded-xl p-3 text-[11px] text-slate-500 dark:text-slate-400">
              Select a launch depot and click{" "}
              <strong className="text-slate-700 dark:text-slate-200">Check Plan</strong> or{" "}
              <strong className="text-slate-700 dark:text-slate-200">Launch Flight</strong> to
              simulate wind-corrected UAV reconnaissance.
            </div>
          )}

          {decisions.length > 0 && (
            <div className="space-y-1.5 pt-1">
              <div className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400">
                UAV Decision Log
              </div>
              <div className="space-y-1.5 max-h-40 overflow-y-auto oew-no-scrollbar">
                {decisions.slice(0, 6).map((d) => (
                  <div
                    key={d.id}
                    className="oew-glass-sub rounded-lg px-2.5 py-1.5 text-[10px] space-y-0.5"
                  >
                    <div className="flex items-center justify-between font-bold">
                      <span
                        className={
                          d.decision === "ABORT_AND_RETURN" ||
                          d.decision === "GROUND" ||
                          d.decision === "NO_GO"
                            ? "text-red-600 dark:text-red-300"
                            : d.decision === "REROUTE"
                              ? "text-amber-600 dark:text-amber-300"
                              : "text-emerald-700 dark:text-emerald-300"
                        }
                      >
                        {d.decision}
                      </span>
                      <span className="text-slate-400 font-normal">#{d.id}</span>
                    </div>
                    <div className="text-slate-600 dark:text-slate-300">{d.reason}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
        )}

      {/* Tab 2: Smart Alerts */}
      {tab === "alerts" && (
        <div className="p-4 space-y-3 text-xs">
          {alertStats && (
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="oew-glass-sub rounded-xl p-2">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">Sent</div>
                <div className="text-sm font-bold text-amber-600 dark:text-amber-300">
                  {alertStats.sent}
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-2">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">Suppressed</div>
                <div className="text-sm font-bold text-sky-700 dark:text-sky-300">
                  {alertStats.suppressed}
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-2">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">Dedup Rate</div>
                <div className="text-sm font-bold text-emerald-700 dark:text-emerald-300">
                  {alertStats.suppression_rate_pct.toFixed(0)}%
                </div>
              </div>
            </div>
          )}

          <label className="flex items-center gap-2 text-[11px] text-slate-600 dark:text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={showSuppressed}
              onChange={(e) => setShowSuppressed(e.target.checked)}
              className="rounded border-slate-300 dark:border-white/20"
            />
            Show suppressed duplicate alerts ({alertStats?.suppressed ?? 0})
          </label>

          <div className="space-y-2">
            {visibleAlerts.length === 0 ? (
              <div className="text-slate-500 dark:text-slate-400">No alerts recorded.</div>
            ) : (
              visibleAlerts.map((a) => {
                const alertIncident = incidents.find((i) => i.id === a.incident_id);
                const nearestAvail = pickNearestAvailableTeam(teams, alertIncident);
                return (
                  <div
                    key={a.id}
                    className={`p-2.5 rounded-xl border text-[11px] space-y-1.5 ${
                      a.resolved
                        ? "oew-glass-sub opacity-60"
                        : a.status === "SUPPRESSED"
                          ? "oew-glass-sub"
                          : a.alert_type === "GEOFENCE_THREAT" ||
                              a.alert_type === "SUPPORT_REQUEST"
                            ? "bg-red-500/10 border-red-500/30"
                            : "bg-amber-500/10 border-amber-500/30"
                    }`}
                  >
                    <div className="flex items-center justify-between font-bold gap-1">
                      <span>
                        {a.alert_type} • {a.incident_code}
                      </span>
                      <div className="flex items-center gap-1">
                        {a.status === "SENT" && a.suppressed_count > 0 && (
                          <span className="px-1.5 py-0.5 rounded-full text-[9px] bg-sky-500/15 text-sky-700 dark:text-sky-300">
                            {a.suppressed_count} dup
                          </span>
                        )}
                        <span className="px-1.5 py-0.5 rounded-full text-[9px] bg-slate-900 text-white dark:bg-white dark:text-slate-950">
                          {a.resolved ? "RESOLVED" : a.acknowledged ? "ACK" : a.status}
                        </span>
                      </div>
                    </div>
                    <div>{a.message}</div>
                    {a.suppression_reason && (
                      <div className="text-[10px] text-sky-700 dark:text-sky-300">
                        Suppressed: {a.suppression_reason}
                      </div>
                    )}
                    {a.status === "SENT" && (
                      <div className="flex flex-wrap gap-1 pt-1">
                        <button
                          disabled={busy}
                          onClick={() => void onLocateIncident(a.incident_id)}
                          className="px-2 py-0.5 rounded-lg oew-glass-sub text-[10px] flex items-center gap-1"
                        >
                          <LocateFixed className="w-3 h-3 text-sky-500" /> Locate
                        </button>
                        {!a.acknowledged && (
                          <button
                            disabled={busy}
                            onClick={() => void onAcknowledgeAlert(a.id)}
                            className="px-2 py-0.5 rounded-lg bg-slate-900 text-white dark:bg-white dark:text-slate-950 text-[10px] flex items-center gap-1 font-semibold"
                          >
                            <Check className="w-3 h-3" /> Ack
                          </button>
                        )}
                        {!a.resolved && (
                          <button
                            disabled={busy}
                            onClick={() => void onResolveAlert(a.id)}
                            className="px-2 py-0.5 rounded-lg bg-emerald-600 text-white text-[10px] font-semibold"
                          >
                            Resolve
                          </button>
                        )}
                        {nearestAvail && !a.resolved && (
                          <button
                            disabled={busy}
                            onClick={() => void onDispatchTeam(nearestAvail.team.id, a.incident_id)}
                            className="px-2 py-0.5 rounded-lg bg-orange-600 text-white text-[10px] font-semibold"
                          >
                            Dispatch {nearestAvail.team.team_code}
                            {nearestAvail.distanceKm !== null
                              ? ` (~${nearestAvail.distanceKm.toFixed(0)} km)`
                              : ""}
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}

      {/* Tab 3: Ground Emergency Teams */}
      {tab === "teams" && (() => {
        const rankedTeams = sortTeamsByIncidentDistance(teams, selectedIncident);
        const nearestAvail = pickNearestAvailableTeam(teams, selectedIncident);
        const nearestTeamId = rankedTeams[0]?.team.id ?? null;
        return (
          <div className="p-4 space-y-3 text-xs">
            <div className="bg-sky-500/10 border border-sky-500/30 rounded-xl px-3 py-2 text-[11px] text-sky-900 dark:text-sky-200 space-y-1.5">
              <div>
                Ground Emergency Teams select the shortest OpenStreetMap driving road to each
                incident&apos;s nearest road access point.
              </div>
              {selectedIncident && nearestAvail && (
                <button
                  disabled={busy}
                  onClick={() =>
                    void (onDispatchNearest
                      ? onDispatchNearest(selectedIncident.id)
                      : onDispatchTeam(nearestAvail.team.id, selectedIncident.id))
                  }
                  className="w-full px-2.5 py-1.5 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-[11px] font-semibold transition"
                >
                  Dispatch Nearest Unit: {nearestAvail.team.team_code}
                  {nearestAvail.distanceKm !== null
                    ? ` (~${nearestAvail.distanceKm.toFixed(1)} km)`
                    : ""}{" "}
                  → {selectedIncident.incident_code}
                </button>
              )}
            </div>

            {rankedTeams.length === 0 ? (
              <div className="text-slate-500 dark:text-slate-400">
                No emergency teams registered.
              </div>
            ) : (
              rankedTeams.map(({ team: tm, distanceKm }) => {
                const targetInc =
                  incidents.find((i) => i.id === tm.assigned_incident_id) ?? selectedIncident;
                const isNearest = selectedIncident !== null && tm.id === nearestTeamId;
                return (
                  <div
                    key={tm.id}
                    className={`p-3 rounded-xl border space-y-2 ${
                      tm.needs_support
                        ? "bg-red-500/10 border-red-500/40"
                        : "oew-glass-sub"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <div className="font-bold flex items-center gap-1.5">
                          <span>{tm.team_code}</span>
                          {isNearest && (
                            <span className="px-1.5 py-0.5 rounded-full text-[9px] font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30">
                              Nearest
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-500 dark:text-slate-400">
                          {tm.name}
                          {selectedIncident && distanceKm !== null
                            ? ` • ~${distanceKm.toFixed(1)} km to ${selectedIncident.incident_code}`
                            : ""}
                        </div>
                      </div>
                      <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-slate-900 text-white dark:bg-white dark:text-slate-950">
                        {tm.status}
                      </span>
                    </div>

                    {tm.assigned_incident_code && (
                      <div className="text-[11px] text-sky-700 dark:text-sky-300 space-y-0.5">
                        <div className="flex items-center justify-between gap-2">
                          <span>Assigned: {tm.assigned_incident_code}</span>
                          <span>
                            {tm.route_distance_km != null ? `${tm.route_distance_km.toFixed(1)} km` : ""}
                            {tm.route_distance_km != null && tm.eta_min !== null ? " • " : ""}
                            {tm.eta_min !== null ? `ETA ${tm.eta_min.toFixed(0)} min` : ""}
                          </span>
                        </div>
                        {tm.route_steps && tm.route_steps.length > 0 && (
                          <div className="text-[10px] text-slate-500 dark:text-slate-400 truncate">
                            Route: {tm.route_steps[0].instruction}
                          </div>
                        )}
                      </div>
                    )}

                    {tm.needs_support && (
                      <div className="text-[10px] font-semibold text-red-600 dark:text-red-300 flex items-center gap-1">
                        <AlertTriangle className="w-3 h-3" /> REINFORCEMENT REQUESTED
                      </div>
                    )}

                    <div className="flex flex-wrap gap-1.5">
                      {tm.status === "AVAILABLE" && selectedIncident && (
                        <button
                          disabled={busy}
                          onClick={() => void onDispatchTeam(tm.id, selectedIncident.id)}
                          className="px-2.5 py-1 rounded-xl bg-slate-900 text-white dark:bg-white dark:text-slate-950 text-[11px] font-semibold"
                        >
                          Dispatch to {selectedIncident.incident_code}
                        </button>
                      )}
                      {tm.status === "EN_ROUTE" && (
                        <button
                          disabled={busy}
                          onClick={() => void onUpdateTeamStatus(tm.id, "ON_SCENE")}
                          className="px-2.5 py-1 rounded-xl bg-amber-600 text-white text-[11px] font-semibold"
                        >
                          Mark On Scene
                        </button>
                      )}
                      {(tm.status === "EN_ROUTE" || tm.status === "ON_SCENE") && (
                        <>
                          <button
                            disabled={busy}
                            onClick={() => void onUpdateTeamStatus(tm.id, "CONTAINED")}
                            className="px-2.5 py-1 rounded-xl bg-emerald-600 text-white text-[11px] font-semibold"
                          >
                            Contained
                          </button>
                          <button
                            disabled={busy || tm.needs_support}
                            onClick={() => void onUpdateTeamStatus(tm.id, tm.status, true)}
                            className="px-2.5 py-1 rounded-xl bg-red-600 disabled:opacity-40 text-white text-[11px] font-semibold"
                          >
                            Needs Support
                          </button>
                        </>
                      )}
                      {tm.status !== "AVAILABLE" && (
                        <button
                          disabled={busy}
                          onClick={() => void onUpdateTeamStatus(tm.id, "AVAILABLE", false)}
                          className="px-2.5 py-1 rounded-xl bg-slate-200 text-slate-800 dark:bg-white/10 dark:text-white text-[11px]"
                        >
                          Stand Down
                        </button>
                      )}
                      {targetInc && (
                        <button
                          disabled={busy}
                          onClick={() => void onLocateIncident(targetInc.id)}
                          className="px-2 py-1 rounded-xl border border-slate-300 dark:border-white/15 text-[11px]"
                        >
                          Locate
                        </button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        );
      })()}

      {/* Tab 4: ML Feature Extraction & Inference Audit */}
      {tab === "ml" && (
        <div className="p-4 space-y-3 text-xs">
          <div className="oew-glass-sub rounded-xl px-3 py-2 text-[11px] text-slate-600 dark:text-slate-300 flex items-center justify-between gap-2">
            <span>
              ML Engine (<code>{mlStatus?.schema_version ?? "cluster-close-v1"}</code>)
            </span>
            <span
              className={`px-2 py-0.5 rounded-full text-[9px] font-bold ${
                mlStatus?.model_loaded
                  ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                  : "bg-amber-500/20 text-amber-700 dark:text-amber-300"
              }`}
            >
              {mlStatus?.model_loaded ? "ONNX ACTIVE" : "NOT TRAINED"}
            </span>
          </div>

          {!selectedIncident ? (
            <div className="text-slate-500 dark:text-slate-400">
              Select an incident on the map to inspect ML features and observation-support scoring.
            </div>
          ) : (
            <>
              <div className="flex items-center justify-between gap-2">
                <div className="font-bold text-slate-900 dark:text-white">
                  {selectedIncident.incident_code} Audit
                </div>
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    disabled={mlLoading}
                    onClick={() => void loadMlAudit(selectedIncident.id)}
                    className="px-2.5 py-1 rounded-xl oew-glass-sub hover:opacity-90 text-[11px] font-semibold"
                  >
                    {mlLoading ? "Loading..." : "Refresh"}
                  </button>
                  <button
                    type="button"
                    disabled={mlLoading}
                    onClick={() => void handleRunMlPredict()}
                    className="px-2.5 py-1 rounded-xl bg-slate-900 text-white dark:bg-white dark:text-slate-950 text-[11px] font-semibold"
                  >
                    Run &amp; Save Score
                  </button>
                </div>
              </div>

              {mlError && (
                <div className="rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-[11px] text-red-700 dark:text-red-200">
                  {mlError}
                </div>
              )}

              {mlFeatures && (
                <>
                  <div className="oew-glass-sub rounded-xl p-3 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold">Observation Support Score</span>
                      <span className="text-sm font-bold text-sky-700 dark:text-sky-300">
                        {mlFeatures.prototype.score}/100
                      </span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-200 dark:bg-white/10 overflow-hidden">
                      <div
                        className="h-full bg-sky-500 rounded-full"
                        style={{
                          width: `${Math.min(100, Math.max(0, mlFeatures.prototype.score))}%`,
                        }}
                      />
                    </div>
                    <div className="grid grid-cols-3 gap-1.5 text-[10px] text-slate-600 dark:text-slate-300">
                      <div>Det: {mlFeatures.prototype.score_components.detections ?? 0}/40</div>
                      <div>Passes: {mlFeatures.prototype.score_components.observation_times ?? 0}/30</div>
                      <div>Span: {mlFeatures.prototype.score_components.observed_duration ?? 0}/30</div>
                    </div>
                    <p className="text-[10px] text-slate-500 dark:text-slate-400 leading-relaxed">
                      {mlFeatures.prototype.explanation}
                    </p>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-[11px]">
                    <div className="oew-glass-sub rounded-xl px-2.5 py-2">
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Detections / Extent
                      </div>
                      <div className="font-bold">
                        {mlFeatures.thermal.detection_count} pts •{" "}
                        {mlFeatures.thermal.extent_diagonal_km.toFixed(1)} km
                      </div>
                    </div>
                    <div className="oew-glass-sub rounded-xl px-2.5 py-2">
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Mean / Max FRP
                      </div>
                      <div className="font-bold">
                        {mlFeatures.thermal.mean_frp_mw?.toFixed(1) ?? "—"} /{" "}
                        {mlFeatures.thermal.max_frp_mw?.toFixed(1) ?? "—"} MW
                      </div>
                    </div>
                    <div className="oew-glass-sub rounded-xl px-2.5 py-2">
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Wind &amp; Dryness
                      </div>
                      <div className="font-bold">
                        {mlFeatures.environment.wind_speed_kmh?.toFixed(1) ?? "—"} km/h •{" "}
                        {mlFeatures.environment.fuel_dryness_index?.toFixed(2) ?? "—"}
                      </div>
                    </div>
                    <div className="oew-glass-sub rounded-xl px-2.5 py-2">
                      <div className="text-[10px] text-slate-500 dark:text-slate-400">
                        Protected / Industrial
                      </div>
                      <div className="font-bold">
                        {mlFeatures.geography.intersected_zone_count ?? 0} zones •{" "}
                        {mlFeatures.geography.nearest_industrial_site_km != null
                          ? `${mlFeatures.geography.nearest_industrial_site_km.toFixed(1)} km ind`
                          : "no near flare"}
                      </div>
                    </div>
                  </div>

                  {mlLastPredict && (
                    <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 px-3 py-2 text-[11px] space-y-0.5 text-sky-900 dark:text-sky-100">
                      <div className="font-semibold">
                        Logged Prediction #{mlLastPredict.prediction_id ?? "—"} (
                        {mlLastPredict.latency_ms.toFixed(2)} ms)
                      </div>
                      <div className="text-[10px]">
                        ONNX Status: <strong>{mlLastPredict.classification.status}</strong> •{" "}
                        Support: <strong>{mlLastPredict.prototype.score}/100</strong>
                      </div>
                    </div>
                  )}
                </>
              )}
            </>
          )}
        </div>
      )}

      {/* Tab 5: Scenario Injector */}
      {tab === "inject" && (
        <div className="p-4 space-y-4 text-xs">
          <div className="bg-emerald-500/10 border border-emerald-500/30 rounded-xl p-2.5 text-[11px] text-emerald-800 dark:text-emerald-200">
            Inject live events to trigger instant recomputation of footprints, spread cones,
            alerts, and UAV CONTINUE / REROUTE / ABORT / GROUND decisions.
          </div>

          <button
            disabled={busy}
            onClick={handleInjectFlareUp}
            className="w-full py-2 px-3 rounded-xl bg-slate-900 text-white dark:bg-white dark:text-slate-950 hover:opacity-90 disabled:opacity-40 font-semibold flex items-center justify-center gap-1.5"
          >
            <Zap className="w-3.5 h-3.5" /> Inject Synthetic Flare-Up (+3 Detections)
          </button>

          <div className="space-y-2 border-t border-slate-200/80 dark:border-white/10 pt-3">
            <div className="font-semibold flex items-center gap-1.5">
              <Wind className="w-3.5 h-3.5 text-sky-500" /> Wind Vector Override
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[10px] text-slate-500 dark:text-slate-400">
                  Speed (km/h)
                </label>
                <input
                  type="number"
                  value={windSpeed}
                  onChange={(e) => setWindSpeed(e.target.value)}
                  className="w-full mt-0.5 oew-glass-sub rounded-xl px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="text-[10px] text-slate-500 dark:text-slate-400">
                  From Bearing (°)
                </label>
                <input
                  type="number"
                  value={windBearing}
                  onChange={(e) => setWindBearing(e.target.value)}
                  className="w-full mt-0.5 oew-glass-sub rounded-xl px-2.5 py-1.5"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button
                disabled={busy}
                onClick={() => handleInjectWind(Number(windSpeed), Number(windBearing))}
                className="py-1.5 px-2 rounded-xl bg-slate-900 text-white dark:bg-white dark:text-slate-950 font-semibold"
              >
                Apply Wind
              </button>
              <button
                disabled={busy}
                onClick={() => handleInjectWind(52, 260)}
                className="py-1.5 px-2 rounded-xl bg-red-600 text-white font-semibold"
              >
                Storm (52 km/h)
              </button>
            </div>
          </div>

          <div className="space-y-2 border-t border-slate-200/80 dark:border-white/10 pt-3">
            <div className="font-semibold flex items-center gap-1.5">
              <Sliders className="w-3.5 h-3.5 text-amber-500" /> Depot Operational Limits
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[10px] text-slate-500 dark:text-slate-400">
                  Max Safe Wind (km/h)
                </label>
                <input
                  type="number"
                  value={maxWind}
                  onChange={(e) => setMaxWind(e.target.value)}
                  className="w-full mt-0.5 oew-glass-sub rounded-xl px-2.5 py-1.5"
                />
              </div>
              <div>
                <label className="text-[10px] text-slate-500 dark:text-slate-400">
                  RTB Reserve (%)
                </label>
                <input
                  type="number"
                  value={rtbReserve}
                  onChange={(e) => setRtbReserve(e.target.value)}
                  className="w-full mt-0.5 oew-glass-sub rounded-xl px-2.5 py-1.5"
                />
              </div>
            </div>
            <button
              disabled={busy}
              onClick={handleUpdateDepot}
              className="w-full py-1.5 px-3 rounded-xl oew-glass-sub hover:opacity-90 font-semibold"
            >
              Update Depot Policy
            </button>
          </div>

          {injectStatus && (
            <div className="text-[11px] bg-sky-500/10 border border-sky-500/30 rounded-xl px-2.5 py-1.5 text-sky-800 dark:text-sky-200">
              {injectStatus}
            </div>
          )}
        </div>
      )}
      </div>
    </aside>
  );
}
