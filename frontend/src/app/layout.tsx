import type { Metadata } from "next";
import "leaflet/dist/leaflet.css";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";
import { ThemeProvider } from "@/lib/theme";

export const metadata: Metadata = {
  title: "FIRIX — Space-to-Ground Wildfire Radar & Simulated UAV Command",
  description:
    "FIRIX: Space-to-ground wildfire hazard radar and simulated UAV reconnaissance platform for Algeria & Mediterranean.",
  manifest: "/manifest.json",
  icons: {
    icon: [
      { url: "/logo-light.png?v=4", media: "(prefers-color-scheme: light)" },
      { url: "/logo-dark.png?v=4", media: "(prefers-color-scheme: dark)" },
    ],
    apple: "/logo-light.png?v=4",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="antialiased oew-canvas-bg text-[var(--oew-ink)] transition-colors duration-200">
        <ThemeProvider>
          <AuthProvider>{children}</AuthProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
