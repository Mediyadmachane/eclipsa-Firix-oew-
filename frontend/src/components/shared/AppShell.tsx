"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Bell,
  BellRing,
  ClipboardCheck,
  FileText,
  Flame,
  LayoutDashboard,
  LogOut,
  Map,
  Menu,
  Megaphone,
  Radio,
  Satellite,
  ShieldCheck,
  UserCircle,
  Users,
  X,
} from "lucide-react";
import { oewApi } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { triggerBrowserNotification, useRealtimeStream } from "@/lib/realtime";
import type { NotificationItem, UserRole } from "@/types/oew";

interface NavItem {
  href: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const ADMIN_NAV: NavItem[] = [
  { href: "/admin/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/admin/map", label: "Operations Radar", icon: Map },
  { href: "/admin/interventions", label: "Interventions & Reports", icon: ClipboardCheck },
  { href: "/admin/warnings", label: "Public Warnings", icon: Megaphone },
  { href: "/admin/users", label: "Users & Teams", icon: Users },
  { href: "/admin/logs", label: "Audit Logs", icon: FileText },
];

const TEAM_NAV: NavItem[] = [
  { href: "/team/dashboard", label: "Operations Dashboard", icon: Radio },
];

const CITIZEN_NAV: NavItem[] = [
  { href: "/user/map", label: "Public Safety Portal", icon: ShieldCheck },
  { href: "/user/alerts", label: "Location & Area Alerts", icon: BellRing },
];

function navForRole(role: UserRole | string | undefined): NavItem[] {
  if (role === "ADMIN") return ADMIN_NAV;
  if (role === "EMERGENCY_TEAM") return TEAM_NAV;
  return CITIZEN_NAV;
}

const ROLE_BADGE: Record<string, string> = {
  ADMIN: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  EMERGENCY_TEAM: "bg-sky-500/20 text-sky-300 border-sky-500/40",
  CITIZEN: "bg-emerald-500/20 text-emerald-300 border-emerald-500/40",
};

export default function AppShell({
  children,
  fullBleed = false,
}: {
  children: React.ReactNode;
  fullBleed?: boolean;
}) {
  const { user, logout } = useAuth();
  const pathname = usePathname();
  const [navOpen, setNavOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);

  useEffect(() => {
    if (!user) return;
    oewApi
      .notifications()
      .then(setNotifications)
      .catch(() => {});
  }, [user, pathname]);

  useRealtimeStream(Boolean(user), (evt) => {
    oewApi
      .notifications()
      .then(setNotifications)
      .catch(() => {});
    if (evt.type === "PUBLIC_WARNING_PUBLISHED") {
      const title = String(evt.payload.title || "Wildfire Public Warning");
      const area = String(evt.payload.area_summary || "Active Warning Area");
      triggerBrowserNotification(`OEW Alert: ${title}`, area);
    } else if (evt.type === "INTERVENTION_ASSIGNED") {
      const code = String(evt.payload.incident_code || "");
      triggerBrowserNotification("New Emergency Dispatch", `Assigned to ${code}`);
    }
  });

  const unreadCount = notifications.filter((n) => !n.is_read).length;
  const items = navForRole(user?.role);

  const handleMarkRead = async (id: number) => {
    try {
      const updated = await oewApi.markNotificationRead(id);
      setNotifications((prev) => prev.map((x) => (x.id === id ? updated : x)));
    } catch {
      // ignore
    }
  };

  return (
    <div className="min-h-screen bg-obsidian text-gray-100 flex flex-col">
      {/* Top Navbar */}
      <header className="h-14 border-b border-gray-800 bg-gray-900/95 backdrop-blur px-4 flex items-center justify-between z-40 shrink-0">
        <div className="flex items-center gap-3">
          <button
            onClick={() => setNavOpen((v) => !v)}
            className="lg:hidden p-1.5 rounded-lg bg-gray-800 text-gray-200"
            aria-label="Toggle navigation"
          >
            {navOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>
          <Link href="/" className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-orange-500/20 border border-orange-400/40 flex items-center justify-center">
              <Satellite className="w-4 h-4 text-orange-400" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-wider text-white">ECLIPSA &bull; OEW</div>
              <div className="text-[10px] text-gray-400 hidden sm:block">
                Orbital Earth-Watch Wildfire Command
              </div>
            </div>
          </Link>
        </div>

        <div className="flex items-center gap-3">
          {user && (
            <span
              title="Real-time SSE stream active"
              className="hidden md:inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-950/40 px-2 py-0.5 text-[10px] font-semibold text-emerald-300"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
              LIVE
            </span>
          )}
          {user && (
            <span
              className={`text-[10px] px-2.5 py-0.5 rounded-full border font-semibold ${
                ROLE_BADGE[user.role] || ROLE_BADGE.CITIZEN
              }`}
            >
              {user.role === "EMERGENCY_TEAM"
                ? `TEAM ${user.team_code ?? ""}`
                : user.role}
            </span>
          )}

          {/* Notifications Bell */}
          <div className="relative">
            <button
              onClick={() => setNotifOpen((v) => !v)}
              className="relative p-2 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-200"
              aria-label="Notifications"
            >
              <Bell className="w-4 h-4" />
              {unreadCount > 0 && (
                <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-red-500 text-[10px] font-bold flex items-center justify-center text-white">
                  {unreadCount}
                </span>
              )}
            </button>

            {notifOpen && (
              <div className="absolute right-0 mt-2 w-80 bg-gray-900 border border-gray-700 rounded-xl shadow-2xl p-3 space-y-2 z-50 max-h-96 overflow-y-auto">
                <div className="flex items-center justify-between text-xs font-bold text-gray-200 border-b border-gray-800 pb-2">
                  <span>Notifications ({unreadCount} unread)</span>
                  <button
                    onClick={() => setNotifOpen(false)}
                    className="text-gray-400 hover:text-white"
                  >
                    ✕
                  </button>
                </div>
                {notifications.length === 0 ? (
                  <div className="text-xs text-gray-500 py-3">No notifications yet.</div>
                ) : (
                  notifications.map((n) => (
                    <div
                      key={n.id}
                      onClick={() => !n.is_read && void handleMarkRead(n.id)}
                      className={`p-2 rounded-lg border text-[11px] cursor-pointer ${
                        n.is_read
                          ? "bg-gray-950/60 border-gray-800 text-gray-400"
                          : "bg-amber-950/30 border-amber-500/40 text-gray-100"
                      }`}
                    >
                      <div className="flex items-center justify-between font-semibold">
                        <span className="flex items-center gap-1">
                          <AlertTriangle className="w-3 h-3 text-amber-400" />
                          {n.title}
                        </span>
                        <span className="text-[9px] text-gray-500">
                          {new Date(n.created_at).toLocaleTimeString()}
                        </span>
                      </div>
                      <div className="mt-1">{n.message}</div>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          <Link
            href="/profile"
            className="hidden sm:flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 text-xs text-gray-200"
          >
            <UserCircle className="w-4 h-4 text-sky-400" />
            <span>{user?.full_name || "Account"}</span>
          </Link>

          <button
            onClick={() => void logout()}
            className="px-2.5 py-1.5 rounded-lg bg-gray-800 hover:bg-red-600/80 text-xs text-gray-200 flex items-center gap-1"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Logout</span>
          </button>
        </div>
      </header>

      <div className="flex-1 flex relative min-h-0">
        {/* Sidebar Navigation */}
        <aside
          className={`${
            navOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
          } fixed lg:static inset-y-14 left-0 w-60 bg-gray-900/95 border-r border-gray-800 p-3 flex flex-col justify-between transition-transform z-30 shrink-0`}
        >
          <nav className="space-y-1">
            {items.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setNavOpen(false)}
                  className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors ${
                    active
                      ? "bg-orange-500/15 text-orange-300 border border-orange-500/30"
                      : "text-gray-300 hover:bg-gray-800"
                  }`}
                >
                  <Icon className="w-4 h-4" />
                  <span>{item.label}</span>
                </Link>
              );
            })}
            <Link
              href="/profile"
              onClick={() => setNavOpen(false)}
              className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors ${
                pathname === "/profile"
                  ? "bg-orange-500/15 text-orange-300 border border-orange-500/30"
                  : "text-gray-300 hover:bg-gray-800"
              }`}
            >
              <Activity className="w-4 h-4" />
              <span>Profile &amp; Password</span>
            </Link>
          </nav>

          <div className="p-2.5 rounded-lg bg-gray-950/70 border border-gray-800 text-[10px] text-gray-400 space-y-1">
            <div className="font-semibold text-gray-300 flex items-center gap-1">
              <Flame className="w-3 h-3 text-orange-400" /> Track 02 Safety Notice
            </div>
            <p>
              Satellite footprints &amp; spread cones are simplified estimates. UAV modules are
              simulated only.
            </p>
          </div>
        </aside>

        {/* Main Workspace */}
        <main
          className={`flex-1 min-w-0 ${
            fullBleed ? "relative h-[calc(100vh-3.5rem)] overflow-hidden" : "p-6 overflow-y-auto"
          }`}
        >
          {children}
        </main>
      </div>
    </div>
  );
}
