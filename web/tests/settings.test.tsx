// The Settings page on a made-up hub: what each change sends, and what shows when it isn't saved.

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { App } from "@/app";

const PROFILE = {
  id: "hakim",
  name: "Hakim",
  language: "en",
  admin: true,
  keeps_data: true,
  rinse_ml: 60,
  caffeine_cut_off_hour: 16,
};
const PHONE = { id: 3, profile: "hakim", signed_in_at: "2026-12-27T07:00:00Z" };
const NO_KEYS = {
  connections: [
    { ai: "gemini", connected: false, in_use: false },
    { ai: "claude", connected: false, in_use: false },
  ],
};
const PERSON = { id: "hakim", name: "Hakim", connected: true, last_success_at: null, sync_error: null };
const recipe = (id: string, brewable = true) => ({ id, name: `Recipe ${id}`, brewable, water_ml: 250 });
const refused = (code: string, message: string) => ({ error: { code, message, details: [] } });

let answers: Record<string, [status: number, body: unknown] | "no answer">;
let sent: [call: string, body: unknown][];

beforeEach(() => {
  answers = {
    "GET /phone": [200, { phone: PHONE, profile: PROFILE, usual: null }],
    "GET /idle": [200, { screensaver: { mode: "both" } }],
    "GET /phone/taste-notes": [200, { notes: [{ id: 1, note: "No milk" }, { id: 2, note: "Likes light" }] }],
    "GET /phone/computers": [200, { phones: [] }],
    "GET /guest/menu": [200, { recipes: [recipe("a")], most: 6 }],
    "GET /profiles/hakim/recipes": [200, { recipes: [recipe("a"), recipe("b"), recipe("c", false)] }],
    "GET /phone/ai": [200, NO_KEYS],
    "GET /phone/setup": [200, { profiles: [PERSON, { ...PERSON, id: "brother", name: "Brother", connected: false }] }],
  };
  sent = [];
  vi.stubGlobal("fetch", async (request: Request) => {
    const call = `${request.method} ${new URL(request.url).pathname.replace("/api/v1", "")}`;
    if (request.method !== "GET") {
      const body = await request.text();
      sent.push([call, body ? (JSON.parse(body) as unknown) : null]);
    }
    const answer = answers[call] ?? [404, refused("not_found", "Not found.")];
    if (answer === "no answer") throw new TypeError("Failed to fetch");
    return Response.json(answer[1], { status: answer[0] });
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function open(at: string, title: string) {
  globalThis.location.hash = `#machine/settings${at}`;
  render(<App />);
  await screen.findByRole("heading", { level: 1, name: title });
}
const radio = (name: string) => screen.getByRole<HTMLInputElement>("radio", { name });
const tap = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

test("each line says what is set now", async () => {
  await open("", "Settings");
  await screen.findByRole("link", { name: "Guest menu 1 recipe" });
  await screen.findByRole("link", { name: "AI for the house No key saved" });
  await screen.findByRole("link", { name: "What Gahwaji remembers 2 notes" });
  await screen.findByRole("link", { name: "Screensaver coffees Our bag and examples" });
  screen.getByRole("link", { name: "Filter rinse 60 ml" });
  screen.getByRole("link", { name: "Suggest decaf after 16:00" });
  screen.getByRole("link", { name: "Language English" });
});

test("another person has no guest menu, AI key or xBloom logins to set", async () => {
  answers["GET /phone"] = [200, { phone: PHONE, profile: { ...PROFILE, admin: false }, usual: null }];
  await open("", "Settings");
  const links = screen.getAllByRole("link").filter((link) => !link.closest("nav"));
  expect(links.map((link) => link.getAttribute("href")?.split("/").at(-1))).toEqual([
    "saver",
    "rinse",
    "decaf",
    "memory",
    "connect",
    "language",
    "people",
  ]);
  cleanup();
  await open("/ai", "Settings");
});

test("a choice shows at once, and goes back when the hub couldn't save it", async () => {
  await open("/decaf", "Suggest decaf after");
  expect(radio("16:00").checked).toBe(true);
  answers["PUT /profiles/hakim/caffeine-cut-off"] = [200, { ...PROFILE, caffeine_cut_off_hour: null }];
  fireEvent.click(radio("Never"));
  expect(radio("Never").checked).toBe(true);
  await screen.findByText("Saved.");
  expect(radio("Never").checked).toBe(true);
  answers["PUT /profiles/hakim/caffeine-cut-off"] = "no answer";
  fireEvent.click(radio("5:00"));
  await screen.findByText("Finjan couldn't save that. Try again.");
  expect(radio("Never").checked).toBe(true);
  expect(sent).toEqual([
    ["PUT /profiles/hakim/caffeine-cut-off", { hour: null }],
    ["PUT /profiles/hakim/caffeine-cut-off", { hour: 5 }],
  ]);
});

test("the rinse and the screensaver send what was picked", async () => {
  answers["PUT /profiles/hakim/filter-rinse"] = [200, { ...PROFILE, rinse_ml: 75 }];
  await open("/rinse", "Filter rinse");
  fireEvent.click(radio("75 ml"));
  await screen.findByText("Saved.");
  cleanup();
  answers["PUT /screensaver"] = [200, { mode: "bag" }];
  await open("/saver", "Screensaver coffees");
  await waitFor(() => expect(radio("Our bag and examples").checked).toBe(true));
  fireEvent.click(radio("Our bag only"));
  await screen.findByText(/^Saved\./);
  expect(radio("Our bag only").checked).toBe(true);
  expect(sent).toEqual([
    ["PUT /profiles/hakim/filter-rinse", { ml: 75 }],
    ["PUT /screensaver", { mode: "bag", profile_id: "hakim" }],
  ]);
});

test("a setting that can't be read says so, and Try again reads it", async () => {
  answers["GET /idle"] = "no answer";
  await open("/saver", "Screensaver coffees");
  await screen.findByText(/^Check that Tailscale is on/);
  answers["GET /idle"] = [200, { screensaver: { mode: "examples" } }];
  tap("Try again");
  await waitFor(() => expect(radio("Example coffees only").checked).toBe(true));
});

test("the guest menu takes brewable recipes, and says why one can't go on", async () => {
  await open("/guests", "Guest menu");
  await screen.findByText("1 of 6 on the guest menu");
  expect(screen.getAllByRole("switch")).toHaveLength(2);
  answers["PUT /phone/guest-menu/b"] = [200, { recipes: [recipe("a"), recipe("b")], most: 6 }];
  fireEvent.click(screen.getByRole("switch", { name: /Recipe b/ }));
  await screen.findByText("2 of 6 on the guest menu");
  answers["DELETE /phone/guest-menu/a"] = [409, refused("guest_menu_full", "The guest menu is full.")];
  fireEvent.click(screen.getByRole("switch", { name: /Recipe a/ }));
  await screen.findByRole("alert");
  expect(screen.getByRole<HTMLInputElement>("switch", { name: /Recipe a/ }).checked).toBe(true);
});

test("a note is deleted, and one already gone reads the list again", async () => {
  await open("/memory", "What Gahwaji remembers");
  await screen.findByText("No milk");
  answers["DELETE /phone/taste-notes/1"] = [200, { notes: [{ id: 2, note: "Likes light" }] }];
  tap("Delete: No milk");
  await waitFor(() => expect(screen.queryByText("No milk")).toBeNull());
  answers["DELETE /phone/taste-notes/2"] = [404, refused("taste_note_not_found", "Gone.")];
  answers["GET /phone/taste-notes"] = [200, { notes: [] }];
  tap("Delete: Likes light");
  await screen.findByText("Nothing yet.");
});

test("Connect Claude makes one line, and lists and removes the computers", async () => {
  await open("/connect", "Connect Claude");
  await screen.findByText("None yet.");
  answers["POST /phone/computers/code"] = [200, { code: "ABC234", expires_at: "2027-01-01T08:10:00Z" }];
  tap("Connect a computer");
  await screen.findByText(/^curl -s http.*\/connect \| bash -s ABC234$/);
  const computer = { ...PHONE, id: 9, last_seen_at: PHONE.signed_in_at, ai: "claude" };
  answers["GET /phone/computers"] = [200, { phones: [computer] }];
  tap("I ran it");
  await screen.findByText(/^Claude, connected/);
  answers["DELETE /phone/computers/9"] = [200, computer];
  answers["GET /phone/computers"] = [200, { phones: [] }];
  tap("Remove");
  await screen.findByText("None yet.");
});

test("the AI key is tested, saved and removed, and never stays on the screen", async () => {
  await open("/ai", "AI for the house");
  await screen.findByText("No key saved");
  answers["PUT /phone/ai/claude"] = [422, refused("ai_key_refused", "The AI didn't take this key.")];
  fireEvent.click(radio("Claude"));
  type("API key", " wrong ");
  tap("Test and save");
  await screen.findByRole("alert");
  expect(screen.getByLabelText<HTMLInputElement>("API key").value).toBe("");
  const saved = { connections: [NO_KEYS.connections[0], { ai: "claude", connected: true, in_use: true }] };
  answers["PUT /phone/ai/claude"] = [200, saved];
  type("API key", "right");
  tap("Test and save");
  await screen.findByText("The key works and is saved.");
  screen.getByText("Key saved and in use");
  answers["DELETE /phone/ai/claude"] = "no answer";
  tap("Remove this key");
  await screen.findByText(/^Finjan didn't answer/);
  expect(sent).toEqual([
    ["PUT /phone/ai/claude", { key: "wrong" }],
    ["PUT /phone/ai/claude", { key: "right" }],
    ["DELETE /phone/ai/claude", null],
  ]);
});

test("the owner renames a person and saves an xBloom login", async () => {
  await open("/people", "People, phones, xBloom");
  await screen.findByRole("link", { name: "Brother No login saved" });
  cleanup();
  await open("/people/hakim", "Hakim");
  await screen.findByText(/^Login saved/);
  answers["PUT /phone/setup/hakim/name"] = [200, { ...PERSON, name: "Hakeem" }];
  type("Display name", "Hakeem");
  tap("Save name");
  await screen.findByRole("heading", { level: 1, name: "Hakeem" });
  const message = "xBloom didn't accept this login.";
  answers["PUT /phone/setup/hakim/xbloom"] = [422, refused("owner_setup_invalid", message)];
  type("xBloom email", "me@example.invalid");
  type("xBloom password", "fake-pass");
  tap("Save and sync");
  await screen.findByText(message);
  expect(screen.getByLabelText<HTMLInputElement>("xBloom password").value).toBe("");
  expect(sent).toEqual([
    ["PUT /phone/setup/hakim/name", { name: "Hakeem" }],
    ["PUT /phone/setup/hakim/xbloom", { email: "me@example.invalid", password: "fake-pass" }],
  ]);
});

test("settings changed elsewhere show when the app is back on the screen", async () => {
  await open("", "Settings");
  screen.getByRole("link", { name: "Filter rinse 60 ml" });
  answers["GET /phone"] = [200, { phone: PHONE, profile: { ...PROFILE, rinse_ml: 75 }, usual: null }];
  fireEvent(document, new Event("visibilitychange"));
  await screen.findByRole("link", { name: "Filter rinse 75 ml" });
});

test("a page on a phone the Pi removed shows sign-in", async () => {
  answers["GET /phone/taste-notes"] = [401, refused("phone_not_signed_in", "Sign in.")];
  globalThis.location.hash = "#machine/settings/memory";
  render(<App />);
  await screen.findByRole("heading", { level: 1, name: "Sign in this phone" });
});
