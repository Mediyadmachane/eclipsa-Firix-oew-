"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertCircle, RefreshCw, Satellite } from "lucide-react";
import IncidentSidebar from "@/components/IncidentSidebar";
import OperationsDrawer from "@/components/OperationsDrawer";
import type { LayerVisibility } from "@/components/RadarMap";
import TimePlaybackBar from "@/components/TimePlaybackBar";
import { oewApi, WS_BASE } from "@/lib/api";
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

const RadarMap = dynamic(() => import("@/components/RadarMap"), {
  ssr: false,
  loading: () => (
    <div className="w-full h-full flex items-center justify-center bg-obsidian text-gray-400 text-sm">
      Initializing Orbital Earth-Watch Tactical Map...
    </div>
  ),
});

export default function CommandDashboardPage() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [detections, setDetections] = useState<ThermalDetection[]>([]);
  const [heatSources, setHeatSources] = useState<HeatSource[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [selectedIncident, setSelectedIncident] = useState<Incident | null>(null);
  const [snapshots, setSnapshots] = useState<IncidentSnapshot[]>([]);
  const [eonetEvents, setEonetEvents] = useState<EonetEvent[]>([]);
  const [spread, setSpread] = useState<SpreadResponse | null>(null);
  const [threats, setThreats] = useState<Threat[]>([]);
  const [geofences, setGeofences] = useState<Geofence[]>([]);
  const [depots, setDepots] = useState<UavDepot[]>([]);
  const [selectedDepotId, setSelectedDepotId] = useState<string>("");
  const [alerts, setAlerts] = useState<AlertLog[]>([]);
  const [alertStats, setAlertStats] = useState<AlertStats | null>(null);
  const [teams, setTeams] = useState<EmergencyTeam[]>([]);
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [planPreview, setPlanPreview] = useState<MissionPlanPreview | null>(null);
  const [activeMission, setActiveMission] = useState<UavMission | null>(null);
  const [decisions, setDecisions] = useState<DecisionLog[]>([]);

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [cutoffTs, setCutoffTs] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [basemap, setBasemap] = useState<"dark" | "satellite">("dark");
  const [layers, setLayers] = useState<LayerVisibility>({
    detections: true,
    noise: false,
    heatSources: true,
    incidents: true,
    eonetVerified: true,
    spread: true,
    geofences: true,
    depots: true,
    uav: true,
  });

  const loadIncidentDetails = useCallback(async (inc: Incident) => {
    const [snaps, sp, th] = await Promise.all([
      oewApi.incidentHistory(inc.id),
      oewApi.incidentSpread(inc.id),
      oewApi.incidentThreats(inc.id),
    ]);
    setSnapshots(snaps);
    setSpread(sp);
    setThreats(th.threats);
  }, []);

  const refreshAll = useCallback(async () => {
    setErrorMsg(null);
    try {
      const [h, detRes, hs, incs, evRes, gfs, deps, alr, stats, msns, decs, tms, sum] =
        await Promise.all([
          oewApi.health(),
          oewApi.detections(5000),
          oewApi.heatSources(),
          oewApi.incidents(),
          oewApi.events(),
          oewApi.geofences(),
          oewApi.depots(),
          oewApi.alerts(100),
          oewApi.alertStats(),
          oewApi.missions(),
          oewApi.decisions(),
          oewApi.teams(),
          oewApi.dashboardSummary(),
        ]);
      setHealth(h);
      setDetections(detRes.items);
      setHeatSources(hs);
      setIncidents(incs);
      setEonetEvents(evRes.items);
      setGeofences(gfs);
      setDepots(deps);
      setAlerts(alr);
      setAlertStats(stats);
      setDecisions(decs);
      setTeams(tms);
      setSummary(sum);

      if (deps.length > 0 && !selectedDepotId) {
        setSelectedDepotId(deps[0].depot_id);
      }
      if (msns.length > 0) {
        setActiveMission(msns[0]);
      }
      const nextInc =
        incs.find((x) => x.id === selectedIncident?.id) ?? incs[0] ?? null;
      setSelectedIncident(nextInc);
      if (nextInc) {
        await loadIncidentDetails(nextInc);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to connect to OEW API");
    } finally {
      setLoading(false);
    }
  }, [loadIncidentDetails, selectedDepotId, selectedIncident?.id]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  // WebSocket live telemetry subscription for active/returning missions
  useEffect(() => {
    if (!activeMission || !["ACTIVE", "RETURNING"].includes(activeMission.status)) {
      return;
    }
    const ws = new WebSocket(`${WS_BASE}/uav/missions/${activeMission.id}/ws`);
    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.error) return;
        setActiveMission((prev) =>
          prev
            ? {
                ...prev,
                status: msg.status,
                current_phase: msg.phase,
                current_lat: msg.lat,
                current_lon: msg.lon,
                current_heading_deg: msg.heading_deg,
                current_ground_speed_kmh: msg.ground_speed_kmh,
                current_battery_pct: msg.battery_pct,
                wind_speed_kmh: msg.wind_speed_kmh,
                downwind_bearing_deg: msg.downwind_bearing_deg,
                headwind_kmh: msg.headwind_kmh,
                crosswind_kmh: msg.crosswind_kmh,
                achieved_coverage_pct: msg.coverage_pct,
                current_waypoint_idx: msg.waypoint_idx,
                trail: msg.trail,
              }
            : prev
        );
      } catch {
        // Ignore malformed frame
      }
    };
    return () => ws.close();
  }, [activeMission?.id, activeMission?.status]);

  const { minTs, maxTs } = useMemo(() => {
    if (detections.length === 0) return { minTs: null, maxTs: null };
    let lo = Infinity;
    let hi = -Infinity;
    for (const d of detections) {
      const t = new Date(d.acq_time).getTime();
      if (t < lo) lo = t;
      if (t > hi) hi = t;
    }
    return { minTs: lo, maxTs: hi };
  }, [detections]);

  useEffect(() => {
    if (!playing || minTs === null || maxTs === null) return;
    const timer = setInterval(() => {
      setCutoffTs((prev) => {
        const cur = prev ?? minTs;
        const next = cur + 3600000 * 3;
        if (next >= maxTs) {
          setPlaying(false);
          return null;
        }
        return next;
      });
    }, 700);
    return () => clearInterval(timer);
  }, [playing, minTs, maxTs]);

  const handleSelectIncident = async (inc: Incident) => {
    setSelectedIncident(inc);
    setPlanPreview(null);
    try {
      await loadIncidentDetails(inc);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed loading incident details");
    }
  };

  const handlePreviewPlan = async () => {
    if (!selectedIncident || !selectedDepotId) return;
    setBusy(true);
    try {
      const p = await oewApi.planUav(selectedIncident.id, selectedDepotId);
      setPlanPreview(p);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to plan UAV route");
    } finally {
      setBusy(false);
    }
  };

  const handleLaunchMission = async () => {
    if (!selectedIncident || !selectedDepotId) return;
    setBusy(true);
    try {
      const m = await oewApi.createMission(selectedIncident.id, selectedDepotId);
      let finalM = m;
      if (m.feasibility_status !== "NO_GO") {
        finalM = await oewApi.startMission(m.id);
      }
      setActiveMission(finalM);
      setDecisions(await oewApi.decisions());
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to launch mission");
    } finally {
      setBusy(false);
    }
  };

  const handleTickMission = async (seconds: number) => {
    if (!activeMission) return;
    setBusy(true);
    try {
      const updated = await oewApi.tickMission(activeMission.id, seconds);
      setActiveMission(updated);
    } finally {
      setBusy(false);
    }
  };

  const handleAbortMission = async () => {
    if (!activeMission) return;
    setBusy(true);
    try {
      const updated = await oewApi.abortMission(activeMission.id);
      setActiveMission(updated);
      setDecisions(await oewApi.decisions());
    } finally {
      setBusy(false);
    }
  };

  const handleInjectEvent = async (payload: Record<string, unknown>) => {
    setBusy(true);
    try {
      await oewApi.injectEvent(payload);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Event injection failed");
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateLifecycle = async (incidentId: number, lifecycleState: string) => {
    setBusy(true);
    try {
      await oewApi.updateLifecycle(incidentId, lifecycleState);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed updating lifecycle");
    } finally {
      setBusy(false);
    }
  };

  const handleCitizenReport = async (incidentId: number, confirmsFire: boolean) => {
    setBusy(true);
    try {
      await oewApi.submitCitizenReport(incidentId, confirmsFire);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed submitting citizen report");
    } finally {
      setBusy(false);
    }
  };

  const handleAcknowledgeAlert = async (alertId: number) => {
    setBusy(true);
    try {
      await oewApi.acknowledgeAlert(alertId);
      await refreshAll();
    } finally {
      setBusy(false);
    }
  };

  const handleResolveAlert = async (alertId: number) => {
    setBusy(true);
    try {
      await oewApi.resolveAlert(alertId);
      await refreshAll();
    } finally {
      setBusy(false);
    }
  };

  const handleLocateIncident = async (incidentId: number) => {
    const target = incidents.find((x) => x.id === incidentId);
    if (target) {
      await handleSelectIncident(target);
    }
  };

  const handleDispatchTeam = async (teamId: number, incidentId: number) => {
    setBusy(true);
    try {
      await oewApi.dispatchTeam(teamId, incidentId);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed dispatching ground team");
    } finally {
      setBusy(false);
    }
  };

  const handleUpdateTeamStatus = async (
    teamId: number,
    status: string,
    needsSupport?: boolean
  ) => {
    setBusy(true);
    try {
      await oewApi.updateTeamStatus(teamId, status, needsSupport);
      await refreshAll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed updating team status");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="relative w-screen h-screen overflow-hidden bg-obsidian select-none">
      {/* Full-screen Tactical Map */}
      <RadarMap
        detections={detections}
        heatSources={heatSources}
        incidents={incidents}
        selectedIncident={selectedIncident}
        snapshots={snapshots}
        eonetEvents={eonetEvents}
        spreadHorizons={spread?.horizons ?? []}
        threats={threats}
        geofences={geofences}
        depots={depots}
        teams={teams}
        activeMission={activeMission}
        plannedWaypoints={planPreview?.waypoints ?? []}
        layers={layers}
        basemap={basemap}
        playbackCutoffMs={cutoffTs}
        onSelectIncident={handleSelectIncident}
      />

      {/* Top Command Banner + Simulation/Estimate Disclaimer */}
      <header className="absolute top-3 left-3 right-3 z-20 flex items-center justify-between gap-3 pointer-events-none">
        <div className="bg-gray-900/90 backdrop-blur-md border border-gray-800 rounded-xl px-4 py-2 shadow-xl flex items-center gap-3 pointer-events-auto">
          <div className="w-8 h-8 rounded-lg bg-orange-500/20 border border-orange-400/40 flex items-center justify-center">
            <Satellite className="w-4 h-4 text-orange-400" />
          </div>
          <div>
            <h1 className="text-sm font-bold tracking-wide text-white">
              ORBITAL EARTH-WATCH (OEW)
            </h1>
            <p className="text-[11px] text-gray-400">
              Space-to-Ground Wildfire Radar &bull; North Africa / Mediterranean
            </p>
          </div>
          {health && (
            <span className="ml-2 text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 border border-emerald-500/30 text-emerald-300">
              {health.counts.detections ?? 0} detections &bull;{" "}
              {health.postgis_enabled ? "PostGIS" : health.database}
            </span>
          )}
          {summary && (
            <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/15 border border-sky-500/30 text-sky-200">
              Confirmed {summary.confirmed_incidents}/{summary.active_incidents} &bull; Zones{" "}
              {summary.threatened_zones} &bull; Teams {summary.deployed_teams} &bull; Unack{" "}
              {summary.unacknowledged_critical_alerts}
            </span>
          )}
        </div>

        <div className="bg-amber-950/85 backdrop-blur-md border border-amber-500/40 rounded-xl px-3.5 py-2 text-[11px] text-amber-200 font-medium shadow-xl pointer-events-auto">
          DISCLAIMER: UAV operations are <strong>SIMULATED</strong> only. Footprints &amp; spread
          cones are <strong>simplified operational estimates</strong> unless marked verified.
        </div>

        <button
          onClick={() => void refreshAll()}
          disabled={loading || busy}
          className="bg-gray-900/90 hover:bg-gray-800 backdrop-blur-md border border-gray-700 rounded-xl px-3 py-2 text-xs text-gray-200 flex items-center gap-1.5 shadow-xl pointer-events-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </header>

      {/* Error Banner */}
      {errorMsg && (
        <div className="absolute top-20 left-1/2 -translate-x-1/2 z-30 bg-red-950/95 border border-red-500/60 text-red-200 px-4 py-2 rounded-xl text-xs flex items-center gap-2 shadow-2xl">
          <AlertCircle className="w-4 h-4 text-red-400" />
          <span>{errorMsg}</span>
          <button
            onClick={() => setErrorMsg(null)}
            className="ml-2 text-red-300 hover:text-white font-bold"
          >
            ✕
          </button>
        </div>
      )}

      {/* Left & Right Command Panels */}
      <div className="absolute top-20 bottom-24 left-3 right-3 z-10 flex justify-between gap-4 pointer-events-none">
        <IncidentSidebar
          incidents={incidents}
          selectedIncident={selectedIncident}
          snapshots={snapshots}
          spread={spread}
          threats={threats}
          busy={busy}
          onSelectIncident={handleSelectIncident}
          onUpdateLifecycle={handleUpdateLifecycle}
          onCitizenReport={handleCitizenReport}
        />

        <OperationsDrawer
          selectedIncident={selectedIncident}
          incidents={incidents}
          depots={depots}
          selectedDepotId={selectedDepotId}
          onSelectDepotId={setSelectedDepotId}
          planPreview={planPreview}
          activeMission={activeMission}
          alerts={alerts}
          alertStats={alertStats}
          decisions={decisions}
          teams={teams}
          busy={busy}
          onPreviewPlan={handlePreviewPlan}
          onLaunchMission={handleLaunchMission}
          onTickMission={handleTickMission}
          onAbortMission={handleAbortMission}
          onInjectEvent={handleInjectEvent}
          onAcknowledgeAlert={handleAcknowledgeAlert}
          onResolveAlert={handleResolveAlert}
          onLocateIncident={handleLocateIncident}
          onDispatchTeam={handleDispatchTeam}
          onUpdateTeamStatus={handleUpdateTeamStatus}
        />
      </div>

      {/* Bottom Time Slider & Layer Toggles */}
      <div className="absolute bottom-3 left-3 right-3 z-20 pointer-events-none">
        <TimePlaybackBar
          minTs={minTs}
          maxTs={maxTs}
          cutoffTs={cutoffTs}
          playing={playing}
          onTogglePlay={() => setPlaying((p) => !p)}
          onChangeCutoff={setCutoffTs}
          layers={layers}
          onToggleLayer={(key) => setLayers((prev) => ({ ...prev, [key]: !prev[key] }))}
          basemap={basemap}
          onToggleBasemap={() =>
            setBasemap((b) => (b === "dark" ? "satellite" : "dark"))
          }
        />
      </div>
    </main>
  );
}
