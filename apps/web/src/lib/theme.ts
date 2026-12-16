// Shared by the root layout (a server component) and the theme switch.
export type Theme = "light" | "dark";

export const THEME_KEY = "firstpr-theme";
export const THEME_CHANGED = "firstpr-theme-change";

/** Runs in <head> before the first paint, so a saved theme never flashes the other one. */
export const THEME_SCRIPT = `try{var t=localStorage.getItem("${THEME_KEY}");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}`;

/** Shows `theme` now and remembers it in this browser for the next first paint.
 * Null goes back to following the system. Browser only. */
export function applyTheme(theme: Theme | null) {
  const root = document.documentElement;
  if (theme) root.dataset.theme = theme;
  else delete root.dataset.theme;
  try {
    if (theme) localStorage.setItem(THEME_KEY, theme);
    else localStorage.removeItem(THEME_KEY);
  } catch {
    // Private browsing: the theme still applies until the tab closes.
  }
  window.dispatchEvent(new Event(THEME_CHANGED));
}
