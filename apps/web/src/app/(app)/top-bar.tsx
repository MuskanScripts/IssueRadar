"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef } from "react";
import { NotificationBell } from "@/components/notification-bell";
import { ThemeSwitch } from "@/components/theme-switch";
import type { Me } from "@/lib/api";
import { AccountMenu } from "./account-menu";

/** True while someone is typing, so "/" goes into the field instead of jumping to search. */
function typing(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName);
}

function SearchBox() {
  const router = useRouter();
  const pathname = usePathname();
  const field = useRef<HTMLInputElement>(null);

  // "/" focuses the search box from anywhere.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
      if (typing(event.target)) return;
      event.preventDefault();
      field.current?.focus();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const q = String(new FormData(event.currentTarget).get("q") ?? "").trim();
    router.push(q ? `/search?q=${encodeURIComponent(q)}` : "/search");
  }

  return (
    <form role="search" onSubmit={submit} className="min-w-0 flex-1">
      <label htmlFor="site-search" className="sr-only">
        Search issues, repos and people
      </label>
      <input
        ref={field}
        id="site-search"
        name="q"
        type="search"
        // Keyed on the page, so it starts empty again after moving to another page.
        key={pathname}
        placeholder="Search issues, repos and people ( / )"
        className="w-full max-w-md rounded-md border border-line bg-bg px-3 py-2 text-sm placeholder:text-ink-2"
      />
    </form>
  );
}

export function TopBar({ me }: { me: Me }) {
  return (
    <header className="flex items-center gap-2 border-b border-line bg-surface px-4 py-3 md:px-6">
      <SearchBox />
      <NotificationBell />
      <ThemeSwitch />
      <AccountMenu me={me} />
    </header>
  );
}
