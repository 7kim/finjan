// What a brew's answers show and what the person can do next, and what each tap sends (#256).

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { App } from "@/app";
import { ownBrew } from "@/brew/brew";
import { errorView, requestView } from "@/brew/views";

type BrewRequest = Schemas["BrewRequest"];
type Brew = Schemas["Brew"];

const HAKIM = { profile: "hakim", name: "Hakim", guest: false };
const BREW = {
  id: 12,
  profile: "hakim",
  recipe_id: "a",
  recipe_name: "House omni",
  status: "finished",
  ok: true,
  failure: null,
  message: null,
  stop_reason: null,
  machine_reasons: [],
  water_needed_ml: null,
  grams: 240.4,
  seconds: 138,
  started_at: "2027-01-02T07:00:00Z",
  estimated_caffeine_mg: null,
  estimated_cost: null,
  one_time: false,
  settings: null,
} as unknown as Brew;
const brew = (changed: Partial<Brew>): Brew => ({ ...BREW, ...changed });
const request = (changed: Partial<BrewRequest>): BrewRequest => ({
  request_id: 5,
  profile: "hakim",
  recipe_id: "a",
  requested_at: "2027-01-02T07:00:00Z",
  status: "running",
  position: 0,
  message: null,
  brew: null,
  ready_check_answer_by: null,
  who: HAKIM,
  brewing_now: null,
  one_time: null,
  ...changed,
});
const failed = (failure: Brew["failure"], more: Partial<Brew> = {}) =>
  requestView(request({ status: "done", brew: brew({ status: "failed", failure, started_at: null, ...more }) }), "en");

test("a request says where it stands", () => {
  const guest = { profile: "guest", name: "guest", guest: true };
  const waiting = requestView(request({ status: "waiting", position: 2, brewing_now: guest }), "en");
  expect(waiting.kind).toBe("waiting");
  expect(waiting.message).toContain("number 2");
  expect(waiting.lines).toEqual(["The machine is brewing for Guest."]);
  const asking = request({ ready_check_answer_by: "2027-01-02T07:01:00Z" });
  expect(requestView(asking, "en").kind).toBe("asking");
  expect(requestView(request({}), "en").kind).toBe("starting");
  expect(requestView(request({ brew: brew({ status: "started" }) }), "en").kind).toBe("brewing");
  // Ended, but the queue hasn't let it go: its last words wait for that.
  expect(requestView(request({ brew: BREW }), "en").kind).toBe("brewing");
  const done = requestView(request({ status: "done", brew: BREW }), "en");
  expect(done.kind).toBe("finished");
  expect(done.lines).toEqual(["In the cup: 240 ml", "Time: 2:18"]);
  expect(requestView(request({ status: "cancelled" }), "en").kind).toBe("stopped");
});

test("only a brew that never began is asked for again without a new Confirm", () => {
  expect(failed("machine_unavailable")).toMatchObject({ again: "new", why: "machine", note: "brew.nothing" });
  expect(failed("low_water_warning")).toMatchObject({ again: "new", why: "water", brewAnyway: true });
  expect(failed("low_water")).toMatchObject({ again: "new", why: "water", brewAnyway: false });
  for (const began of ["machine_error", "link_lost", "no_reply", "machine_refused"] as const) {
    expect(failed(began), began).toMatchObject({ again: "confirm", note: "brew.look", brewAnyway: false });
  }
  // A turn nobody answered: the cup before it may still be there.
  expect(failed("not_ready")).toMatchObject({ again: "confirm", note: "brew.nothing" });
  expect(failed("limits")).toMatchObject({ again: "confirm", note: "brew.nothing" });
  expect(requestView(request({ status: "not_started" }), "en").note).toBe("brew.look");
  // The water ran out part way: there is coffee in the cup.
  const partWay = failed("low_water", { started_at: "2027-01-02T07:00:00Z" });
  expect(partWay).toMatchObject({ again: "confirm", note: "brew.look" });
  expect(failed("machine_error", { machine_reasons: ["no_beans"] }).lines).toEqual([
    "The machine's reason: no_beans",
  ]);
});

const error = (code: string) => ({ code, message: "The hub's own words.", details: [] }) as Schemas["ErrorBody"];

test("an error says what Try again does, in both languages", () => {
  expect(errorView(null, null, "en")).toMatchObject({ again: "same", why: "hub" });
  expect(errorView(error("machine_busy"), null, "en")).toMatchObject({ again: "new", note: "brew.nothing" });
  expect(errorView(error("machine_no_reply"), null, "en")).toMatchObject({ again: "confirm", note: "brew.look" });
  for (const code of ["driver_error", "internal_error", "brew_request_not_found"]) {
    expect(errorView(error(code), null, "en"), code).toMatchObject({ again: "confirm", note: "brew.look" });
  }
  const low = errorView(error("low_water_warning"), 340, "ar");
  expect(low.brewAnyway).toBe(true);
  expect(low.message).toContain("340");
});

test("finds this person's own brew in the queue, but not a rinse or a blind test's cup", () => {
  const mine = request({ status: "waiting", position: 1 });
  const guests = request({ request_id: 4, profile: "guest" });
  expect(ownBrew({ busy: true, running: guests, waiting: [mine] }, "hakim")).toBe(mine);
  expect(ownBrew({ busy: true, running: guests, waiting: [] }, "hakim")).toBeUndefined();
  for (const recipe_id of ["rinse-omni", "blind-a"]) {
    expect(ownBrew({ busy: true, running: request({ recipe_id }), waiting: [] }, "hakim")).toBeUndefined();
  }
});

// --- The pages, on a made-up hub ---------------------------------------------

const PROFILE = { id: "hakim", name: "Hakim", language: "en", admin: false, rinse_ml: null };
const USUAL = { id: "a", name: "House omni", brewable: true, water_ml: 240, ice_g: 0 };
const SETTINGS = {
  name: "House omni",
  settings: { dripper: "omni", dose_g: 15, ice_g: 0, pours: [{ temperature: 91 }, { temperature: 94 }] },
  water_ml: 240,
};
const IDLE = { busy: false, running: null, waiting: [] };
const refused = (code: string) => ({ error: { code, message: "The hub's own words.", details: [] } });

let answers: Record<string, [status: number, body: unknown] | "no answer">;
let sent: { call: string; key: string | null; body: unknown }[];

beforeEach(() => {
  answers = {
    "GET /phone": [200, { phone: { id: 3, profile: "hakim" }, profile: PROFILE, usual: USUAL }],
    "GET /machine": [200, { connected: true, link: "connected", busy: false }],
    "GET /queue": [200, IDLE],
    "GET /profiles/hakim/recipes/a/one-time": [200, SETTINGS],
    "GET /profiles/hakim/recipes": [200, { recipes: [], last_sync: null, sort: "recent", sort_note: null, today: "2027-01-02" }],
    "GET /profiles/hakim/decaf": [200, { suggest: false }],
    "GET /tank": [200, { low: false, cups: 3 }],
  };
  sent = [];
  globalThis.location.hash = "";
  vi.stubGlobal("EventSource", class extends EventTarget {
    close() {}
  });
  vi.stubGlobal("fetch", async (asked: Request) => {
    const call = `${asked.method} ${new URL(asked.url).pathname.replace("/api/v1", "")}`;
    if (asked.method !== "GET") {
      const body = await asked.text();
      const key = asked.headers.get("Idempotency-Key");
      sent.push({ call, key, body: body ? (JSON.parse(body) as unknown) : null });
    }
    const answer = answers[call] ?? [404, refused("not_found")];
    if (answer === "no answer") throw new TypeError("Failed to fetch");
    return Response.json(answer[1], { status: answer[0] });
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const tap = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const heading = (name: string) => screen.findByRole("heading", { level: 1, name });

/** From the Brew tab to a tap on Confirm, after the time a double tap takes. */
async function confirmUsual() {
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Brew" }));
  await heading("House omni");
  await screen.findByText("About 3 cups");
  const now = performance.now();
  vi.spyOn(performance, "now").mockReturnValue(now + 1000);
  tap("Confirm");
}

test("Confirm shows the cup and sends one brew", async () => {
  answers["POST /phone/brews"] = [202, request({ status: "done", brew: BREW })];
  render(<App />);
  await screen.findByText("91–94 °C");
  cleanup();
  await confirmUsual();
  await heading("Your coffee is ready");
  expect(sent).toHaveLength(1);
  expect(sent[0]).toMatchObject({
    call: "POST /phone/brews",
    body: {
      recipe_id: "a",
      one_time: null,
      ready: { said_by: "person", in_place: ["beans", "filter", "water", "cup"], brew_on_low_water: false },
    },
  });
});

test("a double tap on Brew isn't a Confirm", async () => {
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Brew" }));
  await heading("House omni");
  tap("Confirm");
  expect(sent).toEqual([]);
  expect(globalThis.location.hash).toBe("#brew/check");
});

test("Try again after a lost answer sends the same brew, and Brew anyway a new one", async () => {
  answers["POST /phone/brews"] = "no answer";
  await confirmUsual();
  await heading("Can't reach Finjan");
  answers["POST /phone/brews"] = [409, refused("low_water_warning")];
  tap("Try again");
  await heading("Not enough water?");
  answers["POST /phone/brews"] = [202, request({ status: "done", brew: BREW })];
  tap("Brew anyway");
  await heading("Your coffee is ready");
  const [first, again, anyway] = sent;
  expect(first!.key).toMatch(/^iphone-[0-9a-f]{32}$/);
  expect(again).toEqual(first);
  expect(anyway!.key).not.toBe(first!.key);
  expect(anyway!.body).toMatchObject({ ready: { brew_on_low_water: true } });
});

test("the Brew tab opens an earlier brew whose turn has come", async () => {
  const asking = request({ ready_check_answer_by: "2027-01-02T07:05:00Z" });
  answers["GET /queue"] = [200, { ...IDLE, busy: true, running: asking }];
  answers["POST /queue/5/ready"] = [200, request({ status: "done", brew: BREW })];
  render(<App />);
  await heading("Your turn, Hakim");
  const now = performance.now();
  vi.spyOn(performance, "now").mockReturnValue(now + 1000);
  tap("It's ready, brew");
  await heading("Your coffee is ready");
  expect(sent.map(({ call }) => call)).toEqual(["POST /queue/5/ready"]);
});

test("after a lost answer the Brew tab still leads to the brew the hub has", async () => {
  answers["POST /phone/brews"] = "no answer";
  await confirmUsual();
  await heading("Can't reach Finjan");
  answers["GET /queue"] = [200, { ...IDLE, busy: true, running: request({ brew: brew({ status: "started" }) }) }];
  globalThis.location.hash = "#brew";
  await screen.findByRole("link", { name: /^Your brew/ });
});

test("looking at another recipe leaves a waiting brew followed, and its turn comes up", async () => {
  answers["POST /phone/brews"] = [202, request({ status: "waiting", position: 1 })];
  answers["GET /queue/5"] = [200, request({ status: "waiting", position: 1 })];
  await confirmUsual();
  await heading("Waiting its turn");
  globalThis.location.hash = "#brew";
  fireEvent.click(await screen.findByRole("button", { name: "Brew" }));
  await heading("House omni");
  globalThis.location.hash = "#recipes";
  answers["GET /queue/5"] = [200, request({ ready_check_answer_by: "2027-01-02T07:05:00Z" })];
  await screen.findByRole("heading", { name: "Your turn, Hakim" }, { timeout: 3000 });
});

test("a brew found in the queue again can brew anyway, with its recipe's ice at its turn", async () => {
  const iced = { ...SETTINGS, settings: { ...SETTINGS.settings, ice_g: 96 } };
  answers["GET /profiles/hakim/recipes/a/one-time"] = [200, iced];
  const asking = request({ ready_check_answer_by: "2027-01-02T07:05:00Z" });
  answers["GET /queue"] = [200, { ...IDLE, busy: true, running: asking }];
  const low = brew({ status: "failed", failure: "low_water_warning", started_at: null });
  answers["GET /queue/5"] = [200, request({ status: "done", brew: low })];
  render(<App />);
  await screen.findByText("A cup with 96 g of ice under the dripper");
  await screen.findByRole("button", { name: "Brew anyway" }, { timeout: 3000 });
});

const rinse = (status: BrewRequest["status"]) =>
  request({ recipe_id: "rinse-60", status, brew: status === "done" ? BREW : null });

test("a rinse that ends while Confirm is closed still says to empty the cup", async () => {
  answers["GET /phone"] = [
    200,
    { phone: { id: 3, profile: "hakim" }, profile: { ...PROFILE, rinse_ml: 60 }, usual: USUAL },
  ];
  answers["POST /phone/rinse"] = [202, rinse("running")];
  answers["GET /queue/5"] = [200, rinse("done")];
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "Brew" }));
  fireEvent.click(await screen.findByRole("button", { name: "Rinse the filter with 60 ml" }));
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Confirm" }).disabled).toBe(true);
  globalThis.location.hash = "#brew";
  const again = await screen.findByRole("button", { name: "Brew" });
  await new Promise((done) => setTimeout(done, 1200));
  fireEvent.click(again);
  await screen.findByText(/^The filter is rinsed\. Empty the cup/);
});

test("scores stay when the person looks at another page", async () => {
  answers["POST /phone/brews"] = [202, request({ status: "done", brew: BREW })];
  answers["PUT /phone/brews/12/rating"] = [200, {}];
  await confirmUsual();
  await heading("Your coffee is ready");
  tap("How was this cup?: 5 out of 5");
  await screen.findByText(/^Thanks\./);
  globalThis.location.hash = "#recipes";
  await heading("Recipes");
  globalThis.location.hash = "#brew/cup";
  const five = await screen.findByRole("button", { name: "How was this cup?: 5 out of 5" });
  expect(five.getAttribute("aria-pressed")).toBe("true");
});

test("a rating that isn't saved says so, and a cup's taste goes out one save at a time", async () => {
  answers["POST /phone/brews"] = [202, request({ status: "done", brew: BREW })];
  answers["PUT /phone/brews/12/rating"] = "no answer";
  answers["PUT /phone/brews/12/taste"] = [200, {}];
  await confirmUsual();
  await heading("Your coffee is ready");
  tap("How was this cup?: 2 out of 5");
  await screen.findByText(/^Finjan couldn't save your rating/);
  tap("Score the taste too");
  tap("Acidity: 1 out of 5");
  tap("Acidity: 1 out of 5"); // takes it off again
  tap("Body: 4 out of 5");
  await screen.findByText("Saved.");
  const none = { sweetness: null, acidity: null, bitterness: null, body: null };
  const tastes = sent.filter(({ call }) => call.endsWith("/taste")).map(({ body }) => body);
  expect(tastes).toEqual([
    { ...none, acidity: 1 },
    { ...none, body: 4 },
  ]);
});

test("a hub that started again during a brew says to look at the machine", async () => {
  answers["POST /phone/brews"] = [202, request({ brew: brew({ status: "started" }) })];
  answers["GET /queue/5"] = [404, refused("brew_request_not_found")];
  await confirmUsual();
  await screen.findByText("Look at the machine and empty the cup first.", undefined, { timeout: 3000 });
  tap("Not now");
  await heading("Hello, Hakim");
  await waitFor(() => expect(screen.queryByText("Your brew")).toBeNull());
});
