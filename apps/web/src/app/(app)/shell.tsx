"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { NotificationBell } from "@/components/notification-bell";
import { useHeartbeat } from "@/components/use-heartbeat";
import { AuthGate, ReconnectBanner } from "./auth-gate";

const LINKS: { href: string; label: string; soon?: boolean }[] = [
  { href: "/home", label: "Home" },
  { href: "/explore", label: "Explore" },
  { href: "/trending", label: "Trending" },
  { href: "/workspaces", label: "My work" },
  { href: "/pulls", label: "My PRs" },
  { href: "/repos", label: "My repos" },
  { href: "/progress", label: "Progress" },
];
// Planned pages, kept in the menu so they are easy to switch on later.
const MORE: { href: string; label: string; soon?: boolean }[] = [
  { href: "/leaderboard", label: "Leaderboard", soon: true },
  { href: "/paths", label: "Paths", soon: true },
];

function MoreMenu({ admin }: { admin: boolean }) {
  const pathname = usePathname();
  const items = admin ? [...MORE, { href: "/admin", label: "Admin" }] : MORE;
  return (
    // Keyed on the path, so it closes after picking a page.
    <details key={pathname} className="relative">
      <summary className="cursor-pointer list-none text-ink-2 hover:text-ink">More ▾</summary>
      <ul className="absolute left-0 z-20 mt-2 flex min-w-40 flex-col gap-2 rounded-md border border-line bg-surface p-3 shadow">
        {items.map((link) => (
          <li key={link.href}>
            <NavLink {...link} />
          </li>
        ))}
      </ul>
    </details>
  );
}

function NavLink({ href, label, soon }: { href: string; label: string; soon?: boolean }) {
  const pathname = usePathname();
  const here = pathname === href || pathname.startsWith(`${href}/`);
  return (
    <Link
      href={href}
      aria-current={here ? "page" : undefined}
      className={`flex items-center gap-1 ${here ? "font-semibold text-ink" : "text-ink-2 hover:text-ink"}`}
    >
      {label}
      {soon ? (
        <span className="rounded-full border border-line px-1.5 text-[10px] uppercase tracking-wide">
          Soon
        </span>
      ) : null}
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  useHeartbeat();
  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 px-4 py-6">
      <AuthGate>
        {(me) => (
          <>
            <nav className="flex flex-wrap items-center gap-x-6 gap-y-2 border-b border-line pb-4">
              <Link href="/" className="text-lg font-bold">
                FirstPR
              </Link>
              {LINKS.map((link) => (
                <NavLink key={link.href} {...link} />
              ))}
              <MoreMenu admin={me.role === "admin"} />
              <span className="ml-auto">
                <NotificationBell />
              </span>
              <Link
                href="/profile"
                className="flex items-center gap-2 rounded-md px-2 py-1 hover:bg-surface"
                aria-label="Your profile"
              >
                {me.avatar_url ? (
                  // eslint-disable-next-line @next/next/no-img-element -- small GitHub avatar
                  <img src={me.avatar_url} alt="" width={28} height={28} className="rounded-full" />
                ) : null}
                <span className="font-semibold">{me.handle}</span>
                {me.github.status !== "connected" ? (
                  <span className="h-2 w-2 rounded-full bg-warn" title="GitHub needs reconnecting" />
                ) : null}
              </Link>
            </nav>
            <ReconnectBanner me={me} />
            {children}
            <footer className="mt-8 flex flex-wrap gap-x-6 gap-y-1 border-t border-line pt-4 text-sm text-ink-2">
              <span>Something wrong or missing?</span>
              <a href="/feedback" className="underline">
                Send feedback
              </a>
              <a href="/maintainers" className="underline">
                For maintainers
              </a>
            </footer>
          </>
        )}
      </AuthGate>
    </div>
  );
}
