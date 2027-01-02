// The chat with Gahwaji (#69), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { t } from "../../src/finjan/api/i18n/strings.js";
import { cardLines, sentenceParts } from "../../src/finjan/api/i18n/chat_lines.js";
import { SKILLS, showChat } from "../../src/finjan/api/iphone_app/chat.js";

globalThis.document = {
  createElement: () => ({
    children: [],
    append(...given) {
      this.children.push(...given);
    },
  }),
};

const good = (text) => ({ ok: true, status: 200, data: { text } });
const bad = (status, code) => ({ ok: false, status, data: { error: { code } } });
const settle = () => new Promise((done) => setImmediate(done));

let clock = 0;
performance.now = () => clock;

/** ``decaf`` answers the caffeine cut-off's read; it never takes one of ``answers``. */
function page(answers, decaf = async () => ({ ok: true, status: 200, data: { suggest: false } })) {
  const els = {};
  const $ = (id) =>
    (els[id] ??= {
      value: "",
      children: [],
      replaceChildren(...given) {
        this.children = given;
      },
    });
  const sent = [];
  const lost = [];
  let lang = "en";
  const brews = [];
  const kept = [];
  const opened = [];
  const call = async (path, { method, body, headers } = {}) => {
    if (path.includes("/decaf?")) return decaf(path);
    sent.push(headers ? { path, method, body, headers } : { path, method, body });
    const answer = await answers.shift();
    if (answer instanceof Error) throw answer;
    return answer;
  };
  const chat = showChat({
    call,
    $,
    lang: () => lang,
    problem: (status) => lost.push(status),
    onBrew: (card) => brews.push(card),
    onSaved: () => kept.push(true),
    onOpen: (id) => opened.push(id),
  });
  chat.open("hakim");
  const ask = (text) => {
    $("chat-text").value = text;
    return $("chat-form").onsubmit({ preventDefault() {} });
  };
  const said = () =>
    $("chat-turns").children.map(({ children }) => children.map((part) => part.textContent));
  // The newest card's parts, and a tap on one of its buttons.
  const box = () => $("chat-turns").children.at(-1).children.at(-1);
  const buttons = () => box().children.filter(({ onclick }) => onclick);
  const tap = (name, after = 1000) => {
    clock += after;
    return buttons().find(({ textContent }) => textContent === name).onclick();
  };
  const names = () => buttons().map(({ textContent }) => textContent);
  return { $, chat, sent, lost, ask, said, box, tap, names, brews, kept, opened, speak: (to) => (lang = to) };
}

test("each question goes with the turns before it, and both languages show", async () => {
  const { $, chat, sent, ask, said, speak } = page([good("Your V60."), good("٣ أكواب")]);
  assert.equal($("chat-empty").hidden, false);
  await ask("  What do I brew most? ");
  assert.equal($("chat-text").value, "");
  await ask("كم كوبًا؟");
  assert.deepEqual(sent[1], {
    path: "/phone/chat",
    method: "POST",
    body: {
      messages: [
        { role: "user", text: "What do I brew most?" },
        { role: "assistant", text: "Your V60." },
        { role: "user", text: "كم كوبًا؟" },
      ],
    },
  });
  assert.deepEqual(said().at(-1), ["Gahwaji", "٣ أكواب"]);
  assert.equal($("chat-turns").children[0].children[1].dir, "auto");
  speak("ar");
  chat.redraw();
  assert.deepEqual(said().at(-1), ["قهوجي", "٣ أكواب"]);
});

test("while Gahwaji thinks, nothing more can be sent", async () => {
  let answer;
  const { $, sent, ask } = page([new Promise((done) => (answer = done))]);
  const first = ask("Hi");
  assert.equal($("chat-wait").textContent, "Gahwaji is thinking…");
  assert.equal($("chat-send").disabled, true);
  await ask("Hi again");
  assert.equal(sent.length, 1);
  answer(good("Hello"));
  await first;
  assert.equal($("chat-wait").textContent, "");
  assert.equal($("chat-send").disabled, false);
});

test("a failed question goes back in the box, says why, and isn't sent twice", async () => {
  const { $, sent, lost, ask, said } = page([
    bad(409, "ai_not_connected"),
    bad(422, "ai_key_refused"),
    bad(502, "ai_limit_reached"),
    bad(502, "ai_unavailable"),
    new Error("offline"),
    bad(401, "phone_not_signed_in"),
  ]);
  for (const why of [/save a key/, /no longer accepts/, /no use left/, /didn't answer/, /hub did not/]) {
    await ask("Hi");
    assert.match($("chat-message").textContent, why);
    assert.equal($("chat-text").value, "Hi");
    assert.deepEqual(said(), []);
  }
  await ask("Hi");
  assert.deepEqual(lost, [401]);
  assert.equal(sent.at(-1).body.messages.length, 1);
});

test("a long chat sends only what the hub takes, starting with the person", async () => {
  const { sent, ask } = page(Array.from({ length: 13 }, () => good("x".repeat(30000))));
  for (let turn = 0; turn < 13; turn += 1) await ask(`Question ${turn}`);
  const { messages } = sent.at(-1).body;
  assert.equal(messages.length, 21);
  assert.equal(messages[0].role, "user");
  assert.equal(messages[1].text.length, 19000);
});

test("a new chat or another person never sees the old one, or its late answer", async () => {
  let answer;
  const { $, chat, ask, said } = page([good("Hello"), new Promise((done) => (answer = done))]);
  await ask("Hi");
  chat.open("hakim");
  assert.equal(said().length, 2);
  const late = ask("My secret taste?");
  chat.open("brother");
  assert.deepEqual(said(), []);
  answer(good("Dark roast"));
  await late;
  await settle();
  assert.deepEqual(said(), []);
  assert.equal($("chat-send").disabled, false);
});

const RECIPE = {
  dripper: "omni",
  dose_g: 15,
  ratio: 16,
  grind: 60,
  grinder_speed_rpm: 90,
  pours: [
    {
      water_ml: 45,
      temperature: 92,
      pattern: "spiral",
      flow_ml_s: 3.5,
      pause_s: 30,
      agitate_before: false,
      agitate_after: true,
    },
    {
      water_ml: 195,
      temperature: "room temperature",
      pattern: "center",
      flow_ml_s: 3,
      pause_s: 0,
      agitate_before: false,
      agitate_after: false,
    },
  ],
  bypass: null,
};
const SAVE = {
  id: "c-1",
  action: "save_recipe",
  name: "Morning",
  recipe_id: null,
  recipe: RECIPE,
  water_ml: 240,
  one_time: null,
  changes: null,
  bag: null,
};
const BREW = { ...SAVE, id: "c-2", action: "brew", recipe_id: "r-1" };
const offered = (card) => ({ ok: true, status: 200, data: { text: "Here it is.", card } });
const done = (can_undo) => ({ ok: true, status: 200, data: { brew: null, can_undo } });

test("a card shows everything it would save or brew, in both languages", () => {
  assert.deepEqual(cardLines(SAVE), [
    "Omni dripper",
    "15 g at 1:16",
    "Grind 60, 90 RPM",
    "Pour 1: 45 ml, 92 °C, Spiral, 3.5 ml/s · shake after · then wait 30 s",
    "Pour 2: 195 ml, Room temperature, Centre, 3 ml/s",
    "240 ml of water in all",
  ]);
  const cup = { ...BREW, one_time: { dose_g: 15, ratio: 16 }, recipe: { ...RECIPE, grind: 0 } };
  assert.deepEqual(cardLines(cup).slice(1, 3), ["For this cup only: 15 g at 1:16", "No grinding"]);
  const bag = {
    name: "Guji",
    weight_g: 250,
    origin: "Ethiopia",
    roast_date: "2026-12-01",
    price: 60,
    rest_from_days: 7,
    rest_to_days: 30,
  };
  assert.equal(cardLines({ ...SAVE, recipe: null, bag }).length, 5);
  const few = { ...bag, origin: null, roast_date: null, price: null, rest_from_days: null };
  assert.deepEqual(cardLines({ ...SAVE, recipe: null, bag: few }), ["250 g"]);
  assert.match(cardLines(SAVE, "ar").join(" "), /الطحن 60/);
});

test("the coach's card says the one change first, in both languages", () => {
  const first = (setting, by, lang) => cardLines({ ...SAVE, adjusts: { setting, by } }, lang)[0];
  assert.equal(first("grind", -3), "Only the grind changes: 63 to 60, finer");
  assert.equal(first("temperature", 2), "Only the temperature changes: 2 °C hotter");
  assert.equal(first("ratio", 1.5), "Only the ratio changes: 1:14.5 to 1:16, more water");
  assert.equal(first("grind", 3, "ar"), "يتغيّر الطحن فقط: من 57 إلى 60، أخشن");
});

test("a save happens only on Confirm, once, and Undo takes it back", async () => {
  const lostReply = new Error("no reply");
  const { sent, ask, tap, names, $ } = page([offered(SAVE), lostReply, done(true), done(false)]);
  await ask("Save it");
  assert.equal(sent.length, 1);
  assert.deepEqual(names(), ["Confirm", "Stop"]);
  await tap("Confirm");
  assert.equal($("chat-message").hidden, false);
  await tap("Confirm");
  assert.equal(sent[1].path, "/phone/cards/c-1/confirm");
  assert.equal(sent[1].headers["Idempotency-Key"], sent[2].headers["Idempotency-Key"]);
  assert.deepEqual(names(), ["Undo"]);
  await tap("Undo");
  assert.equal(sent[3].path, "/phone/cards/c-1/undo");
  assert.deepEqual(names(), []);
});

test("Stop asks the hub for nothing, and Gahwaji is told what became of the card", async () => {
  const { sent, ask, tap, names } = page([offered(SAVE), good("Fine.")]);
  await ask("Save it");
  await tap("Stop");
  assert.deepEqual(names(), []);
  assert.equal(sent.length, 1);
  await ask("Thanks");
  assert.equal(
    sent[1].body.messages[1].text,
    'Here it is.\n[Finjan card: save_recipe "Morning", stopped]',
  );
});

test("a new question closes a card nobody confirmed", async () => {
  const { sent, ask, said } = page([offered(SAVE), good("Fine.")]);
  await ask("Save it");
  await ask("What is a V60?");
  assert.match(sent[1].body.messages[1].text, /stopped\]$/);
  assert.equal(said().length, 4);
});

test("a brew's card says what must be in place, its Confirm starts it, and it has no Undo", async () => {
  const { chat, sent, ask, tap, names, brews, box, speak } = page([offered(BREW)]);
  await ask("Brew it");
  const inPlace = () => {
    const at = box().children.findIndex(({ textContent }) => textContent === t("en", "ready.legend") || textContent === t("ar", "ready.legend"));
    return box().children[at + 1].children.map(({ textContent }) => textContent);
  };
  assert.deepEqual(inPlace(), ["Beans in the grinder", "A filter in the dripper", "A cup under the dripper"]);
  speak("ar");
  chat.redraw();
  assert.deepEqual(inPlace(), ["حبوب في المطحنة", "فلتر في المقطّر", "كوب تحت المقطّر"]);
  speak("en");
  chat.redraw();
  await tap("Confirm");
  assert.deepEqual(brews, [BREW]);
  assert.equal(sent.length, 1);
  assert.deepEqual(names(), ["Confirm", "Stop"]);
  chat.confirmed("c-2");
  chat.redraw();
  assert.deepEqual(names(), []);
});

test("after the cut-off the brew card suggests decaf, and Confirm never waits for it (#78, #251)", async () => {
  const line = (box) => box().children.find(({ className }) => className === "note")?.textContent;
  let asked;
  let late;
  const { ask, tap, names, brews, box, chat, speak } = page([offered(BREW)], (path) => {
    asked = path;
    return new Promise((done) => (late = done));
  });
  await ask("Brew it");
  assert.match(asked, new RegExp(`^/profiles/hakim/decaf\\?recipe_id=${BREW.recipe_id}$`));
  assert.equal(line(box), undefined);
  await tap("Confirm");
  assert.equal(brews.length, 1, "the read hasn't answered yet");

  late({ ok: true, status: 200, data: { suggest: true, cut_off_hour: 15, bag_id: 4, bag_name: "Swiss Water" } });
  await settle();
  assert.match(line(box), /past your 15:00 caffeine cut-off.*Swiss Water/);
  assert.deepEqual(names(), ["Confirm", "Stop"], "a note, and no button for the bag");
  // The line moved the buttons, so a tap already on its way to Stop is no yes.
  await tap("Confirm", 300);
  assert.equal(brews.length, 1);
  await tap("Confirm");
  assert.equal(brews.length, 2);
  speak("ar");
  chat.redraw();
  assert.match(line(box), /الكافيين.*Swiss Water/);
});

test("a decaf read that fails leaves the card and its Confirm as they were (#251)", async () => {
  const failures = [
    async () => { throw new Error("lost"); },
    async () => bad(500, "internal"),
  ];
  for (const decaf of failures) {
    const { ask, tap, names, brews } = page([offered(BREW)], decaf);
    await ask("Brew it");
    await settle();
    assert.deepEqual(names(), ["Confirm", "Stop"]);
    await tap("Confirm");
    assert.equal(brews.length, 1);
  }
});

test("the 10 skills show first, and those that wait for a later ticket say so", () => {
  const { $, opened } = page([]);
  const skills = $("skills").children;
  skills.find(({ textContent }) => textContent === "Dial in a bean").onclick();
  assert.deepEqual(opened, ["dial_in"]);
  assert.equal($("skill-form").hidden, true);
  assert.equal(skills.length, 10);
  assert.deepEqual(
    skills.filter(({ disabled }) => disabled).map(({ textContent }) => textContent),
    ["Schedule (coming)"],
  );
});

test("every skill's sentence has its blanks and a hint for each, in both languages", () => {
  for (const { id, blanks } of SKILLS.filter((one) => one.blanks)) {
    for (const lang of ["en", "ar"]) {
      const found = sentenceParts(id, lang).filter((_, at) => at % 2 === 1);
      assert.deepEqual(found.sort(), [...blanks].sort());
      for (const blank of blanks) assert.notEqual(t(lang, `skill.${id}.${blank}`), "");
    }
  }
});

test("a skill hides the buttons, and its filled sentence is asked", async () => {
  const { $, sent, speak, chat, ask } = page([good("Added."), good("Hi.")]);
  const submit = () => $("skill-form").onsubmit({ preventDefault() {} });
  $("skills").children.find(({ textContent }) => textContent === "Add beans").onclick();
  assert.equal($("skills").hidden, true);
  assert.equal($("skill-form").hidden, false);
  const blanks = () => $("skill-sentence").children.filter(({ blank }) => blank);
  blanks()[0].value = "250";
  await submit();
  assert.equal(sent.length, 0); // two blanks are still empty
  chat.redraw();
  assert.equal(blanks()[0].value, "250");
  blanks()[1].value = " Guji ";
  blanks()[2].value = "20 December";
  await submit();
  assert.equal(sent[0].body.messages[0].text, "Add a 250 g bag of Guji, roasted on 20 December.");
  assert.equal($("skill-form").hidden, true);
  assert.equal($("skills").hidden, true);
  await ask("Typing works too");
  assert.equal(sent.length, 2);
  speak("ar");
  $("skills-open").onclick();
  assert.equal($("skills").hidden, false);
  assert.equal($("skills").children[0].textContent, "حضّر قهوتي");
});

test("a taste note's card shows its words, and the list is read again after it", async () => {
  const NOTE = { ...SAVE, action: "remember_taste", name: "Likes light coffee", recipe: null };
  const { ask, tap, kept } = page([offered(NOTE), done(true), done(false)]);
  assert.deepEqual(cardLines(NOTE), []);
  await ask("I like it light");
  assert.equal(kept.length, 0);
  await tap("Confirm");
  assert.equal(kept.length, 1);
  await tap("Undo");
  assert.equal(kept.length, 2);
});

test("save it and brew it: every step is on the card, and the brew's card comes after", async () => {
  const BOTH = { ...SAVE, then_brew: true };
  const NEXT = { ...SAVE, id: "next", action: "brew", recipe_id: "x-1", then_brew: false };
  const went = { ok: true, status: 200, data: { brew: null, can_undo: false, next: NEXT } };
  const { chat, ask, tap, names, said, sent, brews } = page([offered(BOTH), went, good("Enjoy.")]);
  assert.deepEqual(cardLines(BOTH).slice(0, 4), [
    "1. Save the recipe",
    "2. Write it to your xBloom account",
    "3. Ask you to confirm that all is in place",
    "4. Brew one cup",
  ]);
  await ask("Save it and brew it");
  assert.equal(brews.length, 0);
  await tap("Confirm");
  // Saved, and the brew waits for its own Confirm.
  assert.deepEqual(brews, []);
  assert.deepEqual(names(), ["Confirm", "Stop"]);
  await tap("Confirm", 500); // the second tap of a double tap on the save
  assert.deepEqual(brews, []);
  await tap("Confirm");
  assert.deepEqual(brews, [NEXT]);
  assert.match(said().at(-1).join(" "), /Saved, and in your xBloom account/);
  chat.confirmed("next");
  await ask("Thanks");
  assert.match(sent.at(-1).body.messages[1].text, /in your xBloom account.*card: brew .* confirmed\]/s);
});

test("save it and brew it: when the sync fails nothing brews, and the card says so", async () => {
  const BOTH = { ...SAVE, then_brew: true };
  const { ask, tap, names, box, sent, brews } = page([
    offered(BOTH),
    { ok: true, status: 200, data: { brew: null, can_undo: true, next: null } },
    good("It is saved."),
  ]);
  await ask("Save it and brew it");
  await tap("Confirm");
  assert.equal(brews.length, 0);
  assert.deepEqual(names(), ["Undo"]);
  assert.match(box().children.at(-2).textContent, /nothing was brewed/);
  await ask("What happened?");
  assert.match(sent.at(-1).body.messages[1].text, /saved, but not in xBloom, so not brewed/);
});

test("the hub's own answers are worded in the person's language, and kept in the chat", async () => {
  const own = (did, queue = null) => ({ ok: true, status: 200, data: { text: "", card: null, did, queue } });
  const queue = { running: { who: { name: "Hakim", guest: false } }, waiting: [] };
  const { sent, ask, said, speak } = page([
    own("next", queue),
    own("next", { running: null, waiting: [] }),
    own("stopped"),
    own("nothing_to_stop"),
  ]);
  await ask("What's next?");
  assert.equal(said().at(-1)[1], "The machine is brewing for Hakim.");
  await ask("What's next?");
  assert.equal(said().at(-1)[1], "Finjan has no brew running or waiting.");
  assert.equal(sent[1].body.messages[1].text, "The machine is brewing for Hakim.");
  await ask("Stop");
  assert.equal(said().at(-1)[1], "Stopping your brew.");
  speak("ar");
  await ask("أوقف");
  assert.equal(said().at(-1)[1], t("ar", "chat.nothing_to_stop"));
});

test("with no AI, Gahwaji says it is offline and which commands work", async () => {
  const { $, ask, speak } = page([bad(502, "ai_unavailable"), bad(409, "ai_not_connected"), bad(409, "no_usual")]);
  await ask("Hi");
  assert.match($("chat-message").textContent, /didn't answer.*offline.*brew my usual.*stop.*what's next/);
  speak("ar");
  await ask("مرحبا");
  assert.match($("chat-message").textContent, /غير متصل.*المعتادة.*أوقف.*ما التالي/);
  speak("en");
  await ask("Brew my usual");
  assert.doesNotMatch($("chat-message").textContent, /offline/);
});
