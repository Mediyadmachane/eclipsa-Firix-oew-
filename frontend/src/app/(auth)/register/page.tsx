"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ShieldCheck } from "lucide-react";
import { roleHomePath, useAuth } from "@/lib/auth";

export default function CitizenRegisterPage() {
  const { registerCitizen } = useAuth();
  const router = useRouter();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [preferredRegion, setPreferredRegion] = useState("Kabylie");
  const [phone, setPhone] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const user = await registerCitizen({
        email,
        full_name: fullName,
        password,
        preferred_region: preferredRegion || undefined,
        phone: phone || undefined,
      });
      router.replace(roleHomePath(user.role));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-obsidian flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-gray-900 border border-gray-800 rounded-2xl shadow-2xl p-8 space-y-5">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-emerald-500/20 border border-emerald-400/40 flex items-center justify-center">
            <ShieldCheck className="w-5 h-5 text-emerald-400" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-white">Citizen Safety Registration</h1>
            <p className="text-xs text-gray-400">
              Public accounts provide read-only access to approved wildfire warnings
            </p>
          </div>
        </div>

        <div className="p-2.5 rounded-lg bg-emerald-950/40 border border-emerald-700/40 text-[11px] text-emerald-200">
          Note: Only Citizen accounts can be created publicly. Emergency Team and Administrator
          accounts are provisioned exclusively by authorized administrators.
        </div>

        {error && (
          <div className="p-3 rounded-lg bg-red-950/60 border border-red-500/40 text-xs text-red-200">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5 text-sm">
          <div>
            <label className="text-xs text-gray-300">Full Name</label>
            <input
              required
              minLength={2}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full mt-1 bg-gray-950 border border-gray-700 rounded-lg px-3 py-2 text-gray-100"
            />
          </div>
          <div>
            <label className="text-xs text-gray-300">Email Address</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full mt-1 bg-gray-950 border border-gray-700 rounded-lg px-3 py-2 text-gray-100"
            />
          </div>
          <div>
            <label className="text-xs text-gray-300">Password (min 8 characters)</label>
            <input
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full mt-1 bg-gray-950 border border-gray-700 rounded-lg px-3 py-2 text-gray-100"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="text-xs text-gray-300">Preferred Region</label>
              <input
                value={preferredRegion}
                onChange={(e) => setPreferredRegion(e.target.value)}
                className="w-full mt-1 bg-gray-950 border border-gray-700 rounded-lg px-3 py-2 text-gray-100"
              />
            </div>
            <div>
              <label className="text-xs text-gray-300">Phone (optional)</label>
              <input
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="w-full mt-1 bg-gray-950 border border-gray-700 rounded-lg px-3 py-2 text-gray-100"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={busy}
            className="w-full py-2.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 font-semibold text-white"
          >
            {busy ? "Creating account..." : "Register as Citizen"}
          </button>
        </form>

        <div className="text-xs text-center text-gray-400">
          Already registered?{" "}
          <Link href="/login" className="text-orange-400 hover:underline font-semibold">
            Sign In
          </Link>
        </div>
      </div>
    </div>
  );
}
