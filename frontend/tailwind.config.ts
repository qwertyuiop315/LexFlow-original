import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{js,ts,jsx,tsx}", "./components/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        // All semantic tokens reference CSS variables (globals.css :root) as the
        // single source of truth, so light/dark theme is a pure variable swap.
        ink: "var(--ink)",
        "ink-subtle": "var(--ink-subtle)",
        line: "var(--line)",
        "line-subtle": "var(--line-subtle)",
        "surface-sunken": "var(--surface-sunken)",
        court: "var(--court)",
        "court-strong": "var(--court-strong)",
        "court-hover": "var(--court-hover)",
        "court-subtle": "var(--court-subtle)",
        "court-border": "var(--court-border)",
        mint: "var(--mint)",
        "mint-subtle": "var(--mint-subtle)",
        "mint-border": "var(--mint-border)",
        "primary-700": "var(--primary-700)",
        "primary-600": "var(--primary-600)",
        "primary-100": "var(--primary-100)",
        "success-700": "var(--success-700)",
        "success-600": "var(--success-600)",
        "success-100": "var(--success-100)",
        "ai-700": "var(--ai-700)",
        "ai-600": "var(--ai-600)",
        "ai-100": "var(--ai-100)",
        "ai-border": "var(--ai-border)",
        "warning": "var(--warning)",
        "warning-bg": "var(--warning-bg)",
        "warning-border": "var(--warning-border)",
        "danger": "var(--danger)",
        "danger-bg": "var(--danger-bg)",
        "danger-border": "var(--danger-border)",
        "inactive": "var(--inactive)",
        "inactive-subtle": "var(--inactive-subtle)"
      },
      fontFamily: {
        sans: [
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
          "Apple Color Emoji",
          "Segoe UI Emoji",
          "Segoe UI Symbol",
          "Noto Color Emoji"
        ]
      },
      fontSize: {
        xs: ["var(--text-xs)", { lineHeight: "1.4" }],
        sm: ["var(--text-sm)", { lineHeight: "1.45" }],
        base: ["var(--text-base)", { lineHeight: "1.5" }],
        md: ["var(--text-md)", { lineHeight: "1.5" }],
        lg: ["var(--text-lg)", { lineHeight: "1.5" }],
        xl: ["var(--text-xl)", { lineHeight: "1.4" }],
        "2xl": ["var(--text-2xl)", { lineHeight: "1.35" }],
        "3xl": ["var(--text-2xl)", { lineHeight: "1.3" }]
      },
      spacing: {
        "1": "4px",
        "2": "8px",
        "3": "12px",
        "4": "16px",
        "5": "20px",
        "6": "24px",
        "8": "32px"
      },
      boxShadow: {
        "card-sm": "0 1px 2px rgba(0, 0, 0, 0.04)",
        "card": "0 1px 3px rgba(0, 0, 0, 0.06)",
        "card-lg": "0 2px 8px rgba(0, 0, 0, 0.08)"
      }
    }
  },
  plugins: []
};

export default config;
