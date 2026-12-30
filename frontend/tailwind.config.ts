import type { Config } from "tailwindcss";

export default {
  darkMode: ["class"],
  content: ["./client/index.html", "./client/src/**/*.{js,jsx,ts,tsx}"],
  theme: {
    extend: {
      borderRadius: {
        lg: ".5625rem", /* 9px */
        md: ".375rem", /* 6px */
        sm: ".1875rem", /* 3px */
      },

      colors: {
        background: "hsl(var(--background) / <alpha-value>)",
        foreground: "hsl(var(--foreground) / <alpha-value>)",
        border: "hsl(var(--border) / <alpha-value>)",
        input: "hsl(var(--input) / <alpha-value>)",

        card: {
          DEFAULT: "hsl(var(--card) / <alpha-value>)",
          foreground: "hsl(var(--card-foreground) / <alpha-value>)",
          border: "hsl(var(--card-border) / <alpha-value>)",
        },

        popover: {
          DEFAULT: "hsl(var(--popover) / <alpha-value>)",
          foreground: "hsl(var(--popover-foreground) / <alpha-value>)",
          border: "hsl(var(--popover-border) / <alpha-value>)",
        },

        primary: {
          DEFAULT: "hsl(var(--primary) / <alpha-value>)",
          foreground: "hsl(var(--primary-foreground) / <alpha-value>)",
          border: "var(--primary-border)",
        },

        secondary: {
          DEFAULT: "hsl(var(--secondary) / <alpha-value>)",
          foreground: "hsl(var(--secondary-foreground) / <alpha-value>)",
          border: "var(--secondary-border)",
        },

        muted: {
          DEFAULT: "hsl(var(--muted) / <alpha-value>)",
          foreground: "hsl(var(--muted-foreground) / <alpha-value>)",
          border: "var(--muted-border)",
        },

        accent: {
          DEFAULT: "hsl(var(--accent) / <alpha-value>)",
          foreground: "hsl(var(--accent-foreground) / <alpha-value>)",
          border: "var(--accent-border)",
        },

        destructive: {
          DEFAULT: "hsl(var(--destructive) / <alpha-value>)",
          foreground: "hsl(var(--destructive-foreground) / <alpha-value>)",
          border: "var(--destructive-border)",
        },

        /* Status palette (see design.md §4.5). Reserved for status meaning —
           never use these for decoration. */
        success: {
          DEFAULT: "hsl(var(--success) / <alpha-value>)",
        },
        warning: {
          DEFAULT: "hsl(var(--warning) / <alpha-value>)",
        },
        info: {
          DEFAULT: "hsl(var(--info) / <alpha-value>)",
        },

        ring: "hsl(var(--ring) / <alpha-value>)",

        chart: {
          "1": "hsl(var(--chart-1) / <alpha-value>)",
          "2": "hsl(var(--chart-2) / <alpha-value>)",
          "3": "hsl(var(--chart-3) / <alpha-value>)",
          "4": "hsl(var(--chart-4) / <alpha-value>)",
          "5": "hsl(var(--chart-5) / <alpha-value>)",
        },

        sidebar: {
          ring: "hsl(var(--sidebar-ring) / <alpha-value>)",
          DEFAULT: "hsl(var(--sidebar) / <alpha-value>)",
          foreground: "hsl(var(--sidebar-foreground) / <alpha-value>)",
          border: "hsl(var(--sidebar-border) / <alpha-value>)",
        },

        "sidebar-primary": {
          DEFAULT: "hsl(var(--sidebar-primary) / <alpha-value>)",
          foreground: "hsl(var(--sidebar-primary-foreground) / <alpha-value>)",
          border: "var(--sidebar-primary-border)",
        },

        "sidebar-accent": {
          DEFAULT: "hsl(var(--sidebar-accent) / <alpha-value>)",
          foreground: "hsl(var(--sidebar-accent-foreground) / <alpha-value>)",
          border: "var(--sidebar-accent-border)",
        },

        status: {
          online: "rgb(34 197 94)",
          away: "rgb(245 158 11)",
          busy: "rgb(239 68 68)",
          offline: "rgb(156 163 175)",
        },

        od: {
          bg: "rgb(var(--od-bg) / <alpha-value>)",
          elevated: "rgb(var(--od-bg-elevated) / <alpha-value>)",
          surface: "rgb(var(--od-surface) / <alpha-value>)",
          "surface-2": "rgb(var(--od-surface-2) / <alpha-value>)",
          border: "rgb(var(--od-border) / <alpha-value>)",
          "border-strong": "rgb(var(--od-border-strong) / <alpha-value>)",
          fg: "rgb(var(--od-fg) / <alpha-value>)",
          muted: "rgb(var(--od-muted) / <alpha-value>)",
          faint: "rgb(var(--od-faint) / <alpha-value>)",
          accent: "rgb(var(--od-accent) / <alpha-value>)",
          "accent-2": "rgb(var(--od-accent-2) / <alpha-value>)",
          mint: "rgb(var(--od-mint) / <alpha-value>)",
        },

        sev: {
          critical: "rgb(var(--sev-critical) / <alpha-value>)",
          high: "rgb(var(--sev-high) / <alpha-value>)",
          medium: "rgb(var(--sev-medium) / <alpha-value>)",
          low: "rgb(var(--sev-low) / <alpha-value>)",
          info: "rgb(var(--sev-info) / <alpha-value>)",
        },

        /* Code syntax palette (code views only) */
        syntax: {
          keyword: "hsl(var(--syntax-keyword) / <alpha-value>)",
          string: "hsl(var(--syntax-string) / <alpha-value>)",
          number: "hsl(var(--syntax-number) / <alpha-value>)",
          comment: "hsl(var(--syntax-comment) / <alpha-value>)",
          type: "hsl(var(--syntax-type) / <alpha-value>)",
          call: "hsl(var(--syntax-call) / <alpha-value>)",
        },
      },

      fontFamily: {
        sans: ["var(--font-sans)"],
        serif: ["var(--font-serif)"],
        mono: ["var(--font-mono)"],
        display: ["var(--font-display)"],
      },

      /* ===============================
         ADDED FOR GEMINI UI SUPPORT
      =============================== */
      perspective: {
        500: "500px",
        800: "800px",
        1000: "1000px",
      },

      rotate: {
        "y-2": "2deg",
        "-y-2": "-2deg",
      },

      keyframes: {
        "accordion-down": {
          from: { height: "0" },
          to: { height: "var(--radix-accordion-content-height)" },
        },
        "accordion-up": {
          from: { height: "var(--radix-accordion-content-height)" },
          to: { height: "0" },
        },

        "hover-elevate": {
          "0%": {
            transform: "translateY(0) scale(1)",
            boxShadow: "0 0 0 rgba(0, 0, 0, 0)",
          },
          "100%": {
            transform: "translateY(-2px) scale(1.01)",
            boxShadow: "0 4px 12px rgba(0, 0, 0, 0.1)",
          },
        },

        fadeIn: {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },

        slideUp: {
          "0%": { opacity: "0", transform: "translateY(16px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
      },

      animation: {
        "accordion-down": "accordion-down 0.2s ease-out",
        "accordion-up": "accordion-up 0.2s ease-out",
        "hover-elevate": "hover-elevate 0.2s ease-out forwards",
        "fade-in": "fadeIn 0.5s ease-out forwards",
        "slide-up": "slideUp 0.6s ease-out forwards",
      },
    },
  },
  plugins: [
    require("tailwindcss-animate"),
    require("@tailwindcss/typography"),
  ],
} satisfies Config;
