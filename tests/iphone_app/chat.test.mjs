// The chat with Gahwaji (#69), on a fake page and a fake hub.

import assert from "node:assert/strict";
import { test } from "node:test";

import { showChat } from "../../src/finjan/api/iphone_app/chat.js";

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

function page(answers) {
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
  const call = async (path, { method, body }) => {
    sent.push({ path, method, body });
    const answer = await answers.shift();
    if (answer instanceof Error) throw answer;
    return answer;
  };
  const chat = showChat({ call, $, lang: () => lang, problem: (status) => lost.push(status) });
  chat.open("hakim");
  const ask = (text) => {
    $("chat-text").value = text;
    return $("chat-form").onsubmit({ preventDefault() {} });
  };
  const said = () =>
    $("chat-turns").children.map(({ children }) => children.map((part) => part.textContent));
  return { $, chat, sent, lost, ask, said, speak: (to) => (lang = to) };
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
  assert.equal(messages[1].text.length, 20000);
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
