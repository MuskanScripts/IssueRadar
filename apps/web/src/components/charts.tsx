"use client";

// Small charts for /radar and /insights. Each has a title, a one-line summary that
// screen readers get instead of the drawing, a hover value on every mark, and a
// "Show as a table" switch. One measure per chart: never two axes.

import { useState } from "react";

export type Row = { label: string; value: number | null; note?: string };

/** A chart's frame: title, summary, and the chart or its table. */
export function ChartFrame({
  id,
  title,
  summary,
  head,
  rows,
  children,
}: {
  id: string;
  title: string;
  summary: string;
  head: [string, ...string[]];
  rows: (string | number)[][];
  children: React.ReactNode;
}) {
  const [table, setTable] = useState(false);
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id={id} className="text-lg font-semibold">
          {title}
        </h2>
        <button type="button" onClick={() => setTable((t) => !t)} className="text-sm underline">
          {table ? "Show the chart" : "Show as a table"}
        </button>
      </div>
      <p className="text-sm text-ink-2">{summary}</p>
      {table ? (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-ink-2">
                {head.map((h) => (
                  <th key={h} className="py-1 pr-4 font-normal">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={String(row[0])} className="border-t border-line">
                  {row.map((cell, i) => (
                    <td key={i} className={`py-1 pr-4 ${i ? "tabular-nums" : ""}`}>
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div aria-hidden="true">{children}</div>
      )}
    </section>
  );
}

/** Vertical bars, one per row, from a zero baseline; the hover tip shows the row's note. */
export function Columns({ rows, short }: { rows: Row[]; short?: (row: Row) => string }) {
  const [hover, setHover] = useState<number | null>(null);
  const most = Math.max(0, ...rows.map((r) => r.value ?? 0));
  return (
    <div className="flex flex-col gap-1">
      <div className="relative flex h-40 items-end gap-[2px] border-b border-line pt-4">
        <span className="absolute left-0 top-0 text-xs text-ink-2">{most}</span>
        {rows.map((row, i) => {
          const value = row.value ?? 0;
          const height = most && value ? Math.max(value / most, 0.04) : 0;
          return (
            <div
              key={row.label}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              className="relative flex h-full flex-1 items-end justify-center"
            >
              <div
                className={`w-full max-w-8 rounded-t ${hover === i ? "bg-ink" : "bg-accent"}`}
                style={{ height: `${height * 100}%` }}
              />
              {hover === i ? (
                <div className="pointer-events-none absolute bottom-full z-10 mb-1 whitespace-nowrap rounded-md border border-line bg-surface px-2 py-1 text-xs shadow">
                  {row.label}: <span className="font-semibold tabular-nums">{row.value ?? "-"}</span>
                  {row.note ? <span className="text-ink-2"> · {row.note}</span> : null}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
      <div className="flex gap-[2px] text-[11px] text-ink-2">
        {rows.map((row) => (
          <span key={row.label} className="flex-1 truncate text-center">
            {short ? short(row) : row.label}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Horizontal bars with the value at the end; rows without a value say why instead. */
export function Bars({ rows, format = String }: { rows: Row[]; format?: (value: number) => string }) {
  const most = Math.max(0, ...rows.map((r) => r.value ?? 0));
  return (
    <ul className="flex flex-col gap-2">
      {rows.map((row) => (
        <li key={row.label} className="grid grid-cols-[minmax(0,10rem)_1fr] items-center gap-3 text-sm">
          <span className="truncate font-mono" title={row.label}>
            {row.label}
          </span>
          {row.value === null ? (
            <span className="text-ink-2">{row.note ?? "Not enough data"}</span>
          ) : (
            <span className="flex items-center gap-2" title={`${row.label}: ${format(row.value)}`}>
              <span
                className="h-3 rounded-r bg-accent"
                style={{ width: `${most ? Math.max((row.value / most) * 100, 2) : 0}%`, maxWidth: "calc(100% - 4rem)" }}
              />
              <span className="tabular-nums">{format(row.value)}</span>
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}
