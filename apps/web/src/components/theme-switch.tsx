"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useSyncExternalStore } from "react";
import { sendJson, type Me } from "@/lib/api";
import { THEME_CHANGED, applyTheme, type Theme } from "@/lib/theme";

export type ThemeChoice = Theme | "system";

function shown(): Theme {
  const picked = document.documentElement.dataset.theme;
  if (picked === "light" || picked === "dark") return picked;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function subscribe(onChange: () => void) {
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  media.addEventListener("change", onChange);
  window.addEventListener(THEME_CHANGED, onChange);
  return () => {
    media.removeEventListener("change", onChange);
    window.removeEventListener(THEME_CHANGED, onChange);
  };
}

/** The theme on screen now. Null on the server, where it is not known. */
export function useShownTheme() {
  return useSyncExternalStore<Theme | null>(subscribe, shown, () => null);
}

/** The account's theme wins over this browser's copy, so it follows the person between
 * devices. Runs once the account has loaded and again whenever it changes. */
export function useAccountTheme(me: Me) {
  useEffect(() => {
    applyTheme(me.theme);
  }, [me.theme]);
}

/** Saves a theme to the account. It shows at once and goes back if saving fails. */
export function useSaveTheme() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (choice: ThemeChoice) =>
      sendJson<{ theme: Theme | null }>("/api/v1/me/theme", "save the theme", {
        method: "PUT",
        json: { theme: choice },
      }),
    onMutate: (choice) => {
      const before = queryClient.getQueryData<Me>(["me"]);
      const theme = choice === "system" ? null : choice;
      applyTheme(theme);
      if (before) queryClient.setQueryData<Me>(["me"], { ...before, theme });
      return { before };
    },
    onError: (_error, _choice, context) => {
      if (context?.before) {
        queryClient.setQueryData<Me>(["me"], context.before);
        applyTheme(context.before.theme);
      }
    },
  });
}

/** The sun or moon in the top bar: flips between light and dark and saves it. */
export function ThemeSwitch() {
  const theme = useShownTheme();
  const save = useSaveTheme();
  const next: Theme = theme === "dark" ? "light" : "dark";
  const label = save.error ? "Could not save the theme. Try again" : `Switch to ${next} theme`;

  return (
    <button
      type="button"
      onClick={() => save.mutate(next)}
      disabled={theme === null}
      aria-label={label}
      title={label}
      className="rounded-md p-2 text-ink-2 hover:bg-bg hover:text-ink"
    >
      {theme === "dark" ? (
        // A sun: pressing it brings the light theme.
        <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      ) : (
        <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
        </svg>
      )}
    </button>
  );
}
