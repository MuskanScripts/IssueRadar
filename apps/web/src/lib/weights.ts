// Weights are whole numbers 0-100; each counts for its share of the total.

export type WeightItem = { key: string; label: string };

/** Each weight as a whole percentage of the total. */
export function sharesOf(values: Record<string, number>): Record<string, number> {
  const total = Object.values(values).reduce((sum, v) => sum + v, 0);
  return Object.fromEntries(
    Object.entries(values).map(([key, v]) => [key, total ? Math.round((v / total) * 100) : 0]),
  );
}

/** "Stars gained 40%, forks gained 15%, ..." for a sentence. */
export function sharesText(items: WeightItem[], values: Record<string, number>): string {
  const share = sharesOf(values);
  return items.map((item, i) => `${i ? item.label.toLowerCase() : item.label} ${share[item.key]}%`).join(", ");
}
