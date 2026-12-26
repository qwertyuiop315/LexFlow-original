import type { Config } from "tailwindcss";

/** 颜色、字号、圆角都指向 app/styles/tokens.css 里的变量，换外观只换变量。 */
const config: Config = {
  content: ["./app/**/*.{js,ts,jsx,tsx}", "./components/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: "var(--ink)", 2: "var(--ink2)", 3: "var(--ink3)" },
        card: "var(--card)",
        sunk: "var(--sunk)",
        fill: { DEFAULT: "var(--fill)", 2: "var(--fill2)" },
        line: { DEFAULT: "var(--line)", 2: "var(--line2)" },
        ok: { DEFAULT: "var(--ok)", 1: "var(--ok1)", 2: "var(--ok2)" },
        near: { DEFAULT: "var(--near)", 1: "var(--near1)", 2: "var(--near2)" },
        miss: { DEFAULT: "var(--miss)", 1: "var(--miss1)", 2: "var(--miss2)" },
        idle: { DEFAULT: "var(--none)", 1: "var(--none1)" }
      },
      fontFamily: { sans: "var(--sans)", serif: "var(--serif)", mono: "var(--mono)" },
      fontSize: {
        xs: ["var(--t-xs)", { lineHeight: "1.5" }],
        sm: ["var(--t-sm)", { lineHeight: "1.55" }],
        base: ["var(--t-md)", { lineHeight: "1.55" }],
        lg: ["var(--t-lg)", { lineHeight: "1.5" }],
        xl: ["var(--t-h2)", { lineHeight: "1.3" }]
      },
      borderRadius: { md: "var(--r-sm)", lg: "var(--r)", xl: "var(--r-lg)" },
      boxShadow: { sm: "var(--sh)", DEFAULT: "var(--sh)", lg: "var(--sh2)" }
    }
  },
  plugins: []
};

export default config;
