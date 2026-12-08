/**
 * Design tokens, imported from the Python package.
 *
 * The desktop app and this build read the same JSON, so a palette change lands
 * in both. Colours become CSS custom properties; nothing here decides a colour
 * of its own.
 */
import raw from "../../mlenz/ui/tokens.json";

export type Theme = "light" | "dark";
export type Palette = typeof raw.light;

export const RADIUS = raw.radius;
export const FONT = raw.font;

export function palette(theme: Theme): Palette {
  return raw[theme];
}

/** Write one palette onto an element as ``--token-name`` properties. */
export function applyTheme(theme: Theme, root: HTMLElement = document.documentElement) {
  root.dataset.theme = theme;
  for (const [key, value] of Object.entries(palette(theme))) {
    root.style.setProperty(`--${key.replaceAll("_", "-")}`, String(value));
  }
  for (const [key, value] of Object.entries(RADIUS)) {
    root.style.setProperty(`--radius-${key}`, `${value}px`);
  }
  for (const [key, value] of Object.entries(FONT)) {
    root.style.setProperty(`--font-${key}`, `${value}px`);
  }
}
