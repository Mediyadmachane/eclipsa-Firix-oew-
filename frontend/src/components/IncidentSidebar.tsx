"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Download,
  Flame,
  ShieldAlert,
  ThumbsDown,
  ThumbsUp,
  TrendingUp,
  XCircle,
} from "lucide-react";
import type { Incident, IncidentSnapshot, SpreadResponse, Threat } from "@/types/oew";

interface IncidentSidebarProps {
  incidents: Incident[];
  selectedIncident: Incident | null;
  snapshots: IncidentSnapshot[];
  spread: SpreadResponse | null;
  threats: Threat[];
  busy?: boolean;
  onSelectIncident: (inc: Incident) => void;
  onUpdateLifecycle: (incidentId: number, lifecycleState: string) => Promise<void>;
  onCitizenReport: (incidentId: number, confirmsFire: boolean) => Promise<void>;
  onExportSituationReport?: (incidentId: number) => Promise<void>;
}

const SEVERITY_BADGE: Record<string, string> = {
  CRITICAL: "bg-red-500/20 text-red-300 border-red-500/40",
  HIGH: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  MEDIUM: "bg-amber-500/20 text-amber-300 border-amber-500/40",
  LOW: "bg-slate-600/30 text-slate-300 border-slate-500/40",
};

export default function IncidentSidebar({
  incidents,
  selectedIncident,
  snapshots,
  spread,
  threats,
  busy = false,
  onSelectIncident,
  onUpdateLifecycle,
  onCitizenReport,
  onExportSituationReport,
}: IncidentSidebarProps) {
  const latestSnap = snapshots.length > 0 ? snapshots[snapshots.length - 1] : null;
  const h1 = spread?.horizons.find((h) => h.horizon_hours === 1);
  const ev = selectedIncident?.evidence_breakdown;

  return (
    <aside className="w-80 bg-gray-900/90 backdrop-blur-md border border-gray-800 rounded-xl shadow-2xl flex flex-col overflow-hidden pointer-events-auto">
      <div className="px-4 py-3 border-b border-gray-800 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Flame className="w-4 h-4 text-orange-400" />
          <h2 className="text-sm font-semibold tracking-wide uppercase text-gray-200">
            Active Incidents ({incidents.length})
          </h2>
        </div>
      </div>

      {/* Incident selector list */}
      <div className="max-h-44 overflow-y-auto divide-y divide-gray-800/70">
        {incidents.length === 0 ? (
          <div className="p-4 text-xs text-gray-400">
            No active wildfire incidents. Ingest dataset or inject synthetic detections.
          </div>
        ) : (
          incidents.map((inc) => {
            const active = selectedIncident?.id === inc.id;
            return (
              <button
                key={inc.id}
                onClick={() => onSelectIncident(inc)}
                className={`w-full text-left px-4 py-2.5 transition-colors ${
                  active ? "bg-orange-500/15 border-l-2 border-orange-400" : "hover:bg-gray-800/60"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-gray-100">{inc.incident_code}</span>
                  <span
                    className={`text-[10px] px-1.5 py-0.5 rounded border font-semibold ${
                      SEVERITY_BADGE[inc.severity] || SEVERITY_BADGE.LOW
                    }`}
                  >
                    {inc.severity}
                  </span>
                </div>
                <div className="text-[11px] text-gray-400 truncate mt-0.5">{inc.name}</div>
                <div className="flex items-center justify-between text-[11px] text-gray-400 mt-1">
                  <span>{inc.area_km2.toFixed(2)} km² (est.)</span>
                  <span>{inc.lifecycle_state || "DETECTED"}</span>
                  <span>{inc.total_frp_mw.toFixed(0)} MW</span>
                </div>
              </button>
            );
          })
        )}
      </div>

      {/* Selected Incident Detail */}
      {selectedIncident && (
        <div className="flex-1 overflow-y-auto p-4 space-y-4 border-t border-gray-800">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold text-white">
                {selectedIncident.incident_code}
              </span>
              <span
                className={`text-[10px] px-2 py-0.5 rounded-full font-semibold ${
                  selectedIncident.boundary_status === "verified"
                    ? "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40"
                    : "bg-amber-500/20 text-amber-300 border border-amber-500/40"
                }`}
              >
                {selectedIncident.boundary_status === "verified"
                  ? "VERIFIED PERIMETER"
                  : "ESTIMATED FOOTPRINT"}
              </span>
            </div>

            {/* Lifecycle State + Quick Triage */}
            <div className="flex items-center justify-between gap-2 pt-1">
              <span className="text-[10px] px-2 py-0.5 rounded bg-sky-500/20 border border-sky-500/40 text-sky-200 font-semibold">
                {selectedIncident.lifecycle_state || "DETECTED"}
              </span>
              <div className="flex items-center gap-1">
                <button
                  disabled={busy || selectedIncident.lifecycle_state === "CONFIRMED"}
                  onClick={() => void onUpdateLifecycle(selectedIncident.id, "CONFIRMED")}
                  className="px-2 py-0.5 rounded bg-emerald-600/80 hover:bg-emerald-500 disabled:opacity-40 text-[10px] font-semibold text-white flex items-center gap-1"
                >
                  <CheckCircle2 className="w-3 h-3" /> Confirm
                </button>
                <button
                  disabled={busy || selectedIncident.lifecycle_state === "FALSE_ALARM"}
                  onClick={() => void onUpdateLifecycle(selectedIncident.id, "FALSE_ALARM")}
                  className="px-2 py-0.5 rounded bg-gray-700 hover:bg-red-600/80 disabled:opacity-40 text-[10px] font-semibold text-gray-100 flex items-center gap-1"
                >
                  <XCircle className="w-3 h-3" /> False
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 text-xs pt-1">
              <div className="bg-gray-800/70 rounded-lg p-2">
                <div className="text-[10px] text-gray-400">Est. Area</div>
                <div className="font-semibold text-gray-100">
                  {selectedIncident.area_km2.toFixed(2)} km²
                </div>
              </div>
              <div className="bg-gray-800/70 rounded-lg p-2">
                <div className="text-[10px] text-gray-400">Total / Max FRP</div>
                <div className="font-semibold text-orange-300">
                  {selectedIncident.total_frp_mw.toFixed(0)} /{" "}
                  {selectedIncident.max_frp_mw.toFixed(0)} MW
                </div>
              </div>
              <div className="bg-gray-800/70 rounded-lg p-2">
                <div className="text-[10px] text-gray-400">Detections</div>
                <div className="font-semibold text-gray-100">
                  {selectedIncident.detection_count}
                </div>
              </div>
              <div className="bg-gray-800/70 rounded-lg p-2">
                <div className="text-[10px] text-gray-400 flex items-center gap-1">
                  <TrendingUp className="w-3 h-3" /> Trend
                </div>
                <div className="font-semibold text-sky-300">
                  {latestSnap?.trend || "ACTIVE"}
                  {latestSnap?.area_delta_pct !== null && latestSnap?.area_delta_pct !== undefined
                    ? ` (${latestSnap.area_delta_pct > 0 ? "+" : ""}${latestSnap.area_delta_pct.toFixed(0)}%)`
                    : ""}
                </div>
              </div>
            </div>

            {selectedIncident.eonet_event_id && (
              <div className="text-[11px] bg-emerald-950/40 border border-emerald-800/50 rounded-lg px-2.5 py-1.5 text-emerald-200">
                EONET Match: <strong>{selectedIncident.eonet_event_id}</strong> (
                {selectedIncident.eonet_match_distance_km?.toFixed(1)} km,{" "}
                {selectedIncident.eonet_boundary_status})
              </div>
            )}

            {h1 && (
              <div className="text-[11px] bg-gray-800/60 border border-gray-700/70 rounded-lg px-2.5 py-2 space-y-0.5">
                <div className="font-semibold text-gray-200">
                  Spread Projection (Simplified Estimate)
                </div>
                <div className="text-gray-300">
                  Rate: <strong>{h1.spread_rate_kmh.toFixed(2)} km/h</strong> • Downwind:{" "}
                  <strong>{h1.downwind_bearing_deg.toFixed(0)}°</strong>
                </div>
                <div className="text-gray-400">
                  Wind {h1.wind_speed_kmh.toFixed(1)} km/h • Slope{" "}
                  {h1.terrain_slope_deg.toFixed(0)}° • Fuel {h1.fuel_dryness_index.toFixed(2)}
                </div>
              </div>
            )}

            {/* 5-Criteria Evidence Breakdown */}
            {ev && ev.composite_score !== undefined && (
              <div className="bg-gray-800/60 border border-gray-700/70 rounded-lg p-2.5 space-y-1.5 text-[11px]">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-gray-200">Evidence Composite Score</span>
                  <span className="font-bold text-emerald-300">
                    {(ev.composite_score * 100).toFixed(0)}%
                  </span>
                </div>
                {ev.industrial_context && ev.industrial_context !== "NONE" && (
                  <div
                    className={`px-2 py-0.5 rounded text-[10px] font-semibold ${
                      ev.industrial_context === "UNUSUAL_HEAT_NEAR_INDUSTRIAL_SITE"
                        ? "bg-red-500/20 text-red-300 border border-red-500/40"
                        : "bg-purple-500/20 text-purple-200 border border-purple-500/40"
                    }`}
                  >
                    {ev.industrial_context.replaceAll("_", " ")}
                  </div>
                )}
                {(
                  [
                    ["Spatial Cohesion", ev.distance ?? 0, "bg-sky-400"],
                    ["Time Recency", ev.time ?? 0, "bg-emerald-400"],
                    ["FRP Energy", ev.frp ?? 0, "bg-orange-400"],
                    ["Confidence", ev.confidence ?? 0, "bg-amber-400"],
                    ["History Penalty", ev.history_penalty ?? 0, "bg-purple-400"],
                  ] as const
                ).map(([label, val, barColor]) => (
                  <div key={label} className="space-y-0.5">
                    <div className="flex justify-between text-[10px] text-gray-400">
                      <span>{label}</span>
                      <span>{(val * 100).toFixed(0)}%</span>
                    </div>
                    <div className="h-1 bg-gray-900 rounded-full overflow-hidden">
                      <div
                        className={`h-full ${barColor}`}
                        style={{ width: `${Math.round(val * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* FRP Trend Sparkline */}
            {snapshots.length >= 2 && (() => {
              const vals = snapshots.map((s) => s.total_frp_mw);
              const maxV = Math.max(...vals, 1);
              const pts = vals
                .map((v, idx) => {
                  const x = (idx / Math.max(1, vals.length - 1)) * 220;
                  const y = 36 - (v / maxV) * 30;
                  return `${x.toFixed(1)},${y.toFixed(1)}`;
                })
                .join(" ");
              return (
                <div className="bg-gray-800/50 border border-gray-700/60 rounded-lg p-2 space-y-1">
                  <div className="flex justify-between text-[10px] text-gray-400">
                    <span>FRP Evolution ({snapshots.length} windows)</span>
                    <span>Peak {maxV.toFixed(0)} MW</span>
                  </div>
                  <svg viewBox="0 0 220 40" className="w-full h-10 overflow-visible">
                    <polyline
                      fill="none"
                      stroke="#fb923c"
                      strokeWidth="2"
                      points={pts}
                    />
                  </svg>
                </div>
              );
            })()}

            {/* Citizen Verification Reports */}
            <div className="bg-gray-800/50 border border-gray-700/60 rounded-lg p-2.5 flex items-center justify-between gap-2 text-[11px]">
              <div>
                <div className="font-semibold text-gray-200">Citizen Verification</div>
                <div className="text-[10px] text-gray-400">
                  Confirmed: {selectedIncident.citizen_yes_count ?? 0} • Denied:{" "}
                  {selectedIncident.citizen_no_count ?? 0}
                </div>
              </div>
              <div className="flex items-center gap-1">
                <button
                  disabled={busy}
                  onClick={() => void onCitizenReport(selectedIncident.id, true)}
                  className="px-2 py-1 rounded bg-emerald-700/70 hover:bg-emerald-600 text-white text-[10px] font-semibold flex items-center gap-1"
                >
                  <ThumbsUp className="w-3 h-3" /> Yes
                </button>
                <button
                  disabled={busy}
                  onClick={() => void onCitizenReport(selectedIncident.id, false)}
                  className="px-2 py-1 rounded bg-gray-700 hover:bg-gray-600 text-gray-200 text-[10px] font-semibold flex items-center gap-1"
                >
                  <ThumbsDown className="w-3 h-3" /> No
                </button>
              </div>
            </div>

            {onExportSituationReport && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void onExportSituationReport(selectedIncident.id)}
                className="w-full flex items-center justify-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-950/30 px-2.5 py-1.5 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-900/40"
              >
                <Download className="w-3.5 h-3.5" />
                Export Situation Report (JSON)
              </button>
            )}
          </div>

          {/* Geofence Threats / ETI */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-gray-300">
              <ShieldAlert className="w-3.5 h-3.5 text-amber-400" />
              Geofence ETI Ranking
            </div>
            {threats.length === 0 ? (
              <div className="text-xs text-gray-500">No geofences configured.</div>
            ) : (
              <div className="space-y-1.5">
                {threats.map((t) => (
                  <div
                    key={t.zone_id}
                    className={`p-2 rounded-lg border text-xs ${
                      t.intersects_now || (t.eti_hours !== null && t.eti_hours <= 1.0)
                        ? "bg-red-950/40 border-red-500/40"
                        : t.eti_hours !== null && t.eti_hours <= 3.0
                          ? "bg-orange-950/30 border-orange-500/40"
                          : "bg-gray-800/50 border-gray-700/60"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-semibold text-gray-100 truncate">
                        {t.zone_name}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-gray-900 text-gray-300">
                        {t.priority}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-gray-300 mt-1">
                      <span>{t.distance_km.toFixed(1)} km</span>
                      <span className="font-semibold">
                        {t.intersects_now ? (
                          <span className="text-red-400 flex items-center gap-1">
                            <AlertTriangle className="w-3 h-3" /> IMPACTING
                          </span>
                        ) : t.eti_hours !== null ? (
                          `ETI ${t.eti_hours.toFixed(2)} h`
                        ) : (
                          "Not downwind"
                        )}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </aside>
  );
}
