// The Recipes tab on a made-up hub: the order, a recipe's marks, and a changed cup (#257).

import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { App } from "@/app";

const PROFILE = {
  id: "hakim",
  name: "Hakim",
  language: "en",
  admin: true,
  rinse_ml: null,
  usual_recipe_id: "b",
  favourite_recipe_ids: [] as string[],
};
const recipe = (id: string, name: string, more: object = {}) => ({
  id,
  name,
  dripper: "omni",
  brewable: true,
  not_brewable_reason: null,
  dose_g: 15,
  water_ml: 240,
  ice_g: 0,
  favourite: false,
  brews: 19,
  last_brewed_on: "2027-01-01",
  rating: 4.5,
  ...more,
});
const LIST = {
  recipes: [
    recipe("x", "Too hot", { brewable: false, not_brewable_reason: "Pour 1 is too hot.", dose_g: null }),
    recipe("a", "House omni"),
  ],
  last_sync: { ok: true, finished_at: "2020-12-20T12:00:00Z" },
  sort: "most_used",
  sort_note: null,
  today: "2027-01-02",
};
const settings = (query: URLSearchParams) => {
  const dose_g = Number(query.get("dose_g") ?? 15);
  const ratio = Number(query.get("ratio") ?? 16);
  const ice = Math.round((dose_g * ratio * Number(query.get("ice_percent") ?? 0)) / 100);
  const pour = { temperature: 93, pattern: "spiral", flow_ml_s: 3, pause_s: 30 };
  return {
    name: "House omni",
    settings: {
      dripper: "omni",
      dose_g,
      ratio: (dose_g * ratio - ice) / dose_g,
      grind: 50,
      grinder_speed_rpm: 100,
      bypass: null,
      ice_g: ice,
      pours: [{ ...pour, water_ml: dose_g * ratio - ice }],
    },
    water_ml: dose_g * ratio - ice,
    pours: [],
    problems: dose_g > 16 ? ["Dose is 17 g, above 16 g."] : [],
    bag_dose_g: null,
  };
};

const MADE = {
  id: 4,
  name: "House omni, iced",
  version: 2,
  settings: settings(new URLSearchParams()).settings,
  xbloom: { state: "waiting", account_recipe_id: null },
};

type Answer = [status: number, body: unknown];
let answers: Record<string, Answer | ((query: URLSearchParams) => Answer | Promise<Answer>)>;
let sent: { call: string; body: unknown }[];

beforeEach(() => {
  answers = {
    "GET /phone": [200, { phone: { id: 3, profile: "hakim" }, profile: PROFILE, usual: null }],
    "GET /profiles/hakim/recipes": (query) => [200, { ...LIST, sort: query.get("sort") ?? "name" }],
    "GET /profiles/hakim/recipes/a/one-time": (query) => [200, settings(query)],
    "GET /profiles/hakim/made-recipes": [200, { recipes: [MADE] }],
    "GET /profiles/hakim/decaf": [200, { suggest: false }],
    "GET /guest/menu": [200, { recipes: [], most: 6 }],
    "GET /tank": [200, { low: false, cups: 3 }],
  };
  sent = [];
  localStorage.clear();
  globalThis.location.hash = "#recipes";
  vi.stubGlobal("fetch", async (asked: Request) => {
    const url = new URL(asked.url);
    const call = `${asked.method} ${url.pathname.replace("/api/v1", "")}`;
    if (asked.method !== "GET") {
      const body = await asked.text();
      sent.push({ call, body: body ? (JSON.parse(body) as unknown) : null });
    }
    const refused = { error: { code: "not_found", message: "Not here.", details: [] } };
    const answer = answers[call] ?? [404, refused];
    const [status, body] = typeof answer === "function" ? await answer(url.searchParams) : answer;
    return Response.json(body, { status });
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const button = (name: string) => screen.findByRole<HTMLButtonElement>("button", { name });
const tap = async (name: string) => fireEvent.click(await button(name));
const open = (hash: string) => {
  globalThis.location.hash = hash;
  render(<App />);
};

const rows = () => screen.getAllByRole("row").map((row) => row.textContent);

test("the last column follows the order, which is kept for next time", async () => {
  render(<App />);
  await screen.findByText("2 recipes · synced on 20 Dec 2020");
  // What can't brew comes last.
  expect(rows()).toEqual([
    "RecipeCoffeeWaterTimes used",
    "House omni15 g240 ml19×",
    "Too hotCan't brew–240 ml19×",
  ]);
  await tap("Recent");
  await screen.findByText("Last used");
  expect(rows()[1]).toBe("House omni15 g240 mlYesterday");
  cleanup();
  render(<App />);
  await screen.findByText("Last used");
  expect((await button("Recent")).getAttribute("aria-pressed")).toBe("true");
});

test("Sync now says what came of it", async () => {
  answers["POST /profiles/hakim/recipes/sync"] = [200, { added: 2 }];
  render(<App />);
  await tap("Sync now");
  await screen.findByText("Synced. 2 new.");
  const error = { code: "no_xbloom_account", message: "No xBloom account yet.", details: [] };
  answers["POST /profiles/hakim/recipes/sync"] = [409, { error }];
  await tap("Sync now");
  await screen.findByText("No xBloom account yet.");
});

test("a recipe shows its pours, and its marks are saved one by one", async () => {
  open("#recipes/a");
  await screen.findByText("Omni dripper · grind 50");
  const [, pour] = screen.getAllByRole("row");
  expect(within(pour!).getAllByRole("cell").map((cell) => cell.textContent)).toEqual(["240 ml", "93 °C", "30 s"]);
  answers["PUT /profiles/hakim/favourites/a"] = [200, { ...PROFILE, favourite_recipe_ids: ["a"] }];
  await tap("Favourite");
  await waitFor(() => expect(sent).toHaveLength(1));
  await waitFor(async () => expect((await button("Favourite")).getAttribute("aria-pressed")).toBe("true"));
  await tap("On the guest menu"); // refused
  await screen.findByRole("alert");
  expect((await button("On the guest menu")).getAttribute("aria-pressed")).toBe("false");
  answers["PUT /profiles/hakim/usual"] = [200, { ...PROFILE, usual_recipe_id: "a" }];
  await tap("My usual");
  await waitFor(async () => expect((await button("My usual")).getAttribute("aria-pressed")).toBe("true"));
  expect(sent.at(-1)).toEqual({ call: "PUT /profiles/hakim/usual", body: { recipe_id: "a" } });
  // The Brew tab has it at once.
  globalThis.location.hash = "#brew";
  await button("Brew");
});

test("a recipe that can't brew says why, and can't be confirmed or made the usual", async () => {
  const mine = { ...MADE, xbloom: { state: "written", account_recipe_id: "x" } };
  answers["GET /profiles/hakim/made-recipes"] = [200, { recipes: [mine] }];
  open("#recipes/x");
  await screen.findByText("Pour 1 is too hot.");
  await button("Favourite");
  await screen.findByRole("link", { name: "Edit this recipe" });
  for (const name of ["Confirm and brew", "My usual", "On the guest menu"]) {
    expect(screen.queryByRole("button", { name })).toBeNull();
  }
});

test("a cup changed to iced brews once with that change, and Back keeps it", async () => {
  open("#recipes/a/change");
  await tap("Iced");
  await tap("More coffee");
  await screen.findByText("102 g"); // 16 × 16 ml, 40% of it ice
  await waitFor(async () => expect((await button("Brew once")).disabled).toBe(false));
  cleanup();
  render(<App />);
  await screen.findByText("102 g");
  await tap("Brew once");
  await screen.findByText("A cup with 102 g of ice under the dripper");
  const now = performance.now();
  vi.spyOn(performance, "now").mockReturnValue(now + 1000);
  await tap("Confirm");
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]).toMatchObject({
    call: "POST /phone/brews",
    body: { recipe_id: "a", one_time: { dose_g: 16, ratio: 16, ice_percent: 40 } },
  });
});

test("a changed cup is saved once, under a name that is free", async () => {
  answers["POST /profiles/hakim/made-recipes"] = [
    201,
    { name: "House omni, iced 2", xbloom: { state: "no_account" } },
  ];
  open("#recipes/a/change");
  await tap("Iced");
  await screen.findByText("96 g");
  await waitFor(async () => expect((await button("Save as a new recipe")).disabled).toBe(false));
  await tap("Save as a new recipe");
  await screen.findByText(/^Saved as House omni, iced 2\. Not in an xBloom app/);
  expect(sent).toHaveLength(1);
  expect(sent[0]!.body).toMatchObject({ name: "House omni, iced 2", dose_g: 15, ice_g: 96 });
  expect((await button("Save as a new recipe")).disabled).toBe(true);
});

test("a change outside the machine's limits can't be brewed or saved", async () => {
  open("#recipes/a/change");
  await tap("More coffee");
  await tap("More coffee");
  await screen.findByText(/Dose is 17 g, above 16 g\./);
  expect((await button("Brew once")).disabled).toBe(true);
  expect((await button("Save as a new recipe")).disabled).toBe(true);
});

test("an order picked while a sync runs stays when it ends", async () => {
  const ended: ((answer: Answer) => void)[] = [];
  answers["POST /profiles/hakim/recipes/sync"] = () =>
    new Promise<Answer>((done) => {
      ended.push(done);
    });
  render(<App />);
  await tap("Sync now");
  await tap("Recent");
  await screen.findByText("Last used");
  ended[0]!([200, { added: 0 }]);
  await screen.findByText("Synced. Your recipes are up to date.");
  await new Promise((done) => setTimeout(done, 50));
  screen.getByText("Last used");
});

test("a recipe saved iced keeps its own ice, with no switch even while the hub works", async () => {
  const found = settings(new URLSearchParams());
  const iced = { ...found, settings: { ...found.settings, ice_g: 90 } };
  answers["GET /profiles/hakim/recipes/a/one-time"] = [200, iced];
  open("#recipes/a/change");
  await screen.findByText("90 g");
  answers["GET /profiles/hakim/recipes/a/one-time"] = () => new Promise<Answer>(() => {});
  await tap("More coffee");
  await screen.findByText("16 g");
  expect(screen.queryByRole("button", { name: "Iced" })).toBeNull();
  expect((await button("Brew once")).disabled).toBe(true);
});

test("nothing changes while a cup is being saved", async () => {
  answers["POST /profiles/hakim/made-recipes"] = () => new Promise<Answer>(() => {});
  open("#recipes/a/change");
  await tap("Save as a new recipe");
  await waitFor(() => expect(screen.getByRole("group", { name: "" })).toHaveProperty("disabled", true));
});

test("a rinse's word to empty the cup stays on the way through Change to Confirm", async () => {
  const profile = { ...PROFILE, rinse_ml: 60 };
  answers["GET /phone"] = [200, { phone: { id: 3, profile: "hakim" }, profile, usual: null }];
  const brew = { status: "finished", ok: true };
  answers["POST /phone/rinse"] = [202, { request_id: 5, status: "done", recipe_id: "rinse-omni", brew }];
  open("#recipes/a");
  await tap("Rinse the filter with 60 ml");
  await screen.findByText(/^The filter is rinsed\. Empty the cup/);
  globalThis.location.hash = "#recipes/a/change";
  await tap("Brew once");
  await screen.findByText(/^The filter is rinsed\. Empty the cup/);
});

test("a recipe made here shows until its sync has run, and one in the list can be edited", async () => {
  render(<App />);
  const link = await screen.findByRole("link", { name: /^House omni, iced/ });
  expect(link.getAttribute("href")).toBe("#recipes/made/4");
  expect(link.textContent).toContain("Going to your xBloom app at the next sync");
  const written = { ...MADE, xbloom: { state: "failed", account_recipe_id: "a" } };
  answers["GET /profiles/hakim/made-recipes"] = [200, { recipes: [written] }];
  cleanup();
  render(<App />);
  await screen.findByRole("columnheader", { name: "Times used" });
  await waitFor(() => expect(screen.queryByText("Recipes you made")).toBeNull());
  globalThis.location.hash = "#recipes/a";
  const edit = await screen.findByRole("link", { name: "Edit this recipe" });
  expect(edit.getAttribute("href")).toBe("#recipes/made/4");
  screen.getByText("Your last edit shows here once it is in your xBloom app.");
});

const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

test("a new recipe: four numbers, or every setting, with each limit beside its field", async () => {
  open("#recipes/new");
  expect((await button("Save the recipe")).disabled).toBe(true);
  type("Name", "Sunday cup");
  await tap("More coffee");
  await tap("Hotter");
  screen.getByText("Pours 256 ml in 3 pours.");
  await tap("Change every setting");
  expect(screen.getAllByLabelText<HTMLInputElement>("Water (ml)").map(({ value }) => value)).toEqual(["43", "107", "106"]);
  expect(screen.getAllByLabelText<HTMLInputElement>("Temperature, Degrees (°C)")[2]!.value).toBe("94");
  // Typed wrong: the phone says so itself.
  type("Dose (g)", "a lot");
  await tap("Save the recipe");
  await screen.findByText("Type a number.");
  expect(sent).toEqual([]);
  // Typed with an Arabic keyboard, and outside the limits: the hub says which field.
  type("Dose (g)", "٤٠");
  const error = {
    code: "recipe_outside_limits",
    message: "Outside.",
    details: [],
    fields: [
      { field: "dose_g", message: "Dose is 40 g, above 18 g." },
      { field: "pours.1.water_ml", message: "Pour 2 is too much." },
      { field: "total", message: "All of it is too much." },
    ],
  };
  answers["POST /profiles/hakim/made-recipes"] = [422, { error }];
  await tap("Save the recipe");
  await screen.findByText("Dose is 40 g, above 18 g.");
  const dose = screen.getByLabelText("Dose (g)");
  expect(dose.getAttribute("aria-invalid")).toBe("true");
  expect(document.activeElement).toBe(dose);
  expect(screen.getAllByLabelText("Water (ml)").map((one) => one.getAttribute("aria-invalid"))).toEqual(["false", "true", "false"]);
  expect(screen.getByRole("alert").textContent).toContain("All of it is too much.");
  expect(sent[0]!.body).toMatchObject({ name: "Sunday cup", dose_g: 40, bypass: null });
});

test("an edit sends the whole recipe, and comes back from the history as it was typed", async () => {
  answers["GET /profiles/hakim/made-recipes/4"] = [200, MADE];
  const version = { number: 1, name: "House omni", settings: MADE.settings, saved_at: "2027-01-01T08:00:00Z", saved_by: "hakim", surface: "iphone", restored_from: null };
  answers["GET /profiles/hakim/made-recipes/4/versions"] = [
    200,
    { versions: [{ ...version, number: 2, name: "House omni, iced" }, version] },
  ];
  open("#recipes/made/4");
  await screen.findByDisplayValue("House omni, iced");
  type("Name", "Mine");
  await tap("Remove this pour");
  await tap("Add a pour");
  cleanup();
  render(<App />);
  await screen.findByDisplayValue("Mine");
  answers["PUT /profiles/hakim/made-recipes/4"] = [500, { error: { code: "internal_error", message: "No.", details: [] } }];
  await tap("Save the recipe");
  await screen.findByText("Finjan couldn't save the recipe. Your changes are still here.");
  expect(sent[0]!.body).toMatchObject({ name: "Mine", pours: [{ water_ml: 100 }] });

  // A version restored takes the place of what was typed.
  answers["POST /profiles/hakim/made-recipes/4/versions/1/restore"] = [200, { ...MADE, version: 3 }];
  globalThis.location.hash = "#recipes/made/4/versions";
  await screen.findByText("In use now");
  expect(screen.getAllByRole("button", { name: "Restore this version" })).toHaveLength(1);
  await tap("Restore this version");
  await screen.findByText("Version 1 is back, saved as version 3.");
});

test("a shared link shows the recipe before it is saved, and one outside the limits is changed first", async () => {
  const preview = { name: "Friend's pour", settings: MADE.settings, can_save: true, problems: [], unreadable: [] };
  answers["POST /profiles/hakim/shared-recipes/preview"] = [200, preview];
  answers["POST /profiles/hakim/shared-recipes"] = [201, MADE];
  open("#recipes/link");
  await button("Read the link");
  type("Recipe link", "https://example.test/1");
  await tap("Read the link");
  await screen.findByRole("heading", { name: "Friend's pour" });
  expect(sent.map(({ call }) => call)).toEqual(["POST /profiles/hakim/shared-recipes/preview"]);

  const problems = [{ field: "dose_g", message: "Dose is 40 g, above 18 g." }];
  answers["POST /profiles/hakim/shared-recipes/preview"] = [200, { ...preview, can_save: false, problems }];
  type("Recipe link", "https://example.test/2");
  expect(screen.queryByRole("heading", { name: "Friend's pour" })).toBeNull();
  await tap("Read the link");
  await tap("Change it first");
  await screen.findByDisplayValue("Friend's pour");
  expect(screen.getByLabelText("Dose (g)").getAttribute("aria-invalid")).toBe("true");
});

test("a save that ends after the person has gone elsewhere moves nothing, and nothing is typed again", async () => {
  const ended: ((answer: Answer) => void)[] = [];
  answers["POST /profiles/hakim/made-recipes"] = () =>
    new Promise<Answer>((done) => {
      ended.push(done);
    });
  render(<App />);
  await screen.findByRole("columnheader", { name: "Times used" });
  globalThis.location.hash = "#recipes/new";
  await button("Save the recipe");
  type("Name", "Sunday cup");
  await tap("Save the recipe");
  expect(screen.getByLabelText("Name").closest("fieldset")!.disabled).toBe(true);
  globalThis.location.hash = "#machine";
  await screen.findByRole("heading", { level: 1, name: "Machine" });
  ended[0]!([201, MADE]);
  await new Promise((done) => setTimeout(done, 50));
  expect(globalThis.location.hash).toBe("#machine");
  globalThis.history.back();
  await waitFor(() => expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe(""));
});

test("taking a pour away takes what was wrong with it too", async () => {
  const fields = [{ field: "pours.1.water_ml", message: "Pour 2 is too much." }];
  const error = { code: "recipe_outside_limits", message: "Outside.", details: [], fields };
  answers["GET /profiles/hakim/made-recipes/4"] = [200, MADE];
  answers["PUT /profiles/hakim/made-recipes/4"] = [422, { error }];
  open("#recipes/made/4");
  await tap("Add a pour");
  await tap("Save the recipe");
  await screen.findByText("Pour 2 is too much.");
  fireEvent.click(screen.getAllByRole("button", { name: "Remove this pour" })[0]!);
  await waitFor(() => expect(screen.queryByText("Pour 2 is too much.")).toBeNull());
});

test("a version restored after the editor opened shows there", async () => {
  const ended: ((answer: Answer) => void)[] = [];
  const version = { number: 1, name: "First", settings: MADE.settings, saved_at: "2027-01-01T08:00:00Z", saved_by: "hakim", surface: "iphone", restored_from: null };
  answers["GET /profiles/hakim/made-recipes/4"] = [200, MADE];
  answers["GET /profiles/hakim/made-recipes/4/versions"] = [200, { versions: [{ ...version, number: 2 }, version] }];
  answers["POST /profiles/hakim/made-recipes/4/versions/1/restore"] = () =>
    new Promise<Answer>((done) => {
      ended.push(done);
    });
  open("#recipes/made/4/versions");
  await tap("Restore this version");
  globalThis.location.hash = "#recipes/made/4";
  await screen.findByDisplayValue("House omni, iced");
  type("Name", "Half typed");
  answers["GET /profiles/hakim/made-recipes/4"] = [200, { ...MADE, name: "First" }];
  ended[0]!([200, { ...MADE, name: "First", version: 3 }]);
  await screen.findByDisplayValue("First");
});

test("signing out forgets what was typed", async () => {
  open("#recipes/new");
  await button("Save the recipe");
  type("Name", "Sunday cup");
  globalThis.dispatchEvent(new Event("finjan-signed-out"));
  await screen.findByRole("button", { name: "Sign in" });
  cleanup();
  render(<App />);
  await button("Save the recipe");
  expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("");
});
