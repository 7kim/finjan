// A phone for the browser tests: signed in to a hub with a simulated machine (tests/phone_hub.py).

import { type APIRequestContext, expect, type Page, test as base } from "@playwright/test";

export const IPHONE = { "X-Forwarded-For": "100.101.102.103" }; // a phone on the tailnet
export const HOME_WIFI = { "X-Forwarded-For": "192.168.1.20" }; // Tailscale is off
const WIDTHS = [320, 390, 440];

// Each test fails on any error on the page, and on anything loaded from elsewhere.
export const test = base.extend<{ noTrouble: void }>({
  noTrouble: [
    async ({ page, context, baseURL }, use) => {
      await context.setExtraHTTPHeaders(IPHONE);
      const trouble: string[] = [];
      page.on("pageerror", (error) => trouble.push(error.message));
      page.on("request", (request) => {
        if (!request.url().startsWith(`${baseURL}/`)) trouble.push(`outside: ${request.url()}`);
      });
      page.on("response", (response) => {
        // Asking who an unknown phone is, a wrong code and no Tailscale are answers, not trouble.
        // So are a brew the hub refuses, and a recipe outside the machine's limits.
        const expected =
          response.url().endsWith("/api/v1/phone/brews") ||
          response.url().endsWith("/api/v1/phone/chat") || // no AI
          (response.url().includes("/made-recipes") && response.status() === 422) ||
          (response.url().includes("/api/v1/phone") && response.status() < 404);
        if (response.status() >= 400 && !expected) {
          trouble.push(`${response.status()} ${response.url()}`);
        }
      });
      await use();
      expect(trouble).toEqual([]);
    },
    { auto: true },
  ],
});

/** A sign-in code, made as the Pi makes it. */
async function makeCode(request: APIRequestContext): Promise<string> {
  const answer = await request.post("/api/v1/phones/sign-in-codes", {
    headers: { "Finjan-Surface": "pi" },
    data: { profile: "hakim" },
  });
  expect(answer.ok()).toBe(true);
  return ((await answer.json()) as { code: string }).code;
}

export async function signIn(page: Page, request: APIRequestContext) {
  await page.goto("/next/");
  await page.getByLabel("Code from the Pi").fill(await makeCode(request));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Hello, Hakim" })).toBeVisible();
}

/** At every iPhone width: no sideways scrolling, and controls big enough to tap. */
export async function expectToFit(page: Page) {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 844 });
    const found = await page.evaluate(() => ({
      wide: [document.documentElement, ...document.querySelectorAll("*")]
        // A long text in its own field scrolls there, and some words are only for a screen reader.
        .filter((one) => one.tagName !== "INPUT" && !one.classList.contains("sr-only") && one.scrollWidth > one.clientWidth && getComputedStyle(one).overflowX !== "visible")
        .map((one) => one.outerHTML.slice(0, 80)),
      page: document.documentElement.scrollWidth - innerWidth,
      small: [...document.querySelectorAll("a, button, input, select")]
        .filter((one) => one.checkVisibility())
        .filter((one) => {
          const { width: across, height } = one.getBoundingClientRect();
          return across < 48 || height < 48;
        })
        .map((one) => one.outerHTML.slice(0, 80)),
    }));
    expect(found, `at ${width} px`).toEqual({ wide: [], page: 0, small: [] });
  }
}

export { expect, type Page };
