"use client";

import { AlertTriangle, Flame, ShieldAlert, TrendingUp } from "lucide-react";
import type { Incident, IncidentSnapshot, SpreadResponse, Threat } from "@/types/oew";

interface IncidentSidebarProps {
  incidents: Incident[];
  selectedIncident: Incident | null;
  snapshots: IncidentSnapshot[];
  spread: SpreadResponse | null;
  threats: Threat[];
  onSelectIncident: (inc: Incident) => void;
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
  onSelectIncident,
}: IncidentSidebarProps) {
  const latestSnap = snapshots.length > 0 ? snapshots[snapshots.length - 1] : null;
  const h1 = spread?.horizons.find((h) => h.horizon_hours === 1);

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
