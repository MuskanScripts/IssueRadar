"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { post, type Me } from "@/lib/api";

const ITEM = "block w-full rounded-md px-3 py-2 text-left text-sm hover:bg-bg";

/** The avatar in the top bar: Profile, Settings and Sign out. */
export function AccountMenu({ me }: { me: Me }) {
  const [open, setOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const pathname = usePathname();
  const router = useRouter();
  const queryClient = useQueryClient();

  // Close after moving to another page.
  const [shownFor, setShownFor] = useState(pathname);
  if (shownFor !== pathname) {
    setShownFor(pathname);
    setOpen(false);
  }

  // Close on Escape (focus goes back to the avatar) and on a click outside.
  useEffect(() => {
    if (!open) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        button.current?.focus();
      }
    }
    function onClick(event: MouseEvent) {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onClick);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onClick);
    };
  }, [open]);

  async function signOut() {
    setSigningOut(true);
    setProblem(null);
    const resp = await post("/api/v1/auth/logout");
    if (resp.ok) {
      queryClient.clear();
      router.replace("/");
      return;
    }
    setSigningOut(false);
    setProblem("Signing out did not work. Refresh the page and try again.");
  }

  return (
    <div ref={box} className="relative">
      <button
        ref={button}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-controls="account-menu"
        aria-label={`Account menu for ${me.handle}`}
        className="flex items-center gap-2 rounded-md px-2 py-1 hover:bg-bg"
      >
        {me.avatar_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- small GitHub avatar
          <img src={me.avatar_url} alt="" width={28} height={28} className="rounded-full" />
        ) : (
          <span className="flex h-7 w-7 items-center justify-center rounded-full bg-accent text-sm font-bold text-accent-ink">
            {me.handle.slice(0, 1).toUpperCase()}
          </span>
        )}
        <span className="hidden font-semibold sm:inline">{me.handle}</span>
        {me.github.status !== "connected" ? (
          <span className="h-2 w-2 rounded-full bg-warn" title="GitHub needs reconnecting" />
        ) : null}
      </button>
      {open ? (
        <div
          id="account-menu"
          className="absolute right-0 z-30 mt-2 w-48 rounded-md border border-line bg-surface p-1 shadow-lg"
        >
          <ul>
            <li>
              <Link href="/profile" className={ITEM}>
                Profile
              </Link>
            </li>
            <li>
              <Link href="/settings" className={ITEM}>
                Settings
              </Link>
            </li>
            <li>
              <button type="button" onClick={signOut} disabled={signingOut} className={ITEM}>
                {signingOut ? "Signing out" : "Sign out"}
              </button>
            </li>
          </ul>
          {problem ? (
            <p role="alert" className="px-3 py-2 text-sm text-warn">
              {problem}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
