import { describe, expect, it } from "vitest";

import { summary } from "./RefreshButton";
import type { RefreshState } from "@/lib/types";

const done = (counts: Partial<RefreshState["counts"]>): RefreshState => ({
  available: true,
  state: "done",
  started_at: null,
  finished_at: null,
  message: null,
  counts: {
    repos_synced: 0,
    repos_failed: 0,
    new_issues: 0,
    updated_issues: 0,
    closed_issues: 0,
    open_issues: 0,
    ...counts,
  },
});

describe("refresh summary", () => {
  it("counts what changed", () => {
    expect(summary(done({ repos_synced: 9, new_issues: 12, updated_issues: 30, closed_issues: 4 }))).toBe(
      "Synced 9 repos: 12 new issues, 30 updated, 4 closed.",
    );
  });
  it("uses singulars and mentions failures", () => {
    expect(summary(done({ repos_synced: 1, repos_failed: 1, new_issues: 1 }))).toBe(
      "Synced 1 repo (1 failed): 1 new issue, 0 updated, 0 closed.",
    );
  });
});
