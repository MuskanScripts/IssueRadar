"use client";

// "Work on my computer": commands built from the user's setup, with tabs to switch the
// system and the clone method, a Copy button on each block, the repo's rules to read
// first, and how long the work has taken so far.

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { getJson, type Workspace } from "@/lib/api";
import {
  buildCommands,
  CLONE_METHODS,
  elapsed,
  firstChoice,
  SYSTEMS,
  type Block,
  type CloneMethod,
  type LocalWork,
  type System,
} from "@/lib/local-commands";
import { guessSystem } from "@/lib/setup";

/** Tabs that follow the ARIA pattern: arrow keys move between them, Home and End jump. */
function Tabs<T extends string>({
  label,
  options,
  value,
  onChange,
  controls,
}: {
  label: string;
  options: Record<T, string>;
  value: T;
  onChange: (value: T) => void;
  controls: string;
}) {
  const keys = Object.keys(options) as T[];
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  const move = (to: T) => {
    onChange(to);
    refs.current[to]?.focus();
  };
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap gap-1 rounded-md border border-line p-1">
      {keys.map((key, i) => (
        <button
          key={key}
          ref={(el) => {
            refs.current[key] = el;
          }}
          type="button"
          role="tab"
          aria-selected={value === key}
          aria-controls={controls}
          tabIndex={value === key ? 0 : -1}
          onClick={() => onChange(key)}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") move(keys[(i + 1) % keys.length]);
            else if (e.key === "ArrowLeft") move(keys[(i - 1 + keys.length) % keys.length]);
            else if (e.key === "Home") move(keys[0]);
            else if (e.key === "End") move(keys[keys.length - 1]);
            else return;
            e.preventDefault();
          }}
          className={`min-h-8 rounded px-3 text-sm font-semibold ${
            value === key ? "bg-accent text-accent-ink" : "text-ink hover:bg-bg"
          }`}
        >
          {options[key]}
        </button>
      ))}
    </div>
  );
}

function CopyButton({ text, what }: { text: string; what: string }) {
  const [copied, setCopied] = useState<"yes" | "failed" | null>(null);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(null), 2000);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <>
      <button
        type="button"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(text);
            setCopied("yes");
          } catch {
            setCopied("failed");
          }
        }}
        aria-label={`Copy the ${what} commands`}
        className="min-h-8 rounded-md border border-line px-3 text-sm font-semibold"
      >
        {copied === "yes" ? "Copied" : "Copy"}
      </button>
      <span role="status" className="sr-only">
        {copied === "yes" ? `${what} commands copied` : copied === "failed" ? "Copy did not work: select the text instead" : ""}
      </span>
    </>
  );
}

function CommandBlock({ block, step, contributing }: { block: Block; step: number; contributing: string | null }) {
  const text = block.lines.join("\n");
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="font-semibold">
          {step}. {block.title}
        </h4>
        <CopyButton text={text} what={block.title.toLowerCase()} />
      </div>
      <pre className="overflow-x-auto rounded-md border border-line bg-bg p-3 text-sm">
        <code>{text}</code>
      </pre>
      {block.note ? (
        <p className="text-xs text-ink-2">
          {block.note}
          {contributing && block.note.includes("CONTRIBUTING") ? (
            <>
              {" "}
              <a href={contributing} target="_blank" rel="noreferrer" className="underline">
                Open CONTRIBUTING
              </a>
            </>
          ) : null}
        </p>
      ) : null}
    </div>
  );
}

/** Minutes since a moment, updated each minute. */
function useNow(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 60_000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

export function WorkSoFar({ ws }: { ws: Workspace }) {
  const now = useNow();
  const local = useQuery({
    queryKey: ["workspace-local", ws.id],
    queryFn: () => getJson<LocalWork>(`/api/v1/workspaces/${ws.id}/local`, "your work so far"),
  });
  const data = local.data;
  if (!data) return local.error ? <p className="text-sm text-warn">{local.error.message}</p> : null;
  const until = data.pr_opened_at ?? now;
  return (
    <section aria-labelledby="before-title" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <dl className="grid grid-cols-2 gap-3 sm:max-w-md">
        <div>
          <dt className="text-xs text-ink-2">{data.pr_opened_at ? "Time until the pull request" : "Time on this issue"}</dt>
          <dd className="text-xl font-bold tabular-nums">{elapsed(data.started_at, until)}</dd>
        </div>
        <div>
          <dt className="text-xs text-ink-2">Commits pushed</dt>
          <dd className="text-xl font-bold tabular-nums">{data.commits_pushed}</dd>
        </div>
      </dl>
      <div>
        <h2 id="before-title" className="font-semibold">
          Before you code
        </h2>
        <p className="mb-1 text-xs text-ink-2">
          {data.before_from === "CONTRIBUTING"
            ? "From the repo's CONTRIBUTING guide."
            : "The repo's guide had no clear rules, so this is FirstPR's checklist."}
          {data.tooling?.contributing_url ? (
            <>
              {" "}
              <a href={data.tooling.contributing_url} target="_blank" rel="noreferrer" className="underline">
                Read the whole guide
              </a>
            </>
          ) : null}
        </p>
        <ul className="list-disc pl-5 text-sm">
          {data.before.map((rule) => (
            <li key={rule}>{rule}</li>
          ))}
        </ul>
      </div>
      {ws.clone_url && ws.branch ? <LocalCommands data={data} /> : null}
    </section>
  );
}

function LocalCommands({ data }: { data: LocalWork }) {
  const panel = useId();
  const [system, setSystem] = useState<System>(
    () =>
      firstChoice(
        data.setup.system,
        guessSystem(typeof navigator === "undefined" ? "" : navigator.userAgent),
        "linux",
      ) as System,
  );
  const [clone, setClone] = useState<CloneMethod>((data.setup.clone_method || "https") as CloneMethod);
  // The saved folder fits the saved system; another system gets its usual folder.
  const folder =
    data.setup.projects_folder && system === data.setup.system
      ? data.setup.projects_folder
      : data.default_folders[system];
  const blocks = buildCommands({
    system,
    clone,
    folder,
    upstream: data.upstream,
    fork: data.fork ?? data.upstream,
    branch: data.branch ?? "",
    number: data.number,
    editor: data.setup.editor,
    name: data.setup.commit_name,
    email: data.setup.commit_email,
    tooling: data.tooling,
  });
  return (
    <div className="flex flex-col gap-3 border-t border-line pt-4">
      <div>
        <h3 className="font-semibold">Work on your computer</h3>
        <p className="text-sm text-ink-2">
          Your fork and branch are ready. {system === "windows" ? "These are PowerShell commands." : "These are bash commands."}{" "}
          {data.setup.saved ? (
            <>
              Built from <Link href="/setup" className="underline">your setup</Link>.
            </>
          ) : (
            <>
              <Link href="/setup" className="underline">Fill in your setup</Link> to get your own folder, editor and
              commit name here.
            </>
          )}
        </p>
      </div>
      <div className="flex flex-wrap gap-3">
        <Tabs label="System" options={SYSTEMS} value={system} onChange={setSystem} controls={panel} />
        <Tabs label="Clone method" options={CLONE_METHODS} value={clone} onChange={setClone} controls={panel} />
      </div>
      <div id={panel} role="tabpanel" aria-label={`${SYSTEMS[system]}, ${CLONE_METHODS[clone]}`} className="flex flex-col gap-4">
        {blocks.map((block, i) => (
          <CommandBlock key={block.key} block={block} step={i + 1} contributing={data.tooling?.contributing_url ?? null} />
        ))}
      </div>
    </div>
  );
}
