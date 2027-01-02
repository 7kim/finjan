// The app on a made-up hub: who it opens for, what it sends, and what it says when things fail.

import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { App } from "@/app";

const phone = (language = "en") => ({
  phone: { id: 3, profile: "hakim", signed_in_at: "2026-12-27T07:00:00Z" },
  profile: {
    id: "hakim",
    name: "Hakim",
    language,
    admin: false,
    keeps_data: true,
    rinse_ml: null,
    caffeine_cut_off_hour: null,
  },
  usual: null,
});
const refused = (code: string, message = "The hub's own words.") => ({
  error: { code, message, details: [] },
});
const MACHINE = { connected: true, link: "connected", busy: false };
const QUEUE = { busy: false, running: null, waiting: [] };

type Answer = [status: number, body: unknown];
let answers: Record<string, Answer>;
let sent: { call: string; surface: string | null; body: unknown }[];
let offline: boolean;

beforeEach(() => {
  answers = {
    "GET /phone": [200, phone()],
    "GET /machine": [200, MACHINE],
    "GET /queue": [200, QUEUE],
  };
  sent = [];
  offline = false;
  globalThis.location.hash = "";
  vi.stubGlobal("fetch", async (request: Request) => {
    if (offline) throw new TypeError("Failed to fetch");
    const call = `${request.method} ${new URL(request.url).pathname.replace("/api/v1", "")}`;
    if (request.method !== "GET") {
      const body = await request.text();
      sent.push({
        call,
        surface: request.headers.get("Finjan-Surface"),
        body: body ? (JSON.parse(body) as unknown) : null,
      });
    }
    const [status, body] = answers[call] ?? [404, refused("not_found")];
    return Response.json(body, { status });
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const title = (name: string) => screen.findByRole("heading", { level: 1, name });
const pick = (name: string) => fireEvent.click(screen.getByRole("radio", { name }));
const tap = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

test("a signed-in phone opens on its person, with the machine's state and five tabs", async () => {
  render(<App />);
  await title("Hello, Hakim");
  await screen.findByText("The machine is free.");
  const tabs = screen.getAllByRole("link").filter((link) => link.closest("nav"));
  expect(tabs.map((tab) => tab.textContent)).toEqual(["Brew", "Recipes", "Gahwaji", "My cups", "Machine"]);
  expect(tabs.map((tab) => tab.getAttribute("aria-current"))).toEqual(["page", null, null, null, null]);
});

test.each([
  [{ ...MACHINE, connected: false, link: "disconnected" }, QUEUE, "Not connected to the machine"],
  [{ ...MACHINE, connected: false, link: "connecting" }, QUEUE, "Connecting to the machine…"],
  [{ ...MACHINE, connected: false, link: "not_found" }, QUEUE, /^Can't reach the machine/],
  [{ ...MACHINE, busy: true }, QUEUE, "The machine is busy with a brew."],
  [
    { ...MACHINE, busy: true },
    { busy: true, running: { who: { name: "Brother", guest: false } }, waiting: [] },
    "The machine is brewing for Brother.",
  ],
])("the machine's state reads plainly (%#)", async (machine, queue, line) => {
  answers["GET /machine"] = [200, machine];
  answers["GET /queue"] = [200, queue];
  render(<App />);
  await screen.findByText(line);
});

test("a machine that can't be read says so", async () => {
  answers["GET /machine"] = [500, refused("internal_error")];
  render(<App />);
  await screen.findByText("Finjan couldn't read the machine just now.");
});

test("a new phone signs in with the code, and says it is an iPhone", async () => {
  answers["GET /phone"] = [401, refused("phone_not_signed_in")];
  answers["POST /phone/sign-in"] = [200, phone()];
  render(<App />);
  await title("Sign in this phone");
  const field = screen.getByLabelText("Code from the Pi");
  fireEvent.change(field, { target: { value: "123 456" } });
  tap("Sign in");
  await title("Hello, Hakim");
  expect(sent).toEqual([{ call: "POST /phone/sign-in", surface: "iphone", body: { code: "123456" } }]);
});

test("a short code isn't sent, and a wrong one can be typed again", async () => {
  answers["GET /phone"] = [401, refused("phone_not_signed_in")];
  answers["POST /phone/sign-in"] = [403, refused("sign_in_code_wrong", "That code isn't right.")];
  render(<App />);
  await title("Sign in this phone");
  const field = screen.getByLabelText<HTMLInputElement>("Code from the Pi");
  fireEvent.change(field, { target: { value: "123" } });
  tap("Sign in");
  expect(screen.getByRole("alert").textContent).toBe("Type all 6 digits of the code from the Pi.");
  expect(sent).toEqual([]);
  fireEvent.change(field, { target: { value: "000000" } });
  tap("Sign in");
  await screen.findByText("That code isn't right.");
  expect(field.value).toBe("");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Sign in" }).disabled).toBe(false);
});

test("without Tailscale the app says to turn it on, and Try again opens it", async () => {
  answers["GET /phone"] = [403, refused("not_over_tailscale", "Turn on Tailscale on this phone.")];
  render(<App />);
  await title("Turn on Tailscale");
  screen.getByText("Turn on Tailscale on this phone.");
  answers["GET /phone"] = [200, phone()];
  tap("Try again");
  await title("Hello, Hakim");
});

test("a hub that can't be reached says so", async () => {
  offline = true;
  render(<App />);
  await title("Can't reach Finjan");
  offline = false;
  tap("Try again");
  await title("Hello, Hakim");
});

test("an Arabic profile opens right to left, with the hub's messages in Arabic", async () => {
  answers["GET /phone"] = [200, phone("ar")];
  render(<App />);
  await title("أهلًا، Hakim");
  expect(document.documentElement.dir).toBe("rtl");
  expect(document.documentElement.lang).toBe("ar");
  await screen.findByText("الآلة متاحة.");
});

test("the language changes at once, is saved, and says when it isn't", async () => {
  globalThis.location.hash = "#machine/settings/language";
  answers["PUT /profiles/hakim/language"] = [200, phone("ar").profile];
  render(<App />);
  await title("Language");
  pick("العربية");
  await title("اللغة");
  await screen.findByText("تم الحفظ.");
  expect(sent).toEqual([
    { call: "PUT /profiles/hakim/language", surface: "iphone", body: { language: "ar" } },
  ]);
  offline = true;
  pick("English");
  await screen.findByText(/^Finjan couldn't save the language/);
});

test("signing out takes two taps", async () => {
  globalThis.location.hash = "#machine/settings/people";
  answers["DELETE /phone"] = [200, phone().phone];
  render(<App />);
  await title("This phone");
  tap("Sign out of this phone");
  tap("Keep me signed in");
  expect(sent).toEqual([]);
  tap("Sign out of this phone");
  tap("Sign out");
  await title("Sign in this phone");
  expect(sent).toEqual([{ call: "DELETE /phone", surface: "iphone", body: null }]);
});

const comeBack = () => fireEvent(document, new Event("visibilitychange"));

test("a phone signed out on the Pi shows sign-in when the app is back on the screen", async () => {
  render(<App />);
  await title("Hello, Hakim");
  answers["GET /phone"] = [401, refused("phone_not_signed_in")];
  comeBack();
  await title("Sign in this phone");
});

test("someone else signed in with today's app is greeted when this one is back", async () => {
  render(<App />);
  await title("Hello, Hakim");
  const other = phone();
  answers["GET /phone"] = [
    200,
    { ...other, phone: { ...other.phone, id: 4 }, profile: { ...other.profile, name: "Brother" } },
  ];
  comeBack();
  await title("Hello, Brother");
});

test("a read that fails when the app is back signs nobody out", async () => {
  render(<App />);
  await title("Hello, Hakim");
  await screen.findByText("The machine is free.");
  for (const fail of [
    () => (offline = true),
    () => {
      offline = false;
      answers["GET /phone"] = [500, refused("internal_error")];
      answers["GET /machine"] = [500, refused("internal_error")];
    },
  ]) {
    fail();
    comeBack();
    // The machine's line is read at the same moment, so the phone's answer is in too.
    await screen.findByText("Finjan couldn't read the machine just now.");
    await new Promise((done) => setTimeout(done, 20));
    await title("Hello, Hakim");
  }
});

test("an address the app doesn't know opens the Brew tab", async () => {
  globalThis.location.hash = "#nowhere";
  render(<App />);
  await title("Hello, Hakim");
});
