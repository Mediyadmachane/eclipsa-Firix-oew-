"use client";

import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Download,
  EyeOff,
  Flame,
  PanelRightClose,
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
  onCollapse?: () => void;
}

const SEVERITY_BADGE: Record<string, string> = {
  CRITICAL:
    "bg-red-500/15 text-red-700 border-red-500/30 dark:text-red-300 dark:border-red-400/40",
  HIGH:
    "bg-orange-500/15 text-orange-700 border-orange-500/30 dark:text-orange-300 dark:border-orange-400/40",
  MEDIUM:
    "bg-amber-500/15 text-amber-700 border-amber-500/30 dark:text-amber-300 dark:border-amber-400/40",
  LOW:
    "bg-slate-500/15 text-slate-700 border-slate-500/30 dark:text-slate-300 dark:border-slate-400/40",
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
  onCollapse,
}: IncidentSidebarProps) {
  const latestSnap = snapshots.length > 0 ? snapshots[snapshots.length - 1] : null;
  const h1 = spread?.horizons.find((h) => h.horizon_hours === 1);
  const ev = selectedIncident?.evidence_breakdown;

  return (
    <aside className="w-80 sm:w-96 h-full oew-glass-card rounded-2xl flex flex-col overflow-hidden pointer-events-auto text-slate-900 dark:text-white shadow-2xl">
      <div className="px-4 py-3 border-b border-slate-200/80 dark:border-white/10 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="p-1.5 rounded-lg bg-orange-500/15 text-orange-500">
            <Flame className="w-4 h-4" />
          </span>
          <div>
            <h2 className="text-xs font-bold tracking-wide uppercase">
              Active Incidents ({incidents.length})
            </h2>
            <p className="text-[10px] text-slate-500 dark:text-slate-400">
              Select an incident to inspect telemetry
            </p>
          </div>
        </div>
        {onCollapse && (
          <button
            type="button"
            onClick={onCollapse}
            title="Hide right sidebar"
            className="px-2.5 py-1 rounded-xl border border-slate-200 dark:border-white/15 bg-white/70 dark:bg-white/10 text-[11px] font-semibold text-slate-700 dark:text-slate-200 hover:bg-slate-200/70 dark:hover:bg-white/20 flex items-center gap-1 shrink-0 transition"
          >
            <EyeOff className="w-3.5 h-3.5" />
            <span>Hide</span>
            <PanelRightClose className="w-3.5 h-3.5 hidden sm:inline" />
          </button>
        )}
      </div>

      {/* Top Incident Selection Buttons: [INC1] [INC2] [INC3] */}
      <div className="px-4 py-3 border-b border-slate-200/80 dark:border-white/10 space-y-2 shrink-0">
        <div className="flex items-center justify-between text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          <span>Incident Selection</span>
          {selectedIncident && (
            <span className="text-orange-600 dark:text-orange-300 font-bold">
              Active: {selectedIncident.incident_code}
            </span>
          )}
        </div>

        {incidents.length === 0 ? (
          <div className="py-1 text-xs text-slate-500 dark:text-slate-400">
            No active wildfire incidents. Ingest dataset or inject synthetic detections.
          </div>
        ) : (
          <div className="flex flex-wrap gap-1.5 max-h-28 overflow-y-auto oew-no-scrollbar">
            {incidents.map((inc) => {
              const active = selectedIncident?.id === inc.id;
              const sevDot =
                inc.severity === "CRITICAL"
                  ? "bg-red-500"
                  : inc.severity === "HIGH"
                    ? "bg-orange-500"
                    : inc.severity === "MEDIUM"
                      ? "bg-amber-400"
                      : "bg-slate-400";
              return (
                <button
                  key={inc.id}
                  type="button"
                  onClick={() => onSelectIncident(inc)}
                  title={`${inc.incident_code} — ${inc.name} (${inc.total_frp_mw.toFixed(0)} MW)`}
                  className={`px-2.5 py-1.5 rounded-xl text-[11px] font-bold border flex items-center gap-1.5 transition-all ${
                    active
                      ? "bg-gradient-to-r from-orange-500 to-amber-500 text-white border-orange-400 shadow-md ring-2 ring-orange-500/30 scale-[1.02]"
                      : "oew-glass-sub text-slate-700 dark:text-slate-200 hover:border-orange-400/60 hover:bg-orange-500/10"
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full ${
                      active ? "bg-white animate-pulse" : sevDot
                    }`}
                  />
                  <span>{inc.incident_code}</span>
                </button>
              );
            })}
          </div>
        )}

        {selectedIncident && (
          <div className="oew-glass-sub rounded-xl px-3 py-2 flex items-center justify-between gap-2 text-[11px]">
            <div className="min-w-0">
              <div className="font-semibold truncate text-slate-900 dark:text-white">
                {selectedIncident.name}
              </div>
              <div className="text-[10px] text-slate-500 dark:text-slate-400">
                {selectedIncident.area_km2.toFixed(2)} km² •{" "}
                {selectedIncident.total_frp_mw.toFixed(0)} MW total
              </div>
            </div>
            <span
              className={`text-[10px] px-2 py-0.5 rounded-full border font-semibold shrink-0 ${
                SEVERITY_BADGE[selectedIncident.severity] || SEVERITY_BADGE.LOW
              }`}
            >
              {selectedIncident.severity}
            </span>
          </div>
        )}
      </div>

      {/* Selected Incident Detail */}
      {selectedIncident && (
        <div className="flex-1 overflow-y-auto oew-no-scrollbar p-4 space-y-3.5">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-bold">{selectedIncident.incident_code}</span>
              <span
                className={`text-[10px] px-2 py-0.5 rounded-full font-semibold ${
                  selectedIncident.boundary_status === "verified"
                    ? "bg-emerald-500/15 text-emerald-700 border border-emerald-500/30 dark:text-emerald-300"
                    : "bg-amber-500/15 text-amber-700 border border-amber-500/30 dark:text-amber-300"
                }`}
              >
                {selectedIncident.boundary_status === "verified"
                  ? "VERIFIED PERIMETER"
                  : "ESTIMATED FOOTPRINT"}
              </span>
            </div>

            {/* Lifecycle State + Quick Triage */}
            <div className="flex items-center justify-between gap-2 pt-1">
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-900 text-white dark:bg-white dark:text-slate-950 font-semibold">
                {selectedIncident.lifecycle_state || "DETECTED"}
              </span>
              <div className="flex items-center gap-1">
                <button
                  disabled={busy || selectedIncident.lifecycle_state === "CONFIRMED"}
                  onClick={() => void onUpdateLifecycle(selectedIncident.id, "CONFIRMED")}
                  className="px-2 py-0.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-[10px] font-semibold text-white flex items-center gap-1"
                >
                  <CheckCircle2 className="w-3 h-3" /> Confirm
                </button>
                <button
                  disabled={busy || selectedIncident.lifecycle_state === "FALSE_ALARM"}
                  onClick={() => void onUpdateLifecycle(selectedIncident.id, "FALSE_ALARM")}
                  className="px-2 py-0.5 rounded-lg bg-slate-200 text-slate-700 hover:bg-red-600 hover:text-white dark:bg-white/10 dark:text-slate-200 disabled:opacity-40 text-[10px] font-semibold flex items-center gap-1"
                >
                  <XCircle className="w-3 h-3" /> False
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-2 text-xs pt-1">
              <div className="oew-glass-sub rounded-xl p-2">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">Est. Area</div>
                <div className="font-semibold">{selectedIncident.area_km2.toFixed(2)} km²</div>
              </div>
              <div className="oew-glass-sub rounded-xl p-2">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">
                  Total / Max FRP
                </div>
                <div className="font-semibold text-orange-600 dark:text-orange-300">
                  {selectedIncident.total_frp_mw.toFixed(0)} /{" "}
                  {selectedIncident.max_frp_mw.toFixed(0)} MW
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-2">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">Detections</div>
                <div className="font-semibold">{selectedIncident.detection_count}</div>
              </div>
              <div className="oew-glass-sub rounded-xl p-2">
                <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
                  <TrendingUp className="w-3 h-3" /> Trend
                </div>
                <div className="font-semibold text-sky-700 dark:text-sky-300">
                  {latestSnap?.trend || "ACTIVE"}
                  {latestSnap?.area_delta_pct !== null && latestSnap?.area_delta_pct !== undefined
                    ? ` (${latestSnap.area_delta_pct > 0 ? "+" : ""}${latestSnap.area_delta_pct.toFixed(0)}%)`
                    : ""}
                </div>
              </div>
            </div>

            {selectedIncident.eonet_event_id && (
              <div className="text-[11px] bg-emerald-500/10 border border-emerald-500/30 rounded-xl px-2.5 py-1.5 text-emerald-800 dark:text-emerald-200">
                EONET Match: <strong>{selectedIncident.eonet_event_id}</strong> (
                {selectedIncident.eonet_match_distance_km?.toFixed(1)} km,{" "}
                {selectedIncident.eonet_boundary_status})
              </div>
            )}

            {h1 && (
              <div className="text-[11px] oew-glass-sub rounded-xl px-2.5 py-2 space-y-0.5">
                <div className="font-semibold">Spread Projection (Simplified Estimate)</div>
                <div className="text-slate-600 dark:text-slate-300">
                  Rate: <strong>{h1.spread_rate_kmh.toFixed(2)} km/h</strong> • Downwind:{" "}
                  <strong>{h1.downwind_bearing_deg.toFixed(0)}°</strong>
                </div>
                <div className="text-slate-500 dark:text-slate-400">
                  Wind {h1.wind_speed_kmh.toFixed(1)} km/h • Slope{" "}
                  {h1.terrain_slope_deg.toFixed(0)}° • Fuel {h1.fuel_dryness_index.toFixed(2)}
                </div>
              </div>
            )}

            {/* 5-Criteria Evidence Breakdown */}
            {ev && ev.composite_score !== undefined && (
              <div className="oew-glass-sub rounded-xl p-2.5 space-y-1.5 text-[11px]">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">Evidence Composite Score</span>
                  <span className="font-bold text-emerald-700 dark:text-emerald-300">
                    {(ev.composite_score * 100).toFixed(0)}%
                  </span>
                </div>
                {ev.industrial_context && ev.industrial_context !== "NONE" && (
                  <div
                    className={`px-2 py-0.5 rounded-lg text-[10px] font-semibold ${
                      ev.industrial_context === "UNUSUAL_HEAT_NEAR_INDUSTRIAL_SITE"
                        ? "bg-red-500/15 text-red-700 border border-red-500/30 dark:text-red-300"
                        : "bg-purple-500/15 text-purple-700 border border-purple-500/30 dark:text-purple-200"
                    }`}
                  >
                    {ev.industrial_context.replaceAll("_", " ")}
                  </div>
                )}
                {(
                  [
                    ["Spatial Cohesion", ev.distance ?? 0, "bg-sky-500"],
                    ["Time Recency", ev.time ?? 0, "bg-emerald-500"],
                    ["FRP Energy", ev.frp ?? 0, "bg-orange-500"],
                    ["Confidence", ev.confidence ?? 0, "bg-amber-500"],
                    ["History Penalty", ev.history_penalty ?? 0, "bg-purple-500"],
                  ] as const
                ).map(([label, val, barColor]) => (
                  <div key={label} className="space-y-0.5">
                    <div className="flex justify-between text-[10px] text-slate-500 dark:text-slate-400">
                      <span>{label}</span>
                      <span>{(val * 100).toFixed(0)}%</span>
                    </div>
                    <div className="h-1 bg-slate-200 dark:bg-white/10 rounded-full overflow-hidden">
                      <div
                        className={`h-full ${barColor}`}
                        style={{ width: `${Math.round(val * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}

            {/* Redesigned Modern FRP Evolution Chart */}
            <div className="oew-glass-sub rounded-2xl p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  <Activity className="w-3.5 h-3.5 text-orange-500" />
                  <span className="text-xs font-semibold text-slate-900 dark:text-white">
                    Fire Radiative Power (FRP)
                  </span>
                </div>
                <span className="rounded-full bg-orange-500/15 border border-orange-500/30 px-2 py-0.5 text-[10px] font-bold text-orange-700 dark:text-orange-300">
                  Peak {Math.max(...snapshots.map((s) => s.total_frp_mw), selectedIncident.total_frp_mw, 0).toFixed(0)} MW
                </span>
              </div>

              {snapshots.length >= 2 ? (
                (() => {
                  const vals = snapshots.map((s) => s.total_frp_mw);
                  const maxV = Math.max(...vals, 1);
                  const minV = Math.min(...vals, 0);
                  const span = Math.max(maxV - minV, 1);
                  const latestV = vals[vals.length - 1];
                  const prevV = vals[vals.length - 2];
                  const deltaPct = prevV > 0 ? ((latestV - prevV) / prevV) * 100 : 0;
                  const peakIdx = vals.indexOf(maxV);

                  const W = 280;
                  const H = 110;
                  const padL = 32;
                  const padR = 10;
                  const padT = 12;
                  const padB = 20;
                  const plotW = W - padL - padR;
                  const plotH = H - padT - padB;

                  const coords = snapshots.map((s, idx) => {
                    const x = padL + (idx / Math.max(1, snapshots.length - 1)) * plotW;
                    const y = padT + plotH - ((s.total_frp_mw - minV) / span) * plotH;
                    return { x, y, val: s.total_frp_mw, snap: s };
                  });

                  const linePts = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
                  const areaPath = `M ${coords[0].x.toFixed(1)},${(padT + plotH).toFixed(1)} ` +
                    coords.map((c) => `L ${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ") +
                    ` L ${coords[coords.length - 1].x.toFixed(1)},${(padT + plotH).toFixed(1)} Z`;

                  const midVal = minV + span / 2;
                  const formatAxisLabel = (iso: string) => {
                    const d = new Date(iso);
                    return Number.isNaN(d.getTime())
                      ? iso.slice(11, 16)
                      : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
                  };

                  return (
                    <>
                      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-32 overflow-visible">
                        <defs>
                          <linearGradient id="oewFrpArea" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#f97316" stopOpacity="0.42" />
                            <stop offset="100%" stopColor="#f97316" stopOpacity="0.02" />
                          </linearGradient>
                        </defs>

                        {/* Y-axis horizontal gridlines & labels */}
                        {[
                          { y: padT, label: maxV.toFixed(0) },
                          { y: padT + plotH / 2, label: midVal.toFixed(0) },
                          { y: padT + plotH, label: minV.toFixed(0) },
                        ].map((tick, i) => (
                          <g key={i}>
                            <line
                              x1={padL}
                              y1={tick.y}
                              x2={W - padR}
                              y2={tick.y}
                              stroke="currentColor"
                              className="text-slate-300/70 dark:text-white/10"
                              strokeDasharray="3 3"
                              strokeWidth="1"
                            />
                            <text
                              x={padL - 5}
                              y={tick.y + 3}
                              textAnchor="end"
                              className="fill-slate-500 dark:fill-slate-400 text-[8.5px] font-mono"
                            >
                              {tick.label}
                            </text>
                          </g>
                        ))}

                        {/* Shaded Gradient Area */}
                        <path d={areaPath} fill="url(#oewFrpArea)" />

                        {/* FRP Curve */}
                        <polyline
                          fill="none"
                          stroke="#f97316"
                          strokeWidth="2.2"
                          strokeLinecap="round"
                          strokeLinejoin="round"
                          points={linePts}
                        />

                        {/* Data Points */}
                        {coords.map((c, idx) => {
                          const isPeak = idx === peakIdx;
                          return (
                            <g key={c.snap.id ?? idx}>
                              {isPeak && (
                                <circle
                                  cx={c.x}
                                  cy={c.y}
                                  r="5.5"
                                  className="fill-orange-500/20"
                                />
                              )}
                              <circle
                                cx={c.x}
                                cy={c.y}
                                r={isPeak ? 3.2 : 2.2}
                                className={
                                  isPeak
                                    ? "fill-orange-500 stroke-white dark:stroke-slate-900"
                                    : "fill-amber-400 stroke-orange-600"
                                }
                                strokeWidth="1.2"
                              >
                                <title>{`${formatAxisLabel(c.snap.window_end)}: ${c.val.toFixed(1)} MW (${c.snap.detection_count} detections)`}</title>
                              </circle>
                            </g>
                          );
                        })}

                        {/* X-axis start / mid / end labels */}
                        <text
                          x={padL}
                          y={H - 3}
                          textAnchor="start"
                          className="fill-slate-500 dark:fill-slate-400 text-[8.5px]"
                        >
                          {formatAxisLabel(snapshots[0].window_end)}
                        </text>
                        {snapshots.length >= 3 && (
                          <text
                            x={padL + plotW / 2}
                            y={H - 3}
                            textAnchor="middle"
                            className="fill-slate-500 dark:fill-slate-400 text-[8.5px]"
                          >
                            {formatAxisLabel(snapshots[Math.floor(snapshots.length / 2)].window_end)}
                          </text>
                        )}
                        <text
                          x={W - padR}
                          y={H - 3}
                          textAnchor="end"
                          className="fill-slate-500 dark:fill-slate-400 text-[8.5px]"
                        >
                          {formatAxisLabel(snapshots[snapshots.length - 1].window_end)}
                        </text>
                      </svg>

                      <div className="grid grid-cols-3 gap-1.5 pt-1 border-t border-slate-200/70 dark:border-white/10 text-[10px]">
                        <div>
                          <div className="text-slate-500 dark:text-slate-400">Latest</div>
                          <div className="font-bold text-slate-900 dark:text-white">
                            {latestV.toFixed(0)} MW
                          </div>
                        </div>
                        <div>
                          <div className="text-slate-500 dark:text-slate-400">Windows</div>
                          <div className="font-bold text-slate-900 dark:text-white">
                            {snapshots.length}
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="text-slate-500 dark:text-slate-400">Step Delta</div>
                          <div
                            className={`font-bold ${
                              deltaPct > 0
                                ? "text-orange-600 dark:text-orange-400"
                                : deltaPct < 0
                                  ? "text-emerald-600 dark:text-emerald-400"
                                  : "text-slate-600 dark:text-slate-300"
                            }`}
                          >
                            {deltaPct > 0 ? "+" : ""}
                            {deltaPct.toFixed(1)}%
                          </div>
                        </div>
                      </div>
                    </>
                  );
                })()
              ) : (
                <div className="rounded-xl bg-white/50 dark:bg-white/5 px-3 py-2.5 flex items-center justify-between text-[11px]">
                  <span className="text-slate-500 dark:text-slate-400">
                    Current radiative output ({snapshots.length} window)
                  </span>
                  <span className="font-bold text-orange-600 dark:text-orange-300">
                    {selectedIncident.total_frp_mw.toFixed(1)} MW
                  </span>
                </div>
              )}
            </div>

            {/* Citizen Verification Reports */}
            <div className="oew-glass-sub rounded-xl p-2.5 flex items-center justify-between gap-2 text-[11px]">
              <div>
                <div className="font-semibold">Citizen Verification</div>
                <div className="text-[10px] text-slate-500 dark:text-slate-400">
                  Confirmed: {selectedIncident.citizen_yes_count ?? 0} • Denied:{" "}
                  {selectedIncident.citizen_no_count ?? 0}
                </div>
              </div>
              <div className="flex items-center gap-1">
                <button
                  disabled={busy}
                  onClick={() => void onCitizenReport(selectedIncident.id, true)}
                  className="px-2 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-[10px] font-semibold flex items-center gap-1"
                >
                  <ThumbsUp className="w-3 h-3" /> Yes
                </button>
                <button
                  disabled={busy}
                  onClick={() => void onCitizenReport(selectedIncident.id, false)}
                  className="px-2 py-1 rounded-lg bg-slate-200 text-slate-800 hover:bg-slate-300 dark:bg-white/10 dark:text-white text-[10px] font-semibold flex items-center gap-1"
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
                className="w-full flex items-center justify-center gap-1.5 rounded-xl bg-slate-900 text-white dark:bg-white dark:text-slate-950 px-2.5 py-2 text-[11px] font-semibold hover:opacity-90"
              >
                <Download className="w-3.5 h-3.5" />
                Export Situation Report (JSON)
              </button>
            )}
          </div>

          {/* Geofence Threats / ETI */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide">
              <ShieldAlert className="w-3.5 h-3.5 text-amber-500" />
              Geofence ETI Ranking
            </div>
            {threats.length === 0 ? (
              <div className="text-xs text-slate-500 dark:text-slate-400">
                No geofences configured.
              </div>
            ) : (
              <div className="space-y-1.5">
                {threats.map((t) => (
                  <div
                    key={t.zone_id}
                    className={`p-2 rounded-xl border text-xs ${
                      t.intersects_now || (t.eti_hours !== null && t.eti_hours <= 1.0)
                        ? "bg-red-500/10 border-red-500/40"
                        : t.eti_hours !== null && t.eti_hours <= 3.0
                          ? "bg-orange-500/10 border-orange-500/40"
                          : "oew-glass-sub"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-semibold truncate">{t.zone_name}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-slate-200/80 dark:bg-white/10">
                        {t.priority}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[11px] text-slate-600 dark:text-slate-300 mt-1">
                      <span>{t.distance_km.toFixed(1)} km</span>
                      <span className="font-semibold">
                        {t.intersects_now ? (
                          <span className="text-red-600 dark:text-red-400 flex items-center gap-1">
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
