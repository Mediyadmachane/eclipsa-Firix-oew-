"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  BookOpen,
  ChevronDown,
  Compass,
  Flame,
  HelpCircle,
  PhoneCall,
  ShieldCheck,
  Trees,
} from "lucide-react";
import AppShell from "@/components/shared/AppShell";
import { useRequireRole } from "@/lib/auth";

const EMERGENCY_NUMBERS = [
  {
    service: "Civil Protection (Protection Civile)",
    number: "14 / 1021",
    purpose: "Wildfires, smoke emergencies, rescue, and evacuation support across Algeria",
  },
  {
    service: "Gendarmerie Nationale",
    number: "1055",
    purpose: "Rural road closures, forest access safety, and emergency traffic coordination",
  },
  {
    service: "National Police (Sûreté Nationale)",
    number: "17",
    purpose: "Urban emergency assistance and public safety support",
  },
];

const FAQS = [
  {
    q: "How do I report suspected fire or smoke?",
    a: "Open the Public Safety Portal, choose the observation type and wilaya, describe what you see from a safe distance, and submit. Never approach flames or dense smoke—and always call 14 or 1021 directly for immediate emergencies.",
  },
  {
    q: "What happens after I submit a report?",
    a: "Your report is saved with status Pending Review. Authorized Civil Protection operators review incoming reports, may link them to active incidents, and publish feedback visible in your My Reports timeline.",
  },
  {
    q: "How do personalized warnings work?",
    a: "On Location & Area Alerts, you can save a monitored region (or optional location radius). Active published warnings overlapping your saved preferences are highlighted automatically.",
  },
  {
    q: "How do I change or remove my monitored region?",
    a: "Visit Location & Area Alerts or Profile & Password at any time to pick another wilaya, update your monitoring radius, or remove your saved region completely.",
  },
  {
    q: "How do browser notification permissions work?",
    a: "You can enable browser alerts on Location & Area Alerts. Notifications appear in real time while the ECLIPSA OEW portal is open in your browser; background alerts when the browser is closed are not enabled.",
  },
];

export default function CitizenSafetyPage() {
  const { loading: authLoading, authorized } = useRequireRole([
    "CITIZEN",
    "EMERGENCY_TEAM",
    "ADMIN",
  ]);
  const [openFaq, setOpenFaq] = useState<number | null>(0);

  if (authLoading || !authorized) {
    return (
      <div className="flex h-screen items-center justify-center oew-canvas-bg text-sm text-slate-500 dark:text-slate-400">
        Loading Safety &amp; Prevention…
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-5xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-emerald-600 dark:text-emerald-400">
              Civil Protection &amp; Forest Safety Guide
            </p>
            <h1 className="text-2xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <BookOpen className="h-6 w-6 text-emerald-500" />
              Safety &amp; Prevention
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Essential wildfire safety steps, forest prevention habits, emergency numbers, and
              plain-language guides to public advisories.
            </p>
          </div>
          <Link
            href="/user/map"
            className="inline-flex items-center gap-1.5 rounded-full oew-glass-pill px-3.5 py-2 text-xs font-medium text-slate-800 dark:text-slate-100"
          >
            <Compass className="h-3.5 w-3.5 text-orange-500" />
            Back to Public Safety Portal
          </Link>
        </div>

        {/* Emergency Contacts (Algeria) */}
        <section className="rounded-2xl oew-glass-card p-5 space-y-3">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
            <PhoneCall className="h-4 w-4 text-red-500" />
            Verified Emergency Contacts (Algeria)
          </h2>
          <div className="grid gap-3 sm:grid-cols-3">
            {EMERGENCY_NUMBERS.map((item) => (
              <div key={item.number} className="oew-glass-sub rounded-xl p-3.5 space-y-1">
                <div className="text-[11px] font-semibold text-slate-600 dark:text-slate-300">
                  {item.service}
                </div>
                <div className="text-xl font-bold font-mono text-red-600 dark:text-red-400">
                  {item.number}
                </div>
                <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
                  {item.purpose}
                </p>
              </div>
            ))}
          </div>
        </section>

        {/* Wildfire Safety & Prevention */}
        <div className="grid gap-6 md:grid-cols-2">
          <section className="rounded-2xl oew-glass-card p-5 space-y-3 text-xs">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
              <ShieldCheck className="h-4 w-4 text-orange-500" />
              Wildfire Safety Guidance
            </h2>
            <ul className="space-y-2 text-slate-700 dark:text-slate-200 leading-relaxed list-disc pl-4">
              <li>
                <strong>If smoke or flames are near:</strong> Leave the area immediately following
                Civil Protection evacuation instructions and official road closures.
              </li>
              <li>
                <strong>Never inspect active fires:</strong> Do not enter forested ridges or smoky
                valleys to take photos or gather GPS coordinates.
              </li>
              <li>
                <strong>Protect against smoke:</strong> Stay indoors if evacuation is not ordered,
                keep windows and vents closed, and follow local radio or official alerts.
              </li>
              <li>
                <strong>Keep access roads clear:</strong> Do not park along narrow forest or
                mountain roads used by emergency fire trucks.
              </li>
            </ul>
          </section>

          <section className="rounded-2xl oew-glass-card p-5 space-y-3 text-xs">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
              <Trees className="h-4 w-4 text-emerald-500" />
              Wildfire Prevention Habits
            </h2>
            <ul className="space-y-2 text-slate-700 dark:text-slate-200 leading-relaxed list-disc pl-4">
              <li>
                <strong>No open flames near vegetation:</strong> Avoid lighting campfires,
                barbecues, or agricultural brush fires during hot, dry, or windy weather.
              </li>
              <li>
                <strong>Dispose of ignition sources safely:</strong> Never discard lit cigarettes or
                hot ash from vehicles along roadside brush.
              </li>
              <li>
                <strong>Maintain defensible space:</strong> Clear dry leaves, branches, and
                flammable materials away from homes bordering forest zones.
              </li>
              <li>
                <strong>Report early from safety:</strong> If you notice an unattended smoke plume
                from afar, alert Civil Protection (14 / 1021) immediately.
              </li>
            </ul>
          </section>
        </div>

        {/* Understanding Wildfire Information */}
        <section className="rounded-2xl oew-glass-card p-5 space-y-3 text-xs">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
            <Flame className="h-4 w-4 text-amber-500" />
            Understanding Wildfire Information
          </h2>
          <div className="grid gap-3 md:grid-cols-2">
            <div className="oew-glass-sub rounded-xl p-3.5 space-y-1">
              <div className="font-semibold text-slate-900 dark:text-white">
                Thermal Anomaly vs. Confirmed Wildfire
              </div>
              <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
                Satellites detect heat signatures that can include industrial flares or hot surfaces.
                Only verified and officially released events are shown to citizens as confirmed
                wildfires.
              </p>
            </div>
            <div className="oew-glass-sub rounded-xl p-3.5 space-y-1">
              <div className="font-semibold text-slate-900 dark:text-white">
                What a Public Warning &amp; Danger Zone Mean
              </div>
              <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
                Public warnings are issued directly by administrators with official guidance.
                Displayed danger zones are generalized advisory boundaries—not exact burned-area
                perimeters.
              </p>
            </div>
            <div className="oew-glass-sub rounded-xl p-3.5 space-y-1">
              <div className="font-semibold text-slate-900 dark:text-white">
                Why Satellite Observations Can Be Delayed
              </div>
              <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
                Weather satellites pass overhead periodically, and heavy cloud cover can obscure heat
                readings. Ground reports and official Civil Protection bulletins remain essential.
              </p>
            </div>
            <div className="oew-glass-sub rounded-xl p-3.5 space-y-1">
              <div className="font-semibold text-slate-900 dark:text-white flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 text-amber-500" /> No Warnings Does Not Equal Zero Risk
              </div>
              <p className="text-slate-600 dark:text-slate-300 leading-relaxed">
                Absence of published warnings only means no active advisory is currently posted—it
                never guarantees fire-free conditions.
              </p>
            </div>
          </div>
        </section>

        {/* Frequently Asked Questions */}
        <section className="rounded-2xl oew-glass-card p-5 space-y-3 text-xs">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">
            <HelpCircle className="h-4 w-4 text-sky-500" />
            Frequently Asked Questions
          </h2>
          <div className="space-y-2">
            {FAQS.map((item, idx) => {
              const isOpen = openFaq === idx;
              return (
                <div key={item.q} className="oew-glass-sub rounded-xl overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setOpenFaq(isOpen ? null : idx)}
                    className="w-full flex items-center justify-between gap-2 px-4 py-3 text-left font-semibold text-slate-900 dark:text-white"
                  >
                    <span>{item.q}</span>
                    <ChevronDown
                      className={`h-4 w-4 shrink-0 text-slate-500 transition-transform ${
                        isOpen ? "rotate-180" : ""
                      }`}
                    />
                  </button>
                  {isOpen && (
                    <div className="px-4 pb-3 text-slate-600 dark:text-slate-300 leading-relaxed border-t border-slate-200/60 dark:border-white/10 pt-2">
                      {item.a}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
