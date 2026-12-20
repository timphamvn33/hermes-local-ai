import { useTheme } from "../../theme";

export function ThemeToggle() {
  const [theme, toggle] = useTheme();
  const dark = theme === "dark";
  return (
    <button type="button" role="switch" aria-checked={dark} aria-label="Dark theme"
      className={`theme-toggle ${dark ? "is-dark" : ""}`} onClick={toggle}>
      <span className="theme-thumb" aria-hidden />
      <span className="theme-opt opt-light">☀ Light</span>
      <span className="theme-opt opt-dark">☾ Dark</span>
    </button>
  );
}
