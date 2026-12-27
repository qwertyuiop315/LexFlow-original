export type VisualTheme = "signal" | "classic";
export const THEME_KEY = "lexflow:visual-theme";
export const THEMES = [
  { id: "signal", label: "明亮", description: "近白底色，状态色最清楚" },
  { id: "classic", label: "纸色", description: "柔和暖色，适合长时间阅读" },
] as const;

// Restore appearance before the first paint, including when storage is unavailable.
export const APPEARANCE_SCRIPT = `try{var t=localStorage.getItem('${THEME_KEY}');document.documentElement.dataset.visualTheme=t==='classic'?'classic':'signal'}catch(e){document.documentElement.dataset.visualTheme='signal'}`;
