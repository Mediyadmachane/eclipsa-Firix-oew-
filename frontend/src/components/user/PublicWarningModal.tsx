"use client";

import { AlertTriangle, Building2, Check, Clock, MapPin, ShieldCheck, X } from "lucide-react";
import { severityBadgeClass } from "@/lib/citizen";
import type { PublicWarningItem } from "@/types/oew";

export default function PublicWarningModal({
  warning,
  isRead,
  onClose,
  onMarkRead,
}: {
  warning: PublicWarningItem | null;
  isRead: boolean;
  onClose: () => void;
  onMarkRead: (id: number) => void;
}) {
  if (!warning) return null;

  return (
    <div
      className="fixed inset-0 z-[9990] flex items-center justify-center bg-slate-950/60 backdrop-blur-sm p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-lg rounded-[26px] oew-glass-popover p-6 space-y-4 text-slate-900 dark:text-slate-100"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3 border-b border-slate-200/80 dark:border-white/10 pb-3">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[11px] font-semibold text-slate-500 dark:text-slate-400">
                WARN-{warning.id}
              </span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${severityBadgeClass(
                  warning.severity
                )}`}
              >
                {warning.severity}
              </span>
              <span className="rounded-full bg-slate-900/10 dark:bg-white/10 px-2 py-0.5 text-[10px] font-semibold">
                {warning.effective_status || warning.status}
              </span>
              {isRead && (
                <span className="inline-flex items-center gap-1 rounded-full bg-slate-200/70 dark:bg-white/10 px-2 py-0.5 text-[10px] text-slate-600 dark:text-slate-300">
                  <Check className="h-3 w-3" /> Read
                </span>
              )}
            </div>
            <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-orange-500 shrink-0" />
              {warning.title}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close details"
            className="rounded-full p-1.5 oew-glass-pill text-slate-500 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="grid grid-cols-2 gap-2.5 text-xs">
          <div className="oew-glass-sub rounded-xl p-2.5">
            <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
              <MapPin className="h-3 w-3" /> Affected Region
            </div>
            <div className="font-semibold mt-0.5">{warning.area_summary}</div>
          </div>
          <div className="oew-glass-sub rounded-xl p-2.5">
            <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center gap-1">
              <Building2 className="h-3 w-3" /> Publishing Authority
            </div>
            <div className="font-semibold mt-0.5">
              {warning.publishing_authority || "Civil Protection Command"}
            </div>
          </div>
        </div>

        <div className="space-y-1.5 text-xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Official Advisory Message
          </div>
          <p className="leading-relaxed text-slate-800 dark:text-slate-100">
            {warning.public_message}
          </p>
        </div>

        <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs space-y-1">
          <div className="font-semibold text-amber-800 dark:text-amber-200 flex items-center gap-1.5">
            <ShieldCheck className="h-4 w-4" /> Official Safety Instructions
          </div>
          <p className="text-slate-800 dark:text-slate-100 leading-relaxed">
            {warning.safety_instructions}
          </p>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 dark:text-slate-400 pt-1 border-t border-slate-200/80 dark:border-white/10">
          <div className="flex items-center gap-1.5">
            <Clock className="h-3.5 w-3.5" />
            <span>
              Published:{" "}
              {warning.published_at
                ? new Date(warning.published_at).toLocaleString()
                : "Pending"}
            </span>
            <span>·</span>
            <span>Updated: {new Date(warning.updated_at).toLocaleString()}</span>
          </div>
          <div className="flex items-center gap-2">
            {!isRead && (
              <button
                type="button"
                onClick={() => onMarkRead(warning.id)}
                className="rounded-full bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14] px-3 py-1.5 text-xs font-semibold hover:opacity-90"
              >
                Mark as Read
              </button>
            )}
            <button
              type="button"
              onClick={onClose}
              className="rounded-full oew-glass-pill px-3 py-1.5 text-xs font-medium"
            >
              Close
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
