"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  Clock,
  Compass,
  Edit3,
  Eye,
  FileCheck2,
  History,
  MapPin,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import AppShell from "@/components/shared/AppShell";
import GlassSelect from "@/components/shared/GlassSelect";
import { useRequireRole } from "@/lib/auth";
import { oewApi } from "@/lib/api";
import {
  CITIZEN_REPORT_CATEGORIES,
  formatCategoryLabel,
  formatReviewStatus,
  reviewStatusBadgeClass,
} from "@/lib/citizen";
import { useRealtimeStream } from "@/lib/realtime";
import type { PublicCitizenReportItem } from "@/types/oew";

export default function CitizenMyReportsPage() {
  const { loading: authLoading, authorized } = useRequireRole([
    "CITIZEN",
    "EMERGENCY_TEAM",
    "ADMIN",
  ]);

  const [reports, setReports] = useState<PublicCitizenReportItem[]>([]);
  const [selected, setSelected] = useState<PublicCitizenReportItem | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [categoryFilter, setCategoryFilter] = useState("ALL");

  const [editing, setEditing] = useState(false);
  const [editNote, setEditNote] = useState("");
  const [editLandmark, setEditLandmark] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadReports = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await oewApi.myPublicReports();
      setReports(items);
      setSelected((prev) => {
        if (!prev) return items[0] ?? null;
        return items.find((r) => r.id === prev.id) ?? items[0] ?? null;
      });
      setLastUpdatedAt(new Date().toISOString());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load your reports.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (authorized) {
      void loadReports();
    }
  }, [authorized, loadReports]);

  useRealtimeStream(authorized, (evt) => {
    if (evt.type === "CITIZEN_REPORT_REVIEWED") {
      void loadReports();
    }
  });

  const stats = useMemo(() => {
    const total = reports.length;
    const pending = reports.filter((r) =>
      ["PENDING", "UNDER_REVIEW", "REVISION_REQUESTED"].includes(r.review_status.toUpperCase())
    ).length;
    const reviewed = reports.filter((r) =>
      ["REVIEWED", "CLOSED"].includes(r.review_status.toUpperCase())
    ).length;
    return { total, pending, reviewed };
  }, [reports]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return reports.filter((r) => {
      if (statusFilter !== "ALL" && r.review_status.toUpperCase() !== statusFilter) return false;
      if (categoryFilter !== "ALL" && r.category !== categoryFilter) return false;
      if (q) {
        const hay = `${r.reference || `REP-${r.id}`} ${r.category} ${r.region || ""} ${
          r.location_label || ""
        } ${r.note || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [reports, search, statusFilter, categoryFilter]);

  const canModifySelected =
    selected !== null &&
    ["PENDING", "REVISION_REQUESTED"].includes(selected.review_status.toUpperCase());

  const startEdit = () => {
    if (!selected) return;
    setEditNote(selected.note || "");
    setEditLandmark(selected.location_label || "");
    setEditing(true);
    setFeedback(null);
    setError(null);
  };

  const handleSaveEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selected || editNote.trim().length < 4) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await oewApi.updatePublicReport(selected.id, {
        note: editNote.trim(),
        location_label: editLandmark.trim(),
      });
      setSelected(updated);
      setEditing(false);
      setFeedback(`Report ${updated.reference || `REP-${updated.id}`} updated.`);
      await loadReports();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update report.");
    } finally {
      setBusy(false);
    }
  };

  const handleWithdraw = async () => {
    if (!selected) return;
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      const updated = await oewApi.withdrawPublicReport(selected.id);
      setSelected(updated);
      setEditing(false);
      setFeedback(`Report ${updated.reference || `REP-${updated.id}`} withdrawn.`);
      await loadReports();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to withdraw report.");
    } finally {
      setBusy(false);
    }
  };

  if (authLoading || !authorized) {
    return (
      <div className="flex h-screen items-center justify-center oew-canvas-bg text-sm text-slate-500 dark:text-slate-400">
        Loading My Reports…
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-6xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-sky-600 dark:text-sky-400">
              Citizen Observations
            </p>
            <h1 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <FileCheck2 className="h-6 w-6 text-sky-500" />
              My Reports
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Complete history and review timeline for observations you submitted.
              {lastUpdatedAt && (
                <span className="ml-2 text-slate-600 dark:text-slate-300">
                  · Updated {new Date(lastUpdatedAt).toLocaleTimeString()}
                </span>
              )}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Link
              href="/user/map"
              className="flex items-center gap-1.5 rounded-full oew-glass-pill px-3.5 py-2 text-xs font-medium text-slate-800 dark:text-slate-100"
            >
              <Compass className="h-3.5 w-3.5 text-orange-500" />
              Submit New Observation
            </Link>
            <button
              type="button"
              disabled={loading}
              onClick={() => void loadReports()}
              className="flex items-center gap-1.5 rounded-full oew-glass-pill px-3.5 py-2 text-xs font-medium text-slate-800 dark:text-slate-100 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        {/* Summary KPI Cards */}
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="rounded-2xl oew-glass-card p-4 space-y-1">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Total Submitted Reports
            </div>
            <div className="text-2xl font-bold text-slate-900 dark:text-white">{stats.total}</div>
          </div>
          <div className="rounded-2xl oew-glass-card p-4 space-y-1">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Pending Review
            </div>
            <div className="text-2xl font-bold text-amber-600 dark:text-amber-400">
              {stats.pending}
            </div>
          </div>
          <div className="rounded-2xl oew-glass-card p-4 space-y-1">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Reviewed Reports
            </div>
            <div className="text-2xl font-bold text-emerald-600 dark:text-emerald-400">
              {stats.reviewed}
            </div>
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

        {/* Filter Bar */}
        <div className="rounded-2xl oew-glass-card p-3 grid gap-2.5 sm:grid-cols-3 text-xs">
          <div className="relative">
            <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search reference, region, description..."
              className="w-full rounded-lg oew-glass-input pl-8 pr-3 py-2 text-xs text-slate-900 dark:text-white"
            />
          </div>
          <GlassSelect
            value={statusFilter}
            onChange={setStatusFilter}
            aria-label="Filter by review status"
            className="w-full"
            options={[
              { value: "ALL", label: "All Review Statuses" },
              { value: "PENDING", label: "Pending Review" },
              { value: "UNDER_REVIEW", label: "Under Review" },
              { value: "REVIEWED", label: "Reviewed" },
              { value: "REVISION_REQUESTED", label: "Additional Info Requested" },
              { value: "CLOSED", label: "Closed" },
              { value: "WITHDRAWN", label: "Withdrawn" },
            ]}
          />
          <GlassSelect
            value={categoryFilter}
            onChange={setCategoryFilter}
            aria-label="Filter by observation category"
            className="w-full"
            options={[
              { value: "ALL", label: "All Categories" },
              ...CITIZEN_REPORT_CATEGORIES,
            ]}
          />
        </div>

        {/* Report History List + Selected Details Inspector */}
        <div className="grid gap-6 lg:grid-cols-5 items-start">
          <section className="lg:col-span-3 rounded-2xl oew-glass-card p-4 space-y-2.5">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
              Report History ({filtered.length})
            </h2>
            {filtered.length === 0 ? (
              <div className="py-10 text-center text-xs text-slate-500 dark:text-slate-400 space-y-2">
                <p>No reports matched the current filters.</p>
                <Link
                  href="/user/map"
                  className="inline-block text-sky-700 dark:text-sky-300 font-semibold hover:underline"
                >
                  Submit an observation on the Public Safety Portal →
                </Link>
              </div>
            ) : (
              <div className="space-y-2.5 max-h-[600px] overflow-y-auto oew-no-scrollbar">
                {filtered.map((rep) => {
                  const isSel = selected?.id === rep.id;
                  return (
                    <div
                      key={rep.id}
                      onClick={() => {
                        setSelected(rep);
                        setEditing(false);
                      }}
                      className={`rounded-xl p-3.5 text-xs space-y-1.5 cursor-pointer transition ${
                        isSel
                          ? "oew-glass-sub ring-2 ring-sky-500/60"
                          : "oew-glass-sub hover:opacity-95"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 font-semibold text-slate-900 dark:text-white">
                          <span className="font-mono">{rep.reference || `REP-${rep.id}`}</span>
                          <span>·</span>
                          <span>{formatCategoryLabel(rep.category)}</span>
                        </div>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${reviewStatusBadgeClass(
                            rep.review_status
                          )}`}
                        >
                          {formatReviewStatus(rep.review_status)}
                        </span>
                      </div>
                      <p className="text-slate-700 dark:text-slate-200 line-clamp-2">{rep.note}</p>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-slate-500 dark:text-slate-400 pt-0.5">
                        <span>
                          {[rep.region, rep.location_label].filter(Boolean).join(" · ") ||
                            "Location not specified"}
                        </span>
                        <div className="flex items-center gap-2">
                          <span>Submitted {new Date(rep.created_at).toLocaleDateString()}</span>
                          <span className="inline-flex items-center gap-1 font-semibold text-sky-700 dark:text-sky-300">
                            <Eye className="h-3 w-3" /> Details
                          </span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Right Detail & Timeline Inspector */}
          <aside className="lg:col-span-2 rounded-2xl oew-glass-card p-5 space-y-4 text-xs">
            {!selected ? (
              <p className="py-12 text-center text-slate-500 dark:text-slate-400">
                Select a report from the list to inspect its details and review timeline.
              </p>
            ) : (
              <>
                <div className="flex items-start justify-between gap-2 border-b border-slate-200/80 dark:border-white/10 pb-3">
                  <div>
                    <div className="font-mono text-sm font-bold text-slate-900 dark:text-white">
                      {selected.reference || `REP-${selected.id}`}
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-slate-400">
                      {formatCategoryLabel(selected.category)}
                    </div>
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${reviewStatusBadgeClass(
                      selected.review_status
                    )}`}
                  >
                    {formatReviewStatus(selected.review_status)}
                  </span>
                </div>

                {editing ? (
                  <form onSubmit={handleSaveEdit} className="space-y-3">
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-500 dark:text-slate-400">
                        Landmark / Location
                      </label>
                      <input
                        type="text"
                        value={editLandmark}
                        onChange={(e) => setEditLandmark(e.target.value)}
                        className="w-full rounded-lg oew-glass-input px-3 py-1.5 text-xs text-slate-900 dark:text-white"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-500 dark:text-slate-400">
                        Updated Description
                      </label>
                      <textarea
                        rows={3}
                        required
                        minLength={4}
                        value={editNote}
                        onChange={(e) => setEditNote(e.target.value)}
                        className="w-full rounded-lg oew-glass-input px-3 py-2 text-xs text-slate-900 dark:text-white"
                      />
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="submit"
                        disabled={busy}
                        className="flex-1 rounded-full bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14] px-3 py-1.5 text-xs font-semibold"
                      >
                        Save Changes
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditing(false)}
                        className="rounded-full oew-glass-pill px-3 py-1.5 text-xs font-medium"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <div className="space-y-1">
                      <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                        Original Observation
                      </div>
                      <p className="text-slate-800 dark:text-slate-100 leading-relaxed">
                        {selected.note}
                      </p>
                    </div>

                    <div className="grid grid-cols-2 gap-2.5">
                      <div className="oew-glass-sub rounded-xl p-2.5">
                        <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
                          <MapPin className="h-3 w-3" /> Location
                        </div>
                        <div className="font-semibold mt-0.5">
                          {[selected.region, selected.location_label].filter(Boolean).join(" · ") ||
                            "Not specified"}
                        </div>
                      </div>
                      <div className="oew-glass-sub rounded-xl p-2.5">
                        <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
                          <Clock className="h-3 w-3" /> Observed At
                        </div>
                        <div className="font-semibold mt-0.5">
                          {new Date(selected.observed_at || selected.created_at).toLocaleString()}
                        </div>
                      </div>
                    </div>

                    {selected.attachment_data && (
                      <div className="space-y-1">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                          Attachment ({selected.attachment_name || "Photo"})
                        </div>
                        <img
                          src={selected.attachment_data}
                          alt={selected.attachment_name || "Citizen observation"}
                          className="max-h-44 w-full rounded-xl object-cover border border-white/20"
                        />
                      </div>
                    )}

                    {selected.admin_feedback && (
                      <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 p-3 space-y-1">
                        <div className="font-semibold text-sky-800 dark:text-sky-200 flex items-center gap-1.5">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Operator Public Feedback
                        </div>
                        <p className="text-slate-800 dark:text-slate-100">
                          {selected.admin_feedback}
                        </p>
                        {selected.reviewed_at && (
                          <p className="text-[10px] text-slate-500 dark:text-slate-400">
                            Reviewed {new Date(selected.reviewed_at).toLocaleString()}
                          </p>
                        )}
                      </div>
                    )}

                    {selected.related_incident_ref && (
                      <div className="oew-glass-sub rounded-xl p-2.5 flex items-center justify-between">
                        <span className="text-slate-500 dark:text-slate-400">
                          Related Public Incident
                        </span>
                        <span className="font-mono font-semibold text-orange-600 dark:text-orange-300">
                          {selected.related_incident_ref}
                        </span>
                      </div>
                    )}

                    {canModifySelected && (
                      <div className="flex gap-2 pt-1">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={startEdit}
                          className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-full oew-glass-pill px-3 py-1.5 text-xs font-medium"
                        >
                          <Edit3 className="h-3.5 w-3.5" /> Edit Report
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleWithdraw()}
                          className="inline-flex items-center gap-1.5 rounded-full border border-red-500/35 bg-red-500/10 px-3 py-1.5 text-xs font-medium text-red-700 dark:text-red-300 hover:bg-red-500/20"
                        >
                          <Trash2 className="h-3.5 w-3.5" /> Withdraw
                        </button>
                      </div>
                    )}
                  </>
                )}

                {/* Chronological Review Timeline */}
                <div className="border-t border-slate-200/80 dark:border-white/10 pt-3 space-y-2">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                    <History className="h-3.5 w-3.5" /> Review Timeline
                  </div>
                  <div className="space-y-2">
                    {(selected.review_history && selected.review_history.length > 0
                      ? selected.review_history
                      : [
                          {
                            status: selected.review_status,
                            timestamp: selected.created_at,
                            note: "Observation submitted.",
                          },
                        ]
                    ).map((step, i) => (
                      <div key={`${step.timestamp}-${i}`} className="oew-glass-sub rounded-xl p-2.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-900 dark:text-white">
                            {formatReviewStatus(step.status)}
                          </span>
                          <span className="text-[10px] text-slate-500 dark:text-slate-400">
                            {new Date(step.timestamp).toLocaleString()}
                          </span>
                        </div>
                        {step.note && (
                          <p className="mt-1 text-[11px] text-slate-600 dark:text-slate-300">
                            {step.note}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </>
            )}
          </aside>
        </div>
      </div>
    </AppShell>
  );
}
