// The phone app in the iPhone's browser, on a hub with a simulated machine (tests/phone_hub.py).

import { type APIRequestContext, expect, type Page, test as base } from "@playwright/test";

const IPHONE = { "X-Forwarded-For": "100.101.102.103" }; // a phone on the tailnet
const HOME_WIFI = { "X-Forwarded-For": "192.168.1.20" }; // Tailscale is off
const WIDTHS = [320, 390, 440];
const TABS = {
  en: ["Brew", "Recipes", "Gahwaji", "My cups", "Machine"],
  ar: ["التحضير", "الوصفات", "قهوجي", "أكوابي", "الآلة"],
};

// Each test fails on any error on the page, and on anything loaded from elsewhere.
const test = base.extend<{ noTrouble: void }>({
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
        const expected = response.url().includes("/api/v1/phone") && response.status() < 404;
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

async function signIn(page: Page, request: APIRequestContext) {
  await page.goto("/next/");
  await page.getByLabel("Code from the Pi").fill(await makeCode(request));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Hello, Hakim" })).toBeVisible();
}

/** At every iPhone width: no sideways scrolling, and controls big enough to tap. */
async function expectToFit(page: Page) {
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: 844 });
    const found = await page.evaluate(() => ({
      wide: [document.documentElement, ...document.querySelectorAll("*")]
        .filter((one) => one.scrollWidth > one.clientWidth && getComputedStyle(one).overflowX !== "visible")
        .map((one) => one.outerHTML.slice(0, 80)),
      page: document.documentElement.scrollWidth - innerWidth,
      small: [...document.querySelectorAll("a, button, input")]
        .filter((one) => {
          const { width: across, height } = one.getBoundingClientRect();
          return across < 48 || height < 48;
        })
        .map((one) => one.outerHTML.slice(0, 80)),
    }));
    expect(found, `at ${width} px`).toEqual({ wide: [], page: 0, small: [] });
  }
}

for (const colorScheme of ["light", "dark"] as const) {
  test(`sign in and open each tab in both languages, ${colorScheme}`, async ({ page, request }) => {
    const fonts = new Set<string>();
    page.on("response", (response) => {
      if (response.ok() && response.url().endsWith(".woff2")) fonts.add(response.url());
    });
    await page.emulateMedia({ colorScheme });
    await page.goto("/next/");
    await expect(page.getByRole("heading", { name: "Sign in this phone" })).toBeVisible();
    await expectToFit(page);
    await signIn(page, request);
    await expect(page.getByText("The machine is free.")).toBeVisible();
    await expect(page.locator("html")).toHaveCSS(
      "background-color",
      colorScheme === "light" ? "rgb(243, 230, 210)" : "rgb(27, 20, 16)",
    );

    for (const lang of ["en", "ar"] as const) {
      await expect(page.locator("html")).toHaveAttribute("dir", lang === "en" ? "ltr" : "rtl");
      for (const tab of TABS[lang]) {
        await page.getByRole("link", { name: tab, exact: true }).click();
        await expect(page.locator("a[aria-current=page]")).toHaveText(tab);
        if (tab !== TABS[lang][0]) await expect(page.getByRole("heading", { level: 1 })).toHaveText(tab);
        await expectToFit(page);
      }
      // The Machine tab is open: Settings holds the language.
      await page.getByRole("link", { name: lang === "en" ? "Settings" : "الإعدادات" }).click();
      await expectToFit(page);
      // Every page behind Settings.
      for (const at of ["saver", "guests", "rinse", "decaf", "memory", "ai", "connect", "people", "people/hakim"]) {
        await page.goto(`/next/#machine/settings/${at}`);
        await expect(page.getByRole("button", { name: lang === "en" ? "Back" : "رجوع" })).toBeVisible();
        await page.waitForLoadState("networkidle");
        await expectToFit(page);
      }
      await page.goto("/next/#machine/settings/language");
      const saved = page.waitForResponse((response) => response.url().endsWith("/language"));
      await page.getByRole("radio", { name: lang === "en" ? "العربية" : "English" }).click();
      expect((await saved).ok()).toBe(true);
    }
    // Two fonts for each language, all from the hub.
    await expect.poll(() => fonts.size).toBe(4);
  });
}

test("the back gesture goes back inside the app", async ({ page, request }) => {
  await signIn(page, request);
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Hello, Hakim" })).toBeVisible();
  await page.getByRole("link", { name: "Machine" }).click();
  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page.getByRole("heading", { name: "Machine" })).toBeVisible();
});

test("Back on a page opened by its own link stays in the app", async ({ page, request }) => {
  await signIn(page, request);
  await page.goto("/app/");
  await page.goto("/next/#machine/settings");
  // Even after a move and the back gesture, which leave pages after this one in the history.
  await page.getByRole("link", { name: "Recipes" }).click();
  await expect(page.getByRole("heading", { name: "Recipes" })).toBeVisible();
  await page.goBack();
  await page.getByRole("button", { name: "Back" }).click();
  await expect(page.getByRole("heading", { name: "Machine" })).toBeVisible();
  expect(new URL(page.url()).pathname).toBe("/next/");
});

test("Back from a page two steps in goes one step at a time, in the app", async ({ page, request }) => {
  await signIn(page, request);
  await page.goto("/app/");
  await page.goto("/next/#machine/settings/rinse");
  for (const title of ["Settings", "Machine"]) {
    await page.getByRole("button", { name: "Back" }).click();
    await expect(page.getByRole("heading", { name: title })).toBeVisible();
  }
  expect(new URL(page.url()).pathname).toBe("/next/");
});

test("one sign-in works for both apps, and signing out ends it", async ({ page, request }) => {
  await signIn(page, request);
  await page.goto("/app/");
  await expect(page.getByRole("heading", { name: "Hello, Hakim" })).toBeVisible();
  await page.goto("/next/#machine/settings/people");
  await page.getByRole("button", { name: "Sign out of this phone" }).click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in this phone" })).toBeVisible();
  await page.goto("/app/");
  await expect(page.getByRole("heading", { name: "Sign in this phone" })).toBeVisible();
});

test("each setting changes and reads back, and says when the hub can't be reached", async ({
  page,
  request,
  context,
}) => {
  await signIn(page, request);
  // The other browser's run left its choices on the hub, and picking the same again saves nothing.
  const pi = { headers: { "Finjan-Surface": "pi" } };
  const phone = { headers: { "Finjan-Surface": "iphone" } };
  for (const answer of [
    await request.put("/api/v1/screensaver", { ...pi, data: { mode: "both", profile_id: "hakim" } }),
    await request.put("/api/v1/profiles/hakim/filter-rinse", { ...pi, data: { ml: null } }),
    await request.put("/api/v1/profiles/hakim/caffeine-cut-off", { ...pi, data: { hour: null } }),
    await request.delete("/api/v1/profiles/hakim/guest-menu/r-1", pi),
    await page.request.delete("/api/v1/phone/ai/gemini", phone),
  ]) {
    expect(answer.ok(), `${answer.status()} ${answer.url()}`).toBe(true);
  }
  await page.reload();
  const row = (name: string | RegExp) => page.getByRole("link", { name });
  const openSettings = () => page.goto("/next/#machine/settings");
  /** Pick an option on the page behind a line, then read it back on a fresh start of the app. */
  async function pick(line: string, option: string, shown = option, done = /^Saved\./) {
    await openSettings();
    await row(line).click();
    await page.getByRole("radio", { name: option, exact: true }).click();
    await expect(page.getByText(done)).toBeVisible();
    await openSettings();
    await page.reload();
    await expect(row(`${line} ${shown}`)).toBeVisible();
  }
  await pick("Screensaver coffees", "Our bag only");
  await pick("Filter rinse", "60 ml");
  await pick("Suggest decaf after", "16:00");

  await row("Guest menu").click();
  await page.getByRole("switch", { name: "House omni" }).click();
  await expect(page.getByText("1 of 6 on the guest menu")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("switch", { name: "House omni" })).toBeChecked();

  // The made-up AI takes any key but a few.
  await openSettings();
  await row("AI for the house").click();
  await page.getByLabel("API key").fill("fake-key");
  await page.getByRole("button", { name: "Test and save" }).click();
  await expect(page.getByText("The key works and is saved.")).toBeVisible();
  await openSettings();
  await page.reload();
  await expect(row("AI for the house Gemini")).toBeVisible();

  await row("Connect Claude").click();
  await page.getByRole("button", { name: "Connect a computer" }).click();
  await expect(page.getByText(/\/connect \| bash -s /)).toBeVisible();
  await expectToFit(page);

  await openSettings();
  await row("People, phones, xBloom").click();
  await row("Hakim Login saved").click();
  await page.getByLabel("xBloom email").fill("hakim@example.invalid");
  await page.getByLabel("xBloom password").fill("fake-xbloom-pass-0001");
  await page.getByRole("button", { name: "Save and sync" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();

  await page.goto("/next/#machine/settings/rinse");
  await context.setOffline(true);
  await page.getByRole("radio", { name: "75 ml" }).click();
  await expect(page.getByText("Finjan couldn't save that. Try again.")).toBeVisible();
  await expect(page.getByRole("radio", { name: "60 ml" })).toBeChecked();
  await context.setOffline(false);
});

test("with Tailscale off the app says to turn it on", async ({ page, context }) => {
  await context.setExtraHTTPHeaders(HOME_WIFI);
  await page.goto("/next/");
  await expect(page.getByRole("heading", { name: "Turn on Tailscale" })).toBeVisible();
  await expectToFit(page);
  await context.setExtraHTTPHeaders(IPHONE);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { name: "Sign in this phone" })).toBeVisible();
});
