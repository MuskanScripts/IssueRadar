import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { useData, useMeta } from "@/lib/data";
import { getRefresh, startRefresh } from "@/lib/source";
import type { RefreshState } from "@/lib/types";

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** "Synced 9 repos: 12 new issues, 30 updated, 4 closed." */
export function summary(state: RefreshState): string {
  const c = state.counts;
  const repos = `Synced ${plural(c.repos_synced, "repo")}${c.repos_failed ? ` (${c.repos_failed} failed)` : ""}`;
  return `${repos}: ${plural(c.new_issues, "new issue")}, ${c.updated_issues} updated, ${c.closed_issues} closed.`;
}

/** Syncs the watched repos from GitHub and says how many issues changed. Live data only. */
export function RefreshButton() {
  const { demo } = useData();
  const meta = useMeta();
  const client = useQueryClient();
  const live = !demo && meta.data?.can_refresh === true;
  const state = useQuery({
    queryKey: ["refresh"],
    queryFn: getRefresh,
    enabled: live,
    refetchInterval: (q) => (q.state.data?.state === "running" ? 2_000 : false),
  });
  const start = useMutation({
    mutationFn: startRefresh,
    onSuccess: (fresh) => client.setQueryData(["refresh"], fresh),
  });

  // When a run finishes, reload everything the sync changed.
  const previous = useRef(state.data?.state);
  useEffect(() => {
    const now = state.data?.state;
    if (previous.current === "running" && now !== "running") {
      for (const key of ["issues", "repos", "settings", "digest", "insights", "pulls"]) {
        void client.invalidateQueries({ queryKey: [key] });
      }
    }
    previous.current = now;
  }, [state.data?.state, client]);

  if (!live) return null;
  const s = state.data;
  const running = s?.state === "running" || start.isPending;
  return (
    <div className="flex flex-col items-end gap-1 text-right">
      <Button onClick={() => start.mutate()} disabled={running} aria-describedby="refresh-status">
        {running ? "Refreshing…" : "Refresh"}
      </Button>
      <p id="refresh-status" role="status" className="max-w-xs text-xs text-ink-muted">
        {start.error
          ? start.error.message
          : running
            ? "Checking GitHub. Big repos take a few minutes."
            : s?.state === "done"
              ? summary(s) + (s.message ? ` ${s.message}` : "")
              : s?.state === "failed"
                ? s.message
                : "Syncs your watched repos from GitHub"}
      </p>
    </div>
  );
}
