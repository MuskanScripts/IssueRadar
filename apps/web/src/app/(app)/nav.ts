// The sidebar, in order. Pages marked soon open a "Coming soon" page with "I want this".
export type NavItem = { href: string; label: string; soon?: boolean };

export const NAV: NavItem[] = [
  { href: "/home", label: "Home" },
  { href: "/explore", label: "Explore Issues" },
  { href: "/repos", label: "Repositories" },
  { href: "/trending", label: "Trending" },
  { href: "/my-repos", label: "My Repositories" },
  { href: "/radar", label: "Radar" },
  { href: "/insights", label: "Insights" },
  { href: "/progress", label: "Progress" },
  { href: "/digest", label: "Daily Digest", soon: true },
  { href: "/pulls", label: "My PRs" },
  { href: "/workspaces", label: "My Work" },
  { href: "/leaderboard", label: "Leaderboard", soon: true },
  { href: "/paths", label: "Learning Paths", soon: true },
];

export const ADMIN: NavItem = { href: "/admin", label: "Admin" };

/** True on the page itself and on pages under it (/workspaces/12 is in My Work). */
export const isCurrent = (pathname: string, href: string) =>
  pathname === href || pathname.startsWith(`${href}/`);
