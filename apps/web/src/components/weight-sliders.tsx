"use client";

import { useId } from "react";
import { sharesOf, type WeightItem } from "@/lib/weights";

/** One slider per weight (0-100). Each shows its share of the total, which is what counts. */
export function WeightSliders({
  items,
  values,
  defaults,
  onChange,
}: {
  items: WeightItem[];
  values: Record<string, number>;
  defaults: Record<string, number>;
  onChange: (next: Record<string, number>) => void;
}) {
  const id = useId();
  const share = sharesOf(values);
  const allZero = Object.values(values).every((v) => v === 0);
  return (
    <div className="flex flex-col gap-3">
      {items.map((item) => {
        const value = values[item.key] ?? 0;
        const inputId = `${id}-${item.key}`;
        return (
          <div key={item.key} className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 sm:grid-cols-[14rem_1fr_6rem]">
            <label htmlFor={inputId} className="text-sm font-semibold">
              {item.label}
            </label>
            <input
              id={inputId}
              type="range"
              min={0}
              max={100}
              step={5}
              value={value}
              aria-valuetext={`${value}, counts for ${share[item.key]}%`}
              onChange={(e) => onChange({ ...values, [item.key]: Number(e.target.value) })}
              className="col-span-2 row-start-2 w-full accent-[var(--accent)] sm:col-span-1 sm:row-start-auto"
            />
            <span className="text-right text-sm tabular-nums text-ink-2">
              {share[item.key]}%
              {value !== defaults[item.key] ? <span className="sr-only"> (changed)</span> : null}
            </span>
          </div>
        );
      })}
      {allZero ? <p className="text-sm text-warn">Give at least one weight more than 0.</p> : null}
    </div>
  );
}
