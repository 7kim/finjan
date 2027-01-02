// The Recipes tab on the simulated machine: sort, open, mark, change a cup to iced, brew it and
// keep it as a new recipe (#257).

import { expect, expectToFit, type Page, signIn, test } from "./phone";

const PI = { "Finjan-Surface": "pi" };
const tap = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();
const title = (page: Page, name: string) => page.getByRole("heading", { level: 1, name });
const pressed = (page: Page, name: string) => page.getByRole("button", { name, exact: true, pressed: true });

test.beforeEach(async ({ page, request }) => {
  expect((await request.post("/test/machine", { data: {} })).ok()).toBe(true);
  // What another browser's run left.
  for (const path of ["favourites/r-3", "guest-menu/r-3"]) {
    const answer = await request.delete(`/api/v1/profiles/hakim/${path}`, { headers: PI });
    expect(answer.ok(), path).toBe(true);
  }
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
  await page.getByRole("link", { name: "Recipes" }).click();
  await expect(title(page, "Recipes")).toBeVisible();
});

test("sorts the list, keeps the order, and syncs", async ({ page }) => {
  await expect(page.getByRole("columnheader", { name: "Times used" })).toBeVisible();
  await expectToFit(page);
  await tap(page, "Recent");
  await expect(page.getByRole("columnheader", { name: "Last used" })).toBeVisible();
  await tap(page, "Favourites");
  await expect(page.getByRole("columnheader", { name: "Rating" })).toBeVisible();
  await page.reload();
  await expect(pressed(page, "Favourites")).toBeVisible();
  await tap(page, "Sync now");
  await expect(page.getByText(/^Synced\./)).toBeVisible();
  await expect(page.getByText(/recipes · synced at \d\d:\d\d$/)).toBeVisible();
});

test("opens a recipe and marks it", async ({ page }) => {
  await page.getByRole("link", { name: "Pink bourbon", exact: true }).click();
  await expect(title(page, "Pink bourbon")).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Heat" })).toBeVisible();
  for (const name of ["Favourite", "My usual", "On the guest menu"]) {
    await tap(page, name);
    await expect(pressed(page, name)).toBeVisible();
  }
  await expectToFit(page);
  await page.waitForLoadState("networkidle"); // each is saved
  await page.reload();
  for (const name of ["Favourite", "My usual", "On the guest menu"]) {
    await expect(pressed(page, name)).toBeVisible();
  }
  await page.getByRole("link", { name: "Brew", exact: true }).click();
  await expect(page.getByText("Pink bourbon").first()).toBeVisible();
});

test("brews a recipe as saved from its own page", async ({ page }) => {
  await page.getByRole("link", { name: "Pink bourbon", exact: true }).click();
  await page.waitForTimeout(750); // sooner, it is taken for a double tap
  await tap(page, "Confirm and brew");
  await expect(title(page, "Your coffee is ready")).toBeVisible();
});

test("changes a cup to iced, brews it, and saves it as new", async ({ page, request }) => {
  await page.getByRole("link", { name: "Pink bourbon", exact: true }).click();
  await page.getByRole("link", { name: "Change this cup" }).click();
  await expect(page.getByText("Pink bourbon stays as it is")).toBeVisible();
  await expect(page.getByText("ice in the cup")).toHaveCount(0);
  await tap(page, "Iced");
  await expect(page.getByText("ice in the cup")).toBeVisible();
  await tap(page, "Less coffee");
  await expectToFit(page);

  await tap(page, "Save as a new recipe");
  await expect(page.getByText(/^Saved as Pink bourbon, iced/)).toBeVisible();
  const made = await request.get("/api/v1/profiles/hakim/made-recipes");
  const { recipes } = (await made.json()) as { recipes: { name: string; settings: { ice_g: number } }[] };
  const saved = recipes.find(({ name }) => name.startsWith("Pink bourbon, iced"));
  expect(saved!.settings.ice_g).toBeGreaterThan(0);

  await tap(page, "Brew once");
  await expect(page.getByText(/^A cup with \d+ g of ice under the dripper$/)).toBeVisible();
  await page.getByRole("button", { name: "Back" }).click();
  await expect(pressed(page, "Iced")).toBeVisible(); // the change is still there
  await tap(page, "Brew once");
  await page.waitForTimeout(750);
  await tap(page, "Confirm");
  await expect(title(page, "Your coffee is ready")).toBeVisible();
  const brews = await request.get("/api/v1/brews?limit=1");
  const [brew] = ((await brews.json()) as { brews: { one_time: boolean; settings: { ice_g: number } }[] }).brews;
  expect(brew!.one_time).toBe(true);
  expect(brew!.settings.ice_g).toBeGreaterThan(0);
});
