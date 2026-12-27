import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/features/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        background: "#F8FAFC",
        surface: "#FFFFFF",
        primary: {
          DEFAULT: "#2563EB",
          hover: "#1D4ED8",
          soft: "#EFF6FF",
          foreground: "#FFFFFF",
        },
        sidebar: {
          DEFAULT: "#101828",
          foreground: "#F9FAFB",
          muted: "#98A2B3",
          hover: "rgba(255, 255, 255, 0.06)",
          active: "rgba(255, 255, 255, 0.10)",
          border: "rgba(255, 255, 255, 0.08)",
          accent: "#93C5FD",
        },
        rail: {
          DEFAULT: "#EEF4FD",
          border: "#D7E3F7",
          hover: "rgba(37, 99, 235, 0.07)",
          active: "#FFFFFF",
          muted: "#64748B",
          accent: "#2563EB",
        },
        foreground: "#101828",
        secondary: "#667085",
        muted: "#667085",
        accent: "#F2F4F7",
        border: "#E4E7EC",
        "border-strong": "#D0D5DD",
        success: {
          DEFAULT: "#16A34A",
          strong: "#166534",
        },
        warning: {
          DEFAULT: "#D97706",
          strong: "#92400E",
        },
        danger: "#DC2626",
        "danger-strong": "#B91C1C",
        neutral: "#64748B",
        ring: "#2563EB",
      },
      fontFamily: {
        sans: ["var(--font-inter)", "Inter", "system-ui", "sans-serif"],
      },
      // Typography scale. Feature code should use these tokens instead of
      // one-off text-[..] sizes.
      fontSize: {
        "page-title": [
          "1.5rem",
          { lineHeight: "2rem", letterSpacing: "-0.015em", fontWeight: "600" },
        ],
        "section-title": [
          "0.9375rem",
          { lineHeight: "1.25rem", letterSpacing: "-0.01em", fontWeight: "600" },
        ],
        subtitle: ["0.875rem", { lineHeight: "1.25rem", fontWeight: "500" }],
        body: ["0.875rem", { lineHeight: "1.5rem", fontWeight: "400" }],
        description: ["0.875rem", { lineHeight: "1.5rem", fontWeight: "400" }],
        meta: ["0.75rem", { lineHeight: "1.25rem", fontWeight: "400" }],
        // Pair with the `uppercase` utility when needed.
        overline: [
          "0.6875rem",
          { lineHeight: "1rem", letterSpacing: "0.06em", fontWeight: "600" },
        ],
      },
      fontWeight: {
        heading: "600",
        label: "500",
      },
      // Layout spacing and control sizing tokens.
      spacing: {
        card: "1.25rem",
        page: "1.5rem",
      },
      height: {
        "control-sm": "2.25rem",
        control: "2.5rem",
        "control-lg": "2.75rem",
        input: "2.5rem",
      },
      width: {
        "control-sm": "2.25rem",
        control: "2.5rem",
        "control-lg": "2.75rem",
      },
      borderRadius: {
        sm: "6px",
        md: "8px",
        lg: "10px",
        xl: "12px",
        "2xl": "16px",
      },
      boxShadow: {
        subtle: "0 1px 2px rgba(16, 24, 40, 0.05)",
        card: "0 1px 3px rgba(16, 24, 40, 0.06), 0 1px 2px rgba(16, 24, 40, 0.04)",
        pop: "0 8px 24px rgba(16, 24, 40, 0.12), 0 20px 40px -24px rgba(16, 24, 40, 0.22)",
        focus: "0 0 0 3px rgba(37, 99, 235, 0.18)",
      },
      transitionDuration: {
        fast: "150ms",
        base: "200ms",
      },
      transitionTimingFunction: {
        standard: "cubic-bezier(0.4, 0, 0.2, 1)",
      },
      keyframes: {
        "fade-in": {
          from: { opacity: "0" },
          to: { opacity: "1" },
        },
        "scale-in": {
          from: { opacity: "0", transform: "translate(-50%, -48%) scale(0.97)" },
          to: { opacity: "1", transform: "translate(-50%, -50%) scale(1)" },
        },
        "slide-up": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
      },
      animation: {
        "fade-in": "fade-in 150ms ease-out",
        "scale-in": "scale-in 160ms ease-out",
        "slide-up": "slide-up 200ms ease-out",
      },
    },
  },
  plugins: [],
};

export default config;
