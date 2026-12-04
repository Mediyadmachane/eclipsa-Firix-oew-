import type { Metadata } from "next";
import "leaflet/dist/leaflet.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "Orbital Earth-Watch (OEW) — Wildfire Radar & Simulated UAV Command",
  description:
    "Space-to-ground wildfire hazard radar and simulated UAV reconnaissance platform for Algeria & Mediterranean.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased bg-obsidian text-gray-100">{children}</body>
    </html>
  );
}
