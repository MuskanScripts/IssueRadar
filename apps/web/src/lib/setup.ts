// The /setup form's pure parts: branch names as the server makes them, a first guess
// at the user's system, a safe "back to" link, and what a save changed.

export type SetupValues = {
  commit_name: string;
  commit_email: string;
  system: string;
  clone_method: string;
  projects_folder: string;
  editor: string;
  start_default: string;
  branch_pattern: string;
};

export const FIELD_NAMES: Record<keyof SetupValues, string> = {
  commit_name: "Commit name",
  commit_email: "Commit email",
  system: "System",
  clone_method: "Clone method",
  projects_folder: "Projects folder",
  editor: "Editor",
  start_default: "Start working default",
  branch_pattern: "Branch name pattern",
};

const slug = (title: string) =>
  title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/, "");

/** The same name firstpr_platform.setup.branch_name makes. */
export function branchName(pattern: string, number: number, title: string, login: string): string {
  let name = pattern
    .replaceAll("{number}", String(number))
    .replaceAll("{login}", login.toLowerCase())
    .replaceAll("{title}", slug(title));
  name = name
    .replace(/-{2,}/g, "-")
    .replace(/-+(\/|$)/g, "$1")
    .replace(/\/-+/g, "/");
  return name.replace(/^\/+|\/+$/g, "") || `firstpr/${number}`;
}

/** Windows, macOS or Linux from the browser, as a first suggestion; "" when unsure. */
export function guessSystem(userAgent: string): string {
  if (/Windows/i.test(userAgent)) return "windows";
  if (/Mac OS X|Macintosh/i.test(userAgent) && !/iPhone|iPad/i.test(userAgent)) return "macos";
  if (/Linux|X11/i.test(userAgent) && !/Android/i.test(userAgent)) return "linux";
  return "";
}

/** A path inside the site to go back to after saving, or null. Never another site. */
export function safeNext(next: string | null): string | null {
  if (!next || !next.startsWith("/") || next.startsWith("//") || next.includes("\\")) return null;
  return next;
}

/** The names of the fields a save changed. */
export function changedFields(before: SetupValues | null, after: SetupValues): string[] {
  return (Object.keys(FIELD_NAMES) as (keyof SetupValues)[])
    .filter((key) => !before || before[key] !== after[key])
    .map((key) => FIELD_NAMES[key]);
}
