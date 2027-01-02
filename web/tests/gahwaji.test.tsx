// The Gahwaji tab on a made-up hub: questions, cards and what becomes of them (#259).

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { App } from "@/app";

const PROFILE = {
  id: "hakim",
  name: "Hakim",
  language: "en",
  admin: true,
  rinse_ml: null,
  usual_recipe_id: null,
  favourite_recipe_ids: [],
};
const pour = { temperature: 93, pattern: "spiral", flow_ml_s: 3, pause_s: 0, water_ml: 240 };
const RECIPE = {
  dripper: "omni",
  dose_g: 15,
  ratio: 16,
  grind: 47,
  grinder_speed_rpm: 100,
  bypass: null,
  ice_g: 0,
  pours: [{ ...pour, agitate_before: false, agitate_after: false }],
};
const card = (more: object) => ({
  id: "c-1",
  action: "brew",
  name: "House omni",
  recipe_id: "a",
  recipe: RECIPE,
  water_ml: 240,
  one_time: null,
  changes: null,
  adjusts: null,
  bag: null,
  then_brew: false,
  ...more,
});
const SAVE = card({ action: "save_recipe", recipe_id: null });
const says = (text: string, more: object = {}): Answer => [200, { text, card: null, did: null, queue: null, ...more }];
const refuses = (status: number, code: string): Answer => [status, { error: { code, message: "No.", details: [] } }];
const lowWater = {
  request_id: 5,
  profile: "hakim",
  recipe_id: "a",
  status: "done",
  position: null,
  ready_check_answer_by: null,
  one_time: null,
  message: null,
  brewing_now: null,
  brew: {
    id: 9,
    status: "failed",
    failure: "low_water_warning",
    message: "Low.",
    water_needed_ml: 240,
    started_at: null,
    machine_reasons: [],
  },
};

type Answer = [status: number, body: unknown];
let answers: Record<string, Answer | (() => Answer | Promise<Answer>)>;
let sent: { call: string; key: string | null; body: unknown }[];

beforeEach(() => {
  answers = {
    "GET /phone": [200, { phone: { id: 3, profile: "hakim" }, profile: PROFILE, usual: null }],
    "GET /profiles/hakim/decaf": [200, { suggest: false }],
    "GET /tank": [200, { low: false, cups: 3 }],
  };
  sent = [];
  globalThis.location.hash = "#gahwaji";
  vi.stubGlobal("fetch", async (asked: Request) => {
    const call = `${asked.method} ${new URL(asked.url).pathname.replace("/api/v1", "")}`;
    if (asked.method !== "GET") {
      const body = await asked.text();
      sent.push({ call, key: asked.headers.get("Idempotency-Key"), body: body ? (JSON.parse(body) as unknown) : null });
    }
    const answer = answers[call] ?? refuses(404, "not_found");
    const [status, body] = typeof answer === "function" ? await answer() : answer;
    return Response.json(body, { status });
  });
  vi.spyOn(performance, "now").mockImplementation(() => (clock += 1000)); // no tap is a double tap
});
let clock = 0;

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const button = (name: string) => screen.findByRole<HTMLButtonElement>("button", { name });
const tap = async (name: string) => fireEvent.click(await button(name));
const box = () => screen.findByRole<HTMLInputElement>("textbox", { name: "Ask Gahwaji" });
async function say(text: string) {
  await waitFor(async () => expect((await box()).disabled).toBe(false));
  fireEvent.change(await box(), { target: { value: text } });
  await tap("Send");
}
const messages = () => (sent.at(-1)!.body as { messages: { role: string; text: string }[] }).messages;

test("a question goes with the turns before it, and New chat forgets them", async () => {
  answers["POST /phone/chat"] = says("Grind finer.\nجرّب طحنًا أنعم.");
  render(<App />);
  await say("Too sour?");
  expect((await screen.findByText("جرّب طحنًا أنعم.")).getAttribute("dir")).toBe("auto");
  await say("And now?");
  await waitFor(() => expect(messages().map(({ role }) => role)).toEqual(["user", "assistant", "user"]));
  await tap("New chat");
  await screen.findByText("What are you in the mood for?");
  await say("Hello");
  await waitFor(() => expect(messages()).toEqual([{ role: "user", text: "Hello" }]));
});

test("an answer that comes after New chat belongs to nobody", async () => {
  const slow: ((answer: Answer) => void)[] = [];
  answers["POST /phone/chat"] = () => new Promise<Answer>((resolve) => void slow.push(resolve));
  render(<App />);
  await say("Slow one");
  await screen.findByText("Gahwaji is thinking…");
  await tap("New chat");
  slow[0]!(says("Too late."));
  await new Promise((resolve) => setTimeout(resolve, 20));
  expect(screen.queryByText("Too late.")).toBeNull();
  expect((await box()).disabled).toBe(false);
});

test("with no AI it says what still works, and the question is back in the box", async () => {
  answers["POST /phone/chat"] = refuses(503, "ai_not_connected");
  render(<App />);
  await say("Hello");
  await screen.findByText(/^No AI is connected yet/);
  await screen.findByText(/"brew my usual"/);
  expect((await box()).value).toBe("Hello");
});

test("a card is saved once, and can be undone", async () => {
  answers["POST /phone/chat"] = says("", { card: SAVE });
  let tries = 0;
  answers["POST /phone/cards/c-1/confirm"] = () => {
    if ((tries += 1) === 1) throw new TypeError("no answer");
    return [200, { brew: null, can_undo: true, next: null }];
  };
  answers["POST /phone/cards/c-1/undo"] = [200, { brew: null, can_undo: false, next: null }];
  render(<App />);
  await say("A lighter one");
  await tap("Confirm");
  await screen.findByText("The hub did not reply. Try again.");
  await tap("Confirm");
  await screen.findByText("Saved in Recipes");
  const [first, second] = sent.slice(-2);
  expect(first!.key).toBe(second!.key);
  await tap("Undo");
  await screen.findByText("Undone.");
});

test("a new question closes a card that waits", async () => {
  answers["POST /phone/chat"] = says("", { card: SAVE });
  render(<App />);
  await say("A lighter one");
  await button("Confirm");
  answers["POST /phone/chat"] = says("Fine.");
  await say("Never mind");
  await screen.findByText("Fine.");
  expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
  expect(messages()[1]!.text).toBe('[Finjan card: save_recipe "House omni", stopped]');
});

test("save it and brew it: the brew's own card waits for its own Confirm", async () => {
  answers["POST /phone/chat"] = says("", { card: { ...SAVE, then_brew: true } });
  answers["POST /phone/cards/c-1/confirm"] = [200, { brew: null, can_undo: false, next: card({ id: "c-2" }) }];
  render(<App />);
  await say("Make one and brew it");
  await screen.findByText("2. Write it to your xBloom account");
  await tap("Confirm");
  await screen.findByText("Saved, and in your xBloom account.");
  await screen.findByText("Brew one cup");
  answers["POST /phone/chat"] = says("Fine.");
  await say("Not now");
  await waitFor(() => expect(messages()[1]!.text).toMatch(/^Saved, and in your xBloom account/));
  expect(sent.filter(({ call }) => call.includes("confirm"))).toHaveLength(1);
});

test("a brew card tapped again after a lost answer finds the same brew", async () => {
  answers["POST /phone/chat"] = says("", { card: card({}) });
  answers["POST /phone/cards/c-1/confirm"] = () => {
    throw new TypeError("no answer");
  };
  render(<App />);
  await say("Brew it");
  await tap("Confirm");
  await tap("Not now"); // back to the chat
  await tap("Confirm");
  await waitFor(() => expect(sent.filter(({ call }) => call.includes("confirm"))).toHaveLength(2));
  expect(sent.at(-1)!.key).toBe(sent.at(-2)!.key);
});

test("a card names the ice, and an empty Send keeps what is filled in", async () => {
  answers["POST /phone/chat"] = says("", { card: { ...SAVE, recipe: { ...RECIPE, ice_g: 96 } } });
  render(<App />);
  await say("An iced one");
  await screen.findByText("96 g of ice");
  await tap("Show the skills");
  await tap("Machine care");
  fireEvent.change(screen.getByLabelText("descale the machine"), { target: { value: "clean it" } });
  fireEvent.click((await screen.findAllByRole("button", { name: "Send" })).at(-1)!);
  expect(screen.getByLabelText<HTMLInputElement>("descale the machine").value).toBe("clean it");
});

test("a brew on low water is asked for anew, as its card is used up", async () => {
  answers["POST /phone/chat"] = says("", { card: card({}) });
  answers["POST /phone/cards/c-1/confirm"] = [200, { brew: lowWater, can_undo: false, next: null }];
  answers["POST /phone/brews"] = [202, lowWater];
  render(<App />);
  await say("Brew it");
  await tap("Confirm");
  await tap("Brew anyway");
  await waitFor(() => expect(sent.at(-1)!.call).toBe("POST /phone/brews"));
  expect(sent.at(-1)!.body).toMatchObject({ recipe_id: "a", ready: { brew_on_low_water: true } });
});

test("a card the hub no longer knows can't be tapped again", async () => {
  answers["POST /phone/chat"] = says("", { card: SAVE });
  answers["POST /phone/cards/c-1/confirm"] = refuses(409, "card_closed");
  render(<App />);
  await say("Save it");
  await tap("Confirm");
  await waitFor(() => expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull());
  expect(screen.getAllByText(/can't be used any more/).length).toBeGreaterThan(0);
});

test("each skill asks, opens its page, or has blanks to fill in", async () => {
  answers["POST /phone/chat"] = says("Done.");
  render(<App />);
  await tap("Fix the taste");
  await tap("Too sour");
  await waitFor(() => expect(messages()[0]!.text).toBe("My last cup was too sour. What should I change?"));
  await waitFor(async () => expect((await button("Show the skills")).disabled).toBe(false));
  await tap("Show the skills");
  await tap("Machine care");
  const sends = await screen.findAllByRole<HTMLButtonElement>("button", { name: "Send" });
  expect(sends[0]!.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("descale the machine"), { target: { value: " clean it " } });
  fireEvent.click(sends[0]!);
  await waitFor(() => expect(messages().at(-1)!.text).toBe("How do I clean it?"));
  await waitFor(async () => expect((await button("Show the skills")).disabled).toBe(false));
  await tap("Show the skills");
  await tap("My report");
  await waitFor(() => expect(globalThis.location.hash).toBe("#gahwaji/report"));
});
