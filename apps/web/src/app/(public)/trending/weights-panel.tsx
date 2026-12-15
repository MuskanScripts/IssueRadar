"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { WeightSliders } from "@/components/weight-sliders";
import { sendJson, type Preferences } from "@/lib/api";
import type { TrendingRepos, TrendingWeights } from "@/lib/public";
import { WEIGHT_ITEMS, WEIGHT_PARAMS, sameWeights, setWeights } from "./weights";

// Set by "Back to defaults", so a signed-in user's saved weights are not put back.
const DEFAULT_MARK = "weights";

/** What own weights did to the list, said plainly. */
function versusNote(data: TrendingRepos): string | null {
  if (!data.custom) return null;
  if (!data.weights_applied) {
    return "Your weights are used from the next hourly update. Until then this is the default order.";
  }
  const v = data.versus_default;
  if (!v || (!v.moved && !v.entered)) return "With your weights the order is the same as the default.";
  const parts = [v.moved ? `${v.moved} moved` : null, v.entered ? `${v.entered} new in the list` : null];
  return `With your weights: ${parts.filter(Boolean).join(", ")}, compared with the default order.`;
}

export function WeightsPanel({ data }: { data: TrendingRepos }) {
  const router = useRouter();
  const search = useSearchParams();
  const [draft, setDraft] = useState<TrendingWeights>(data.weights);
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [saveNote, setSaveNote] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const defaults = data.default_weights;
  const urlHasWeights = Object.values(WEIGHT_PARAMS).some((name) => search.has(name));
  const chosenDefaults = search.get(DEFAULT_MARK) === "default";

  // Signed in: read the saved weights, and open with them when the URL names none.
  useEffect(() => {
    let cancelled = false;
    fetch("/api/v1/me/preferences", { cache: "no-store", credentials: "same-origin" })
      .then((resp) => (resp.ok ? (resp.json() as Promise<Preferences>) : null))
      .then((saved) => {
        if (cancelled || !saved) return;
        setPrefs(saved);
        if (!urlHasWeights && !chosenDefaults && !sameWeights(saved.trending, defaults)) {
          go(saved.trending, true);
        }
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
    // Once per page load: later changes come from this panel itself.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function go(weights: TrendingWeights, replace = false) {
    const params = new URLSearchParams(search.toString());
    params.delete(DEFAULT_MARK);
    setWeights(params, weights, defaults);
    // Back to defaults while weights are saved: say so in the URL, or they come back.
    if (sameWeights(weights, defaults) && prefs && !sameWeights(prefs.trending, defaults)) {
      params.set(DEFAULT_MARK, "default");
    }
    const query = params.toString();
    const url = query ? `/trending?${query}` : "/trending";
    setSaveNote(null);
    if (replace) router.replace(url, { scroll: false });
    else router.push(url, { scroll: false });
  }

  async function save() {
    if (!prefs) return;
    setSaving(true);
    try {
      const fresh = await sendJson<Preferences>("/api/v1/me/preferences", "save your weights", {
        method: "PUT",
        json: {
          trending: draft,
          ranking: prefs.ranking,
          kinds: prefs.kinds,
          min_health: prefs.min_health,
          sizes: prefs.sizes,
          skip_discussion_first: prefs.skip_discussion_first,
        },
      });
      setPrefs(fresh);
      setSaveNote("Saved. When you are signed in, Trending opens with these weights.");
    } catch (error) {
      setSaveNote(error instanceof Error ? error.message : "Could not save your weights.");
    } finally {
      setSaving(false);
    }
  }

  const allZero = WEIGHT_ITEMS.every(({ key }) => draft[key] === 0);
  const changed = !sameWeights(draft, data.weights);
  const atDefaults = sameWeights(draft, defaults) && !data.custom;
  const alreadySaved = prefs !== null && sameWeights(prefs.trending, draft);
  const note = versusNote(data);

  return (
    <details open={data.custom || undefined} className="rounded-lg border border-line bg-surface p-4">
      <summary className="cursor-pointer font-semibold">
        Change how repos are ranked{data.custom ? " (your weights)" : ""}
      </summary>
      <div className="mt-4 flex flex-col gap-4">
        <p className="text-sm text-ink-2">
          Each slider sets how much one signal counts. The percentage is its share of the total.
          {prefs ? "" : " Your weights stay in the link, so you can share or bookmark this list."}
        </p>
        <WeightSliders
          items={WEIGHT_ITEMS}
          values={draft}
          defaults={defaults}
          onChange={(next) => setDraft(next as TrendingWeights)}
        />
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => go(draft)}
            disabled={!changed || allZero}
            className="rounded-md bg-accent px-4 py-2 font-semibold text-accent-ink disabled:opacity-50"
          >
            Apply
          </button>
          <button
            type="button"
            onClick={() => {
              setDraft(defaults);
              go(defaults);
            }}
            disabled={atDefaults}
            className="rounded-md border border-line px-4 py-2 font-semibold disabled:opacity-50"
          >
            Back to defaults
          </button>
          {prefs ? (
            <button
              type="button"
              onClick={save}
              disabled={saving || allZero || alreadySaved}
              className="rounded-md border border-accent px-4 py-2 font-semibold text-accent disabled:opacity-50"
            >
              {alreadySaved ? "Saved as your default" : saving ? "Saving" : "Save as my default"}
            </button>
          ) : null}
        </div>
        <div role="status" aria-live="polite" className="flex flex-col gap-1 text-sm">
          {note ? <p>{note}</p> : null}
          {saveNote ? <p>{saveNote}</p> : null}
        </div>
      </div>
    </details>
  );
}
