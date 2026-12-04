"use client";

import { Layers, Pause, Play } from "lucide-react";
import type { LayerVisibility } from "@/components/RadarMap";

interface TimePlaybackBarProps {
  minTs: number | null;
  maxTs: number | null;
  cutoffTs: number | null;
  playing: boolean;
  onTogglePlay: () => void;
  onChangeCutoff: (ts: number | null) => void;
  layers: LayerVisibility;
  onToggleLayer: (key: keyof LayerVisibility) => void;
  basemap: "dark" | "satellite";
  onToggleBasemap: () => void;
}

const LAYER_LABELS: { key: keyof LayerVisibility; label: string; dot: string }[] = [
  { key: "detections", label: "Detections", dot: "bg-orange-400" },
  { key: "noise", label: "Filtered Noise", dot: "bg-slate-400" },
  { key: "heatSources", label: "Heat Sources", dot: "bg-purple-500" },
  { key: "incidents", label: "Est. Footprints", dot: "bg-amber-500" },
  { key: "eonetVerified", label: "EONET Verified", dot: "bg-emerald-500" },
  { key: "spread", label: "Spread Cones", dot: "bg-red-500" },
  { key: "geofences", label: "Geofences", dot: "bg-teal-400" },
  { key: "depots", label: "Depots", dot: "bg-sky-500" },
  { key: "uav", label: "UAV Sim", dot: "bg-emerald-300" },
];

export default function TimePlaybackBar({
  minTs,
  maxTs,
  cutoffTs,
  playing,
  onTogglePlay,
  onChangeCutoff,
  layers,
  onToggleLayer,
  basemap,
  onToggleBasemap,
}: TimePlaybackBarProps) {
  const activeVal = cutoffTs ?? maxTs ?? 0;

  return (
    <div className="bg-gray-900/90 backdrop-blur-md border border-gray-800 rounded-xl shadow-2xl px-4 py-2.5 pointer-events-auto flex flex-col gap-2">
      {/* Layer Toggles & Legend */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex items-center gap-1.5 flex-wrap">
          <span className="text-gray-400 flex items-center gap-1 mr-1">
            <Layers className="w-3.5 h-3.5" /> Layers:
          </span>
          {LAYER_LABELS.map((item) => {
            const on = layers[item.key];
            return (
              <button
                key={item.key}
                onClick={() => onToggleLayer(item.key)}
                className={`px-2 py-0.5 rounded-full border flex items-center gap-1.5 transition-colors ${
                  on
                    ? "bg-gray-800 border-gray-600 text-gray-100"
                    : "bg-gray-950/60 border-gray-800 text-gray-500"
                }`}
              >
                <span className={`w-2 h-2 rounded-full ${item.dot}`} />
                {item.label}
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={onToggleBasemap}
            className="px-2 py-0.5 rounded-full border border-sky-500/40 bg-sky-950/50 text-sky-200 hover:bg-sky-900/60"
            title="Switch free keyless basemap"
          >
            Map: {basemap === "dark" ? "OSM Dark" : "Satellite"}
          </button>
          <span className="text-[10px] text-gray-400">
            Dashed = Estimated • Solid Green = Verified
          </span>
        </div>
      </div>

      {/* Time Slider */}
      {minTs !== null && maxTs !== null && maxTs > minTs && (
        <div className="flex items-center gap-3 text-xs">
          <button
            onClick={onTogglePlay}
            className="p-1.5 rounded-lg bg-gray-800 hover:bg-gray-700 border border-gray-700 text-gray-100"
            title={playing ? "Pause playback" : "Play timeline"}
          >
            {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
          </button>
          <input
            type="range"
            min={minTs}
            max={maxTs}
            step={3600000}
            value={activeVal}
            onChange={(e) => onChangeCutoff(Number(e.target.value))}
            className="flex-1 accent-orange-500"
          />
          <span className="font-mono text-[11px] text-gray-300 min-w-[165px] text-right">
            {new Date(activeVal).toISOString().slice(0, 16).replace("T", " ")} UTC
          </span>
          {cutoffTs !== null && (
            <button
              onClick={() => onChangeCutoff(null)}
              className="text-[10px] px-2 py-0.5 rounded bg-gray-800 text-gray-300 hover:text-white"
            >
              Live
            </button>
          )}
        </div>
      )}
    </div>
  );
}
