"use client";

import { FormEvent, useEffect, useState } from "react";
import { RefreshCw, UserPlus, Users } from "lucide-react";
import AppShell from "@/components/shared/AppShell";
import { useRequireRole } from "@/lib/auth";
import { oewApi } from "@/lib/api";
import type { EmergencyTeam, UserProfile } from "@/types/oew";

export default function AdminUsersPage() {
  const { loading: authLoading, authorized } = useRequireRole(["ADMIN"]);
  const [users, setUsers] = useState<UserProfile[]>([]);
  const [teams, setTeams] = useState<EmergencyTeam[]>([]);

  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("EMERGENCY_TEAM");
  const [assignedRegion, setAssignedRegion] = useState("");
  const [teamId, setTeamId] = useState<string>("");
  const [isLeader, setIsLeader] = useState(false);

  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadAll = async () => {
    setError(null);
    try {
      const [u, t] = await Promise.all([oewApi.adminUsers(), oewApi.teams()]);
      setUsers(u);
      setTeams(t);
      if (!teamId && t.length > 0) setTeamId(String(t[0].id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load users.");
    }
  };

  useEffect(() => {
    if (authorized) {
      void loadAll();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authorized]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setFeedback(null);
    try {
      await oewApi.adminCreateUser({
        email,
        full_name: fullName,
        password,
        role,
        assigned_region: assignedRegion || undefined,
        team_id: role === "EMERGENCY_TEAM" && teamId ? Number(teamId) : null,
        is_leader: role === "EMERGENCY_TEAM" ? isLeader : false,
      });
      setEmail("");
      setFullName("");
      setPassword("");
      setIsLeader(false);
      setFeedback("User account provisioned.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create user.");
    } finally {
      setBusy(false);
    }
  };

  const handleToggleActive = async (user: UserProfile) => {
    setBusy(true);
    try {
      await oewApi.adminUpdateUser(user.id, { is_active: !user.is_active });
      setFeedback(`Updated active state for ${user.email}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update user.");
    } finally {
      setBusy(false);
    }
  };

  if (authLoading || !authorized) {
    return (
      <div className="flex h-screen items-center justify-center bg-slate-950 text-sm text-slate-400">
        Checking Admin authorization…
      </div>
    );
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-7xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-widest text-cyan-400">
              Role & Team Provisioning
            </p>
            <h1 className="text-2xl font-bold text-white">User Management</h1>
            <p className="text-xs text-slate-400">
              Emergency Team and Admin accounts are created exclusively by Administrators.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadAll()}
            className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-slate-200 hover:bg-slate-800"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>

        {feedback && (
          <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-200">
            {feedback}
          </div>
        )}
        {error && (
          <div className="rounded-lg border border-red-500/40 bg-red-950/40 px-4 py-2.5 text-xs text-red-200">
            {error}
          </div>
        )}

        <div className="grid gap-6 lg:grid-cols-3">
          <form
            onSubmit={handleCreate}
            className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3"
          >
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <UserPlus className="h-4 w-4 text-cyan-400" />
              Provision Account
            </h2>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Full Name</label>
              <input
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Initial Password</label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Role</label>
              <select
                value={role}
                onChange={(e) => setRole(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
              >
                <option value="EMERGENCY_TEAM">EMERGENCY_TEAM</option>
                <option value="ADMIN">ADMIN</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Assigned Region</label>
              <input
                type="text"
                value={assignedRegion}
                onChange={(e) => setAssignedRegion(e.target.value)}
                placeholder="Kabylie / North-East"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
              />
            </div>
            {role === "EMERGENCY_TEAM" && (
              <>
                <div>
                  <label className="mb-1 block text-xs text-slate-400">Emergency Team</label>
                  <select
                    value={teamId}
                    onChange={(e) => setTeamId(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100"
                  >
                    <option value="">Unassigned</option>
                    {teams.map((t) => (
                      <option key={t.id} value={t.id}>
                        {t.team_code} — {t.name}
                      </option>
                    ))}
                  </select>
                </div>
                <label className="flex items-center gap-2 text-xs text-slate-300">
                  <input
                    type="checkbox"
                    checked={isLeader}
                    onChange={(e) => setIsLeader(e.target.checked)}
                    className="rounded border-slate-700 bg-slate-950"
                  />
                  Team Leader (can progress intervention statuses)
                </label>
              </>
            )}
            <button
              type="submit"
              disabled={busy}
              className="w-full rounded-lg bg-cyan-600 px-3 py-2 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-50"
            >
              Create Account
            </button>
          </form>

          <section className="lg:col-span-2 rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-white">
              <Users className="h-4 w-4 text-emerald-400" />
              Registered Accounts ({users.length})
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-[11px] uppercase text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Name</th>
                    <th className="py-2 pr-3">Email</th>
                    <th className="py-2 pr-3">Role</th>
                    <th className="py-2 pr-3">Team</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td className="py-2 pr-3 font-medium text-white">{u.full_name}</td>
                      <td className="py-2 pr-3 text-slate-300">{u.email}</td>
                      <td className="py-2 pr-3">
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] font-semibold text-cyan-300">
                          {u.role}
                        </span>
                      </td>
                      <td className="py-2 pr-3 text-slate-400">
                        {u.team_code ? `${u.team_code}${u.is_leader ? " (Leader)" : ""}` : "—"}
                      </td>
                      <td className="py-2 pr-3">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            u.is_active
                              ? "bg-emerald-500/20 text-emerald-300"
                              : "bg-red-500/20 text-red-300"
                          }`}
                        >
                          {u.is_active ? "ACTIVE" : "SUSPENDED"}
                        </span>
                      </td>
                      <td className="py-2">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleToggleActive(u)}
                          className="rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                        >
                          {u.is_active ? "Suspend" : "Activate"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      </div>
    </AppShell>
  );
}
