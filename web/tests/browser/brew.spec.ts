// Brewing from the phone app on the simulated machine: one cup from start to finish, and every
// screen a brew can end up on (#256).

import type { APIRequestContext, Page } from "@playwright/test";

import { expect, expectToFit, signIn, test } from "./phone";

const PI = { "Finjan-Surface": "pi" };
const READY = { said_by: "person", in_place: ["beans", "filter", "water", "cup"] };

/** What is different about the machine; a brew left over from another test ends first. */
async function setMachine(request: APIRequestContext, machine: object = {}) {
  expect((await request.post("/test/machine", { data: machine })).ok()).toBe(true);
}

async function recipeId(request: APIRequestContext, name: string): Promise<string> {
  const answer = await request.get("/api/v1/profiles/hakim/recipes");
  const { recipes } = (await answer.json()) as { recipes: { id: string; name: string }[] };
  return recipes.find((recipe) => recipe.name === name)!.id;
}

async function brewCount(request: APIRequestContext): Promise<number> {
  const answer = await request.get("/api/v1/brews?limit=200");
  return ((await answer.json()) as { brews: unknown[] }).brews.length;
}

const tap = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();
const title = (page: Page, name: string) => page.getByRole("heading", { level: 1, name });

/** Two taps from the Brew tab: Brew, then Confirm. */
async function brewUsual(page: Page) {
  await page.goto("/next/#brew");
  await tap(page, "Brew");
  await expect(page.getByText("A cup under the dripper")).toBeVisible();
  await page.waitForTimeout(750); // sooner, Confirm takes it for a double tap
  await tap(page, "Confirm");
}

test.beforeEach(async ({ page, request }) => {
  await setMachine(request);
  const usual = { recipe_id: await recipeId(request, "House omni") };
  for (const [path, data] of [
    ["usual", usual],
    ["language", { language: "en" }],
    ["filter-rinse", { ml: null }],
    ["caffeine-cut-off", { hour: null }], // or the picks change with the time of day
  ] as const) {
    const answer = await request.put(`/api/v1/profiles/hakim/${path}`, { headers: PI, data });
    expect(answer.ok(), path).toBe(true);
  }
  await signIn(page, request);
});

test.afterEach(async ({ request }) => setMachine(request));

test("brews one cup from start to finish, rates it and scores its taste", async ({ page, request }) => {
  await setMachine(request, { pace: 0.03 });
  await expect(page.getByText("15 g")).toBeVisible();
  await expectToFit(page);
  await brewUsual(page);
  await expect(page.getByText("Water poured")).toBeVisible();
  await expect(page.getByText("Pour 1 of 2")).toBeVisible();
  await expect(page.getByText("of 300 ml")).toBeVisible();
  await expect(page.getByText("Time left")).toBeVisible();
  await expect(page.getByText("93 °C")).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop the brew" })).toBeVisible();
  await expectToFit(page);

  await expect(title(page, "Your coffee is ready")).toBeVisible({ timeout: 20_000 });
  await expectToFit(page);
  await tap(page, "How was this cup?: 4 out of 5");
  await expect(page.getByText("You gave this cup 4 out of 5")).toBeVisible();
  await tap(page, "Score the taste too");
  await tap(page, "Sweetness: 3 out of 5");
  await tap(page, "Body: 5 out of 5");
  await expect(page.getByText("Saved.")).toBeVisible();
  await expectToFit(page);
  await tap(page, "Done");
  await expect(title(page, "Hello, Hakim")).toBeVisible();

  const answer = await request.get("/api/v1/profiles/hakim/cups");
  const { cups } = (await answer.json()) as { cups: { score: number; taste: object }[] };
  expect(cups[0]).toMatchObject({ score: 4, taste: { sweetness: 3, acidity: null, bitterness: null, body: 5 } });
});

test("a cup can be skipped, and is offered under Brew again", async ({ page, request }) => {
  const other = await recipeId(request, "Pink bourbon");
  await request.put("/api/v1/profiles/hakim/usual", { headers: PI, data: { recipe_id: other } });
  await page.reload();
  await expect(page.getByRole("heading", { name: "Your usual" })).toBeVisible();
  await brewUsual(page);
  await tap(page, "Skip");
  await expect(title(page, "Hello, Hakim")).toBeVisible();
  await request.put("/api/v1/profiles/hakim/usual", {
    headers: PI,
    data: { recipe_id: await recipeId(request, "House omni") },
  });
  await page.reload();
  await page.getByRole("button", { name: /^Pink bourbon/ }).click();
  await expect(title(page, "Pink bourbon")).toBeVisible();
});

test("waits behind another person's brew, then asks at its turn", async ({ page, request }) => {
  const recipe = await recipeId(request, "House omni");
  await request.put(`/api/v1/profiles/hakim/guest-menu/${recipe}`, { headers: PI });
  await setMachine(request, { pace: 0.08 });
  const guest = await request.post("/api/v1/profiles/guest/brews", {
    headers: { ...PI, "Idempotency-Key": `guest-${Date.now()}` },
    data: { recipe_id: recipe, ready: READY },
  });
  expect(guest.ok()).toBe(true);
  // Someone else's brew has no Stop here, and opening its page leads home.
  await expect(page.getByText("The machine is brewing for Guest.")).toBeVisible();
  await page.goto("/next/#brew/cup");
  await expect(title(page, "Hello, Hakim")).toBeVisible();
  await expect(page.getByRole("button", { name: "Stop the brew" })).toHaveCount(0);

  await brewUsual(page);
  await expect(title(page, "Waiting its turn")).toBeVisible();
  await expectToFit(page);
  await tap(page, "Cancel my brew");
  await expect(title(page, "Cancelled")).toBeVisible();
  await tap(page, "Done");

  await brewUsual(page);
  await expect(title(page, "Waiting its turn")).toBeVisible();
  // Its turn comes up over any page.
  await page.getByRole("link", { name: "Recipes" }).click();
  await expect(title(page, "Your turn, Hakim")).toBeVisible({ timeout: 20_000 });
  await expectToFit(page);
  await page.waitForTimeout(750);
  await tap(page, "It's ready, brew");
  await expect(page.getByText("Water poured")).toBeVisible();
  // The app was closed meanwhile: the Brew tab leads back to the brew.
  await page.goto("/next/#brew");
  await page.reload();
  await page.getByRole("link", { name: /^Your brew/ }).click();
  await expect(page.getByText("Water poured")).toBeVisible();
});

test("warns when the tank is low, and brews anyway when asked", async ({ page, request }) => {
  await setMachine(request, { reads_low: 400 });
  await brewUsual(page);
  await expect(title(page, "Not enough water?")).toBeVisible();
  await expect(page.getByText("Nothing was brewed.")).toBeVisible();
  await expectToFit(page);
  await tap(page, "Try again");
  await expect(title(page, "Not enough water?")).toBeVisible();
  await tap(page, "Brew anyway");
  await expect(title(page, "Your coffee is ready")).toBeVisible();
});

test("says when it can't reach the machine", async ({ page, request }) => {
  await setMachine(request, { off: true });
  await brewUsual(page);
  await expect(title(page, "Can't reach the machine")).toBeVisible();
  await expectToFit(page);
  await setMachine(request);
  await tap(page, "Try again");
  await expect(title(page, "Your coffee is ready")).toBeVisible();
});

test("says when a brew failed, and asks for a new Confirm", async ({ page, request }) => {
  await setMachine(request, { fault_at_pour: 2 });
  await brewUsual(page);
  await expect(title(page, "The machine stopped the brew")).toBeVisible();
  await expect(page.getByText("Look at the machine and empty the cup first.")).toBeVisible();
  await expectToFit(page);
  await tap(page, "Try again");
  await expect(page.getByRole("button", { name: "Confirm" })).toBeVisible();
});

test("stops the brew", async ({ page, request }) => {
  await setMachine(request, { pace: 0.05 });
  await brewUsual(page);
  await tap(page, "Stop the brew");
  await expect(title(page, "Stopped")).toBeVisible();
  await expectToFit(page);
  await tap(page, "Done");
  await expect(title(page, "Hello, Hakim")).toBeVisible();
});

test("shows no numbers once the machine stops reporting", async ({ page, request }) => {
  await setMachine(request, { pace: 0.05, silent_at_pour: 1 });
  await brewUsual(page);
  await expect(page.getByText("The machine stopped reporting")).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText("Water poured")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Stop the brew" })).toBeVisible();
  await expectToFit(page);
});

test("rinses the filter, and holds Confirm while the water runs", async ({ page, request }) => {
  await request.put("/api/v1/profiles/hakim/filter-rinse", { headers: PI, data: { ml: 60 } });
  await page.reload();
  await setMachine(request, { pace: 0.05 });
  const before = await brewCount(request);
  await tap(page, "Brew");
  await tap(page, "Rinse the filter with 60 ml");
  await expect(page.getByText(/^Rinsing the filter/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirm" })).toBeDisabled();
  await expectToFit(page);
  await expect(page.getByText(/^The filter is rinsed\./)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: "Confirm" })).toBeEnabled();
  await expectToFit(page);
  // No coffee brewed: it waits for Confirm.
  expect(await brewCount(request)).toBe(before);
});

test("a lost answer never starts a second brew", async ({ page, request }) => {
  const before = await brewCount(request);
  // The hub gets the brew, and its answer is lost on the way back.
  await page.route(
    "**/api/v1/phone/brews",
    async (route) => {
      await route.fetch();
      await route.abort();
    },
    { times: 1 },
  );
  await brewUsual(page);
  await expect(title(page, "Can't reach Finjan")).toBeVisible();
  await expectToFit(page);
  await tap(page, "Try again");
  await expect(title(page, "Your coffee is ready")).toBeVisible();
  expect(await brewCount(request)).toBe(before + 1);
});

test("What should I brew? offers picks, and each opens Confirm", async ({ page }) => {
  await page.getByRole("link", { name: /^What should I brew/ }).click();
  await expect(title(page, "What should I brew?")).toBeVisible();
  await expect(page.getByRole("heading", { level: 2 }).first()).toBeVisible();
  await expectToFit(page);
  await page.getByRole("button", { name: "Brew" }).first().click();
  await expect(page.getByRole("button", { name: "Confirm" })).toBeVisible();
  await page.getByRole("button", { name: "Back" }).click();
  await expect(title(page, "What should I brew?")).toBeVisible();
});
