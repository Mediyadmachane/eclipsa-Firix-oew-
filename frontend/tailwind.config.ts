import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        obsidian: "#090d16",
        panel: "#111827",
      },
    },
  },
  plugins: [],
};

export default config;
