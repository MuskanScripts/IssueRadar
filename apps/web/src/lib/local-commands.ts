// "Work on my computer": the commands for one workspace, built from the user's setup.
// PowerShell on Windows, bash on macOS and Linux. Repo commands come from the repo's
// own files (engine.tooling); when those are unclear the block says to check CONTRIBUTING.

export type System = "windows" | "macos" | "linux";
export type CloneMethod = "https" | "ssh" | "gh";

export const SYSTEMS: Record<System, string> = { windows: "Windows", macos: "macOS", linux: "Linux" };
export const CLONE_METHODS: Record<CloneMethod, string> = { https: "HTTPS", ssh: "SSH", gh: "GitHub CLI" };

export type Tooling = {
  ecosystem: string | null;
  found: string[];
  install: string[];
  install_from: string | null;
  test: string[];
  test_from: string | null;
  sign_off: boolean;
  pre_commit: boolean;
  contributing_url: string | null;
};

export type LocalWork = {
  upstream: string;
  fork: string | null;
  branch: string | null;
  base_branch: string | null;
  number: number;
  setup: {
    saved: boolean;
    system: string;
    clone_method: string;
    projects_folder: string;
    editor: string;
    commit_name: string;
    commit_email: string;
  };
  tooling: Tooling | null;
  before: string[];
  before_from: "CONTRIBUTING" | "checklist";
  started_at: string;
  pr_opened_at: string | null;
  commits_pushed: number;
  default_folders: Record<string, string>;
};

export type CommandInput = {
  system: System;
  clone: CloneMethod;
  folder: string;
  upstream: string;
  fork: string;
  branch: string;
  number: number;
  editor: string;
  name: string;
  email: string;
  tooling: Tooling | null;
};

export type Block = {
  key: "code" | "install" | "test" | "editor" | "push";
  title: string;
  lines: string[];
  /** Where the repo commands came from, or why there are none. */
  note?: string;
};

const CHECK = "Check CONTRIBUTING";
const EDITORS: Record<string, string> = { vscode: "code .", cursor: "cursor .", sublime: "subl .", vim: "vim ." };

/** A double-quoted bash string. */
export function bashQuote(value: string): string {
  return `"${value.replace(/[\\"$`]/g, "\\$&")}"`;
}

/** A single-quoted PowerShell string: nothing inside is expanded. */
export function psQuote(value: string): string {
  return `'${value.replace(/'/g, "''")}'`;
}

/** The projects folder as a quoted path, with ~ and %VAR% turned into the shell's own form. */
export function folderPath(folder: string, system: System): string {
  if (system === "windows") {
    const escaped = folder.replace(/[`"$]/g, "`$&");
    const withEnv = escaped
      .replace(/%([A-Za-z_][A-Za-z0-9_]*)%/g, (_, name: string) => `$env:${name}`)
      .replace(/^~(?=[\\/]|$)/, "$HOME");
    return `"${withEnv}"`;
  }
  const home = /^~(?=\/|$)/.test(folder);
  const rest = home ? folder.slice(1) : folder;
  const quoted = rest.replace(/[\\"$`]/g, "\\$&");
  return `"${home ? "$HOME" : ""}${quoted}"`;
}

const usesPip = (lines: string[]) => lines.some((line) => /^(python3? -m pip|pip3?)\b/.test(line));

export function buildCommands(input: CommandInput): Block[] {
  const win = input.system === "windows";
  const folder = folderPath(input.folder, input.system);
  const dir = input.fork.split("/")[1] ?? input.upstream.split("/")[1];
  const quote = win ? psQuote : bashQuote;

  // 1. Get the code: your fork, your branch, and the original repo as "upstream".
  const code = win
    ? [`New-Item -ItemType Directory -Force -Path ${folder} | Out-Null`, `Set-Location ${folder}`]
    : [`mkdir -p ${folder}`, `cd ${folder}`];
  if (input.clone === "gh") {
    code.push(`gh repo clone ${input.fork}`);
  } else {
    const url = (repo: string) =>
      input.clone === "ssh" ? `git@github.com:${repo}.git` : `https://github.com/${repo}.git`;
    code.push(`git clone ${url(input.fork)}`);
    code.push(`cd ${dir}`);
    code.push(`git remote add upstream ${url(input.upstream)}`);
  }
  if (input.clone === "gh") {
    code.push(`cd ${dir}`);
    code.push("# GitHub CLI added the original repo as the upstream remote");
  }
  code.push(`git checkout ${input.branch}`);
  code.push("git fetch upstream");
  code.push(`git config user.name ${quote(input.name)}`);
  code.push(`git config user.email ${quote(input.email)}`);

  // 2 and 3. Install and test, from the repo's own files.
  const tools = input.tooling;
  const install: string[] = [];
  if (tools?.install.length) {
    if (usesPip(tools.install)) {
      install.push(win ? "python -m venv .venv" : "python3 -m venv .venv");
      install.push(win ? ".venv\\Scripts\\Activate.ps1" : "source .venv/bin/activate");
    }
    install.push(...tools.install);
    if (tools.pre_commit) install.push("pre-commit install");
  }
  const make = [...(tools?.install ?? []), ...(tools?.test ?? [])].some((l) => /^make\b/.test(l));
  const unsure =
    tools && tools.found.length > 1
      ? `This repo mixes ${tools.found.join(" and ")}. ${CHECK} for the setup it expects.`
      : `${CHECK}: the repo's files do not say clearly.`;
  const fromNote = (file: string | null) =>
    `From ${file}.${make && win ? " make is not on Windows by default: use WSL or Git Bash." : ""}`;

  const blocks: Block[] = [
    { key: "code", title: "Get the code", lines: code },
    install.length
      ? { key: "install", title: "Install", lines: install, note: fromNote(tools?.install_from ?? null) }
      : { key: "install", title: "Install", lines: [`# ${CHECK} for how to install this repo`], note: unsure },
    tools?.test.length
      ? { key: "test", title: "Run the tests", lines: [...tools.test], note: fromNote(tools.test_from) }
      : { key: "test", title: "Run the tests", lines: [`# ${CHECK} for how to run the tests`], note: unsure },
  ];
  const editor = EDITORS[input.editor];
  if (editor) blocks.push({ key: "editor", title: "Open your editor", lines: [editor] });

  // 5. Save and push to the same branch; the pull request comes from FirstPR.
  const sign = tools?.sign_off ? " -s" : "";
  blocks.push({
    key: "push",
    title: "Save and push",
    lines: ["git add -A", `git commit${sign} -m "Fix #${input.number}: <what you changed>"`, "git push"],
    note: tools?.sign_off
      ? "The repo asks for a sign-off on each commit, so the commit has -s."
      : "Replace <what you changed> with a short summary.",
  });
  return blocks;
}

/** "45 min", "3 h 5 min", "2 days 4 h": time between two moments. */
export function elapsed(from: string | Date, to: string | Date): string {
  const minutes = Math.max(0, Math.floor((new Date(to).getTime() - new Date(from).getTime()) / 60_000));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`;
  const days = Math.floor(hours / 24);
  const left = hours % 24;
  return `${days} ${days === 1 ? "day" : "days"}${left ? ` ${left} h` : ""}`;
}

/** The system and clone method to show first: the saved setup, else a guess. */
export function firstChoice(saved: string, guess: string, fallback: string): string {
  return saved || guess || fallback;
}
