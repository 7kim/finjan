// The iPhone web app (#30): opens full screen from the Home Screen and knows whose phone it is.
//
// It talks only to the hub API under /api/v1 (NFR-25), at the address it was
// opened from, so it reaches the hub the same way: over the tailnet. The phone
// signs in once with a code from the Pi (Q-12, decision 0026); from then on
// the hub knows it by its cookie, so the app never shows a profile picker.
//
// Its home shows the profile's usual with a Brew button (#34). A tap opens the
// ready check (decision 0024): Brew works once beans, filter, water and cup are
// ticked, or "Skip the check this once" overrides it for this one brew. The hub
// takes the profile from the cookie, so the brew counts for this phone's
// person. A queued brew asks again when its turn comes. A brew is never retried
// by itself (NFR-04): "Try again" appears only after the hub couldn't be
// reached, and it sends the same idempotency key, so the hub never brews twice.

import {
  POLL_MS,
  READY_ITEMS,
  START_TIMEOUT_MS,
  allInPlace,
  brewErrorView,
  brewUnreachableView,
  cleanCode,
  codeIsComplete,
  isOver,
  machineLine,
  newIdempotencyKey,
  phoneNote,
  problemView,
  readyAnswer,
  requestView,
  unreachableView,
  usualView,
} from "./logic.js";

const API = "/api/v1";
const $ = (id) => document.getElementById(id);
const VIEWS = ["loading", "signin", "home", "check", "progress", "problem"];

// Every change says it comes from the iPhone, so the activity log never guesses (#27).
const FROM_IPHONE = { "Finjan-Surface": "iphone" };

const state = {
  usual: null, // the usual's recipe summary, from GET /phone
  brew: null, // { key, ready, requestId }: one tap of Brew
  turn: false, // true while the check screen answers a queued brew's turn
  pollTimer: null,
};

class Unreachable extends Error {}

async function call(path, { method = "GET", body, headers: extra = {}, timeoutMs = 10000 } = {}) {
  const headers = method === "GET" ? { ...extra } : { ...FROM_IPHONE, ...extra };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  let response;
  try {
    response = await fetch(`${API}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
      cache: "no-store",
      signal: controller?.signal,
    });
  } catch {
    throw new Unreachable();
  } finally {
    if (timer !== null) clearTimeout(timer);
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return { ok: response.ok, status: response.status, data };
}

function show(view) {
  for (const name of VIEWS) $(name).hidden = name !== view;
}

function showProblem({ title, message }) {
  $("problem-title").textContent = title;
  $("problem-message").textContent = message;
  $("who").hidden = true;
  show("problem");
}

function showSignIn(message = null) {
  $("who").hidden = true;
  $("signin-message").textContent = message ?? "";
  $("signin-message").hidden = message === null;
  $("signin-button").disabled = false;
  show("signin");
}

async function showHome(thisPhone) {
  stopPolling();
  state.brew = null;
  state.usual = thisPhone.usual ?? null;
  $("who").textContent = thisPhone.profile.name;
  $("who").hidden = false;
  $("hello").textContent = `Hello, ${thisPhone.profile.name}`;
  const usual = usualView(thisPhone);
  $("usual-name").textContent = usual.name;
  $("usual-note").textContent = usual.note;
  $("brew").hidden = !usual.canBrew;
  $("brew").disabled = false;
  $("phone-note").textContent = phoneNote(thisPhone);
  $("signout").hidden = false;
  $("signout-confirm").hidden = true;
  $("machine").textContent = "Checking the machine…";
  show("home");
  try {
    const machine = await call("/machine");
    $("machine").textContent = machineLine(machine.ok ? machine.data : null);
  } catch {
    $("machine").textContent = machineLine(null);
  }
}

async function start() {
  stopPolling();
  state.brew = null;
  state.turn = false;
  show("loading");
  try {
    const answer = await call("/phone");
    if (answer.ok) return showHome(answer.data);
    if (answer.data?.error?.code === "phone_not_signed_in") return showSignIn();
    return showProblem(problemView(answer.status, answer.data));
  } catch {
    return showProblem(unreachableView());
  }
}

async function signIn(event) {
  event.preventDefault();
  const code = cleanCode($("code").value);
  if (!codeIsComplete(code)) return showSignIn("Type all 6 digits of the code from the Pi.");
  $("signin-button").disabled = true;
  $("signin-message").hidden = true;
  try {
    const answer = await call("/phone/sign-in", { method: "POST", body: { code } });
    $("code").value = "";
    if (answer.ok) return showHome(answer.data);
    if (answer.data?.error?.code === "sign_in_code_wrong") {
      return showSignIn(answer.data.error.message);
    }
    return showProblem(problemView(answer.status, answer.data));
  } catch {
    return showProblem(unreachableView());
  }
}

async function signOut() {
  $("signout-yes").disabled = true;
  try {
    const answer = await call("/phone", { method: "DELETE" });
    $("signout-yes").disabled = false;
    if (answer.ok || answer.data?.error?.code === "phone_not_signed_in") return showSignIn();
    return showProblem(problemView(answer.status, answer.data));
  } catch {
    $("signout-yes").disabled = false;
    return showProblem(unreachableView());
  }
}

// --- Brew my usual (#34), with the ready check (FR-03, #28) -----------------

function readyBox(item) {
  return $(`ready-${item}`);
}

function ticked() {
  return READY_ITEMS.filter((item) => readyBox(item).checked);
}

function stopPolling() {
  if (state.pollTimer !== null) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

function openCheck({ turn }) {
  state.turn = turn;
  for (const item of READY_ITEMS) readyBox(item).checked = false;
  $("check-title").textContent = turn ? "Your turn: ready check" : "Ready check";
  $("check-recipe").textContent = state.usual ? state.usual.name : "";
  $("check-brew").disabled = true;
  $("check-skip").disabled = false;
  // A queued brew's turn has a time to answer by: leaving would let it run out.
  $("check-back").hidden = turn;
  $("check-note").hidden = true;
  show("check");
}

function renderProgress(shown) {
  $("progress").className = `view result ${shown.kind}`;
  $("result-title").textContent = shown.title;
  $("result-recipe").textContent = state.usual ? state.usual.name : "";
  $("result-message").textContent = shown.message;
  $("result-detail").textContent = shown.detail ?? "";
  $("result-detail").hidden = !shown.detail;
  $("brew-retry").hidden = !shown.retry;
  $("done").hidden = !shown.over;
  $("done").textContent = shown.kind === "finished" ? "Done" : "Back";
  show("progress");
}

function followRequest(request) {
  state.brew.requestId = request.request_id;
  const shown = requestView(request);
  stopPolling();
  if (shown.asking) {
    if ($("check").hidden || !state.turn) openCheck({ turn: true });
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
    return;
  }
  renderProgress(shown);
  if (!isOver(request)) state.pollTimer = setTimeout(pollRequest, POLL_MS);
}

async function pollRequest() {
  state.pollTimer = null;
  if (!state.brew || state.brew.requestId === undefined) return;
  try {
    const answer = await call(`/queue/${state.brew.requestId}`);
    if (answer.ok && answer.data) return followRequest(answer.data);
    return renderProgress(brewErrorView(answer.status, answer.data));
  } catch {
    // Reading again is safe: it never starts a brew. Keep the last view.
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
    return undefined;
  }
}

async function sendBrew() {
  stopPolling();
  renderProgress({
    kind: "starting",
    title: "Starting",
    message: "Asking Finjan for your usual.",
    over: false,
  });
  try {
    const answer = await call("/phone/usual/brews", {
      method: "POST",
      body: { ready: state.brew.ready },
      headers: { "Idempotency-Key": state.brew.key },
      timeoutMs: START_TIMEOUT_MS,
    });
    if (answer.status === 202 && answer.data) return followRequest(answer.data);
    return renderProgress(brewErrorView(answer.status, answer.data));
  } catch {
    return renderProgress(brewUnreachableView());
  }
}

async function answerTurn(override) {
  if (!state.brew || state.brew.requestId === undefined) return undefined;
  stopPolling();
  $("check-brew").disabled = true;
  $("check-skip").disabled = true;
  $("check-note").hidden = false;
  $("check-note").textContent = "Sending the recipe to the machine.";
  try {
    const answer = await call(`/queue/${state.brew.requestId}/ready`, {
      method: "POST",
      body: readyAnswer(ticked(), override),
      timeoutMs: START_TIMEOUT_MS,
    });
    if (answer.ok && answer.data) return followRequest(answer.data);
    return renderProgress(brewErrorView(answer.status, answer.data));
  } catch {
    // Reading is safe; the next read shows whether the answer got there.
    $("check-skip").disabled = false;
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
    return undefined;
  }
}

function tapCheck(override) {
  if (state.turn) return answerTurn(override);
  // One key per tap: a second tap is a second brew, a retry is the same one.
  state.brew = { key: newIdempotencyKey(), ready: readyAnswer(ticked(), override) };
  return sendBrew();
}

$("brew").addEventListener("click", () => {
  if (state.usual) openCheck({ turn: false });
});
for (const item of READY_ITEMS) {
  readyBox(item).addEventListener("change", () => {
    $("check-brew").disabled = !allInPlace(ticked());
  });
}
$("check-brew").addEventListener("click", () => tapCheck(false));
$("check-skip").addEventListener("click", () => tapCheck(true));
$("check-back").addEventListener("click", start);
// The same key again: the hub gives back the first request, never a second brew.
$("brew-retry").addEventListener("click", sendBrew);
$("done").addEventListener("click", start);

$("signin-form").addEventListener("submit", signIn);
$("signout").addEventListener("click", () => {
  $("signout").hidden = true;
  $("signout-confirm").hidden = false;
});
$("signout-no").addEventListener("click", () => {
  $("signout").hidden = false;
  $("signout-confirm").hidden = true;
});
$("signout-yes").addEventListener("click", signOut);
$("retry").addEventListener("click", start);

start();
