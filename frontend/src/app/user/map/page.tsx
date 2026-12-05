"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BarChart3,
  BellRing,
  Check,
  Compass,
  Eye,
  FileCheck2,
  Flame,
  Image as ImageIcon,
  MapPin,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import AppShell from "@/components/shared/AppShell";
import GlassSelect from "@/components/shared/GlassSelect";
import PublicWarningModal from "@/components/user/PublicWarningModal";
import { useRequireRole } from "@/lib/auth";
import { oewApi } from "@/lib/api";
import {
  ALGERIA_WILAYAS,
  CITIZEN_REPORT_CATEGORIES,
  formatCategoryLabel,
  formatReviewStatus,
  getReadWarningIds,
  markWarningReadLocal,
  reviewStatusBadgeClass,
  severityBadgeClass,
} from "@/lib/citizen";
import {
  getDeviceLocationCookie,
  getSearchAreaCookie,
  setDeviceLocationCookie,
} from "@/lib/cookies";
import { useRealtimeStream } from "@/lib/realtime";
import type {
  PublicCitizenReportItem,
  PublicDangerZone,
  PublicDashboardSummary,
  PublicIncidentItem,
  PublicMatchedAlertsResponse,
  PublicWarningItem,
} from "@/types/oew";

const RadarMap = dynamic(() => import("@/components/RadarMap"), {
  ssr: false,
  loading: () => (
    <div className="flex h-full items-center justify-center oew-canvas-bg text-xs text-slate-500 dark:text-slate-400">
      Loading Public Safety Map…
    </div>
  ),
});

export default function CitizenPublicMapPage() {
  const { loading: authLoading, authorized } = useRequireRole([
    "CITIZEN",
    "EMERGENCY_TEAM",
    "ADMIN",
  ]);

  const [summary, setSummary] = useState<PublicDashboardSummary | null>(null);
  const [warnings, setWarnings] = useState<PublicWarningItem[]>([]);
  const [zones, setZones] = useState<PublicDangerZone[]>([]);
  const [publicIncidents, setPublicIncidents] = useState<PublicIncidentItem[]>([]);
  const [selectedIncident, setSelectedIncident] = useState<PublicIncidentItem | null>(null);
  const [matchedAlerts, setMatchedAlerts] = useState<PublicMatchedAlertsResponse | null>(null);
  const [myReports, setMyReports] = useState<PublicCitizenReportItem[]>([]);

  const [regionFilter, setRegionFilter] = useState<string>("ALL");
  const [regionSearch, setRegionSearch] = useState<string>("");
  const [mapFocus, setMapFocus] = useState<[number, number] | null>(null);
  const [basemap, setBasemap] = useState<"dark" | "satellite">("dark");
  const [activityDaysFilter, setActivityDaysFilter] = useState<"ALL" | "7" | "30">("ALL");

  const [readIds, setReadIds] = useState<number[]>([]);
  const [modalWarning, setModalWarning] = useState<PublicWarningItem | null>(null);

  const [loadingData, setLoadingData] = useState<boolean>(true);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Report Form state
  const [category, setCategory] = useState("SMOKE_PLUME");
  const [reportRegion, setReportRegion] = useState("Tizi Ouzou");
  const [locationLabel, setLocationLabel] = useState("");
  const [observedAt, setObservedAt] = useState(() => {
    const now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    return now.toISOString().slice(0, 16);
  });
  const [note, setNote] = useState("");
  const [contactInfo, setContactInfo] = useState("");
  const [attachmentName, setAttachmentName] = useState<string | null>(null);
  const [attachmentData, setAttachmentData] = useState<string | null>(null);
  const [showCoords, setShowCoords] = useState(false);
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const loadAll = useCallback(async (activeRegion: string) => {
    setLoadingData(true);
    setError(null);
    const devPref = getDeviceLocationCookie();
    const seaPref = getSearchAreaCookie();

    try {
      const [sum, ws, zs, incs, reps, matched] = await Promise.all([
        oewApi.publicDashboardSummary(activeRegion),
        oewApi.publicWarnings(),
        oewApi.publicDangerZones(),
        oewApi.publicIncidents(activeRegion),
        oewApi.myPublicReports(),
        oewApi.publicMatchedAlerts({
          device_lat: devPref?.lat,
          device_lon: devPref?.lon,
          device_radius_km: devPref?.radius_km,
          search_label: seaPref?.label || undefined,
          search_lat: seaPref?.lat ?? undefined,
          search_lon: seaPref?.lon ?? undefined,
          search_radius_km: seaPref?.radius_km,
        }),
      ]);
      setSummary(sum);
      setWarnings(ws);
      setZones(zs);
      setPublicIncidents(incs);
      setSelectedIncident((prev) => {
        if (!prev) return incs[0] ?? null;
        return incs.find((x) => x.id === prev.id) ?? incs[0] ?? null;
      });
      setMyReports(reps);
      setMatchedAlerts(matched);
      setLastUpdatedAt(new Date().toISOString());
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Unable to load regional safety data from server."
      );
    } finally {
      setLoadingData(false);
    }
  }, []);

  useEffect(() => {
    setReadIds(getReadWarningIds());
    const seaPref = getSearchAreaCookie();
    if (seaPref?.label) {
      setReportRegion(seaPref.label);
    }
  }, []);

  useEffect(() => {
    if (authorized) {
      void loadAll(regionFilter);
    }
  }, [authorized, regionFilter, loadAll]);

  useRealtimeStream(authorized, (evt) => {
    if (
      evt.type === "PUBLIC_WARNING_PUBLISHED" ||
      evt.type === "PUBLIC_WARNING_WITHDRAWN" ||
      evt.type === "CITIZEN_REPORT_REVIEWED"
    ) {
      void loadAll(regionFilter);
    }
  });

  const handleRegionChange = (nextRegion: string) => {
    setRegionFilter(nextRegion);
    if (nextRegion === "ALL") {
      setMapFocus(null);
      return;
    }
    const found = ALGERIA_WILAYAS.find(
      (w) => w.label.toLowerCase() === nextRegion.toLowerCase()
    );
    if (found) {
      setMapFocus([found.lat, found.lon]);
    }
  };

  const handleRegionSearch = async (e: FormEvent) => {
    e.preventDefault();
    const q = regionSearch.trim();
    if (!q) return;
    const localMatch = ALGERIA_WILAYAS.find((w) =>
      w.label.toLowerCase().includes(q.toLowerCase())
    );
    if (localMatch) {
      setRegionFilter(localMatch.label);
      setMapFocus([localMatch.lat, localMatch.lon]);
      return;
    }
    try {
      const hits = await oewApi.geocode(q);
      if (hits.length > 0) {
        setMapFocus([hits[0].lat, hits[0].lon]);
      }
    } catch {
      // fallback silently if offline
    }
  };

  const handleUseMyLocation = () => {
    setFormError(null);
    if (!navigator.geolocation) {
      setFormError("Browser location is unavailable on this device.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const nextLat = Number(pos.coords.latitude.toFixed(5));
        const nextLon = Number(pos.coords.longitude.toFixed(5));
        setLat(String(nextLat));
        setLon(String(nextLon));
        setShowCoords(true);
        setDeviceLocationCookie({
          lat: nextLat,
          lon: nextLon,
          radius_km: 50,
          source: "GPS",
          updated_at: new Date().toISOString(),
        });
        void oewApi
          .savePublicAlertCookies({
            device_lat: nextLat,
            device_lon: nextLon,
            device_radius_km: 50,
            device_source: "GPS",
          })
          .then(() => loadAll(regionFilter));
      },
      () => {
        setFormError(
          "Location permission was not granted. You can still submit a report using a region or landmark."
        );
      }
    );
  };

  const handleAttachmentChange = (file: File | null) => {
    setFormError(null);
    if (!file) {
      setAttachmentName(null);
      setAttachmentData(null);
      return;
    }
    const allowed = ["image/png", "image/jpeg", "image/webp"];
    if (!allowed.includes(file.type)) {
      setFormError("Only PNG, JPEG, or WebP images are supported as optional attachments.");
      return;
    }
    if (file.size > 1_400_000) {
      setFormError("Photo attachment must be smaller than 1.4 MB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setAttachmentName(file.name);
        setAttachmentData(reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleSubmitReport = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setFormError(null);
    setFeedback(null);

    const cleanNote = note.trim();
    if (cleanNote.length < 4) {
      setFormError("Please enter a short description of what you observed (at least 4 characters).");
      return;
    }

    const hasLat = lat.trim() !== "";
    const hasLon = lon.trim() !== "";
    if (hasLat !== hasLon) {
      setFormError("Please provide both latitude and longitude, or leave both blank.");
      return;
    }
    let parsedLat: number | undefined;
    let parsedLon: number | undefined;
    if (hasLat && hasLon) {
      parsedLat = Number(lat);
      parsedLon = Number(lon);
      if (
        Number.isNaN(parsedLat) ||
        Number.isNaN(parsedLon) ||
        parsedLat < -90 ||
        parsedLat > 90 ||
        parsedLon < -180 ||
        parsedLon > 180
      ) {
        setFormError("Coordinates must be valid values (latitude -90..90, longitude -180..180).");
        return;
      }
    }

    setBusy(true);
    try {
      const created = await oewApi.submitPublicReport({
        category,
        note: cleanNote,
        region: reportRegion || undefined,
        location_label: locationLabel.trim() || undefined,
        observed_at: observedAt ? new Date(observedAt).toISOString() : undefined,
        contact_info: contactInfo.trim() || undefined,
        attachment_name: attachmentName || undefined,
        attachment_data: attachmentData || undefined,
        reporter_lat: parsedLat,
        reporter_lon: parsedLon,
      });
      setNote("");
      setLocationLabel("");
      setAttachmentName(null);
      setAttachmentData(null);
      setFeedback(
        `Observation ${created.reference || `REP-${created.id}`} submitted (${formatReviewStatus(
          created.review_status
        )}). Thank you — Civil Protection operators will review it.`
      );
      await loadAll(regionFilter);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to submit sighting report.");
    } finally {
      setBusy(false);
    }
  };

  const handleOpenWarning = (w: PublicWarningItem) => {
    setModalWarning(w);
    const next = markWarningReadLocal(w.id);
    setReadIds(next);
  };

  const handleMarkRead = (id: number) => {
    setReadIds(markWarningReadLocal(id));
  };

  const regionOptions = useMemo(() => {
    const base = summary?.available_regions ?? ALGERIA_WILAYAS.map((w) => w.label);
    return [{ value: "ALL", label: "All Monitored Regions" }, ...base.map((r) => ({ value: r, label: r }))];
  }, [summary]);

  const displayedWarnings = useMemo(() => {
    if (regionFilter === "ALL") return warnings;
    const q = regionFilter.toLowerCase();
    const matched = warnings.filter(
      (w) => w.area_summary.toLowerCase().includes(q) || w.title.toLowerCase().includes(q)
    );
    return matched.length > 0 ? matched : warnings;
  }, [warnings, regionFilter]);

  const monitoredRegionLabel = useMemo(() => {
    if (regionFilter !== "ALL") return regionFilter;
    if (matchedAlerts?.search_area_cookie?.label) return matchedAlerts.search_area_cookie.label;
    return "All Regions";
  }, [regionFilter, matchedAlerts]);

  const regionalActivity = useMemo(() => {
    const items = summary?.regional_activity ?? [];
    if (activityDaysFilter === "ALL") return items;
    const limitDays = activityDaysFilter === "7" ? 7 : 30;
    return items.slice(-limitDays);
  }, [summary, activityDaysFilter]);

  if (authLoading || !authorized) {
    return (
      <div className="flex h-screen items-center justify-center oew-canvas-bg text-sm text-slate-500 dark:text-slate-400">
        Loading Public Safety Portal…
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        {/* Heading & Actions */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-orange-500 dark:text-amber-400">
              Public Safety Portal
            </p>
            <h1 className="text-2xl font-bold text-slate-900 dark:text-white">
              Regional Wildfire Overview
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Official Civil Protection warnings, approved wildfire summaries, and safe citizen
              observation reporting.
              {lastUpdatedAt && (
                <span className="ml-2 text-slate-600 dark:text-slate-300">
                  · Updated {new Date(lastUpdatedAt).toLocaleTimeString()}
                </span>
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setBasemap((b) => (b === "dark" ? "satellite" : "dark"))}
              className="rounded-full oew-glass-pill px-3.5 py-2 text-xs font-medium text-slate-800 dark:text-slate-100"
            >
              Basemap: {basemap === "dark" ? "Dark" : "Satellite"}
            </button>
            <button
              type="button"
              disabled={loadingData}
              onClick={() => void loadAll(regionFilter)}
              className="flex items-center gap-1.5 rounded-full oew-glass-pill px-3.5 py-2 text-xs font-medium text-slate-800 dark:text-slate-100 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loadingData ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        {/* 4 Compact Summary Statistics Cards */}
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-2xl oew-glass-card p-4 space-y-1">
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              <span>Published Incidents</span>
              <Flame className="h-4 w-4 text-orange-500" />
            </div>
            <div className="text-2xl font-bold text-slate-900 dark:text-white">
              {error ? "—" : summary?.published_incidents_count ?? 0}
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Publicly approved in {monitoredRegionLabel}
            </p>
          </div>

          <div className="rounded-2xl oew-glass-card p-4 space-y-1">
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              <span>Active Public Warnings</span>
              <ShieldAlert className="h-4 w-4 text-red-500" />
            </div>
            <div className="text-2xl font-bold text-slate-900 dark:text-white">
              {error ? "—" : summary?.active_warnings_count ?? 0}
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Issued for {monitoredRegionLabel}
            </p>
          </div>

          <Link
            href="/user/alerts"
            className="rounded-2xl oew-glass-card p-4 space-y-1 hover:opacity-95 transition block"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              <span>Monitored Region</span>
              <Compass className="h-4 w-4 text-sky-500" />
            </div>
            <div className="text-lg font-bold text-slate-900 dark:text-white truncate">
              {monitoredRegionLabel}
            </div>
            <p className="text-[11px] text-sky-700 dark:text-sky-300">
              Manage area &amp; alert preferences →
            </p>
          </Link>

          <Link
            href="/user/reports"
            className="rounded-2xl oew-glass-card p-4 space-y-1 hover:opacity-95 transition block"
          >
            <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              <span>My Reports</span>
              <FileCheck2 className="h-4 w-4 text-emerald-500" />
            </div>
            <div className="text-2xl font-bold text-slate-900 dark:text-white">
              {error ? "—" : summary?.my_reports_total ?? 0}
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              {summary?.my_reports_pending ?? 0} pending operator review →
            </p>
          </Link>
        </div>

        {/* Public Safety Notice */}
        {error ? (
          <div className="flex items-start gap-3 rounded-2xl border border-red-500/40 bg-red-500/10 px-4 py-3 text-xs text-red-800 dark:text-red-200">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-500" />
            <div>
              <p className="font-semibold">Unable to verify live public warning feed</p>
              <p className="mt-0.5 opacity-90">
                {error} Please retry refresh or contact Civil Protection directly (14 / 1021) if you
                observe active danger.
              </p>
            </div>
          </div>
        ) : displayedWarnings.length > 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-red-500/35 bg-red-500/10 px-4 py-3 text-xs text-slate-900 dark:text-white">
            <div className="flex items-start gap-3">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-red-500" />
              <div>
                <p className="font-semibold">
                  Latest Official Warning: {displayedWarnings[0].title} ({displayedWarnings[0].severity})
                </p>
                <p className="mt-0.5 text-slate-700 dark:text-slate-200">
                  {displayedWarnings[0].area_summary} — {displayedWarnings[0].public_message}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => handleOpenWarning(displayedWarnings[0])}
              className="rounded-full bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14] px-3.5 py-1.5 text-xs font-semibold hover:opacity-90 shrink-0"
            >
              Read Advisory
            </button>
          </div>
        ) : (
          <div className="flex items-start gap-3 rounded-2xl border border-sky-500/30 bg-sky-500/10 px-4 py-3 text-xs text-sky-900 dark:text-sky-100">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-sky-600 dark:text-sky-400" />
            <div>
              <p className="font-semibold">
                No reviewed public warnings are currently displayed. Absence of published warnings
                does not guarantee fire-free conditions.
              </p>
              <p className="mt-0.5 text-sky-800/80 dark:text-sky-200/80">
                If you observe active flames or heavy smoke, prioritize evacuation and contact local
                Civil Protection services immediately.
              </p>
            </div>
          </div>
        )}

        {/* Map (Left 2 cols) + Active Public Advisories (Right 1 col) */}
        <div className="grid gap-6 lg:grid-cols-3 items-start">
          <div className="lg:col-span-2 space-y-4">
            <div className="overflow-hidden rounded-2xl oew-glass-card">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 dark:border-white/10 px-4 py-2.5 text-xs">
                <span className="flex items-center gap-2 font-semibold text-slate-900 dark:text-white">
                  <Compass className="h-4 w-4 text-amber-400" />
                  Public Wildfire &amp; Safety Map ({publicIncidents.length} incidents · {zones.length} zones)
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <form onSubmit={handleRegionSearch} className="relative flex items-center">
                    <Search className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-slate-400" />
                    <input
                      type="text"
                      value={regionSearch}
                      onChange={(e) => setRegionSearch(e.target.value)}
                      placeholder="Search wilaya..."
                      className="w-32 sm:w-40 rounded-lg oew-glass-input pl-7 pr-2.5 py-1.5 text-[11px] text-slate-900 dark:text-white"
                    />
                  </form>
                  <GlassSelect
                    variant="compact"
                    value={regionFilter}
                    onChange={handleRegionChange}
                    aria-label="Filter by region"
                    className="min-w-[155px]"
                    options={regionOptions}
                  />
                </div>
              </div>

              <div className="h-[360px] sm:h-[420px]">
                <RadarMap
                  detections={[]}
                  heatSources={[]}
                  incidents={[]}
                  selectedIncident={null}
                  snapshots={[]}
                  eonetEvents={[]}
                  spreadHorizons={[]}
                  threats={[]}
                  geofences={[]}
                  depots={[]}
                  teams={[]}
                  activeMission={null}
                  plannedWaypoints={[]}
                  publicMode={true}
                  publicZones={zones}
                  publicIncidents={publicIncidents}
                  selectedPublicIncident={selectedIncident}
                  onSelectPublicIncident={setSelectedIncident}
                  publicFocusTarget={mapFocus}
                  deviceCircle={
                    matchedAlerts?.device_cookie
                      ? {
                          lat: matchedAlerts.device_cookie.lat,
                          lon: matchedAlerts.device_cookie.lon,
                          radius_km: matchedAlerts.device_cookie.radius_km,
                        }
                      : null
                  }
                  searchCircle={
                    matchedAlerts?.search_area_cookie &&
                    matchedAlerts.search_area_cookie.lat != null &&
                    matchedAlerts.search_area_cookie.lon != null
                      ? {
                          label: matchedAlerts.search_area_cookie.label,
                          lat: matchedAlerts.search_area_cookie.lat,
                          lon: matchedAlerts.search_area_cookie.lon,
                          radius_km: matchedAlerts.search_area_cookie.radius_km,
                        }
                      : null
                  }
                  layers={{
                    detections: false,
                    noise: false,
                    heatSources: false,
                    incidents: false,
                    eonetVerified: false,
                    spread: false,
                    geofences: false,
                    depots: false,
                    uav: false,
                  }}
                  basemap={basemap}
                  playbackCutoffMs={null}
                  onSelectIncident={() => {}}
                />
              </div>
            </div>

            {/* Selected Public Incident Detail Panel */}
            {selectedIncident && (
              <div className="rounded-2xl oew-glass-card p-4 space-y-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200/80 dark:border-white/10 pb-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-bold text-slate-900 dark:text-white">
                      {selectedIncident.reference}
                    </span>
                    <span className="font-semibold text-slate-800 dark:text-slate-100">
                      {selectedIncident.name}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${severityBadgeClass(
                        selectedIncident.severity
                      )}`}
                    >
                      {selectedIncident.severity}
                    </span>
                  </div>
                  <span className="rounded-full bg-slate-900/10 dark:bg-white/10 px-2.5 py-0.5 text-[10px] font-semibold">
                    {selectedIncident.status}
                  </span>
                </div>

                <div className="grid gap-2.5 sm:grid-cols-4">
                  <div className="oew-glass-sub rounded-xl p-2.5">
                    <div className="text-[10px] text-slate-500 dark:text-slate-400">Region</div>
                    <div className="font-semibold mt-0.5">{selectedIncident.region}</div>
                  </div>
                  <div className="oew-glass-sub rounded-xl p-2.5">
                    <div className="text-[10px] text-slate-500 dark:text-slate-400">
                      Classification
                    </div>
                    <div className="font-semibold mt-0.5">{selectedIncident.classification}</div>
                  </div>
                  <div className="oew-glass-sub rounded-xl p-2.5">
                    <div className="text-[10px] text-slate-500 dark:text-slate-400">
                      Generalized Area
                    </div>
                    <div className="font-semibold mt-0.5">
                      {selectedIncident.estimated_area_km2 != null
                        ? `${selectedIncident.estimated_area_km2.toFixed(1)} km²`
                        : "Estimating"}
                    </div>
                    <div className="text-[9px] text-slate-500 dark:text-slate-400">
                      {selectedIncident.boundary_status === "verified"
                        ? "Verified perimeter"
                        : "Estimated footprint (not burned area)"}
                    </div>
                  </div>
                  <div className="oew-glass-sub rounded-xl p-2.5">
                    <div className="text-[10px] text-slate-500 dark:text-slate-400">
                      Public Response
                    </div>
                    <div className="font-semibold mt-0.5">
                      {selectedIncident.public_response_summary || "Monitoring active"}
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                  <span>
                    First published:{" "}
                    {new Date(selectedIncident.first_published_at).toLocaleString()}
                  </span>
                  <span>
                    Latest update: {new Date(selectedIncident.latest_updated_at).toLocaleString()}
                  </span>
                </div>

                {selectedIncident.public_response_summary === "Response completed" && (
                  <p className="text-[11px] text-amber-700 dark:text-amber-300">
                    Note: A completed emergency field response does not automatically guarantee that
                    wildfire conditions are fully extinguished.
                  </p>
                )}

                {selectedIncident.safety_instructions.length > 0 && (
                  <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-2.5 text-[11px] text-slate-800 dark:text-slate-100">
                    <strong>Official Safety Instructions:</strong>{" "}
                    {selectedIncident.safety_instructions.join(" ")}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Right Column: Active Public Advisories (NO duplicated Cookie Alerts box) */}
          <section className="rounded-2xl oew-glass-card p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
                <AlertTriangle className="h-4 w-4 text-red-500" />
                Active Public Advisories ({displayedWarnings.length})
              </h2>
              <Link
                href="/user/alerts"
                className="inline-flex items-center gap-1 text-[11px] font-semibold text-sky-700 dark:text-sky-300 hover:underline"
              >
                <BellRing className="h-3 w-3" />
                View All Warnings
              </Link>
            </div>

            <div className="space-y-2.5 max-h-[500px] overflow-y-auto oew-no-scrollbar pr-0.5">
              {displayedWarnings.map((w) => {
                const isRead = readIds.includes(w.id);
                return (
                  <div
                    key={w.id}
                    className="rounded-xl border border-red-500/30 bg-red-500/10 p-3 text-xs space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <span className="font-mono text-[10px] text-slate-500 dark:text-slate-400">
                          WARN-{w.id} · {w.area_summary}
                        </span>
                        <div className="font-semibold text-slate-900 dark:text-white">
                          {w.title}
                        </div>
                      </div>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold shrink-0 ${severityBadgeClass(
                          w.severity
                        )}`}
                      >
                        {w.severity}
                      </span>
                    </div>
                    <p className="text-slate-800 dark:text-slate-100 line-clamp-2">
                      {w.public_message}
                    </p>
                    <p className="rounded-xl oew-glass-sub p-2 text-[11px] text-slate-700 dark:text-slate-200 line-clamp-2">
                      <strong>Guidance:</strong> {w.safety_instructions}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[10px] text-slate-500 dark:text-slate-400">
                      <span>
                        {w.publishing_authority || "Civil Protection Command"} ·{" "}
                        {new Date(w.published_at || w.updated_at).toLocaleDateString()}
                      </span>
                      <div className="flex items-center gap-2">
                        <span
                          className={`inline-flex items-center gap-0.5 font-medium ${
                            isRead
                              ? "text-slate-500 dark:text-slate-400"
                              : "text-amber-700 dark:text-amber-300"
                          }`}
                        >
                          {isRead && <Check className="h-3 w-3" />}
                          {isRead ? "Read" : "Unread"}
                        </span>
                        <button
                          type="button"
                          onClick={() => handleOpenWarning(w)}
                          className="inline-flex items-center gap-1 rounded-full oew-glass-pill px-2.5 py-1 text-[10px] font-semibold text-slate-900 dark:text-white"
                        >
                          <Eye className="h-3 w-3" /> View Details
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
              {displayedWarnings.length === 0 && (
                <p className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">
                  No active public advisories are currently published.
                </p>
              )}
            </div>
          </section>
        </div>

        {/* Report Submission (Left) + Compact My Submitted Reports (Right) */}
        <div className="grid gap-6 lg:grid-cols-2 items-start">
          <form
            onSubmit={handleSubmitReport}
            className="rounded-2xl oew-glass-card p-5 space-y-3"
          >
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
              <MapPin className="h-4 w-4 text-orange-500" />
              Report Suspected Fire or Smoke
            </h2>
            <p className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-[11px] text-amber-800 dark:text-amber-200">
              <strong>Safety reminder:</strong> Do not approach active flames or dense smoke to
              collect information. Submitting a report does not replace calling Civil Protection
              (<strong>14</strong> or <strong>1021</strong>).
            </p>

            {feedback && (
              <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-800 dark:text-emerald-200">
                {feedback}
              </div>
            )}
            {formError && (
              <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-800 dark:text-red-200">
                {formError}
              </div>
            )}

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-slate-500 dark:text-slate-400">
                  Observation Type *
                </label>
                <GlassSelect
                  value={category}
                  onChange={setCategory}
                  aria-label="Observation Type"
                  className="w-full"
                  options={CITIZEN_REPORT_CATEGORIES}
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-500 dark:text-slate-400">
                  Wilaya / Region
                </label>
                <GlassSelect
                  value={reportRegion}
                  onChange={setReportRegion}
                  aria-label="Wilaya or Region"
                  className="w-full"
                  options={ALGERIA_WILAYAS.map((w) => ({ value: w.label, label: w.label }))}
                />
              </div>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-slate-500 dark:text-slate-400">
                  Approximate Landmark or Location
                </label>
                <input
                  type="text"
                  value={locationLabel}
                  onChange={(e) => setLocationLabel(e.target.value)}
                  placeholder="e.g. West of Yakouren mountain road"
                  className="w-full rounded-lg oew-glass-input px-3 py-2 text-xs text-slate-900 dark:text-white"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-500 dark:text-slate-400">
                  Observation Date &amp; Time
                </label>
                <input
                  type="datetime-local"
                  value={observedAt}
                  onChange={(e) => setObservedAt(e.target.value)}
                  className="w-full rounded-lg oew-glass-input px-3 py-2 text-xs text-slate-900 dark:text-white"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs text-slate-500 dark:text-slate-400">
                Description *
              </label>
              <textarea
                rows={3}
                required
                minLength={4}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="Describe smoke color, wind direction, or distance from road..."
                className="w-full rounded-lg oew-glass-input px-3 py-2 text-xs text-slate-900 dark:text-white"
              />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs text-slate-500 dark:text-slate-400">
                  Optional Photo (PNG/JPEG/WebP, max 1.4 MB)
                </label>
                <label className="flex items-center justify-between gap-2 rounded-lg oew-glass-input px-3 py-2 text-xs text-slate-700 dark:text-slate-200 cursor-pointer">
                  <span className="inline-flex items-center gap-1.5 truncate">
                    <ImageIcon className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    {attachmentName || "Attach existing photo..."}
                  </span>
                  {attachmentName && (
                    <button
                      type="button"
                      onClick={(ev) => {
                        ev.preventDefault();
                        handleAttachmentChange(null);
                      }}
                      className="text-slate-400 hover:text-red-500"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  )}
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    onChange={(e) => handleAttachmentChange(e.target.files?.[0] ?? null)}
                    className="hidden"
                  />
                </label>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-500 dark:text-slate-400">
                  Optional Contact Phone
                </label>
                <input
                  type="text"
                  value={contactInfo}
                  onChange={(e) => setContactInfo(e.target.value)}
                  placeholder="Optional callback number"
                  className="w-full rounded-lg oew-glass-input px-3 py-2 text-xs text-slate-900 dark:text-white"
                />
              </div>
            </div>

            <div className="space-y-2 pt-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <button
                  type="button"
                  onClick={() => setShowCoords((v) => !v)}
                  className="text-[11px] font-medium text-sky-700 dark:text-sky-300 hover:underline"
                >
                  {showCoords
                    ? "Hide optional coordinates"
                    : "+ Add optional approximate coordinates"}
                </button>
                <button
                  type="button"
                  onClick={handleUseMyLocation}
                  className="rounded-full oew-glass-pill px-3 py-1 text-[11px] font-medium text-slate-800 dark:text-slate-100"
                >
                  Use My Location (Optional)
                </button>
              </div>
              {showCoords && (
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="number"
                    step="any"
                    value={lat}
                    onChange={(e) => setLat(e.target.value)}
                    placeholder="Latitude (e.g. 36.712)"
                    className="w-full rounded-lg oew-glass-input px-3 py-1.5 text-xs text-slate-900 dark:text-white"
                  />
                  <input
                    type="number"
                    step="any"
                    value={lon}
                    onChange={(e) => setLon(e.target.value)}
                    placeholder="Longitude (e.g. 4.049)"
                    className="w-full rounded-lg oew-glass-input px-3 py-1.5 text-xs text-slate-900 dark:text-white"
                  />
                </div>
              )}
            </div>

            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-xl bg-orange-600 px-3 py-2.5 text-xs font-semibold text-white hover:bg-orange-500 disabled:opacity-50"
            >
              {busy ? "Submitting Observation…" : "Submit Sighting for Operator Verification"}
            </button>
            <p className="text-[10px] text-slate-500 dark:text-slate-400">
              Submitted observations stay unverified until reviewed by an authorized operator.
            </p>
          </form>

          {/* Compact My Submitted Reports Summary */}
          <section className="rounded-2xl oew-glass-card p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
                <FileCheck2 className="h-4 w-4 text-sky-600 dark:text-sky-400" />
                My Submitted Reports ({myReports.length})
              </h2>
              <Link
                href="/user/reports"
                className="text-xs font-semibold text-sky-700 dark:text-sky-300 hover:underline"
              >
                Open Full Report History →
              </Link>
            </div>
            <div className="space-y-2.5">
              {myReports.slice(0, 5).map((rep) => (
                <div key={rep.id} className="rounded-xl oew-glass-sub p-3 text-xs space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900 dark:text-white">
                      {rep.reference || `REP-${rep.id}`} · {formatCategoryLabel(rep.category)}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${reviewStatusBadgeClass(
                        rep.review_status
                      )}`}
                    >
                      {formatReviewStatus(rep.review_status)}
                    </span>
                  </div>
                  {(rep.region || rep.location_label) && (
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      {[rep.region, rep.location_label].filter(Boolean).join(" · ")}
                    </p>
                  )}
                  <p className="text-slate-700 dark:text-slate-200 line-clamp-2">{rep.note}</p>
                  {rep.admin_feedback && (
                    <p className="text-[11px] text-sky-700 dark:text-sky-300">
                      Operator feedback: {rep.admin_feedback}
                    </p>
                  )}
                  <p className="text-[10px] text-slate-500 dark:text-slate-400">
                    Submitted {new Date(rep.created_at).toLocaleString()}
                  </p>
                </div>
              ))}
              {myReports.length === 0 && (
                <p className="py-8 text-center text-xs text-slate-500 dark:text-slate-400">
                  You have not submitted any sighting reports yet.
                </p>
              )}
            </div>
          </section>
        </div>

        {/* Optional Regional Wildfire Activity Graph (only rendered when historical public data exists) */}
        {regionalActivity.length > 0 && (
          <section className="rounded-2xl oew-glass-card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
                  <BarChart3 className="h-4 w-4 text-orange-500" />
                  Regional Wildfire Activity
                </h2>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Confirmed and publicly approved wildfire incidents by date in{" "}
                  {monitoredRegionLabel}
                </p>
              </div>
              <div className="flex items-center gap-1.5">
                {(["ALL", "30", "7"] as const).map((rng) => (
                  <button
                    key={rng}
                    type="button"
                    onClick={() => setActivityDaysFilter(rng)}
                    className={`rounded-full px-3 py-1 text-[11px] font-medium transition ${
                      activityDaysFilter === rng
                        ? "bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14]"
                        : "oew-glass-pill text-slate-700 dark:text-slate-200"
                    }`}
                  >
                    {rng === "ALL" ? "All Dates" : `Last ${rng}d`}
                  </button>
                ))}
              </div>
            </div>

            {(() => {
              const maxVal = Math.max(...regionalActivity.map((a) => a.confirmed_incidents), 1);
              return (
                <div className="flex items-end gap-3 h-36 pt-2 px-1">
                  {regionalActivity.map((pt) => {
                    const pct = Math.max(12, Math.round((pt.confirmed_incidents / maxVal) * 100));
                    return (
                      <div
                        key={pt.date}
                        className="flex-1 max-w-[90px] flex flex-col items-center gap-1"
                        title={`${pt.date}: ${pt.confirmed_incidents} approved incident(s)`}
                      >
                        <div className="h-24 w-full flex flex-col items-center justify-end gap-1">
                          <span className="text-[10px] font-mono font-semibold text-slate-700 dark:text-slate-200">
                            {pt.confirmed_incidents}
                          </span>
                          <div className="flex-1 w-full flex items-end justify-center">
                            <div
                              className="w-full max-w-[34px] rounded-t-lg bg-gradient-to-t from-orange-600 to-orange-400"
                              style={{ height: `${pct}%` }}
                            />
                          </div>
                        </div>
                        <span className="text-[10px] text-slate-500 dark:text-slate-400">
                          {pt.date.slice(5)}
                        </span>
                      </div>
                    );
                  })}
                </div>
              );
            })()}
          </section>
        )}
      </div>

      <PublicWarningModal
        warning={modalWarning}
        isRead={modalWarning ? readIds.includes(modalWarning.id) : false}
        onClose={() => setModalWarning(null)}
        onMarkRead={handleMarkRead}
      />
    </AppShell>
  );
}
