// The water test (decision 0081), the same on the Pi and the iPhone: one tap, one question,
// and a screen that says the water is being tested. The hub pours; a tap is one request,
// never sent again by itself (NFR-04).

import { t } from "./strings.js";

const POLL_MS = 1000;

/**
 * Run the view on a page. ``path`` is the page's own route; ``requestView`` and ``errorView``
 * are the page's own words for a brew request; ``stop()`` sends the live panel's stop and gives
 * its note; ``onClose()`` leaves the view.
 */
export function waterTest({ call, $, lang, path, newKey, requestView, errorView, stop, onClose, pollMs = POLL_MS }) {
  let phase = "ask"; // ask, testing, done, failed
  let words = null; // (lang) => { title, message }, when it isn't the phase's own
  let stopping = false;

  const testing = () => phase === "testing" && !$("water-test").hidden;

  function redraw() {
    const own = { title: t(lang(), `water_test.${phase}_title`), message: t(lang(), `water_test.${phase}`) };
    const { title, message } = { ...own, ...words?.(lang()) };
    $("water-test-title").textContent = title;
    $("water-test-text").textContent = message;
    $("water-test-wait").hidden = phase !== "testing";
    $("water-test-go").hidden = phase !== "ask" && phase !== "failed";
    $("water-test-go").textContent = t(lang(), phase === "ask" ? "water_test.start" : "action.try_again");
    $("water-test-stop").hidden = phase !== "testing";
    $("water-test-stop").disabled = stopping;
    $("water-test-close").hidden = phase === "testing";
    $("water-test-close").textContent = t(lang(), phase === "ask" ? "editor.cancel" : "pi.done");
  }

  function move(to, said = null) {
    phase = to;
    words = said;
    stopping = false;
    redraw();
  }

  /** The view opened. A test that still runs stays on it. */
  function open() {
    if (phase === "testing") redraw();
    else move("ask");
  }

  async function run() {
    move("testing");
    let answer;
    try {
      answer = await call(path, {
        method: "POST",
        body: { cup_in_place: true },
        headers: { "Idempotency-Key": newKey() },
        timeoutMs: 40000,
      });
    } catch {
      // It may be pouring: say so, and leave the machine to the person.
      return move("failed", (l) => ({ message: t(l, "water_test.unreachable") }));
    }
    for (;;) {
      const { ok, status, data } = answer;
      if (!ok || !data) return move("failed", (l) => errorView(status, data, l));
      const view = requestView(data, lang());
      if (view.over) {
        return view.kind === "finished" ? move("done") : move("failed", (l) => requestView(data, l));
      }
      await new Promise((resolve) => setTimeout(resolve, pollMs));
      try {
        answer = await call(`/queue/${data.request_id}`);
      } catch {
        // Reading again is safe: it never starts anything.
      }
    }
  }

  async function tapGo() {
    if (phase === "ask") await run();
    else if (phase === "failed") move("ask"); // the cup and the water are asked again
  }

  async function tapStop() {
    if (phase !== "testing" || stopping) return;
    stopping = true;
    words = (l) => ({ message: t(l, "live.stopping") });
    redraw();
    const note = await stop();
    if (phase !== "testing") return; // it ended meanwhile
    stopping = note !== null && !note.again;
    words = (l) => ({ message: note?.text(l) ?? t(l, "live.stop_unreachable") });
    redraw();
  }

  $("water-test-go").onclick = tapGo;
  $("water-test-stop").onclick = tapStop;
  $("water-test-close").onclick = onClose;
  return { open, redraw, testing };
}
