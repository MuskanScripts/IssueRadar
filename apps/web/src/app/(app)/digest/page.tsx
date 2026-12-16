"use client";

import Link from "next/link";
import { ComingSoon } from "@/components/coming-soon";

export default function DigestPage() {
  return (
    <main className="flex flex-col gap-4">
      <h1 className="text-3xl font-bold">Daily Digest</h1>
      <ComingSoon feature="daily-digest" title="The digest on the site">
        Today&apos;s digest as a page: new issues that fit you, your pull requests and what
        changed since yesterday, without waiting for the email.
      </ComingSoon>
      <p className="text-sm text-ink-2">
        The email digest already works. Turn it on in{" "}
        <Link href="/settings" className="underline">
          Settings
        </Link>
        .
      </p>
    </main>
  );
}
