// Making recipes from the phone app on a real hub: a new one, one past a limit, an edit, an older
// version restored, and one shared by link and by QR code (#258).

import { expect, expectToFit, type Page, signIn, test } from "./phone";

const PI = { "Finjan-Surface": "pi" };
// Made-up share ids, which tests/fake_hub.py knows.
const SHARED = "https://share-h5.xbloom.com/?id=7G6KCNhtht2+zWbf9U7Vnw==";
const TOO_STRONG = "https://share-h5.xbloom.com/?id=OutsideTheLimits01==";
const QR = new URL("shared-qr.png", import.meta.url).pathname; // SHARED, as a code

const tap = (page: Page, name: string) => page.getByRole("button", { name, exact: true }).click();
const title = (page: Page, name: string) => page.getByRole("heading", { level: 1, name });
/** The newest recipe of that name, as another browser's run may have left one too. */
const made = (page: Page, name: string) => page.getByRole("link", { name: new RegExp(`^${name}`) }).last();

test.beforeEach(async ({ page, request }) => {
  const language = { headers: PI, data: { language: "en" } };
  expect((await request.put("/api/v1/profiles/hakim/language", language)).ok()).toBe(true);
  await signIn(page, request);
  await page.getByRole("link", { name: "Recipes" }).click();
  await expect(title(page, "Recipes")).toBeVisible();
});

test("makes a recipe, edits it past a limit, and restores its first version", async ({ page }) => {
  const name = `Sunday cup ${Date.now()}`;
  await page.getByRole("link", { name: "New recipe" }).click();
  await page.getByLabel("Name").fill(name);
  await tap(page, "More coffee");
  await tap(page, "Finer");
  await expectToFit(page);
  await tap(page, "Save the recipe");
  await expect(title(page, "Recipes")).toBeVisible();
  await expectToFit(page);

  await made(page, name).click();
  await expect(title(page, "Change recipe")).toBeVisible();
  await expect(page.getByLabel("Dose (g)")).toHaveValue("16");
  await expectToFit(page);
  await page.getByLabel("Dose (g)").fill("90");
  await tap(page, "Save the recipe");
  await expect(page.getByText("Some settings need a change.")).toBeVisible();
  await expect(page.getByLabel("Dose (g)")).toHaveAttribute("aria-invalid", "true");
  await expect(page.getByLabel("Dose (g)")).toBeFocused();
  await expectToFit(page);
  await page.getByLabel("Dose (g)").fill("16");
  await page.getByLabel(/^Grind \(/).fill("44");
  await tap(page, "Save the recipe");
  await expect(title(page, "Recipes")).toBeVisible();

  await made(page, name).click();
  await expect(page.getByLabel(/^Grind \(/)).toHaveValue("44");
  await page.getByRole("link", { name: "History" }).click();
  await expect(page.getByRole("heading", { level: 2, name: "Version 2" })).toBeVisible();
  await expectToFit(page);
  await tap(page, "Restore this version");
  await expect(page.getByText("Version 1 is back, saved as version 3.")).toBeVisible();
  await tap(page, "Back");
  await expect(page.getByLabel(/^Grind \(/)).toHaveValue("59");
});

test("shows a shared recipe from its link and its QR code, and saves it", async ({ page }) => {
  await page.getByRole("link", { name: "From a link or QR" }).click();
  await page.getByLabel("Recipe link").fill(SHARED);
  await tap(page, "Read the link");
  await expect(page.getByRole("heading", { name: "Friend's ring pour" })).toBeVisible();
  await expectToFit(page);
  await page.getByLabel("Recipe link").fill("");
  await expect(page.getByRole("heading", { name: "Friend's ring pour" })).toHaveCount(0);

  await page.locator("input[type=file]").setInputFiles(QR);
  await expect(page.getByRole("heading", { name: "Friend's ring pour" })).toBeVisible();
  await expect(page.getByLabel("Recipe link")).toHaveValue(SHARED);
  await tap(page, "Save the recipe");
  await expect(title(page, "Recipes")).toBeVisible();
  await expect(made(page, "Friend's ring pour")).toBeVisible();
});

test("opens a shared recipe past the limits in the editor", async ({ page }) => {
  await page.getByRole("link", { name: "From a link or QR" }).click();
  await page.getByLabel("Recipe link").fill(TOO_STRONG);
  await tap(page, "Read the link");
  await expect(page.getByText(/^Some settings are outside/)).toBeVisible();
  await expectToFit(page);
  await tap(page, "Change it first");
  await expect(page.getByLabel("Dose (g)")).toHaveAttribute("aria-invalid", "true");
  await page.getByLabel("Dose (g)").fill("15");
  await tap(page, "Save the recipe");
  await expect(made(page, "Too strong")).toBeVisible();
});
