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
      <circle
        cx="32"
        cy="34"
        r="15"
        stroke="currentColor"
        strokeWidth="1.8"
        fill="currentColor"
        fillOpacity="0.08"
      />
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
      <div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_48%,#f6f7f9_0%,#dfe3e8_48%,#c7cdd6_100%)] dark:bg-[radial-gradient(circle_at_50%_48%,#1b1e29_0%,#0c0e15_55%,#05060a_100%)]" />

      {/* Subtle galaxy star specks in dark mode */}
      <div
        className="hidden dark:block absolute inset-0 opacity-70"
        style={{
          backgroundImage:
            "radial-gradient(1.5px 1.5px at 15% 20%, #fff 50%, transparent 100%), radial-gradient(1px 1px at 82% 28%, #e5e7eb 50%, transparent 100%), radial-gradient(1.2px 1.2px at 24% 78%, #fff 50%, transparent 100%), radial-gradient(1px 1px at 74% 80%, #d1d5db 50%, transparent 100%), radial-gradient(1.5px 1.5px at 45% 10%, #fff 50%, transparent 100%)",
        }}
      />

      {/* Centered Larger Low-Blue Earth Sphere + Clear Light-Gray Surrounding Circles */}
      <svg
        viewBox="0 0 1280 860"
        className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-[1280px] max-w-none h-auto opacity-95"
        aria-hidden="true"
      >
        <defs>
          <radialGradient id="earthSphere" cx="44%" cy="38%" r="54%">
            <stop offset="0%" stopColor="#f3f4f6" stopOpacity="0.96" />
            <stop offset="48%" stopColor="#adb5c0" stopOpacity="0.9" />
            <stop offset="82%" stopColor="#68707d" stopOpacity="0.93" />
            <stop offset="100%" stopColor="#3f4652" stopOpacity="0.97" />
          </radialGradient>
          <radialGradient id="earthRim" cx="50%" cy="50%" r="52%">
            <stop offset="76%" stopColor="#ffffff" stopOpacity="0" />
            <stop offset="93%" stopColor="#e2e8f0" stopOpacity="0.55" />
            <stop offset="100%" stopColor="#ffffff" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="emberGlow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#fb923c" stopOpacity="0.95" />
            <stop offset="45%" stopColor="#ea580c" stopOpacity="0.55" />
            <stop offset="100%" stopColor="#ea580c" stopOpacity="0" />
          </radialGradient>
          <clipPath id="earthClip">
            <circle cx="640" cy="430" r="305" />
          </clipPath>
        </defs>

        {/* Outer soft rim */}
        <circle cx="640" cy="430" r="332" fill="url(#earthRim)" />

        {/* Surrounding concentric & orbital circles — crisp light gray for high visibility */}
        <circle
          cx="640"
          cy="430"
          r="356"
          fill="none"
          stroke="currentColor"
          className="text-slate-400/75 dark:text-slate-300/45"
          strokeWidth="1.5"
        />
        <ellipse
          cx="640"
          cy="430"
          rx="520"
          ry="175"
          transform="rotate(-14 640 430)"
          fill="none"
          stroke="currentColor"
          className="text-slate-400/90 dark:text-slate-300/60"
          strokeWidth="1.75"
        />
        <ellipse
          cx="640"
          cy="430"
          rx="455"
          ry="235"
          transform="rotate(22 640 430)"
          fill="none"
          stroke="currentColor"
          className="text-slate-400/80 dark:text-slate-300/50"
          strokeWidth="1.5"
          strokeDasharray="6 6"
        />

        {/* Enlarged Main Globe Circle (r=305) */}
        <circle cx="640" cy="430" r="305" fill="url(#earthSphere)" />

        {/* Continent silhouettes & graticule scaled inside enlarged globe */}
        <g clipPath="url(#earthClip)">
          <ellipse
            cx="640"
            cy="430"
            rx="305"
            ry="112"
            fill="none"
            stroke="#cbd5e1"
            strokeOpacity="0.28"
            strokeWidth="1.1"
          />
          <ellipse
            cx="640"
            cy="430"
            rx="155"
            ry="305"
            fill="none"
            stroke="#cbd5e1"
            strokeOpacity="0.25"
            strokeWidth="1.1"
          />
          <path
            d="M446 262c35-22 85-20 110 5 18 18 5 45-22 57-20 9-44 3-58 18-15 16-1 45-28 56-22 10-52-10-57-35-5-30 22-77 55-101z"
            fill="#525864"
            fillOpacity="0.58"
          />
          <path
            d="M602 287c52-30 127-27 182 8 30 19 55 52 45 87-10 32-52 38-82 55-30 18-38 60-70 72-30 11-65-12-82-40-20-30-35-77-22-115 7-22 10-55 29-67z"
            fill="#4b525e"
            fillOpacity="0.62"
          />
          <path
            d="M584 449c45-18 102-8 132 30 28 35 20 95-5 132-22 32-67 47-102 32-32-15-48-57-52-97-5-35 0-86 27-97z"
            fill="#565d6b"
            fillOpacity="0.55"
          />
          {/* Cloud wisps */}
          <path
            d="M402 355c68-28 150 15 230-10 68-21 138 10 198 32"
            fill="none"
            stroke="#ffffff"
            strokeOpacity="0.34"
            strokeWidth="26"
            strokeLinecap="round"
          />
          <path
            d="M465 524c56-18 118 20 185 5 52-12 108 15 152 28"
            fill="none"
            stroke="#ffffff"
            strokeOpacity="0.26"
            strokeWidth="22"
            strokeLinecap="round"
          />
          {/* Wildfire hotspot ember glows */}
          <circle cx="428" cy="418" r="28" fill="url(#emberGlow)" />
          <circle cx="428" cy="418" r="4.5" fill="#fed7aa" />
          <circle cx="795" cy="386" r="32" fill="url(#emberGlow)" />
          <circle cx="795" cy="386" r="5" fill="#fed7aa" />
          <circle cx="728" cy="474" r="26" fill="url(#emberGlow)" />
          <circle cx="728" cy="474" r="4" fill="#fed7aa" />
          <circle cx="621" cy="349" r="22" fill="url(#emberGlow)" />
          <circle cx="621" cy="349" r="3.6" fill="#fed7aa" />
        </g>

        {/* Satellite icons on outer light-gray orbital rings */}
        <g
          transform="translate(1015 245) rotate(32)"
          stroke="currentColor"
          className="text-slate-500 dark:text-slate-300"
          strokeWidth="1.7"
          fill="none"
        >
          <rect x="-8" y="-10" width="16" height="20" rx="2" fill="currentColor" fillOpacity="0.25" />
          <rect x="-32" y="-6" width="20" height="12" rx="1" />
          <rect x="12" y="-6" width="20" height="12" rx="1" />
          <line x1="-12" y1="0" x2="-8" y2="0" />
          <line x1="8" y1="0" x2="12" y2="0" />
        </g>
        <g
          transform="translate(238 565) rotate(-24)"
          stroke="currentColor"
          className="text-slate-500 dark:text-slate-300"
          strokeWidth="1.6"
          fill="none"
        >
          <rect x="-7" y="-8" width="14" height="16" rx="2" fill="currentColor" fillOpacity="0.25" />
          <rect x="-28" y="-5" width="17" height="10" rx="1" />
          <rect x="11" y="-5" width="17" height="10" rx="1" />
        </g>
        <g
          transform="translate(260 258) rotate(22)"
          stroke="currentColor"
          className="text-slate-500 dark:text-slate-300"
          strokeWidth="1.5"
          fill="none"
        >
          <rect x="-6" y="-7" width="12" height="14" rx="2" fill="currentColor" fillOpacity="0.2" />
          <rect x="-24" y="-4" width="15" height="8" rx="1" />
          <rect x="9" y="-4" width="15" height="8" rx="1" />
        </g>
        <g
          transform="translate(970 618) rotate(-32)"
          stroke="currentColor"
          className="text-slate-500 dark:text-slate-300"
          strokeWidth="1.5"
          fill="none"
        >
          <rect x="-6" y="-7" width="12" height="14" rx="2" fill="currentColor" fillOpacity="0.2" />
          <rect x="-24" y="-4" width="15" height="8" rx="1" />
          <rect x="9" y="-4" width="15" height="8" rx="1" />
        </g>

        {/* Light-gray orbital beacon nodes */}
        <circle cx="675" cy="76" r="4" className="fill-slate-400 dark:fill-slate-300" />
        <circle cx="1075" cy="415" r="4" className="fill-slate-400 dark:fill-slate-300" />
        <circle cx="195" cy="405" r="4" className="fill-slate-400 dark:fill-slate-300" />
      </svg>
    </div>
  );
}
