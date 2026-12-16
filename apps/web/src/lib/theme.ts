// Shared by the root layout (a server component) and the theme switch.
export type Theme = "light" | "dark";

export const THEME_KEY = "firstpr-theme";
export const THEME_CHANGED = "firstpr-theme-change";

/** Runs in <head> before the first paint, so a saved theme never flashes the other one. */
export const THEME_SCRIPT = `try{var t=localStorage.getItem("${THEME_KEY}");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}`;
