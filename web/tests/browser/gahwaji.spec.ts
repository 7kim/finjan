// The Gahwaji tab on the simulated machine, with a fake AI (#259). A question that is a tool call
// as JSON makes that AI ask for a card (tests/fake_hub.py).

import { expect, expectToFit, type Page, signIn, test } from "./phone";

const PI = { "Finjan-Surface": "pi" };
const IPHONE = { "Finjan-Surface": "iphone" };
const AI = "/api/v1/phone/ai/gemini";
const tap = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();
const title = (page: Page, name: string) => page.getByRole("heading", { level: 1, name });
const settle = (page: Page) => page.waitForTimeout(750); // sooner, it is taken for a double tap

async function say(page: Page, text: string) {
  await page.getByRole("textbox", { name: "Ask Gahwaji" }).fill(text);
  await tap(page, "Send");
}

const BAG = JSON.stringify({
  tool: "add_beans",
  given: { bag: { name: "Yemen Haraaz", weight_g: 250, roast_date: "2026-12-20", origin: "Yemen" } },
});

test.beforeEach(async ({ page, request }) => {
  expect((await request.post("/test/machine", { data: {} })).ok()).toBe(true);
  for (const [path, data] of [
    ["usual", { recipe_id: "r-1" }],
    ["language", { language: "en" }],
    ["filter-rinse", { ml: null }],
    ["caffeine-cut-off", { hour: null }],
  ] as const) {
    const answer = await request.put(`/api/v1/profiles/hakim/${path}`, { headers: PI, data });
    expect(answer.ok(), path).toBe(true);
  }
  await signIn(page, request);
  const key = await page.request.put(AI, { headers: IPHONE, data: { key: "fake-key" } });
  expect(key.ok()).toBe(true);
  await page.getByRole("link", { name: "Gahwaji" }).click();
  await expect(page.getByRole("heading", { name: "What are you in the mood for?" })).toBeVisible();
});

test.afterEach(async ({ page }) => {
  await page.request.delete(AI, { headers: IPHONE });
  await page.request.delete("/api/v1/phone/dial-in", { headers: IPHONE });
});

test("answers a question in both directions, and starts over", async ({ page }) => {
  await expectToFit(page);
  await say(page, "ما الفرق بين V60 و Kalita؟");
  const asked = page.getByText("ما الفرق بين V60 و Kalita؟", { exact: true });
  await expect(asked).toHaveCSS("direction", "rtl");
  await expect(page.getByText(/^Heard:/)).toHaveCSS("direction", "ltr");
  await expectToFit(page);
  await page.getByRole("link", { name: "Recipes" }).click();
  await page.getByRole("link", { name: "Gahwaji" }).click();
  await expect(asked).toBeVisible(); // another tab doesn't lose it
  await tap(page, "New chat");
  await expect(asked).toHaveCount(0);
});

test("brews from a card's Confirm, and comes back to the chat", async ({ page }) => {
  await tap(page, "Make my coffee");
  await expect(page.getByText("Brew one cup")).toBeVisible();
  await expect(page.getByText("Confirm that these are in place")).toBeVisible();
  await expectToFit(page);
  await settle(page);
  await tap(page, "Confirm");
  await expect(title(page, "Your coffee is ready")).toBeVisible();
  await tap(page, "Skip");
  await expect(page.getByText(/^Confirmed\./)).toBeVisible();
});

test("stops one card, and undoes another", async ({ page }) => {
  await tap(page, "Make my coffee");
  await tap(page, "Stop");
  await expect(page.getByText("Stopped. Nothing happened.")).toBeVisible();
  await say(page, BAG);
  await expect(page.getByRole("heading", { name: "Yemen Haraaz" })).toBeVisible();
  await settle(page);
  await tap(page, "Confirm");
  await expect(page.getByText("Saved in Beans")).toBeVisible();
  await tap(page, "Undo");
  await expect(page.getByText("Undone.")).toBeVisible();
  const { bags } = (await (await page.request.get("/api/v1/beans")).json()) as { bags: { name: string }[] };
  expect(bags.map(({ name }) => name)).not.toContain("Yemen Haraaz");
});

test("with no AI, the Pi's own commands still work", async ({ page }) => {
  await page.request.delete(AI, { headers: IPHONE });
  await say(page, "What is a V60?");
  await expect(page.getByText(/^No AI is connected yet/)).toBeVisible();
  await expect(page.getByText(/"what's next"/)).toBeVisible();
  await expectToFit(page);
  await say(page, "what's next");
  await expect(page.getByText("Finjan has no brew running or waiting.")).toBeVisible();
  await say(page, "stop");
  await expect(page.getByText(/^None of your brews is running/)).toBeVisible();
  await say(page, "brew Pink bourbon");
  await expect(page.getByRole("heading", { name: "Pink bourbon" })).toBeVisible();
});

test("the keyboard never covers the text box", async ({ page }) => {
  await say(page, "Hello");
  await expect(page.getByText("Heard: Hello")).toBeVisible();
  // What Safari reports with its keyboard up: the same page, with less of it in sight.
  await page.evaluate(() => {
    Object.defineProperty(visualViewport!, "height", { value: 420, configurable: true });
    Object.defineProperty(visualViewport!, "offsetTop", { value: 90, configurable: true });
    visualViewport!.dispatchEvent(new Event("resize"));
  });
  const box = page.getByRole("textbox", { name: "Ask Gahwaji" });
  await expect.poll(async () => (await box.boundingBox())!.y).toBeLessThan(510);
  const { y, height } = (await box.boundingBox())!;
  expect(y).toBeGreaterThan(90);
  expect(y + height).toBeLessThanOrEqual(510);
  await tap(page, "Show the skills");
  await tap(page, "Add beans");
  await expect(page.getByPlaceholder("such as 250")).toBeInViewport();
  expect((await box.boundingBox())!.y + height).toBeLessThanOrEqual(510);
  await page.getByRole("button", { name: "Back" }).click(); // it scrolls into reach
});

test("dials in a bean, one cup after another, and shows the report", async ({ page }) => {
  const added = await page.request.post("/api/v1/beans/bags", {
    headers: PI,
    data: { name: "Guji", weight_g: 250 },
  });
  expect(added.ok()).toBe(true);
  const { bags } = (await (await page.request.get("/api/v1/beans")).json()) as { bags: { id: number; name: string }[] };
  const bag_id = bags.find(({ name }) => name === "Guji")!.id;
  await page.request.put("/api/v1/beans/in-use", { headers: IPHONE, data: { bag_id, profile_id: "hakim" } });
  await tap(page, "Dial in a bean");
  await tap(page, "Start the test cups");
  for (const [cup, score] of [[1, 3], [2, 5], [3, 4]] as const) {
    await tap(page, `Brew cup ${cup} of 3`);
    await settle(page);
    await tap(page, "Confirm");
    await expect(title(page, "Your coffee is ready")).toBeVisible();
    if (cup === 1) {
      await tap(page, "Skip"); // rated on the dial-in's own page instead
      await expectToFit(page);
      await page.getByRole("button", { name: /3 out of 5$/ }).click();
    } else {
      await page.getByRole("button", { name: new RegExp(`: ${score} out of 5$`) }).click();
      await expect(page.getByText(/^Thanks\./)).toBeVisible();
      await tap(page, "Done");
    }
  }
  await expect(page.getByRole("heading", { name: /^The best is grind/ })).toBeVisible();
  await expectToFit(page);
  await tap(page, "Save this bean's recipe");
  await expect(page.getByText(/^Saved as Guji/)).toBeVisible();
  await page.getByRole("button", { name: "Back" }).click();
  await tap(page, "My report");
  await expect(title(page, "My report")).toBeVisible();
  await expect(page.getByText(/^Last week,/)).toBeVisible();
});
