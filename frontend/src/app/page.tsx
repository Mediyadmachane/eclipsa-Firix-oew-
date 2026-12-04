"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import AuthEarthBackdrop, { BrandCrest } from "@/components/shared/AuthEarthBackdrop";
import { roleHomePath, useAuth } from "@/lib/auth";

export default function HomeRedirectPage() {
  const { user, loading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (loading) return;
    if (!user) {
      router.replace("/login");
    } else {
      router.replace(roleHomePath(user.role));
    }
  }, [user, loading, router]);

  return (
    <div className="relative min-h-screen flex items-center justify-center p-4 overflow-hidden text-slate-900 dark:text-white">
      <AuthEarthBackdrop />
      <div className="relative z-10 oew-glass-card rounded-[28px] px-8 py-7 flex flex-col items-center gap-3 text-center">
        <BrandCrest className="w-12 h-12 text-slate-900 dark:text-white animate-pulse" />
        <div className="text-sm font-semibold">Loading ECLIPSA &bull; Orbital Earth-Watch…</div>
      </div>
    </div>
  );
}
