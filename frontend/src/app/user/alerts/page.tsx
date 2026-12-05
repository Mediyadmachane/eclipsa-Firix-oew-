"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Bell,
  BellOff,
  BellRing,
  Check,
  Compass,
  Crosshair,
  Eye,
  History,
  Info,
  MapPin,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import AppShell from "@/components/shared/AppShell";
import GlassSelect from "@/components/shared/GlassSelect";
import PublicWarningModal from "@/components/user/PublicWarningModal";
import { useRequireRole } from "@/lib/auth";
import { oewApi } from "@/lib/api";
import {
  ALGERIA_WILAYAS,
  getCitizenNotifPrefs,
  getReadWarningIds,
  markWarningReadLocal,
  saveCitizenNotifPrefs,
  severityBadgeClass,
  type CitizenNotificationPrefs,
} from "@/lib/citizen";
import {
  clearDeviceLocationCookie,
  clearSearchAreaCookie,
  getDeviceLocationCookie,
  getSearchAreaCookie,
  setDeviceLocationCookie,
  setSearchAreaCookie,
} from "@/lib/cookies";
import { requestNotificationPermission, useRealtimeStream } from "@/lib/realtime";
import type { PublicMatchedAlertsResponse, PublicWarningItem } from "@/types/oew";

export default function CitizenAlertsPage() {
  const { loading: authLoading, authorized } = useRequireRole([
    "CITIZEN",
    "EMERGENCY_TEAM",
    "ADMIN",
  ]);

  const [devLat, setDevLat] = useState("");
  const [devLon, setDevLon] = useState("");
  const [devManualRegion, setDevManualRegion] = useState("");
  const [devRadius, setDevRadius] = useState("50");
  const [showAdvLocation, setShowAdvLocation] = useState(false);

  const [searchLabel, setSearchLabel] = useState("");
  const [searchLat, setSearchLat] = useState("");
  const [searchLon, setSearchLon] = useState("");
  const [searchRadius, setSearchRadius] = useState("50");
  const [showAdvRegion, setShowAdvRegion] = useState(false);

  const [matched, setMatched] = useState<PublicMatchedAlertsResponse | null>(null);
  const [allWarnings, setAllWarnings] = useState<PublicWarningItem[]>([]);
  const [warningHistory, setWarningHistory] = useState<PublicWarningItem[]>([]);
  const [geoResults, setGeoResults] = useState<
    Array<{ display_name: string; lat: number; lon: number }>
  >([]);
  const [pushStatus, setPushStatus] = useState<string>("default");
  const [notifPrefs, setNotifPrefs] = useState<CitizenNotificationPrefs>(() => getCitizenNotifPrefs());

  const [readIds, setReadIds] = useState<number[]>([]);
  const [modalWarning, setModalWarning] = useState<PublicWarningItem | null>(null);

  // Warning filters
  const [filterRegion, setFilterRegion] = useState("ALL");
  const [filterSeverity, setFilterSeverity] = useState("ALL");
  const [filterDate, setFilterDate] = useState("");
  const [filterScope, setFilterScope] = useState<"ACTIVE" | "HISTORY" | "ALL">("ALL");
  const [filterRead, setFilterRead] = useState<"ALL" | "UNREAD" | "READ">("ALL");

  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const syncPreferencesAndFetch = useCallback(async () => {
    setError(null);
    const devPref = getDeviceLocationCookie();
    const seaPref = getSearchAreaCookie();

    if (devPref) {
      setDevLat(String(devPref.lat));
      setDevLon(String(devPref.lon));
      setDevRadius(String(devPref.radius_km || 50));
    }
    if (seaPref) {
      setSearchLabel(seaPref.label || "");
      setSearchLat(seaPref.lat != null ? String(seaPref.lat) : "");
      setSearchLon(seaPref.lon != null ? String(seaPref.lon) : "");
      setSearchRadius(String(seaPref.radius_km || 50));
    }

    try {
      const [m, ws, hist] = await Promise.all([
        oewApi.publicMatchedAlerts({
          device_lat: devPref?.lat,
          device_lon: devPref?.lon,
          device_radius_km: devPref?.radius_km,
          search_label: seaPref?.label || undefined,
          search_lat: seaPref?.lat ?? undefined,
          search_lon: seaPref?.lon ?? undefined,
          search_radius_km: seaPref?.radius_km,
        }),
        oewApi.publicWarnings(),
        oewApi.publicWarningHistory(),
      ]);
      setMatched(m);
      setAllWarnings(ws);
      setWarningHistory(hist);
      setLastUpdatedAt(new Date().toISOString());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load alert preferences.");
    }
  }, []);

  useEffect(() => {
    setReadIds(getReadWarningIds());
    setNotifPrefs(getCitizenNotifPrefs());
    if (typeof window !== "undefined" && "Notification" in window) {
      setPushStatus(Notification.permission);
    }
    if (authorized) {
      void syncPreferencesAndFetch();
    }
  }, [authorized, syncPreferencesAndFetch]);

  useRealtimeStream(authorized, (evt) => {
    if (
      evt.type === "PUBLIC_WARNING_PUBLISHED" ||
      evt.type === "PUBLIC_WARNING_WITHDRAWN"
    ) {
      void syncPreferencesAndFetch();
    }
  });

  const handleToggleBrowserAlerts = async () => {
    if (notifPrefs.enabled && pushStatus === "granted") {
      const next = { ...notifPrefs, enabled: false };
      setNotifPrefs(next);
      saveCitizenNotifPrefs(next);
      setFeedback("Browser notifications paused for this session.");
      return;
    }
    const res = await requestNotificationPermission();
    setPushStatus(res);
    if (res === "granted") {
      const next = { ...notifPrefs, enabled: true };
      setNotifPrefs(next);
      saveCitizenNotifPrefs(next);
      setFeedback("Browser notifications enabled while the portal tab is open.");
    } else {
      setError(`Browser notification permission status: ${res}`);
    }
  };

  const updatePrefToggle = (key: keyof CitizenNotificationPrefs, val: boolean) => {
    const next = { ...notifPrefs, [key]: val };
    setNotifPrefs(next);
    saveCitizenNotifPrefs(next);
  };

  const handleGeocodeSearch = async () => {
    const q = searchLabel.trim();
    if (q.length < 2) return;
    setBusy(true);
    setError(null);
    const localHits = ALGERIA_WILAYAS.filter((w) =>
      w.label.toLowerCase().includes(q.toLowerCase())
    ).map((w) => ({ display_name: `${w.label}, Algeria`, lat: w.lat, lon: w.lon }));
    try {
      const remote = await oewApi.geocode(q);
      setGeoResults(remote.length > 0 ? remote : localHits);
      if (remote.length === 0 && localHits.length === 0) {
        setError("No matching place found; try selecting one of the monitored regions below.");
      }
    } catch {
      setGeoResults(localHits);
      if (localHits.length === 0) {
        setError("Place lookup service unavailable; please choose a region preset.");
      }
    } finally {
      setBusy(false);
    }
  };

  const handleUseMyLocation = () => {
    if (!navigator.geolocation) {
      setError("Location access is unavailable in this browser.");
      return;
    }
    setBusy(true);
    setError(null);
    setFeedback(null);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const lat = Number(pos.coords.latitude.toFixed(5));
          const lon = Number(pos.coords.longitude.toFixed(5));
          const rad = Number(devRadius) || 50;
          setDevLat(String(lat));
          setDevLon(String(lon));
          setDeviceLocationCookie({
            lat,
            lon,
            radius_km: rad,
            source: "GPS",
            updated_at: new Date().toISOString(),
          });
          await oewApi.savePublicAlertCookies({
            device_lat: lat,
            device_lon: lon,
            device_radius_km: rad,
            device_source: "GPS",
          });
          setFeedback(`Saved location updated (${rad} km monitoring radius).`);
          await syncPreferencesAndFetch();
        } catch (err) {
          setError(err instanceof Error ? err.message : "Failed saving location preference.");
        } finally {
          setBusy(false);
        }
      },
      () => {
        setBusy(false);
        setError(
          "Location permission was not granted. You can select a region instead without sharing GPS."
        );
      }
    );
  };

  const handleSaveLocation = async (e: FormEvent) => {
    e.preventDefault();
    let latVal = devLat ? Number(devLat) : NaN;
    let lonVal = devLon ? Number(devLon) : NaN;

    if ((Number.isNaN(latVal) || Number.isNaN(lonVal)) && devManualRegion) {
      const reg = ALGERIA_WILAYAS.find((w) => w.label === devManualRegion);
      if (reg) {
        latVal = reg.lat;
        lonVal = reg.lon;
        setDevLat(String(reg.lat));
        setDevLon(String(reg.lon));
      }
    }
    if (Number.isNaN(latVal) || Number.isNaN(lonVal)) {
      setError("Please click 'Use My Location' or pick a manual region first.");
      return;
    }

    setBusy(true);
    setError(null);
    setFeedback(null);
    const rad = Number(devRadius) || 50;
    try {
      setDeviceLocationCookie({
        lat: latVal,
        lon: lonVal,
        radius_km: rad,
        source: "MANUAL",
        updated_at: new Date().toISOString(),
      });
      await oewApi.savePublicAlertCookies({
        device_lat: latVal,
        device_lon: lonVal,
        device_radius_km: rad,
        device_source: "MANUAL",
      });
      setFeedback(`Saved location monitoring preferences (${rad} km radius).`);
      await syncPreferencesAndFetch();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed saving location preference.");
    } finally {
      setBusy(false);
    }
  };

  const handleClearLocation = async () => {
    setBusy(true);
    try {
      clearDeviceLocationCookie();
      await oewApi.clearPublicAlertCookies("device");
      setDevLat("");
      setDevLon("");
      setDevManualRegion("");
      setFeedback("Saved location removed.");
      await syncPreferencesAndFetch();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed clearing saved location.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveMonitoredRegion = async (e: FormEvent) => {
    e.preventDefault();
    if (!searchLabel.trim() && (!searchLat || !searchLon)) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    const rad = Number(searchRadius) || 50;
    try {
      let sLat = searchLat ? Number(searchLat) : null;
      let sLon = searchLon ? Number(searchLon) : null;
      if (sLat == null && searchLabel.trim()) {
        const hit = ALGERIA_WILAYAS.find(
          (w) => w.label.toLowerCase() === searchLabel.trim().toLowerCase()
        );
        if (hit) {
          sLat = hit.lat;
          sLon = hit.lon;
          setSearchLat(String(hit.lat));
          setSearchLon(String(hit.lon));
        }
      }
      setSearchAreaCookie({
        label: searchLabel.trim(),
        lat: sLat,
        lon: sLon,
        radius_km: rad,
        updated_at: new Date().toISOString(),
      });
      await oewApi.savePublicAlertCookies({
        search_label: searchLabel.trim() || undefined,
        search_lat: sLat ?? undefined,
        search_lon: sLon ?? undefined,
        search_radius_km: rad,
      });
      setFeedback(`Monitored region updated (${searchLabel.trim() || "Custom region"}).`);
      await syncPreferencesAndFetch();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed saving monitored region.");
    } finally {
      setBusy(false);
    }
  };

  const handleClearMonitoredRegion = async () => {
    setBusy(true);
    try {
      clearSearchAreaCookie();
      await oewApi.clearPublicAlertCookies("search");
      setSearchLabel("");
      setSearchLat("");
      setSearchLon("");
      setFeedback("Monitored region cleared.");
      await syncPreferencesAndFetch();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed clearing monitored region.");
    } finally {
      setBusy(false);
    }
  };

  const handleOpenWarning = (w: PublicWarningItem) => {
    setModalWarning(w);
    setReadIds(markWarningReadLocal(w.id));
  };

  const handleMarkRead = (id: number) => {
    setReadIds(markWarningReadLocal(id));
  };

  const filteredWarnings = useMemo(() => {
    const base =
      filterScope === "ACTIVE"
        ? allWarnings
        : filterScope === "HISTORY"
        ? warningHistory.filter((w) => (w.effective_status || w.status) !== "ACTIVE")
        : warningHistory.length > 0
        ? warningHistory
        : allWarnings;

    return base.filter((w) => {
      if (
        filterRegion !== "ALL" &&
        !w.area_summary.toLowerCase().includes(filterRegion.toLowerCase()) &&
        !w.title.toLowerCase().includes(filterRegion.toLowerCase())
      ) {
        return false;
      }
      if (filterSeverity !== "ALL" && w.severity.toUpperCase() !== filterSeverity) {
        return false;
      }
      if (filterDate) {
        const pub = (w.published_at || w.updated_at || "").slice(0, 10);
        if (pub !== filterDate) return false;
      }
      const isRead = readIds.includes(w.id);
      if (filterRead === "READ" && !isRead) return false;
      if (filterRead === "UNREAD" && isRead) return false;
      return true;
    });
  }, [allWarnings, warningHistory, filterScope, filterRegion, filterSeverity, filterDate, filterRead, readIds]);

  const savedRegionSummary = useMemo(() => {
    if (!matched?.device_cookie) return "Not configured";
    const nearMatch = ALGERIA_WILAYAS.find(
      (w) =>
        Math.abs(w.lat - matched.device_cookie!.lat) < 0.08 &&
        Math.abs(w.lon - matched.device_cookie!.lon) < 0.08
    );
    return nearMatch
      ? `${nearMatch.label} (${matched.device_cookie.radius_km} km radius)`
      : `Saved location (${matched.device_cookie.radius_km} km radius)`;
  }, [matched]);

  if (authLoading || !authorized) {
    return (
      <div className="flex h-screen items-center justify-center oew-canvas-bg text-sm text-slate-500 dark:text-slate-400">
        Loading Location &amp; Area Alerts…
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        {/* Header */}
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-amber-500 dark:text-amber-400">
              Personalized Wildfire Notifications
            </p>
            <h1 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <BellRing className="h-6 w-6 text-amber-500" />
              Location &amp; Area Alerts
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Receive official Civil Protection advisories matched to your optional saved location
              or monitored region.
              {lastUpdatedAt && (
                <span className="ml-2 text-slate-600 dark:text-slate-300">
                  · Updated {new Date(lastUpdatedAt).toLocaleTimeString()}
                </span>
              )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/user/map"
              className="flex items-center gap-1.5 rounded-full oew-glass-pill px-3.5 py-2 text-xs font-medium text-slate-800 dark:text-slate-100"
            >
              <Compass className="h-3.5 w-3.5 text-sky-600 dark:text-sky-400" />
              Public Safety Portal
            </Link>
            <button
              type="button"
              onClick={() => void syncPreferencesAndFetch()}
              className="flex items-center gap-1.5 rounded-full oew-glass-pill px-3.5 py-2 text-xs font-medium text-slate-800 dark:text-slate-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh Alerts
            </button>
          </div>
        </div>

        {feedback && (
          <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-800 dark:text-emerald-200">
            {feedback}
          </div>
        )}
        {error && (
          <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-xs text-red-800 dark:text-red-200">
            {error}
          </div>
        )}

        {/* Two-Column Location & Monitored Region Setup */}
        <div className="grid gap-6 lg:grid-cols-2">
          {/* Card 1: My Location */}
          <form onSubmit={handleSaveLocation} className="rounded-2xl oew-glass-card p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
                <Crosshair className="h-4 w-4 text-sky-600 dark:text-sky-400" />
                My Location
              </h2>
              <span className="rounded-full oew-glass-sub px-2.5 py-0.5 text-[10px] font-medium text-sky-700 dark:text-sky-300">
                {savedRegionSummary}
              </span>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
              Sharing location is completely optional. Coordinates are stored only in your browser
              preference to highlight warnings within your chosen radius—never shared publicly or
              tracked continuously.
            </p>

            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
              <button
                type="button"
                disabled={busy}
                onClick={handleUseMyLocation}
                className="flex-1 flex items-center justify-center gap-2 rounded-xl bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14] px-3 py-2 text-xs font-semibold hover:opacity-90 disabled:opacity-50"
              >
                <Crosshair className="h-3.5 w-3.5" />
                Use My Location
              </button>
              <span className="rounded-full oew-glass-sub px-2.5 py-1 text-[10px] text-slate-600 dark:text-slate-300">
                Summary: {matched?.device_cookie ? "Saved" : "Optional"}
              </span>
            </div>

            <div className="grid gap-2.5 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-[11px] text-slate-500 dark:text-slate-400">
                  Or Choose Region Manually
                </label>
                <GlassSelect
                  value={devManualRegion}
                  onChange={(val) => {
                    setDevManualRegion(val);
                    const reg = ALGERIA_WILAYAS.find((w) => w.label === val);
                    if (reg) {
                      setDevLat(String(reg.lat));
                      setDevLon(String(reg.lon));
                    }
                  }}
                  placeholder="Select a wilaya..."
                  aria-label="Choose region manually"
                  className="w-full"
                  options={ALGERIA_WILAYAS.map((w) => ({ value: w.label, label: w.label }))}
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-500 dark:text-slate-400">
                  Monitoring Radius
                </label>
                <GlassSelect
                  value={devRadius}
                  onChange={setDevRadius}
                  aria-label="Monitoring Radius"
                  className="w-full"
                  options={[
                    { value: "25", label: "25 km" },
                    { value: "50", label: "50 km" },
                    { value: "100", label: "100 km" },
                    { value: "200", label: "200 km" },
                  ]}
                />
              </div>
            </div>

            <div>
              <button
                type="button"
                onClick={() => setShowAdvLocation((v) => !v)}
                className="text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:underline"
              >
                {showAdvLocation ? "Hide advanced coordinates" : "Advanced: Enter coordinates manually"}
              </button>
              {showAdvLocation && (
                <div className="mt-2 grid grid-cols-2 gap-2">
                  <input
                    type="number"
                    step="any"
                    value={devLat}
                    onChange={(e) => setDevLat(e.target.value)}
                    placeholder="Latitude (e.g. 36.7118)"
                    className="w-full rounded-lg oew-glass-input px-2.5 py-1.5 text-xs text-slate-900 dark:text-white"
                  />
                  <input
                    type="number"
                    step="any"
                    value={devLon}
                    onChange={(e) => setDevLon(e.target.value)}
                    placeholder="Longitude (e.g. 4.0459)"
                    className="w-full rounded-lg oew-glass-input px-2.5 py-1.5 text-xs text-slate-900 dark:text-white"
                  />
                </div>
              )}
            </div>

            <div className="flex gap-2 pt-1">
              <button
                type="submit"
                disabled={busy}
                className="flex-1 rounded-xl border border-sky-500/40 bg-sky-500/15 px-3 py-2 text-xs font-semibold text-sky-800 dark:text-sky-200 hover:bg-sky-500/25"
              >
                Save Location
              </button>
              {matched?.device_cookie && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleClearLocation()}
                  className="flex items-center gap-1 rounded-xl oew-glass-pill px-3 py-2 text-xs text-slate-700 dark:text-slate-200"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Clear Saved Location
                </button>
              )}
            </div>
          </form>

          {/* Card 2: Monitored Region */}
          <form onSubmit={handleSaveMonitoredRegion} className="rounded-2xl oew-glass-card p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
                <Search className="h-4 w-4 text-amber-500" />
                Monitored Region
              </h2>
              <span className="rounded-full oew-glass-sub px-2.5 py-0.5 text-[10px] font-medium text-amber-700 dark:text-amber-300">
                {matched?.search_area_cookie?.label || "None selected"}
              </span>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Watch any wilaya, forest area, or family hometown for official advisories without
              sharing your device GPS.
            </p>

            <div className="flex flex-wrap gap-1.5">
              {ALGERIA_WILAYAS.slice(0, 8).map((p) => (
                <button
                  key={p.label}
                  type="button"
                  onClick={() => {
                    setSearchLabel(p.label);
                    setSearchLat(String(p.lat));
                    setSearchLon(String(p.lon));
                  }}
                  className={`rounded-full px-2.5 py-1 text-[10px] font-medium transition ${
                    searchLabel.toLowerCase() === p.label.toLowerCase()
                      ? "bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14]"
                      : "oew-glass-pill text-slate-700 dark:text-slate-200"
                  }`}
                >
                  {p.label}
                </button>
              ))}
            </div>

            <div className="grid gap-2.5 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label className="mb-1 block text-[11px] text-slate-500 dark:text-slate-400">
                  Search Wilaya or Region
                </label>
                <div className="flex gap-2">
                  <input
                    type="text"
                    value={searchLabel}
                    onChange={(e) => setSearchLabel(e.target.value)}
                    placeholder="e.g. Tizi Ouzou, Bejaia, El Tarf…"
                    className="flex-1 rounded-lg oew-glass-input px-3 py-1.5 text-xs text-slate-900 dark:text-white"
                  />
                  <button
                    type="button"
                    disabled={busy || searchLabel.trim().length < 2}
                    onClick={() => void handleGeocodeSearch()}
                    className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] font-semibold text-amber-800 dark:text-amber-200 hover:bg-amber-500/20 disabled:opacity-50"
                  >
                    Find
                  </button>
                </div>
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-slate-500 dark:text-slate-400">
                  Radius
                </label>
                <GlassSelect
                  value={searchRadius}
                  onChange={setSearchRadius}
                  aria-label="Monitored region radius"
                  className="w-full"
                  options={[
                    { value: "25", label: "25 km" },
                    { value: "50", label: "50 km" },
                    { value: "100", label: "100 km" },
                    { value: "200", label: "200 km" },
                  ]}
                />
              </div>
            </div>

            {geoResults.length > 0 && (
              <div className="space-y-1 rounded-xl oew-glass-sub p-1.5">
                {geoResults.map((g, i) => (
                  <button
                    key={`${g.lat}-${g.lon}-${i}`}
                    type="button"
                    onClick={() => {
                      setSearchLat(g.lat.toFixed(5));
                      setSearchLon(g.lon.toFixed(5));
                      setGeoResults([]);
                    }}
                    className="block w-full truncate rounded-lg px-2 py-1 text-left text-[11px] text-slate-800 dark:text-slate-100 hover:bg-slate-200/70 dark:hover:bg-white/10"
                  >
                    {g.display_name}
                  </button>
                ))}
              </div>
            )}

            <div>
              <button
                type="button"
                onClick={() => setShowAdvRegion((v) => !v)}
                className="text-[11px] font-medium text-slate-600 dark:text-slate-300 hover:underline"
              >
                {showAdvRegion ? "Hide region center coordinates" : "Advanced: Region center coordinates"}
              </button>
              {showAdvRegion && (
                <div className="mt-2 grid grid-cols-2 gap-2">
                  <input
                    type="number"
                    step="any"
                    value={searchLat}
                    onChange={(e) => setSearchLat(e.target.value)}
                    placeholder="Center Lat"
                    className="w-full rounded-lg oew-glass-input px-2.5 py-1.5 text-xs text-slate-900 dark:text-white"
                  />
                  <input
                    type="number"
                    step="any"
                    value={searchLon}
                    onChange={(e) => setSearchLon(e.target.value)}
                    placeholder="Center Lon"
                    className="w-full rounded-lg oew-glass-input px-2.5 py-1.5 text-xs text-slate-900 dark:text-white"
                  />
                </div>
              )}
            </div>

            <div className="flex gap-2 pt-1">
              <button
                type="submit"
                disabled={busy || (!searchLabel.trim() && (!searchLat || !searchLon))}
                className="flex-1 rounded-xl bg-amber-600 px-3 py-2 text-xs font-semibold text-white hover:bg-amber-500 disabled:opacity-50"
              >
                Save Monitored Region
              </button>
              {matched?.search_area_cookie && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleClearMonitoredRegion()}
                  className="flex items-center gap-1 rounded-xl oew-glass-pill px-3 py-2 text-xs text-slate-700 dark:text-slate-200"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  Remove
                </button>
              )}
            </div>
          </form>
        </div>

        {/* Notification Preferences */}
        <section className="rounded-2xl oew-glass-card p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
                <Bell className="h-4 w-4 text-sky-500" />
                Notification Preferences
              </h2>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Browser permission:{" "}
                <strong className="text-slate-800 dark:text-slate-100">{pushStatus}</strong> ·
                Real-time browser popups notify you while this portal is open in your browser.
              </p>
            </div>
            <button
              type="button"
              onClick={() => void handleToggleBrowserAlerts()}
              className={`inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-semibold transition ${
                notifPrefs.enabled && pushStatus === "granted"
                  ? "bg-emerald-600 text-white hover:bg-emerald-500"
                  : "bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14] hover:opacity-90"
              }`}
            >
              {notifPrefs.enabled && pushStatus === "granted" ? (
                <>
                  <BellOff className="h-3.5 w-3.5" /> Disable Browser Alerts
                </>
              ) : (
                <>
                  <BellRing className="h-3.5 w-3.5" /> Enable Browser Notifications
                </>
              )}
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-3 text-xs">
            <label className="flex items-center gap-2.5 rounded-xl oew-glass-sub px-3 py-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={notifPrefs.regionalWarnings}
                onChange={(e) => updatePrefToggle("regionalWarnings", e.target.checked)}
                className="rounded"
              />
              <span>Relevant regional warnings</span>
            </label>
            <label className="flex items-center gap-2.5 rounded-xl oew-glass-sub px-3 py-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={notifPrefs.warningUpdates}
                onChange={(e) => updatePrefToggle("warningUpdates", e.target.checked)}
                className="rounded"
              />
              <span>Updates to published warnings</span>
            </label>
            <label className="flex items-center gap-2.5 rounded-xl oew-glass-sub px-3 py-2.5 cursor-pointer">
              <input
                type="checkbox"
                checked={notifPrefs.reportUpdates}
                onChange={(e) => updatePrefToggle("reportUpdates", e.target.checked)}
                className="rounded"
              />
              <span>Updates to my submitted reports</span>
            </label>
          </div>
        </section>

        {/* Personalized Matched Sections */}
        <div className="grid gap-6 lg:grid-cols-2">
          <section className="rounded-2xl oew-glass-card p-5 space-y-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
              <MapPin className="h-4 w-4 text-sky-600 dark:text-sky-400" />
              Alerts Near Saved Location ({matched?.device_alerts.length ?? 0})
            </h2>
            {!matched?.device_cookie ? (
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Save your optional location above to check published warnings within your radius.
              </p>
            ) : matched.device_alerts.length === 0 ? (
              <div className="flex items-center gap-2 rounded-xl border border-sky-500/30 bg-sky-500/10 px-3 py-2.5 text-xs text-sky-900 dark:text-sky-100">
                <Info className="h-4 w-4 text-sky-500 shrink-0" />
                No active published warnings matched within {matched.device_cookie.radius_km} km.
                Absence of warnings does not guarantee fire-free conditions.
              </div>
            ) : (
              <div className="space-y-2.5">
                {matched.device_alerts.map((m) => (
                  <AlertCard
                    key={`dev-${m.warning.id}`}
                    warning={m.warning}
                    badge={m.distance_km != null ? `${m.distance_km} km away` : "Nearby"}
                    isRead={readIds.includes(m.warning.id)}
                    onOpen={() => handleOpenWarning(m.warning)}
                  />
                ))}
              </div>
            )}
          </section>

          <section className="rounded-2xl oew-glass-card p-5 space-y-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
              <AlertTriangle className="h-4 w-4 text-amber-500" />
              Alerts for Monitored Region ({matched?.search_area_alerts.length ?? 0})
            </h2>
            {!matched?.search_area_cookie ? (
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Select or save a monitored region above to watch an area of interest.
              </p>
            ) : matched.search_area_alerts.length === 0 ? (
              <div className="flex items-center gap-2 rounded-xl border border-sky-500/30 bg-sky-500/10 px-3 py-2.5 text-xs text-sky-900 dark:text-sky-100">
                <Info className="h-4 w-4 text-sky-500 shrink-0" />
                No active published warnings currently match &quot;
                {matched.search_area_cookie.label || "selected region"}&quot;.
              </div>
            ) : (
              <div className="space-y-2.5">
                {matched.search_area_alerts.map((m) => (
                  <AlertCard
                    key={`sea-${m.warning.id}`}
                    warning={m.warning}
                    badge={
                      m.distance_km != null ? `${m.distance_km} km from region` : "Region match"
                    }
                    isRead={readIds.includes(m.warning.id)}
                    onOpen={() => handleOpenWarning(m.warning)}
                  />
                ))}
              </div>
            )}
          </section>
        </div>

        {/* All Active Advisories & Warning History with Filters */}
        <section className="rounded-2xl oew-glass-card p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
                <History className="h-4 w-4 text-orange-500" />
                Public Advisories &amp; Warning History ({filteredWarnings.length})
              </h2>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Browse active, updated, expired, or withdrawn official warnings.
              </p>
            </div>
          </div>

          {/* Filter Strip */}
          <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5 text-xs">
            <GlassSelect
              value={filterRegion}
              onChange={setFilterRegion}
              aria-label="Filter warnings by region"
              className="w-full"
              options={[
                { value: "ALL", label: "All Regions" },
                ...ALGERIA_WILAYAS.map((w) => ({ value: w.label, label: w.label })),
              ]}
            />
            <GlassSelect
              value={filterSeverity}
              onChange={setFilterSeverity}
              aria-label="Filter warnings by severity"
              className="w-full"
              options={[
                { value: "ALL", label: "All Severities" },
                { value: "CRITICAL", label: "CRITICAL" },
                { value: "HIGH", label: "HIGH" },
                { value: "MODERATE", label: "MODERATE" },
                { value: "LOW", label: "LOW" },
              ]}
            />
            <GlassSelect
              value={filterScope}
              onChange={(val) => setFilterScope(val as "ACTIVE" | "HISTORY" | "ALL")}
              aria-label="Filter active or historical warnings"
              className="w-full"
              options={[
                { value: "ALL", label: "Active & Historical" },
                { value: "ACTIVE", label: "Active Advisories Only" },
                { value: "HISTORY", label: "Expired / Withdrawn History" },
              ]}
            />
            <GlassSelect
              value={filterRead}
              onChange={(val) => setFilterRead(val as "ALL" | "UNREAD" | "READ")}
              aria-label="Filter read or unread warnings"
              className="w-full"
              options={[
                { value: "ALL", label: "Read Status: All" },
                { value: "UNREAD", label: "Unread Only" },
                { value: "READ", label: "Read Only" },
              ]}
            />
            <input
              type="date"
              value={filterDate}
              onChange={(e) => setFilterDate(e.target.value)}
              title="Filter by publication or update date"
              className="rounded-lg oew-glass-input px-2.5 py-2 text-xs text-slate-900 dark:text-white"
            />
          </div>

          {filteredWarnings.length === 0 ? (
            <p className="py-6 text-center text-xs text-slate-500 dark:text-slate-400">
              No reviewed public warnings match the selected filters. Absence of published warnings
              does not guarantee fire-free conditions.
            </p>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {filteredWarnings.map((w) => (
                <AlertCard
                  key={`hist-${w.id}`}
                  warning={w}
                  badge={`${w.effective_status || w.status} · ${w.area_summary}`}
                  isRead={readIds.includes(w.id)}
                  onOpen={() => handleOpenWarning(w)}
                />
              ))}
            </div>
          )}
        </section>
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

function AlertCard({
  warning,
  badge,
  isRead,
  onOpen,
}: {
  warning: PublicWarningItem;
  badge: string;
  isRead: boolean;
  onOpen: () => void;
}) {
  const isHistorical =
    warning.effective_status === "WITHDRAWN" || warning.effective_status === "EXPIRED";
  return (
    <div
      className={`rounded-xl border p-3.5 text-xs space-y-2 ${
        isHistorical
          ? "oew-glass-sub border-slate-300/60 dark:border-white/10 opacity-90"
          : "border-red-500/30 bg-red-500/10"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-slate-900 dark:text-white">{warning.title}</span>
        <span
          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${severityBadgeClass(
            warning.severity
          )}`}
        >
          {warning.severity} · {badge}
        </span>
      </div>
      <p className="text-slate-800 dark:text-slate-100 line-clamp-2">{warning.public_message}</p>
      <p className="rounded-xl oew-glass-sub p-2 text-[11px] text-slate-700 dark:text-slate-200 line-clamp-2">
        <strong>Guidance:</strong> {warning.safety_instructions}
      </p>
      <div className="flex items-center justify-between gap-2 text-[10px] text-slate-500 dark:text-slate-400">
        <span>
          {new Date(warning.published_at || warning.updated_at).toLocaleString()}
        </span>
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-0.5">
            {isRead && <Check className="h-3 w-3" />}
            {isRead ? "Read" : "Unread"}
          </span>
          <button
            type="button"
            onClick={onOpen}
            className="inline-flex items-center gap-1 rounded-full oew-glass-pill px-2.5 py-1 text-[10px] font-semibold text-slate-900 dark:text-white"
          >
            <Eye className="h-3 w-3" /> View Details
          </button>
        </div>
      </div>
    </div>
  );
}
