// The two themes: the same colours named in both, and every pair readable.

import { readFileSync } from "node:fs";

import { describe, expect, test } from "vitest";

const css = readFileSync("src/theme.css", "utf-8");
const root = css.slice(css.indexOf(":root {"), css.indexOf("@theme"));
const at = root.indexOf("@variant dark");

/** Every colour in each token: one, or each stop of a gradient. */
function tokens(block: string): Record<string, string[]> {
  return Object.fromEntries(
    [...block.matchAll(/--([a-z-]+):\s*([^;]+);/g)].map(([, name, value]) => [
      name,
      value!.match(/#[0-9a-f]{6}/g) ?? [],
    ]),
  );
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((from) => {
    const part = Number.parseInt(hex.slice(from, from + 2), 16) / 255;
    return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
  }) as [number, number, number];
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** The worst contrast between any colour of one token and any colour of the other. */
function contrast(text: string[], under: string[]): number {
  expect(text.length * under.length).toBeGreaterThan(0);
  return Math.min(
    ...text.flatMap((one) =>
      under.map((other) => {
        const [dark, light] = [luminance(one), luminance(other)].toSorted((a, b) => a - b) as [number, number];
        return (light + 0.05) / (dark + 0.05);
      }),
    ),
  );
}

const themes = { light: tokens(root.slice(0, at)), dark: tokens(root.slice(at)) };

test("both themes name the same colours", () => {
  expect(Object.keys(themes.dark)).toEqual(Object.keys(themes.light));
});

describe.each(["light", "dark"] as const)("%s", (name) => {
  const theme = themes[name];
  const surfaces = ["background", "page-fill", "card", "card-fill", "nav-fill"];
  const texts = ["foreground", "heading-fill", "muted-foreground", "primary", "good", "warning", "destructive"];

  test.each(texts.flatMap((text) => surfaces.map((under) => [text, under] as const)))(
    "%s on %s is 4.5:1",
    (text, under) => {
      expect(contrast(theme[text]!, theme[under]!)).toBeGreaterThanOrEqual(4.5);
    },
  );

  test.each([
    ["primary-foreground", "primary"],
    ["primary-foreground", "primary-fill"],
    ["bubble-foreground", "bubble"],
    ["foreground", "muted"],
    ["muted-foreground", "muted"],
  ] as const)("%s on %s is 4.5:1", (text, under) => {
    expect(contrast(theme[text]!, theme[under]!)).toBeGreaterThanOrEqual(4.5);
  });

  test.each(surfaces)("a control's edge on %s is 3:1", (under) => {
    expect(contrast(theme["input"]!, theme[under]!)).toBeGreaterThanOrEqual(3);
  });
});
