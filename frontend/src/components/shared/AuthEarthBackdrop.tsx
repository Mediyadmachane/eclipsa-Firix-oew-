"use client";

export function BrandCrest({ className = "w-11 h-11" }: { className?: string }) {
  return (
    <svg viewBox="0 0 64 64" fill="none" className={className} aria-hidden="true">
      {/* Tilted orbital ellipse */}
      <ellipse
        cx="32"
        cy="34"
        rx="24"
        ry="9"
        transform="rotate(-18 32 34)"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeOpacity="0.85"
      />
      {/* Orbiting satellite icons */}
      <g transform="translate(49 20) rotate(25)" stroke="currentColor" strokeWidth="1.5">
        <rect x="-2.5" y="-2.5" width="5" height="5" rx="1" fill="currentColor" />
        <line x1="-8" y1="0" x2="-3" y2="0" />
        <line x1="3" y1="0" x2="8" y2="0" />
      </g>
      <g transform="translate(13 43) rotate(25)" stroke="currentColor" strokeWidth="1.5">
        <rect x="-2" y="-2" width="4" height="4" rx="0.8" fill="currentColor" />
        <line x1="-6" y1="0" x2="-2.5" y2="0" />
        <line x1="2.5" y1="0" x2="6" y2="0" />
      </g>
      {/* Globe silhouette + Flame core */}
      <circle cx="32" cy="34" r="15" stroke="currentColor" strokeWidth="1.8" fill="currentColor" fillOpacity="0.08" />
      <path
        d="M32.8 21.5c.8 4.4-2.1 6.7-3.4 8.7-1.1 1.7-.7 3.7.7 4.7-.9-2.2.8-3.9 2.3-5.2 2.4 2.1 4.1 5 3.6 8.3-.5 3.2-3.2 5.5-6.4 5.5-3.9 0-6.8-3-6.6-7.1.2-3.5 2.5-6.3 5-8.9 1.9-1.9 3.6-3.7 4.8-6z"
        fill="currentColor"
      />
    </svg>
  );
}

export default function AuthEarthBackdrop() {
  return (
    <div className="pointer-events-none fixed inset-0 overflow-hidden select-none">
      {/* Neutral silver-mist light mode / deep obsidian galaxy dark mode */}
      <div
        className="absolute inset-0 bg-[radial-gradient(circle_at_50%_48%,#f6f7f9_0%,#dfe3e8_48%,#c7cdd6_100%)] dark:bg-[radial-gradient(circle_at_50%_48%,#1b1e29_0%,#0c0e15_55%,#05060a_100%)]"
      />

      {/* Subtle atmospheric haze & galaxy star specks */}
      <div
        className="hidden dark:block absolute inset-0 opacity-70"
        style={{
          backgroundImage:
            "radial-gradient(1.5px 1.5px at 15% 20%, #fff 50%, transparent 100%), radial-gradient(1px 1px at 82% 28%, #e5e7eb 50%, transparent 100%), radial-gradient(1.2px 1.2px at 24% 78%, #fff 50%, transparent 100%), radial-gradient(1px 1px at 74% 80%, #d1d5db 50%, transparent 100%), radial-gradient(1.5px 1.5px at 45% 10%, #fff 50%, transparent 100%)",
        }}
      />

      {/* Centered Low-Blue Silver/Charcoal Earth Sphere + Orbiting Satellites */}
      <svg
        viewBox="0 0 1200 800"
        className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-[1120px] max-w-none h-auto opacity-95"
        aria-hidden="true"
      >
        <defs>
          {/* Reduced-blue neutral silver & smoky slate globe shading */}
          <radialGradient id="earthSphere" cx="44%" cy="38%" r="54%">
            <stop offset="0%" stopColor="#f3f4f6" stopOpacity="0.95" className="dark:hidden" />
            <stop offset="48%" stopColor="#adb5c0" stopOpacity="0.88" />
            <stop offset="82%" stopColor="#68707d" stopOpacity="0.92" />
            <stop offset="100%" stopColor="#3f4652" stopOpacity="0.96" />
          </radialGradient>
          <radialGradient id="earthRim" cx="50%" cy="50%" r="52%">
            <stop offset="76%" stopColor="#ffffff" stopOpacity="0" />
            <stop offset="93%" stopColor="#f8fafc" stopOpacity="0.55" />
            <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="emberGlow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#fb923c" stopOpacity="0.95" />
            <stop offset="45%" stopColor="#ea580c" stopOpacity="0.55" />
            <stop offset="100%" stopColor="#ea580c" stopOpacity="0" />
          </radialGradient>
          <clipPath id="earthClip">
            <circle cx="600" cy="400" r="245" />
          </clipPath>
        </defs>

        {/* Outer halo */}
        <circle cx="600" cy="400" r="268" fill="url(#earthRim)" />

        {/* Orbital ellipses */}
        <ellipse
          cx="600"
          cy="400"
          rx="420"
          ry="135"
          transform="rotate(-14 600 400)"
          fill="none"
          stroke="currentColor"
          className="text-white/60 dark:text-white/25"
          strokeWidth="1.2"
        />
        <ellipse
          cx="600"
          cy="400"
          rx="360"
          ry="185"
          transform="rotate(22 600 400)"
          fill="none"
          stroke="currentColor"
          className="text-white/50 dark:text-white/20"
          strokeWidth="1"
          strokeDasharray="4 6"
        />

        {/* Globe body */}
        <circle cx="600" cy="400" r="245" fill="url(#earthSphere)" />

        {/* Stylized continent silhouettes & graticule inside globe (neutral slate tones, no bright blue) */}
        <g clipPath="url(#earthClip)">
          <ellipse cx="600" cy="400" rx="245" ry="90" fill="none" stroke="#ffffff" strokeOpacity="0.16" strokeWidth="1" />
          <ellipse cx="600" cy="400" rx="125" ry="245" fill="none" stroke="#ffffff" strokeOpacity="0.14" strokeWidth="1" />
          {/* Europe / North Africa / Mediterranean land patches */}
          <path
            d="M445 265c28-18 68-16 88 4 14 14 4 36-18 46-16 7-35 2-46 14-12 13-1 36-22 45-18 8-42-8-46-28-4-24 18-62 44-81z"
            fill="#525864"
            fillOpacity="0.58"
          />
          <path
            d="M570 285c42-24 102-22 146 6 24 15 44 42 36 70-8 26-42 30-66 44-24 14-30 48-56 58-24 9-52-10-66-32-16-24-28-62-18-92 6-18 8-44 24-54z"
            fill="#4b525e"
            fillOpacity="0.62"
          />
          <path
            d="M555 415c36-14 82-6 106 24 22 28 16 76-4 106-18 26-54 38-82 26-26-12-38-46-42-78-4-28 0-69 22-78z"
            fill="#565d6b"
            fillOpacity="0.55"
          />
          {/* Cloud wisps */}
          <path
            d="M410 340c55-22 120 12 185-8 55-17 110 8 158 26"
            fill="none"
            stroke="#ffffff"
            strokeOpacity="0.32"
            strokeWidth="22"
            strokeLinecap="round"
          />
          <path
            d="M460 475c45-14 95 16 148 4 42-10 86 12 122 22"
            fill="none"
            stroke="#ffffff"
            strokeOpacity="0.24"
            strokeWidth="18"
            strokeLinecap="round"
          />
          {/* Wildfire hotspot ember glows (warm orange, matching screenshot) */}
          <circle cx="430" cy="390" r="24" fill="url(#emberGlow)" />
          <circle cx="430" cy="390" r="4" fill="#fed7aa" />
          <circle cx="725" cy="365" r="28" fill="url(#emberGlow)" />
          <circle cx="725" cy="365" r="4.5" fill="#fed7aa" />
          <circle cx="670" cy="435" r="22" fill="url(#emberGlow)" />
          <circle cx="670" cy="435" r="3.5" fill="#fed7aa" />
          <circle cx="585" cy="335" r="18" fill="url(#emberGlow)" />
          <circle cx="585" cy="335" r="3.2" fill="#fed7aa" />
        </g>

        {/* Satellite icons on outer orbital ring */}
        <g transform="translate(888 242) rotate(32)" stroke="currentColor" className="text-slate-600 dark:text-slate-200" strokeWidth="1.6" fill="none">
          <rect x="-8" y="-10" width="16" height="20" rx="2" fill="currentColor" fillOpacity="0.25" />
          <rect x="-32" y="-6" width="20" height="12" rx="1" />
          <rect x="12" y="-6" width="20" height="12" rx="1" />
          <line x1="-12" y1="0" x2="-8" y2="0" />
          <line x1="8" y1="0" x2="12" y2="0" />
        </g>
        <g transform="translate(275 495) rotate(-24)" stroke="currentColor" className="text-slate-600 dark:text-slate-200" strokeWidth="1.5" fill="none">
          <rect x="-7" y="-8" width="14" height="16" rx="2" fill="currentColor" fillOpacity="0.25" />
          <rect x="-28" y="-5" width="17" height="10" rx="1" />
          <rect x="11" y="-5" width="17" height="10" rx="1" />
        </g>
        <g transform="translate(290 265) rotate(22)" stroke="currentColor" className="text-slate-600 dark:text-slate-200" strokeWidth="1.4" fill="none">
          <rect x="-6" y="-7" width="12" height="14" rx="2" fill="currentColor" fillOpacity="0.2" />
          <rect x="-24" y="-4" width="15" height="8" rx="1" />
          <rect x="9" y="-4" width="15" height="8" rx="1" />
        </g>
        <g transform="translate(865 550) rotate(-32)" stroke="currentColor" className="text-slate-600 dark:text-slate-200" strokeWidth="1.4" fill="none">
          <rect x="-6" y="-7" width="12" height="14" rx="2" fill="currentColor" fillOpacity="0.2" />
          <rect x="-24" y="-4" width="15" height="8" rx="1" />
          <rect x="9" y="-4" width="15" height="8" rx="1" />
        </g>

        {/* Orbital beacon nodes */}
        <circle cx="628" cy="140" r="3.5" fill="#ffffff" fillOpacity="0.9" />
        <circle cx="945" cy="390" r="3.5" fill="#ffffff" fillOpacity="0.9" />
        <circle cx="245" cy="378" r="3.5" fill="#ffffff" fillOpacity="0.9" />
      </svg>
    </div>
  );
}
