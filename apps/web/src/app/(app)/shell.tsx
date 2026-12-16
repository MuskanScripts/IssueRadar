"use client";

import { useAccountTheme } from "@/components/theme-switch";
import { useHeartbeat } from "@/components/use-heartbeat";
import type { Me } from "@/lib/api";
import { AuthGate, ReconnectBanner } from "./auth-gate";
import { Sidebar } from "./sidebar";
import { TopBar } from "./top-bar";

/** Applies the theme saved on the account. Renders nothing. */
function AccountTheme({ me }: { me: Me }) {
  useAccountTheme(me);
  return null;
}

export function AppShell({ children }: { children: React.ReactNode }) {
  useHeartbeat();
  return (
    <AuthGate>
      {(me) => (
        <div className="flex min-h-screen flex-col md:flex-row">
          <AccountTheme me={me} />
          <a
            href="#content"
            className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2"
          >
            Skip to content
          </a>
          <Sidebar admin={me.role === "admin"} />
          <div className="flex min-w-0 flex-1 flex-col">
            <TopBar me={me} />
            <div
              id="content"
              tabIndex={-1}
              className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-6 px-4 py-6 outline-none md:px-6"
            >
              <ReconnectBanner me={me} />
              {children}
              <footer className="mt-auto flex flex-wrap gap-x-6 gap-y-1 border-t border-line pt-4 text-sm text-ink-2">
                <span>Something wrong or missing?</span>
                <a href="/feedback" className="underline">
                  Send feedback
                </a>
                <a href="/maintainers" className="underline">
                  For maintainers
                </a>
              </footer>
            </div>
          </div>
        </div>
      )}
    </AuthGate>
  );
}
