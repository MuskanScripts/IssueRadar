import Link from "next/link";
import { HeaderAccount } from "./header-account";

export default function PublicLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="mx-auto flex min-h-screen max-w-5xl flex-col px-4">
      <header className="flex flex-wrap items-center gap-x-6 gap-y-2 py-5">
        <Link href="/" className="text-xl font-bold">
          FirstPR
        </Link>
        <Link href="/trending" className="text-ink-2 hover:text-ink">
          Trending
        </Link>
        <HeaderAccount />
      </header>
      <div className="flex-1">{children}</div>
      <footer className="mt-12 flex flex-wrap gap-x-6 gap-y-2 border-t border-line py-6 text-sm text-ink-2">
        <span>FirstPR helps you make your first open-source contributions.</span>
        <a href="/maintainers" className="underline">
          For maintainers
        </a>
        <a href="/feedback" className="underline">
          Feedback
        </a>
        <a href="https://github.com/MuskanScripts/IssueRadar" className="underline">
          Source code
        </a>
      </footer>
    </div>
  );
}
