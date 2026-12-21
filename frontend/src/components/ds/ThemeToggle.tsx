import { Moon, Sun } from "lucide-react";
import { useTheme } from "@/theme/theme";

export function ThemeToggle() {
  const [theme, setTheme] = useTheme();
  const dark = theme === "dark";
  return (
    <button
      type="button"
      aria-label="Alternar tema"
      aria-pressed={dark}
      onClick={() => setTheme(dark ? "light" : "dark")}
      className="inline-flex size-11 items-center justify-center rounded-md border border-rule bg-surface text-ink hover:bg-ground"
    >
      {dark ? <Sun className="size-5" aria-hidden /> : <Moon className="size-5" aria-hidden />}
    </button>
  );
}
