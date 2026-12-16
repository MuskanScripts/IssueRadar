"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ADMIN, NAV, isCurrent, type NavItem } from "./nav";

function SideLink({ href, label, soon }: NavItem) {
  const pathname = usePathname();
  const here = isCurrent(pathname, href);
  return (
    <Link
      href={href}
      aria-current={here ? "page" : undefined}
      className={`flex items-center justify-between gap-2 rounded-md px-3 py-2 text-sm ${
        here ? "bg-accent font-semibold text-accent-ink" : "text-ink-2 hover:bg-bg hover:text-ink"
      }`}
    >
      {label}
      {soon ? (
        <span
          className={`rounded-full border px-1.5 text-[10px] uppercase tracking-wide ${
            here ? "border-accent-ink/60" : "border-line"
          }`}
        >
          Soon
        </span>
      ) : null}
    </Link>
  );
}

/** 240px down the left on desktop; on phones it sits above the page as wrapping links. */
export function Sidebar({ admin }: { admin: boolean }) {
  const items = admin ? [...NAV, ADMIN] : NAV;
  return (
    <aside className="border-b border-line bg-surface md:sticky md:top-0 md:h-screen md:w-60 md:shrink-0 md:overflow-y-auto md:border-b-0 md:border-r">
      <div className="px-4 pt-4 md:px-5 md:pt-5">
        <Link href="/home" className="text-lg font-bold">
          FirstPR
        </Link>
      </div>
      <nav aria-label="Main" className="px-2 py-3 md:px-3">
        <ul className="flex flex-wrap gap-1 md:flex-col md:flex-nowrap">
          {items.map((item) => (
            <li key={item.href}>
              <SideLink {...item} />
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}
