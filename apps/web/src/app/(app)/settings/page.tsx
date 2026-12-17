"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useSaveTheme, type ThemeChoice } from "@/components/theme-switch";
import { getJson, sendJson, type EmailSettings } from "@/lib/api";
import { useMe } from "../auth-gate";
import { PreferencesForm } from "./preferences-form";

const THEMES: { value: ThemeChoice; label: string; hint: string }[] = [
  { value: "system", label: "Same as this device", hint: "Follows your system setting." },
  { value: "dark", label: "Dark", hint: "Violet on near-black." },
  { value: "light", label: "Light", hint: "Violet on white." },
];

function ThemeSection() {
  const { data: me } = useMe();
  const save = useSaveTheme();
  if (!me) return null;
  const current: ThemeChoice = me.theme ?? "system";
  return (
    <section className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <fieldset className="flex flex-col gap-3">
        <legend className="mb-1 font-semibold">Theme</legend>
        <p className="text-sm text-ink-2">
          Saved to your account, so it follows you to every device you sign in on.
        </p>
        {THEMES.map((option) => (
          <label key={option.value} className="flex items-start gap-3">
            <input
              type="radio"
              name="theme"
              value={option.value}
              checked={current === option.value}
              onChange={() => save.mutate(option.value)}
              className="mt-1 accent-[var(--accent)]"
            />
            <span>
              <span className="block font-semibold">{option.label}</span>
              <span className="text-sm text-ink-2">{option.hint}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <p aria-live="polite" className="text-sm text-ink-2">
        {save.isSuccess ? "Saved." : ""}
      </p>
      {save.error ? <p className="text-sm text-warn">{save.error.message}</p> : null}
    </section>
  );
}

export default function SettingsPage() {
  const queryClient = useQueryClient();
  const { data, error } = useQuery({
    queryKey: ["email-settings"],
    queryFn: () => getJson<EmailSettings>("/api/v1/me/email", "your email settings"),
  });
  const save = useMutation({
    mutationFn: (body: { enabled: boolean; digest: boolean }) =>
      sendJson<EmailSettings>("/api/v1/me/email", "save", { method: "PUT", json: body }),
    // Show the new state at once; go back to the old one if saving fails.
    onMutate: (body) => {
      const before = queryClient.getQueryData<EmailSettings>(["email-settings"]);
      if (before) queryClient.setQueryData(["email-settings"], { ...before, ...body });
      return { before };
    },
    onError: (_error, _body, context) => {
      if (context?.before) queryClient.setQueryData(["email-settings"], context.before);
    },
    onSuccess: (fresh) => queryClient.setQueryData(["email-settings"], fresh),
  });

  if (error) return <p className="text-warn">{error.message}</p>;
  if (!data) return <p className="text-ink-2">Loading</p>;
  return (
    <main className="flex flex-col gap-5">
      <h1 className="text-3xl font-bold">Settings</h1>
      <ThemeSection />
      <section className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
        <h2 className="font-semibold">Email</h2>
        <p className="text-sm text-ink-2">
          {data.address
            ? `Emails go to ${data.address}, the primary email on your GitHub account.`
            : "GitHub did not share an email address, so FirstPR cannot email you."}
          {!data.sending ? " Email is not set up on this server yet, so nothing is sent for now." : ""}
        </p>
        <label className="flex items-start gap-3">
          <input
            type="checkbox"
            checked={data.enabled}
            onChange={(e) => save.mutate({ enabled: e.target.checked, digest: data.digest })}
            className="mt-1 accent-[var(--accent)]"
          />
          <span>
            <span className="block font-semibold">Send me email</span>
            <span className="text-sm text-ink-2">
              When a pull request is merged, a maintainer asks for changes, or a workspace has a
              problem. Off means no email at all.
            </span>
          </span>
        </label>
        <label className={`flex items-start gap-3 ${data.enabled ? "" : "opacity-50"}`}>
          <input
            type="checkbox"
            checked={data.digest}
            disabled={!data.enabled}
            onChange={(e) => save.mutate({ enabled: data.enabled, digest: e.target.checked })}
            className="mt-1 accent-[var(--accent)]"
          />
          <span>
            <span className="block font-semibold">Daily digest</span>
            <span className="text-sm text-ink-2">
              At 8 in the morning your time, everything else that changed. Only on days when
              something did.
            </span>
          </span>
        </label>
        {save.error ? <p className="text-sm text-warn">{save.error.message}</p> : null}
      </section>
      <PreferencesForm />
      <section className="rounded-lg border border-line bg-surface p-5">
        <h2 className="mb-1 font-semibold">Get ready to contribute</h2>
        <p className="mb-1 text-sm text-ink-2">
          GitHub access, the name and email on your commits, your computer, and what Start working does.
        </p>
        <Link href="/setup" className="underline">
          Open your setup
        </Link>
      </section>
      <section className="rounded-lg border border-line bg-surface p-5">
        <h2 className="mb-1 font-semibold">Level, skills and starter packs</h2>
        <Link href="/onboarding" className="underline">
          Change them
        </Link>
      </section>
    </main>
  );
}
