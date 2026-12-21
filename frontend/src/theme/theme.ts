import { useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "theme";
const mq = () => window.matchMedia("(prefers-color-scheme: dark)");

function stored(): Theme | null {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

export function currentTheme(): Theme {
  return document.documentElement.dataset.theme === "dark" ? "dark" : "light";
}

function apply(t: Theme): void {
  document.documentElement.dataset.theme = t;
  window.dispatchEvent(new CustomEvent<Theme>("themechange", { detail: t }));
}

/** Explicit user choice: persisted and applied. */
export function setTheme(t: Theme): void {
  try {
    localStorage.setItem(KEY, t);
  } catch {
    /* private mode: still apply for this session */
  }
  apply(t);
}

/** Follow OS changes while the user has not chosen explicitly. */
export function watchSystemTheme(): () => void {
  const m = mq();
  const onChange = () => {
    if (!stored()) apply(m.matches ? "dark" : "light");
  };
  m.addEventListener("change", onChange);
  return () => m.removeEventListener("change", onChange);
}

export function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, set] = useState<Theme>(currentTheme);
  useEffect(() => {
    const on = () => set(currentTheme());
    window.addEventListener("themechange", on);
    const stop = watchSystemTheme();
    return () => {
      window.removeEventListener("themechange", on);
      stop();
    };
  }, []);
  return [theme, setTheme];
}

/** Resolved value of a CSS custom property, e.g. cssVar("amendment"). */
export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
}
