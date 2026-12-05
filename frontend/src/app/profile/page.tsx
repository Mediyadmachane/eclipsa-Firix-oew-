"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { BellRing, Compass, Eye, EyeOff, Lock, MapPin, ShieldCheck, Trash2 } from "lucide-react";
import AppShell from "@/components/shared/AppShell";
import GlassSelect from "@/components/shared/GlassSelect";
import { oewApi } from "@/lib/api";
import { useRequireRole } from "@/lib/auth";
import { ALGERIA_WILAYAS } from "@/lib/citizen";
import {
  clearDeviceLocationCookie,
  clearSearchAreaCookie,
  getDeviceLocationCookie,
  getSearchAreaCookie,
} from "@/lib/cookies";
import type { TeamOverview } from "@/types/oew";

export default function ProfilePage() {
  const { user, authorized } = useRequireRole(["ADMIN", "EMERGENCY_TEAM", "CITIZEN"]);
  const [teamOverview, setTeamOverview] = useState<TeamOverview | null>(null);

  const [fullName, setFullName] = useState("");
  const [preferredRegion, setPreferredRegion] = useState("");
  const [preferredLanguage, setPreferredLanguage] = useState("en");
  const [phone, setPhone] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);

  const [hasSavedLocation, setHasSavedLocation] = useState(false);
  const [monitoredAreaLabel, setMonitoredAreaLabel] = useState<string | null>(null);

  const [curPwd, setCurPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [confirmPwd, setConfirmPwd] = useState("");
  const [showCur, setShowCur] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showConfirm, setShowConfirm] = useState(false);
  const [savingPwd, setSavingPwd] = useState(false);

  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name);
      setPreferredRegion(user.preferred_region ?? "");
      setPreferredLanguage(user.preferred_language ?? "en");
      setPhone(user.phone ?? "");
      setHasSavedLocation(Boolean(getDeviceLocationCookie()));
      setMonitoredAreaLabel(getSearchAreaCookie()?.label || null);
      if (user.role === "EMERGENCY_TEAM") {
        oewApi
          .teamOverview()
          .then(setTeamOverview)
          .catch(() => setTeamOverview(null));
      }
    }
  }, [user]);

  if (!authorized || !user) return null;

  const isCitizen = user.role === "CITIZEN";

  const saveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    setSavingProfile(true);
    try {
      await oewApi.updateMe({
        full_name: fullName.trim(),
        preferred_region: preferredRegion.trim(),
        preferred_language: isCitizen ? preferredLanguage : undefined,
        phone: phone.trim(),
      });
      setMsg("Profile preferences updated.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to update profile");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleClearSavedLocation = async () => {
    setMsg(null);
    setErr(null);
    try {
      clearDeviceLocationCookie();
      await oewApi.clearPublicAlertCookies("device");
      setHasSavedLocation(false);
      setMsg("Saved location cleared.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to clear saved location");
    }
  };

  const handleClearMonitoredRegion = async () => {
    setMsg(null);
    setErr(null);
    try {
      clearSearchAreaCookie();
      await oewApi.clearPublicAlertCookies("search");
      setMonitoredAreaLabel(null);
      setMsg("Monitored region cleared.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to clear monitored region");
    }
  };

  const changePwd = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    if (newPwd.length < 8) {
      setErr("New password must be at least 8 characters.");
      return;
    }
    if (newPwd !== confirmPwd) {
      setErr("New password and confirmation password do not match.");
      return;
    }
    setSavingPwd(true);
    try {
      await oewApi.changePassword(curPwd, newPwd);
      setCurPwd("");
      setNewPwd("");
      setConfirmPwd("");
      setMsg("Password updated securely.");
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "Failed to change password");
    } finally {
      setSavingPwd(false);
    }
  };

  const designation =
    user.role === "EMERGENCY_TEAM"
      ? user.is_leader
        ? "Team Leader"
        : "Regular Team Member"
      : user.role;

  return (
    <AppShell>
      <div className="max-w-2xl space-y-6">
        <h1 className="text-xl font-bold text-slate-900 dark:text-white">
          Profile &amp; Password
        </h1>

        {msg && (
          <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-800 dark:text-emerald-200">
            {msg}
          </div>
        )}
        {err && (
          <div className="p-3 rounded-xl bg-red-500/10 border border-red-500/30 text-xs text-red-700 dark:text-red-200">
            {err}
          </div>
        )}

        {isCitizen ? (
          /* Clean Citizen Account Information (no team/admin fields) */
          <section className="oew-glass-card rounded-2xl p-5 space-y-3 text-xs">
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-white/10 pb-3">
              <div className="flex items-center gap-2 font-semibold text-sm text-slate-900 dark:text-white">
                <ShieldCheck className="w-4 h-4 text-emerald-500" />
                Account Information
              </div>
              <span
                className={`px-2.5 py-0.5 rounded-full text-[10px] font-semibold ${
                  user.is_active
                    ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                    : "bg-red-500/15 text-red-700 dark:text-red-300"
                }`}
              >
                {user.is_active ? "Active" : "Inactive"}
              </span>
            </div>

            <div className="grid sm:grid-cols-2 gap-3">
              <div className="oew-glass-sub rounded-xl p-3">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">Full Name</div>
                <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                  {user.full_name}
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-3">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">Email Address</div>
                <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                  {user.email}
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-3">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">
                  User ID &amp; Account Type
                </div>
                <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                  #{user.id} · Citizen
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-3">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">
                  Registration Date
                </div>
                <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                  {user.created_at ? new Date(user.created_at).toLocaleDateString() : "—"}
                </div>
              </div>
            </div>
          </section>
        ) : (
          /* Admin & Emergency Team Official Assignment Details */
          <section className="oew-glass-card rounded-2xl p-5 space-y-3 text-xs">
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-white/10 pb-3">
              <div className="flex items-center gap-2 font-semibold text-sm text-slate-900 dark:text-white">
                <ShieldCheck className="w-4 h-4 text-sky-600 dark:text-sky-400" />
                Official Account Assignment
              </div>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${
                  user.is_active
                    ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                    : "bg-red-500/15 text-red-700 dark:text-red-300"
                }`}
              >
                {user.is_active ? "ACTIVE" : "INACTIVE"}
              </span>
            </div>

            <div className="grid sm:grid-cols-2 gap-3">
              <div className="oew-glass-sub rounded-xl p-2.5">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">User ID &amp; Email</div>
                <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                  #{user.id} · {user.email}
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-2.5">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">
                  Role &amp; Designation
                </div>
                <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                  {user.role} · {designation}
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-2.5">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">Assigned Team</div>
                <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                  {user.team_id
                    ? `#${user.team_id} (${user.team_code}) — ${user.team_name}`
                    : "Unassigned"}
                </div>
              </div>
              <div className="oew-glass-sub rounded-xl p-2.5">
                <div className="text-[10px] text-slate-500 dark:text-slate-400">
                  Officially Assigned Region
                </div>
                <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                  {user.assigned_region || teamOverview?.region || "Not specified"}
                </div>
              </div>
            </div>

            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Role, team membership, leader designation, and officially assigned operational region
              are managed strictly by Administrators.
            </p>
          </section>
        )}

        {/* Editable Personal Preferences */}
        <form
          onSubmit={saveProfile}
          className="oew-glass-card rounded-2xl p-5 space-y-4 text-sm"
        >
          <div className="font-semibold text-slate-900 dark:text-white border-b border-slate-200 dark:border-white/10 pb-2.5">
            {isCitizen ? "Editable Profile" : "Editable Profile & Contact Preferences"}
          </div>

          <div className="grid sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-slate-600 dark:text-slate-400">Full Name</label>
              <input
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full mt-1 oew-glass-input rounded-xl px-3 py-2 text-xs text-slate-900 dark:text-white"
              />
            </div>
            <div>
              <label className="text-xs text-slate-600 dark:text-slate-400">Phone Number</label>
              <input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+213 ..."
                className="w-full mt-1 oew-glass-input rounded-xl px-3 py-2 text-xs text-slate-900 dark:text-white"
              />
            </div>
          </div>

          <div className="grid sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-slate-600 dark:text-slate-400">
                {isCitizen ? "Preferred Home Wilaya / Region" : "Preferred Region"}
              </label>
              {isCitizen ? (
                <div className="mt-1">
                  <GlassSelect
                    value={preferredRegion}
                    onChange={setPreferredRegion}
                    placeholder="Choose your home region..."
                    aria-label="Preferred Home Wilaya"
                    className="w-full"
                    options={[
                      { value: "", label: "Not specified" },
                      ...ALGERIA_WILAYAS.map((w) => ({ value: w.label, label: w.label })),
                    ]}
                  />
                </div>
              ) : (
                <input
                  value={preferredRegion}
                  onChange={(e) => setPreferredRegion(e.target.value)}
                  placeholder="Optional personal region"
                  className="w-full mt-1 oew-glass-input rounded-xl px-3 py-2 text-xs text-slate-900 dark:text-white"
                />
              )}
            </div>

            {isCitizen && (
              <div>
                <label className="text-xs text-slate-600 dark:text-slate-400">
                  Preferred Language
                </label>
                <div className="mt-1">
                  <GlassSelect
                    value={preferredLanguage}
                    onChange={setPreferredLanguage}
                    aria-label="Preferred Language"
                    className="w-full"
                    options={[
                      { value: "en", label: "English" },
                      { value: "fr", label: "Français" },
                      { value: "ar", label: "العربية" },
                    ]}
                  />
                </div>
              </div>
            )}
          </div>

          {isCitizen && monitoredAreaLabel && (
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Note: Your preferred home region is separate from your additional watched Monitored
              Region (<strong>{monitoredAreaLabel}</strong>).
            </p>
          )}

          <button
            disabled={savingProfile}
            className="px-4 py-2 rounded-full bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14] hover:opacity-90 disabled:opacity-50 text-xs font-semibold"
          >
            {savingProfile ? "Saving…" : "Save Profile"}
          </button>
        </form>

        {/* Citizen Privacy & Location Preferences */}
        {isCitizen && (
          <section className="oew-glass-card rounded-2xl p-5 space-y-3 text-xs">
            <div className="flex items-center gap-2 font-semibold text-sm text-slate-900 dark:text-white border-b border-slate-200 dark:border-white/10 pb-2.5">
              <MapPin className="w-4 h-4 text-sky-500" />
              Privacy &amp; Alert Preferences
            </div>
            <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
              Your optional saved location and monitored region are used strictly to filter
              published wildfire warnings for your safety. They are never displayed publicly or
              shared with other citizens.
            </p>
            <div className="grid sm:grid-cols-2 gap-3">
              <div className="oew-glass-sub rounded-xl p-3 flex items-center justify-between gap-2">
                <div>
                  <div className="text-[10px] text-slate-500 dark:text-slate-400">Saved Location</div>
                  <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                    {hasSavedLocation ? "Active on this device" : "Not saved"}
                  </div>
                </div>
                {hasSavedLocation && (
                  <button
                    type="button"
                    onClick={() => void handleClearSavedLocation()}
                    className="inline-flex items-center gap-1 rounded-full oew-glass-pill px-2.5 py-1 text-[10px] font-medium text-red-600 dark:text-red-300"
                  >
                    <Trash2 className="h-3 w-3" /> Clear
                  </button>
                )}
              </div>
              <div className="oew-glass-sub rounded-xl p-3 flex items-center justify-between gap-2">
                <div>
                  <div className="text-[10px] text-slate-500 dark:text-slate-400">
                    Monitored Region
                  </div>
                  <div className="font-semibold text-slate-900 dark:text-white mt-0.5">
                    {monitoredAreaLabel || "None set"}
                  </div>
                </div>
                {monitoredAreaLabel && (
                  <button
                    type="button"
                    onClick={() => void handleClearMonitoredRegion()}
                    className="inline-flex items-center gap-1 rounded-full oew-glass-pill px-2.5 py-1 text-[10px] font-medium text-red-600 dark:text-red-300"
                  >
                    <Trash2 className="h-3 w-3" /> Remove
                  </button>
                )}
              </div>
            </div>
            <div className="flex flex-wrap gap-2 pt-1">
              <Link
                href="/user/alerts"
                className="inline-flex items-center gap-1.5 rounded-full oew-glass-pill px-3.5 py-1.5 text-xs font-medium text-slate-800 dark:text-slate-100"
              >
                <BellRing className="h-3.5 w-3.5 text-amber-500" />
                Manage Notifications &amp; Location Alerts
              </Link>
              <Link
                href="/user/map"
                className="inline-flex items-center gap-1.5 rounded-full oew-glass-pill px-3.5 py-1.5 text-xs font-medium text-slate-800 dark:text-slate-100"
              >
                <Compass className="h-3.5 w-3.5 text-sky-500" />
                Open Public Safety Portal
              </Link>
            </div>
          </section>
        )}

        {/* Password Security */}
        <form
          onSubmit={changePwd}
          className="oew-glass-card rounded-2xl p-5 space-y-4 text-sm"
        >
          <div className="flex items-center gap-2 font-semibold text-slate-900 dark:text-white border-b border-slate-200 dark:border-white/10 pb-2.5">
            <Lock className="w-4 h-4 text-slate-500 dark:text-slate-400" />
            Change Password
          </div>

          <div className="space-y-3">
            <div>
              <label className="text-xs text-slate-600 dark:text-slate-400">
                Current Password
              </label>
              <div className="relative mt-1">
                <input
                  type={showCur ? "text" : "password"}
                  required
                  value={curPwd}
                  onChange={(e) => setCurPwd(e.target.value)}
                  className="w-full oew-glass-input rounded-xl pl-3 pr-9 py-2 text-xs text-slate-900 dark:text-white"
                />
                <button
                  type="button"
                  onClick={() => setShowCur((v) => !v)}
                  aria-label="Toggle current password visibility"
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 dark:hover:text-white"
                >
                  {showCur ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>
            </div>

            <div className="grid sm:grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-slate-600 dark:text-slate-400">
                  New Password (min 8 chars)
                </label>
                <div className="relative mt-1">
                  <input
                    type={showNew ? "text" : "password"}
                    required
                    minLength={8}
                    value={newPwd}
                    onChange={(e) => setNewPwd(e.target.value)}
                    className="w-full oew-glass-input rounded-xl pl-3 pr-9 py-2 text-xs text-slate-900 dark:text-white"
                  />
                  <button
                    type="button"
                    onClick={() => setShowNew((v) => !v)}
                    aria-label="Toggle new password visibility"
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 dark:hover:text-white"
                  >
                    {showNew ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
              <div>
                <label className="text-xs text-slate-600 dark:text-slate-400">
                  Confirm New Password
                </label>
                <div className="relative mt-1">
                  <input
                    type={showConfirm ? "text" : "password"}
                    required
                    minLength={8}
                    value={confirmPwd}
                    onChange={(e) => setConfirmPwd(e.target.value)}
                    className="w-full oew-glass-input rounded-xl pl-3 pr-9 py-2 text-xs text-slate-900 dark:text-white"
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirm((v) => !v)}
                    aria-label="Toggle confirm password visibility"
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 dark:hover:text-white"
                  >
                    {showConfirm ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
            </div>
          </div>

          <button
            disabled={savingPwd}
            className="px-4 py-2 rounded-full bg-[#13161f] text-white dark:bg-white dark:text-[#0b0d14] hover:opacity-90 disabled:opacity-50 text-xs font-semibold"
          >
            {savingPwd ? "Updating Password…" : "Update Password"}
          </button>
        </form>
      </div>
    </AppShell>
  );
}
