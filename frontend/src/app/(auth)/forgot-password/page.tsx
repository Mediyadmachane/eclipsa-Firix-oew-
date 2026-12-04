"use client";

import Link from "next/link";
import { KeyRound } from "lucide-react";

export default function ForgotPasswordPage() {
  return (
    <div className="min-h-screen bg-obsidian flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-gray-900 border border-gray-800 rounded-2xl p-8 space-y-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-sky-500/20 border border-sky-400/40 flex items-center justify-center">
            <KeyRound className="w-5 h-5 text-sky-400" />
          </div>
          <h1 className="text-lg font-bold text-white">Password Recovery</h1>
        </div>
        <p className="text-xs text-gray-300 leading-relaxed">
          Email/SMS password reset delivery is not enabled in this offline hackathon deployment. If
          you are an Emergency Team member or Citizen who lost access, please contact your Command
          Administrator to update or re-provision your account.
        </p>
        <p className="text-xs text-gray-400">
          Logged-in users can update their password directly from{" "}
          <span className="text-gray-200 font-semibold">Profile &amp; Password</span>.
        </p>
        <Link
          href="/login"
          className="inline-block w-full text-center py-2 rounded-lg bg-gray-800 hover:bg-gray-700 text-xs font-semibold text-white"
        >
          Back to Sign In
        </Link>
      </div>
    </div>
  );
}
