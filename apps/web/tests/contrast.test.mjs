// Every text colour the site uses must reach 4.5:1 against the background it sits on,
// in both themes (WCAG 2.2 AA for normal text). The colours are read from globals.css,
// so changing the palette there is enough to re-check it: `npm test`.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const css = readFileSync(new URL("../src/app/globals.css", import.meta.url), "utf8");

/** The custom properties in the first block whose selector is exactly `selector`. */
function block(selector) {
  const start = css.indexOf(`${selector} {`);
  assert.notEqual(start, -1, `globals.css has no "${selector} {" block`);
  const body = css.slice(start, css.indexOf("}", start));
  return Object.fromEntries(
    [...body.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)].map(([, name, hex]) => [name, hex]),
  );
}

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

function luminance(color) {
  const [r, g, b] = color.map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function ratio(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** `top` at `alpha` over `under`, as Tailwind's bg-accent/10 paints it. */
const mix = (top, under, alpha) => top.map((v, i) => Math.round(v * alpha + under[i] * (1 - alpha)));

// [text, background] pairs as they appear in the pages.
const TEXT = ["ink", "ink-2", "accent", "good", "warn"];
const PAIRS = [
  ...TEXT.flatMap((text) => [
    [text, "bg"],
    [text, "surface"],
  ]),
  ["accent-ink", "accent"],
];

const THEMES = {
  light: block(":root"),
  dark: block(':root[data-theme="dark"]'),
  "dark (system)": block(':root:not([data-theme="light"])'),
};

for (const [theme, colors] of Object.entries(THEMES)) {
  test(`${theme}: text reaches 4.5:1`, () => {
    const low = [];
    for (const [text, background] of PAIRS) {
      const value = ratio(rgb(colors[text]), rgb(colors[background]));
      if (value < 4.5) low.push(`${text} on ${background}: ${value.toFixed(2)}`);
    }
    // Badges: accent text on a 10% accent tint over the surface.
    const tint = mix(rgb(colors.accent), rgb(colors.surface), 0.1);
    const badge = ratio(rgb(colors.accent), tint);
    if (badge < 4.5) low.push(`accent on accent/10: ${badge.toFixed(2)}`);
    assert.deepEqual(low, []);
  });
}

for (const [theme, colors] of Object.entries(THEMES)) {
  // Radar dots are graphics, so they need 3:1: amber on the radar, and amber against the dark dot it rings.
  test(`${theme}: radar dots reach 3:1`, () => {
    assert.ok(ratio(rgb(colors.amber), rgb(colors.surface)) >= 3, "amber on surface");
    assert.ok(ratio(rgb(colors.amber), rgb(colors["radar-dark"])) >= 3, "amber on the dark dot");
  });
}

test("the system dark theme and the picked dark theme are the same colours", () => {
  assert.deepEqual(THEMES["dark (system)"], THEMES.dark);
});

test("the preview images use the dark theme's colours", () => {
  const brand = readFileSync(new URL("../src/lib/brand.ts", import.meta.url), "utf8");
  const dark = THEMES.dark;
  const names = { bg: "bg", ink: "ink", ink2: "ink-2", accent: "accent", good: "good" };
  for (const [key, cssName] of Object.entries(names)) {
    const match = brand.match(new RegExp(`${key}: "(#[0-9a-fA-F]{6})"`));
    assert.ok(match, `lib/brand.ts has no ${key}`);
    assert.equal(match[1].toLowerCase(), dark[cssName].toLowerCase(), `${key} differs from --${cssName}`);
  }
});
