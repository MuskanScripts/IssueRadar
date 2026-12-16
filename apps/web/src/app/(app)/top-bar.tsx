"use client";

import { NotificationBell } from "@/components/notification-bell";
import { SearchBox } from "@/components/search-box";
import { ThemeSwitch } from "@/components/theme-switch";
import type { Me } from "@/lib/api";
import { AccountMenu } from "./account-menu";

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
