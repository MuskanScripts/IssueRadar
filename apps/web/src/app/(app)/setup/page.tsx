"use client";

// /setup, "Get ready to contribute": done once before the first Start working, and
// reachable from Settings. Never asks for a password or a personal token.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useId, useState } from "react";
import { ResultNote } from "@/components/result-note";
import { ApiError, getJson, sendJson, type GitHubAccess, type SetupForm } from "@/lib/api";
import { clock, type NoteContent } from "@/lib/notes";
import { branchName, changedFields, guessSystem, safeNext, type SetupValues } from "@/lib/setup";
import { useMe } from "../auth-gate";

export default function SetupPage() {
  return (
    <Suspense fallback={<p className="text-ink-2">Loading</p>}>
      <Setup />
    </Suspense>
  );
}

function Setup() {
  const next = safeNext(useSearchParams().get("next"));
  const setup = useQuery({
    queryKey: ["setup"],
    queryFn: () => getJson<SetupForm>("/api/v1/me/setup", "your setup"),
  });
  return (
    <main className="flex max-w-3xl flex-col gap-6">
      <div>
        <h1 className="text-3xl font-bold">Get ready to contribute</h1>
        <p className="text-ink-2">
          A two-minute setup, done once. FirstPR uses it to start your work the way you like and to
          write the commands for your computer. It never asks for a password or a token.
        </p>
      </div>
      <AccessCheck />
      {setup.error ? <p className="text-warn">{setup.error.message}</p> : null}
      {setup.data ? <Form data={setup.data} next={next} /> : null}
      {setup.isPending ? <p className="text-ink-2">Loading your setup</p> : null}
    </main>
  );
}

// ------------------------------------------------------------------ 1. GitHub access

function AccessCheck() {
  const check = useMutation({
    mutationFn: () => sendJson<GitHubAccess>("/api/v1/me/setup/access", "check GitHub access"),
  });
  const result = check.data;
  return (
    <section aria-labelledby="access-title" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <h2 id="access-title" className="text-lg font-semibold">
        1. GitHub access
      </h2>
      <p className="text-sm text-ink-2">
        To start work for you, the FirstPR app needs to fork a repository to your account, create a
        branch in the fork and open a pull request when you are ready. Checking reads what the app is
        allowed to do; it changes nothing.
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => check.mutate()}
          disabled={check.isPending}
          className="rounded-md border border-line px-4 py-2 font-semibold disabled:opacity-50"
        >
          {check.isPending ? "Checking" : result ? "Check again" : "Check GitHub access"}
        </button>
        {result ? (
          <span className="text-sm text-ink-2">Checked at {clock(result.checked_at)}</span>
        ) : null}
      </div>
      {check.error ? <p className="text-sm text-warn">{check.error.message}</p> : null}
      <div role="status" aria-live="polite">
        {result ? (
          <div className="flex flex-col gap-2">
            <p className={`font-semibold ${result.ready ? "text-good" : "text-warn"}`}>
              {result.ready ? "All set: FirstPR can do all three." : "Something is missing."}
            </p>
            <ul className="flex flex-col gap-1 text-sm">
              {result.rights.map((right) => (
                <li key={right.key}>
                  <span className={right.ok ? "text-good" : "text-warn"}>{right.ok ? "Allowed" : "Missing"}:</span>{" "}
                  {right.label}
                  {right.detail ? <span className="block text-ink-2">{right.detail}</span> : null}
                </li>
              ))}
            </ul>
            {!result.ready ? (
              <p className="text-sm">
                {result.install_url ? (
                  <a href={result.install_url} className="font-semibold text-accent underline">
                    Install FirstPR on your account
                  </a>
                ) : (
                  <a href={result.settings_url} target="_blank" rel="noreferrer" className="font-semibold text-accent underline">
                    Open the app&apos;s settings on GitHub
                  </a>
                )}
                , then press Check again.
              </p>
            ) : null}
          </div>
        ) : null}
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ 2 to 4: the form

type Errors = Partial<Record<keyof SetupValues, string>>;

/** A labelled field with its hint and error right under it, tied together for screen readers. */
function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: React.ReactNode;
  error?: string;
  children: (ids: { id: string; describedBy: string | undefined; invalid: boolean }) => React.ReactNode;
}) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : "";
  const errorId = error ? `${id}-error` : "";
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="font-semibold">
        {label}
      </label>
      {children({ id, describedBy, invalid: Boolean(error) })}
      {hint ? (
        <p id={hintId} className="text-sm text-ink-2">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="text-sm font-semibold text-warn">
          {error}
        </p>
      ) : null}
    </div>
  );
}

/** Radio buttons as one group, with the error under the group. */
function Choice({
  legend,
  name,
  options,
  value,
  onChange,
  error,
}: {
  legend: string;
  name: keyof SetupValues;
  options: Record<string, string>;
  value: string;
  onChange: (value: string) => void;
  error?: string;
}) {
  const errorId = `${name}-error`;
  return (
    <fieldset className="flex flex-col gap-1" aria-describedby={error ? errorId : undefined}>
      <legend className="font-semibold">{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {Object.entries(options).map(([key, text]) => (
          <label
            key={key}
            className={`flex min-h-9 cursor-pointer items-center gap-2 rounded-md border px-3 text-sm has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-accent ${
              value === key ? "border-accent" : "border-line"
            }`}
          >
            <input
              type="radio"
              name={name}
              value={key}
              checked={value === key}
              onChange={() => onChange(key)}
              aria-invalid={Boolean(error) || undefined}
            />
            {text}
          </label>
        ))}
      </div>
      {error ? (
        <p id={errorId} className="text-sm font-semibold text-warn">
          {error}
        </p>
      ) : null}
    </fieldset>
  );
}

const INPUT =
  "min-h-10 rounded-md border bg-bg px-3 aria-[invalid=true]:border-warn border-line focus-visible:outline-2";

function Form({ data, next }: { data: SetupForm; next: string | null }) {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const [values, setValues] = useState<SetupValues>(() => ({
    ...data.values,
    // A first guess from the browser; the person can change it.
    system: data.values.system || guessSystem(typeof navigator === "undefined" ? "" : navigator.userAgent),
  }));
  const [errors, setErrors] = useState<Errors>({});
  const [note, setNote] = useState<NoteContent | null>(null);
  // What the server holds now, to say what a save changed.
  const [lastSaved, setLastSaved] = useState<SetupValues | null>(data.saved ? data.values : null);
  const suggested = data.choices.emails.map((e) => e.email);
  const [otherEmail, setOtherEmail] = useState(!suggested.includes(data.values.commit_email));
  const set = (key: keyof SetupValues, value: string) => {
    setValues((v) => ({ ...v, [key]: value }));
    // The old message no longer fits once the field changes.
    setErrors((e) => ({ ...e, [key]: undefined }));
  };

  const save = useMutation({
    mutationFn: (body: SetupValues) =>
      sendJson<SetupForm>("/api/v1/me/setup", "save your setup", { method: "PUT", json: body }),
    onSuccess: (saved) => {
      const changed = changedFields(lastSaved, saved.values);
      setLastSaved(saved.values);
      setErrors({});
      setNote({
        title: `Saved at ${clock(saved.updated_at ?? new Date())} · ${
          changed.length ? `${changed.length} ${changed.length === 1 ? "field" : "fields"} changed` : "nothing changed"
        }`,
        details: changed.length ? [changed.join(", ")] : ["Everything was already as you set it."],
      });
      queryClient.setQueryData(["setup"], saved);
    },
    onError: (error) => {
      if (error instanceof ApiError && error.code === "invalid") {
        setErrors((error.extra.fields as Errors) ?? {});
        setNote(null);
        // Take the keyboard to the first field that needs a fix, once the messages show.
        requestAnimationFrame(() => document.querySelector<HTMLElement>("[aria-invalid=true]")?.focus());
      }
    },
  });

  const example = branchName(values.branch_pattern, 123, "Fix a typo in the README", me?.handle ?? "you");
  const folderHint = data.choices.default_folders[values.system];
  const count = Object.values(errors).filter(Boolean).length;

  return (
    <form
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate(values);
      }}
      className="flex flex-col gap-6"
    >
      <section aria-labelledby="identity-title" className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5">
        <h2 id="identity-title" className="text-lg font-semibold">
          2. Commit identity
        </h2>
        <Field label="Name on your commits" error={errors.commit_name}>
          {({ id, describedBy, invalid }) => (
            <input
              id={id}
              value={values.commit_name}
              onChange={(e) => set("commit_name", e.target.value)}
              autoComplete="name"
              aria-describedby={describedBy}
              aria-invalid={invalid}
              className={INPUT}
            />
          )}
        </Field>
        <fieldset className="flex flex-col gap-2" aria-describedby={errors.commit_email ? "commit_email-error" : undefined}>
          <legend className="font-semibold">Email on your commits</legend>
          {data.choices.emails.map((choice) => (
            <label key={choice.email} className="flex items-start gap-2 text-sm">
              <input
                type="radio"
                name="commit_email"
                className="mt-1"
                checked={!otherEmail && values.commit_email === choice.email}
                onChange={() => {
                  setOtherEmail(false);
                  set("commit_email", choice.email);
                }}
              />
              <span>
                <span className="font-mono">{choice.email}</span>
                <span className="block text-ink-2">{choice.label}</span>
              </span>
            </label>
          ))}
          <label className="flex items-center gap-2 text-sm">
            <input type="radio" name="commit_email" checked={otherEmail} onChange={() => setOtherEmail(true)} />
            Another email
          </label>
          {otherEmail ? (
            <input
              aria-label="Another email"
              type="email"
              autoComplete="email"
              value={values.commit_email}
              onChange={(e) => set("commit_email", e.target.value)}
              aria-invalid={Boolean(errors.commit_email)}
              aria-describedby={errors.commit_email ? "commit_email-error" : undefined}
              className={INPUT}
            />
          ) : null}
          {errors.commit_email ? (
            <p id="commit_email-error" className="text-sm font-semibold text-warn">
              {errors.commit_email}
            </p>
          ) : null}
        </fieldset>
      </section>

      <section aria-labelledby="computer-title" className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5">
        <h2 id="computer-title" className="text-lg font-semibold">
          3. Your computer
        </h2>
        <Choice
          legend="System"
          name="system"
          options={data.choices.systems}
          value={values.system}
          onChange={(v) => set("system", v)}
          error={errors.system}
        />
        <Choice
          legend="How you clone repositories"
          name="clone_method"
          options={data.choices.clone_methods}
          value={values.clone_method}
          onChange={(v) => set("clone_method", v)}
          error={errors.clone_method}
        />
        <Field
          label="Projects folder"
          hint={
            folderHint ? (
              <>
                Where your code lives, for example <span className="font-mono">{folderHint}</span>.{" "}
                <button type="button" onClick={() => set("projects_folder", folderHint)} className="underline">
                  Use this
                </button>
              </>
            ) : (
              "Pick your system first."
            )
          }
          error={errors.projects_folder}
        >
          {({ id, describedBy, invalid }) => (
            <input
              id={id}
              value={values.projects_folder}
              onChange={(e) => set("projects_folder", e.target.value)}
              spellCheck={false}
              aria-describedby={describedBy}
              aria-invalid={invalid}
              className={`${INPUT} font-mono`}
            />
          )}
        </Field>
        <Field label="Editor" error={errors.editor}>
          {({ id, describedBy, invalid }) => (
            <select
              id={id}
              value={values.editor}
              onChange={(e) => set("editor", e.target.value)}
              aria-describedby={describedBy}
              aria-invalid={invalid}
              className={INPUT}
            >
              {!values.editor ? <option value="">Pick one</option> : null}
              {Object.entries(data.choices.editors).map(([key, text]) => (
                <option key={key} value={key}>
                  {text}
                </option>
              ))}
            </select>
          )}
        </Field>
      </section>

      <section aria-labelledby="start-title" className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5">
        <h2 id="start-title" className="text-lg font-semibold">
          4. Start working
        </h2>
        <Choice
          legend="When you press Start working"
          name="start_default"
          options={data.choices.start_defaults}
          value={values.start_default}
          onChange={(v) => set("start_default", v)}
          error={errors.start_default}
        />
        <Field
          label="Branch name pattern"
          hint={
            <>
              Use {"{number}"} (required), {"{title}"} and {"{login}"}. Example:{" "}
              <span className="font-mono text-ink">{example}</span>
            </>
          }
          error={errors.branch_pattern}
        >
          {({ id, describedBy, invalid }) => (
            <input
              id={id}
              value={values.branch_pattern}
              onChange={(e) => set("branch_pattern", e.target.value)}
              spellCheck={false}
              aria-describedby={describedBy}
              aria-invalid={invalid}
              className={`${INPUT} font-mono`}
            />
          )}
        </Field>
      </section>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={save.isPending}
          className="rounded-md bg-accent px-5 py-2 font-semibold text-accent-ink hover:opacity-90 disabled:opacity-50"
        >
          {save.isPending ? "Saving" : "Save"}
        </button>
        {next && lastSaved ? (
          <Link href={next} className="font-semibold text-accent underline">
            Back to where you were
          </Link>
        ) : null}
      </div>
      <div role="alert">
        {count ? (
          <p className="text-sm font-semibold text-warn">
            {count === 1 ? "One field needs" : `${count} fields need`} a fix. The message is next to each one.
          </p>
        ) : null}
      </div>
      {save.error && !(save.error instanceof ApiError && save.error.code === "invalid") ? (
        <p className="text-sm text-warn">{save.error.message}</p>
      ) : null}
      <ResultNote note={note} />
    </form>
  );
}
