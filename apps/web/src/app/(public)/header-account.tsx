"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { SignInLink } from "@/components/track";
import { signInUrl } from "@/lib/api";

const BUTTON = "ml-auto rounded-md bg-accent px-4 py-2 font-semibold text-accent-ink hover:opacity-90";

/** "Sign in with GitHub", or a way back into the app for someone already signed in.
 * Checked in the browser, so public pages stay cacheable. */
export function HeaderAccount() {
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => {
    let cancelled = false;
    fetch("/api/v1/me", { cache: "no-store", credentials: "same-origin" })
      .then((resp) => {
        if (!cancelled) setSignedIn(resp.ok);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);
  if (signedIn) {
    return (
      <Link href="/home" className={BUTTON}>
        Open FirstPR
      </Link>
    );
  }
  return (
    <SignInLink href={signInUrl("/home")} from="header" className={BUTTON}>
      Sign in with GitHub
    </SignInLink>
  );
}
