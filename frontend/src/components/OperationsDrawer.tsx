"use client";

import { useState } from "react";
import { Bell, Navigation, Plane, Play, RotateCcw, Sliders, Wind, Zap } from "lucide-react";
import type {
  AlertLog,
  AlertStats,
  DecisionLog,
  Incident,
  MissionPlanPreview,
  UavDepot,
  UavMission,
} from "@/types/oew";

interface OperationsDrawerProps {
  selectedIncident: Incident | null;
  depots: UavDepot[];
  selectedDepotId: string;
  onSelectDepotId: (id: string) => void;
  planPreview: MissionPlanPreview | null;
  activeMission: UavMission | null;
  alerts: AlertLog[];
  alertStats: AlertStats | null;
  decisions: DecisionLog[];
  busy: boolean;
  onPreviewPlan: () => void;
  onLaunchMission: () => void;
  onTickMission: (seconds: number) => void;
  onAbortMission: () => void;
  onInjectEvent: (payload: Record<string, unknown>) => Promise<void>;
}

export default function OperationsDrawer({
  selectedIncident,
  depots,
  selectedDepotId,
  onSelectDepotId,
  planPreview,
  activeMission,
  alerts,
  alertStats,
  decisions,
  busy,
  onPreviewPlan,
  onLaunchMission,
  onTickMission,
  onAbortMission,
  onInjectEvent,
}: OperationsDrawerProps) {
  const [tab, setTab] = useState<"uav" | "alerts" | "inject">("uav");
  const [showSuppressed, setShowSuppressed] = useState(false);

  // Scenario injector form state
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
    <aside className="w-96 bg-gray-900/90 backdrop-blur-md border border-gray-800 rounded-xl shadow-2xl flex flex-col overflow-hidden pointer-events-auto">
      {/* Tabs */}
      <div className="grid grid-cols-3 border-b border-gray-800 text-xs font-semibold">
        <button
          onClick={() => setTab("uav")}
          className={`py-2.5 flex items-center justify-center gap-1.5 border-b-2 transition-colors ${
            tab === "uav"
              ? "border-sky-400 text-sky-300 bg-sky-500/10"
              : "border-transparent text-gray-400 hover:text-gray-200"
          }`}
        >
          <Plane className="w-3.5 h-3.5" /> UAV Sim
        </button>
        <button
          onClick={() => setTab("alerts")}
          className={`py-2.5 flex items-center justify-center gap-1.5 border-b-2 transition-colors ${
            tab === "alerts"
              ? "border-amber-400 text-amber-300 bg-amber-500/10"
              : "border-transparent text-gray-400 hover:text-gray-200"
          }`}
        >
          <Bell className="w-3.5 h-3.5" /> Alerts ({alertStats?.sent ?? 0})
        </button>
        <button
          onClick={() => setTab("inject")}
          className={`py-2.5 flex items-center justify-center gap-1.5 border-b-2 transition-colors ${
            tab === "inject"
              ? "border-emerald-400 text-emerald-300 bg-emerald-500/10"
              : "border-transparent text-gray-400 hover:text-gray-200"
          }`}
        >
          <Zap className="w-3.5 h-3.5" /> Scenario
        </button>
      </div>

      {/* Tab 1: UAV Control + Live Telemetry */}
      {tab === "uav" && (
        <div className="flex-1 overflow-y-auto p-4 space-y-3 text-xs">
          <div className="bg-sky-950/40 border border-sky-700/40 rounded-lg px-2.5 py-1.5 text-[11px] text-sky-200">
            SIMULATED UAV OPERATIONS ONLY — Wind triangle & RTB reserve checked at every waypoint.
          </div>

          <div className="space-y-1.5">
            <label className="block text-[11px] text-gray-400">Launch Depot</label>
            <select
              value={selectedDepotId}
              onChange={(e) => onSelectDepotId(e.target.value)}
              className="w-full bg-gray-800 border border-gray-700 rounded-lg px-2.5 py-1.5 text-gray-100"
            >
              {depots.map((d) => (
                <option key={d.depot_id} value={d.depot_id}>
                  {d.depot_id} — {d.name}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <button
              disabled={!selectedIncident || !selectedDepotId || busy}
              onClick={onPreviewPlan}
              className="px-3 py-2 rounded-lg bg-gray-800 hover:bg-gray-700 disabled:opacity-40 border border-gray-700 font-semibold text-gray-100 flex items-center justify-center gap-1.5"
            >
              <Navigation className="w-3.5 h-3.5 text-sky-400" /> Check Plan
            </button>
            <button
              disabled={!selectedIncident || !selectedDepotId || busy}
              onClick={onLaunchMission}
              className="px-3 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 font-semibold text-white flex items-center justify-center gap-1.5"
            >
              <Play className="w-3.5 h-3.5" /> Launch Sim
            </button>
          </div>

          {planPreview && (
            <div
              className={`p-2.5 rounded-lg border space-y-1 ${
                planPreview.feasible
                  ? "bg-emerald-950/30 border-emerald-600/40"
                  : "bg-red-950/40 border-red-600/40"
              }`}
            >
              <div className="flex items-center justify-between font-bold">
                <span>Feasibility: {planPreview.feasibility_status}</span>
                <span>{planPreview.coverage_type}</span>
              </div>
              <div className="text-[11px] text-gray-300">
                {planPreview.reasons.join(" ")}
              </div>
              {planPreview.feasible && (
                <div className="text-[11px] text-gray-400">
                  Dist {planPreview.planned_distance_km.toFixed(1)} km • Est.{" "}
                  {planPreview.planned_duration_min.toFixed(1)} min • Coverage{" "}
                  {planPreview.planned_coverage_pct.toFixed(1)}%
                </div>
              )}
            </div>
          )}

          {activeMission && (
            <div className="bg-gray-800/70 border border-gray-700 rounded-lg p-3 space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="font-bold text-white">{activeMission.mission_code}</span>
                <span className="px-2 py-0.5 rounded bg-sky-500/20 text-sky-300 font-semibold text-[10px]">
                  {activeMission.status} • {activeMission.current_phase}
                </span>
              </div>

              {/* Battery gauge */}
              <div>
                <div className="flex justify-between text-[11px] mb-1">
                  <span className="text-gray-400">Battery</span>
                  <span className="font-semibold text-emerald-300">
                    {activeMission.current_battery_pct.toFixed(1)}%
                  </span>
                </div>
                <div className="w-full h-2 bg-gray-900 rounded-full overflow-hidden">
                  <div
                    className={`h-full transition-all ${
                      activeMission.current_battery_pct < 25
                        ? "bg-red-500"
                        : activeMission.current_battery_pct < 50
                          ? "bg-amber-400"
                          : "bg-emerald-400"
                    }`}
                    style={{ width: `${Math.max(0, Math.min(100, activeMission.current_battery_pct))}%` }}
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-1.5 text-[11px]">
                <div className="bg-gray-900/70 p-1.5 rounded">
                  <span className="text-gray-400">Ground Spd:</span>{" "}
                  <strong>{activeMission.current_ground_speed_kmh.toFixed(1)} km/h</strong>
                </div>
                <div className="bg-gray-900/70 p-1.5 rounded">
                  <span className="text-gray-400">Heading:</span>{" "}
                  <strong>{activeMission.current_heading_deg.toFixed(0)}°</strong>
                </div>
                <div className="bg-gray-900/70 p-1.5 rounded">
                  <span className="text-gray-400">Head / Cross:</span>{" "}
                  <strong>
                    {activeMission.headwind_kmh.toFixed(1)} /{" "}
                    {activeMission.crosswind_kmh.toFixed(1)}
                  </strong>
                </div>
                <div className="bg-gray-900/70 p-1.5 rounded">
                  <span className="text-gray-400">Scan Cov:</span>{" "}
                  <strong>
                    {activeMission.achieved_coverage_pct.toFixed(1)}% /{" "}
                    {activeMission.planned_coverage_pct.toFixed(0)}%
                  </strong>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2">
                <button
                  disabled={busy || !["ACTIVE", "RETURNING"].includes(activeMission.status)}
                  onClick={() => onTickMission(120)}
                  className="px-2.5 py-1.5 rounded bg-sky-600 hover:bg-sky-500 disabled:opacity-40 font-semibold text-white"
                >
                  Step +2 min
                </button>
                <button
                  disabled={busy || !["ACTIVE", "PLANNED"].includes(activeMission.status)}
                  onClick={onAbortMission}
                  className="px-2.5 py-1.5 rounded bg-red-600/80 hover:bg-red-500 disabled:opacity-40 font-semibold text-white flex items-center justify-center gap-1"
                >
                  <RotateCcw className="w-3 h-3" /> Abort & RTB
                </button>
              </div>
            </div>
          )}

          {/* Decision Log */}
          <div className="space-y-1.5 pt-1">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-gray-400">
              Autonomous Decision Log
            </div>
            {decisions.length === 0 ? (
              <div className="text-[11px] text-gray-500">No UAV decisions logged yet.</div>
            ) : (
              <div className="space-y-1.5 max-h-44 overflow-y-auto">
                {decisions.slice(0, 10).map((d) => (
                  <div
                    key={d.id}
                    className="p-2 rounded bg-gray-800/60 border border-gray-700/60 text-[11px]"
                  >
                    <div className="flex items-center justify-between font-bold">
                      <span
                        className={
                          d.decision.includes("ABORT") || d.decision === "GROUND" || d.decision === "NO_GO"
                            ? "text-red-400"
                            : d.decision === "REROUTE"
                              ? "text-amber-300"
                              : "text-emerald-300"
                        }
                      >
                        {d.decision}
                      </span>
                      <span className="text-gray-500 text-[10px]">
                        {new Date(d.created_at).toLocaleTimeString()}
                      </span>
                    </div>
                    <div className="text-gray-300 mt-0.5">{d.reason}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Tab 2: Smart Alerts */}
      {tab === "alerts" && (
        <div className="flex-1 overflow-y-auto p-4 space-y-3 text-xs">
          {alertStats && (
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="bg-gray-800/80 rounded-lg p-2">
                <div className="text-[10px] text-gray-400">Sent</div>
                <div className="text-sm font-bold text-amber-300">{alertStats.sent}</div>
              </div>
              <div className="bg-gray-800/80 rounded-lg p-2">
                <div className="text-[10px] text-gray-400">Suppressed</div>
                <div className="text-sm font-bold text-sky-300">{alertStats.suppressed}</div>
              </div>
              <div className="bg-gray-800/80 rounded-lg p-2">
                <div className="text-[10px] text-gray-400">Dedup Rate</div>
                <div className="text-sm font-bold text-emerald-300">
                  {alertStats.suppression_rate_pct.toFixed(0)}%
                </div>
              </div>
            </div>
          )}

          <label className="flex items-center gap-2 text-[11px] text-gray-300 cursor-pointer">
            <input
              type="checkbox"
              checked={showSuppressed}
              onChange={(e) => setShowSuppressed(e.target.checked)}
              className="rounded border-gray-600 bg-gray-800"
            />
            Show suppressed duplicate alerts ({alertStats?.suppressed ?? 0})
          </label>

          <div className="space-y-2">
            {visibleAlerts.length === 0 ? (
              <div className="text-gray-500">No alerts recorded.</div>
            ) : (
              visibleAlerts.map((a) => (
                <div
                  key={a.id}
                  className={`p-2.5 rounded-lg border text-[11px] space-y-1 ${
                    a.status === "SUPPRESSED"
                      ? "bg-gray-800/40 border-gray-700/50 text-gray-400"
                      : a.alert_type === "GEOFENCE_THREAT"
                        ? "bg-red-950/30 border-red-500/40 text-gray-100"
                        : "bg-amber-950/30 border-amber-500/40 text-gray-100"
                  }`}
                >
                  <div className="flex items-center justify-between font-bold">
                    <span>
                      {a.alert_type} • {a.incident_code}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded text-[9px] ${
                        a.status === "SENT"
                          ? "bg-amber-500/20 text-amber-300"
                          : "bg-gray-700 text-gray-300"
                      }`}
                    >
                      {a.status}
                    </span>
                  </div>
                  <div>{a.message}</div>
                  {a.suppression_reason && (
                    <div className="text-[10px] text-sky-400">
                      Suppressed: {a.suppression_reason}
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* Tab 3: Scenario Injector (Phase 6) */}
      {tab === "inject" && (
        <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
          <div className="bg-emerald-950/30 border border-emerald-700/40 rounded-lg p-2.5 text-[11px] text-emerald-200">
            Inject live events to trigger instant recomputation of footprints, spread cones,
            alerts, and UAV CONTINUE / REROUTE / ABORT / GROUND decisions.
          </div>

          <button
            disabled={busy}
            onClick={handleInjectFlareUp}
            className="w-full py-2 px-3 rounded-lg bg-orange-600 hover:bg-orange-500 disabled:opacity-40 font-semibold text-white flex items-center justify-center gap-1.5"
          >
            <Zap className="w-3.5 h-3.5" /> Inject Synthetic Flare-Up (+3 Detections)
          </button>

          <div className="space-y-2 border-t border-gray-800 pt-3">
            <div className="font-semibold text-gray-200 flex items-center gap-1.5">
              <Wind className="w-3.5 h-3.5 text-sky-400" /> Wind Vector Override
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[10px] text-gray-400">Speed (km/h)</label>
                <input
                  type="number"
                  value={windSpeed}
                  onChange={(e) => setWindSpeed(e.target.value)}
                  className="w-full mt-0.5 bg-gray-800 border border-gray-700 rounded px-2 py-1 text-gray-100"
                />
              </div>
              <div>
                <label className="text-[10px] text-gray-400">From Bearing (°)</label>
                <input
                  type="number"
                  value={windBearing}
                  onChange={(e) => setWindBearing(e.target.value)}
                  className="w-full mt-0.5 bg-gray-800 border border-gray-700 rounded px-2 py-1 text-gray-100"
                />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button
                disabled={busy}
                onClick={() => handleInjectWind(Number(windSpeed), Number(windBearing))}
                className="py-1.5 px-2 rounded bg-sky-600 hover:bg-sky-500 font-semibold text-white"
              >
                Apply Wind
              </button>
              <button
                disabled={busy}
                onClick={() => handleInjectWind(52, 260)}
                className="py-1.5 px-2 rounded bg-red-600/80 hover:bg-red-500 font-semibold text-white"
              >
                Storm (52 km/h)
              </button>
            </div>
          </div>

          <div className="space-y-2 border-t border-gray-800 pt-3">
            <div className="font-semibold text-gray-200 flex items-center gap-1.5">
              <Sliders className="w-3.5 h-3.5 text-amber-400" /> Depot Operational Limits
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[10px] text-gray-400">Max Safe Wind (km/h)</label>
                <input
                  type="number"
                  value={maxWind}
                  onChange={(e) => setMaxWind(e.target.value)}
                  className="w-full mt-0.5 bg-gray-800 border border-gray-700 rounded px-2 py-1 text-gray-100"
                />
              </div>
              <div>
                <label className="text-[10px] text-gray-400">RTB Reserve (%)</label>
                <input
                  type="number"
                  value={rtbReserve}
                  onChange={(e) => setRtbReserve(e.target.value)}
                  className="w-full mt-0.5 bg-gray-800 border border-gray-700 rounded px-2 py-1 text-gray-100"
                />
              </div>
            </div>
            <button
              disabled={busy || !selectedDepotId}
              onClick={handleUpdateDepot}
              className="w-full py-1.5 px-3 rounded bg-amber-600 hover:bg-amber-500 font-semibold text-white"
            >
              Update Depot Constraints
            </button>
          </div>

          {injectStatus && (
            <div className="p-2 rounded bg-gray-800 border border-gray-700 text-[11px] text-emerald-300">
              {injectStatus}
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
