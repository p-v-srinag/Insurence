import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "#FFFFFF",
        slate: {
          soft: "#F8FAFC",
        },
        royal: {
          DEFAULT: "#1D4ED8",
          light: "#2563EB",
          deep: "#1E40AF",
        },
        forest: {
          DEFAULT: "#10B981",
          deep: "#059669",
        },
        amber: {
          warn: "#F59E0B",
        },
        crimson: {
          alert: "#EF4444",
        },
      },
      fontFamily: {
        sans: ["Inter", "Roboto", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
