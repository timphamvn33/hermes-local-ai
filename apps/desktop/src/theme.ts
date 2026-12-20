import { useEffect, useState } from "react";

export type Theme = "dark" | "light";
const KEY = "hermes-local.theme";

function initial(): Theme {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    /* storage unavailable: follow the OS */
  }
  return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

/** Apply before the first render so the app never flashes the wrong theme. */
export function initTheme() {
  document.documentElement.dataset.theme = initial();
}

export function useTheme(): [Theme, () => void] {
  const [theme, setTheme] = useState<Theme>(() => (document.documentElement.dataset.theme as Theme) || initial());
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem(KEY, next); // only an explicit choice is remembered
    } catch {
      /* best effort */
    }
    setTheme(next);
  };
  return [theme, toggle];
}
