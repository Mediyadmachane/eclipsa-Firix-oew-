export interface RegionOption {
  label: string;
  lat: number;
  lon: number;
}

export const ALGERIA_WILAYAS: RegionOption[] = [
  { label: "Tizi Ouzou", lat: 36.7118, lon: 4.0459 },
  { label: "Bejaia", lat: 36.7509, lon: 5.0567 },
  { label: "El Tarf", lat: 36.7672, lon: 8.3138 },
  { label: "Algiers", lat: 36.7538, lon: 3.0588 },
  { label: "Chlef", lat: 36.1653, lon: 1.3345 },
  { label: "Bouira", lat: 36.3749, lon: 3.902 },
  { label: "Boumerdes", lat: 36.7664, lon: 3.4772 },
  { label: "Blida", lat: 36.47, lon: 2.8277 },
  { label: "Jijel", lat: 36.8206, lon: 5.7667 },
  { label: "Skikda", lat: 36.8762, lon: 6.9092 },
  { label: "Annaba", lat: 36.9, lon: 7.7667 },
  { label: "Setif", lat: 36.1911, lon: 5.4137 },
  { label: "Medea", lat: 36.2642, lon: 2.7539 },
  { label: "Tipaza", lat: 36.5897, lon: 2.4475 },
  { label: "Guelma", lat: 36.4621, lon: 7.4261 },
  { label: "Souk Ahras", lat: 36.2864, lon: 7.9511 },
  { label: "Ain Defla", lat: 36.264, lon: 1.9679 },
];

export const CITIZEN_REPORT_CATEGORIES = [
  { value: "SMOKE_PLUME", label: "Visible Smoke Plume" },
  { value: "OPEN_FLAME", label: "Active Flame / Brush Fire" },
  { value: "BURNING_SMELL", label: "Strong Smoke Odor / Embers" },
  { value: "OTHER", label: "Other Wildfire Hazard" },
];

export function formatCategoryLabel(category: string): string {
  const found = CITIZEN_REPORT_CATEGORIES.find((c) => c.value === category);
  return found ? found.label : category.replaceAll("_", " ");
}

export function formatReviewStatus(status: string): string {
  switch (status.toUpperCase()) {
    case "PENDING":
      return "Pending Review";
    case "UNDER_REVIEW":
      return "Under Review";
    case "REVIEWED":
      return "Reviewed";
    case "REVISION_REQUESTED":
      return "Additional Info Requested";
    case "CLOSED":
      return "Closed";
    case "WITHDRAWN":
      return "Withdrawn";
    default:
      return status.replaceAll("_", " ");
  }
}

export function reviewStatusBadgeClass(status: string): string {
  switch (status.toUpperCase()) {
    case "REVIEWED":
      return "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30";
    case "UNDER_REVIEW":
      return "bg-sky-500/15 text-sky-700 dark:text-sky-300 border border-sky-500/30";
    case "REVISION_REQUESTED":
      return "bg-amber-500/20 text-amber-800 dark:text-amber-200 border border-amber-500/40";
    case "WITHDRAWN":
    case "CLOSED":
      return "bg-slate-200/80 dark:bg-white/10 text-slate-600 dark:text-slate-300 border border-slate-300/60 dark:border-white/15";
    default:
      return "bg-orange-500/15 text-orange-700 dark:text-orange-300 border border-orange-500/30";
  }
}

export function severityBadgeClass(severity: string): string {
  switch (severity.toUpperCase()) {
    case "CRITICAL":
      return "bg-red-500/20 text-red-700 dark:text-red-300 border border-red-500/40";
    case "HIGH":
      return "bg-orange-500/20 text-orange-700 dark:text-orange-300 border border-orange-500/40";
    case "MODERATE":
    case "MEDIUM":
      return "bg-amber-500/20 text-amber-800 dark:text-amber-200 border border-amber-500/40";
    default:
      return "bg-sky-500/15 text-sky-700 dark:text-sky-300 border border-sky-500/30";
  }
}

const READ_WARNINGS_KEY = "oew_read_public_warning_ids";
const NOTIF_PREFS_KEY = "oew_citizen_notif_prefs";

export function getReadWarningIds(): number[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(READ_WARNINGS_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((x) => typeof x === "number") : [];
  } catch {
    return [];
  }
}

export function markWarningReadLocal(warningId: number): number[] {
  const cur = new Set(getReadWarningIds());
  cur.add(warningId);
  const next = Array.from(cur);
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(READ_WARNINGS_KEY, JSON.stringify(next));
    } catch {
      // ignore storage errors
    }
  }
  return next;
}

export interface CitizenNotificationPrefs {
  enabled: boolean;
  regionalWarnings: boolean;
  warningUpdates: boolean;
  reportUpdates: boolean;
}

const DEFAULT_PREFS: CitizenNotificationPrefs = {
  enabled: true,
  regionalWarnings: true,
  warningUpdates: true,
  reportUpdates: true,
};

export function getCitizenNotifPrefs(): CitizenNotificationPrefs {
  if (typeof window === "undefined") return DEFAULT_PREFS;
  try {
    const raw = window.localStorage.getItem(NOTIF_PREFS_KEY);
    if (!raw) return DEFAULT_PREFS;
    return { ...DEFAULT_PREFS, ...JSON.parse(raw) };
  } catch {
    return DEFAULT_PREFS;
  }
}

export function saveCitizenNotifPrefs(prefs: CitizenNotificationPrefs): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(NOTIF_PREFS_KEY, JSON.stringify(prefs));
  } catch {
    // ignore
  }
}
