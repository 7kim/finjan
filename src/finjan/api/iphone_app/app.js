// The iPhone web app (#30): opens full screen from the Home Screen and knows whose phone it is.
//
// It talks only to the hub API under /api/v1 (NFR-25), at the address it was
// opened from, so it reaches the hub the same way: over the tailnet. The phone
// signs in once with a code from the Pi (Q-12, decision 0026); from then on
// the hub knows it by its cookie, so the app never shows a profile picker.
//
// Every word is in English or Arabic (#31). A signed-in phone shows its
// profile's language, and the switch saves the new one to the profile. Before
// it signs in, the app follows the phone's own language.
//
// Its home shows the profile's usual and their recipes, each with a Brew button (#34). A
// tap opens one Confirm screen (decision 0085): Confirm says that the beans, filter, water
// and cup are in place, for the hub's ready check (decision 0024). The hub
// takes the profile from the cookie, so the brew counts for this phone's
// person. A queued brew asks again when its turn comes. A brew is never retried
// by itself (NFR-04): "Try again" appears only after the hub couldn't be
// reached, and it sends the same idempotency key, so the hub never brews twice.
//
// While a brew runs, the live panel on top shows its pour, weight, time left
// and target temperature from the hub's stream, and says so when the machine
// stops reporting (#36, FR-04). It shows any running brew, so a brew started
// on the Pi can be watched here too; Stop shows only for this phone's own
// person's brew.
//
// While the machine is busy, home names whose brew is running and each waiting
// request's place, read again every few seconds while the app is on screen (#33).
//
// Home also lists the recipes this phone's person made in Finjan, and opens the
// recipe editor (#42) to make one or change one. The hub checks each save against
// the machine's limits and names each field that failed.
//
// From home a person can also add a friend's recipe (#45): paste its xBloom share
// link or photograph its QR code, see the recipe, then tap Add.
//
// Home also shows the shared beans (#51): the bag in use and what it has left,
// a warning when it is low, every bag, and a form to add one by typing.

import {
  POLL_MS,
  START_TIMEOUT_MS,
  STATUS_MS,
  ALL_IN_PLACE,
  brewAnywayAnswer,
  brewErrorView,
  brewUnreachableView,
  cleanCode,
  codeIsComplete,
  errorMessage,
  hello,
  isOver,
  machineLine,
  newIdempotencyKey,
  phoneLanguage,
  phoneNote,
  problemView,
  profileLanguage,
  requestView,
  unreachableView,
  usualView,
  tooSoon,
} from "./logic.js";
import { adjustPanel, adjustPath } from "../i18n/adjust.js";
import { cupsList, offerTaste } from "../i18n/cup_taste.js";
import { decafNote } from "../i18n/decaf.js";
import { cupLine } from "../i18n/recipe_lines.js";
import { rinsePanel } from "../i18n/rinse.js";
import { waterTest } from "../i18n/water_test.js";
import { showBeans } from "./beans.js";
import { showAi } from "./ai.js";
import { showChat } from "./chat.js";
import { showTaste } from "./taste.js";
import { showBlindTest } from "./blind_test.js";
import { showDialIn } from "./dial_in.js";
import { showFirstRecipe } from "./first_recipe.js";
import { showPicks } from "./picks.js";
import { backButton } from "./back_button.js";
import { showConnect } from "./connect.js";
import { showCutOff } from "./cut_off.js";
import { showRinseSetting } from "./rinse_setting.js";
import { showCare } from "./care.js";
import { showInsights } from "./insights.js";
import { showScreensaver } from "./screensaver.js";
import { showSupplies } from "./supplies.js";
import { showTank } from "./tank.js";
import { showWaters } from "./waters.js";
import { showMadeRecipes } from "./made.js";
import { canRate, showRating } from "./rating.js";
import { showRecipes } from "./recipes.js";
import { showReport } from "./report.js";
import { showSent } from "./sent.js";
import { livePanel } from "../i18n/live.js";
import { showSharedRecipes } from "./shared.js";
import {
  applyLanguage,
  changeLine,
  cupInPlace,
  formatGrams,
  otherLanguage,
  t,
} from "../i18n/strings.js";

const API = "/api/v1";
const $ = (id) => document.getElementById(id);
const VIEWS = [
  "loading",
  "signin",
  "home",
  "check",
  "adjust",
  "progress",
  "editor",
  "history",
  "shared",
  "bag",
  "bag-rest",
  "bag-coffee",
  "care-edit",
  "supply-edit",
  "problem",
  "setup",
  "chat",
  "dial-in",
  "blind-test",
  "first-recipe",
  "picks",
  "report",
  "connect",
  "water-test",
];

// Every change says it comes from the iPhone, so the activity log never guesses (#27).
const FROM_IPHONE = { "Finjan-Surface": "iphone" };

class Unreachable extends Error {}

const state = {
  lang: phoneLanguage(globalThis.navigator?.languages),
  phone: null, // whose phone this is, once signed in
  redraw: null, // shows the current view again, in a new language
  brew: null, // { key, ready, requestId }: one tap of Brew (#34)
  once: null, // { recipe, change }: a recipe changed for one cup (#171); null brews the usual
  turn: false, // true while the check screen answers a queued brew's turn
  rating: null, // the offer to rate the finished brew's cup (#55)
  taste: null, // the offer to say how it tasted (#178)
  checkShownAt: 0, // when the check screen came up, so a double tap never presses its Confirm
  pollTimer: null,
  pollVersion: 0, // a read from before the last stop is dropped
  statusTimer: null, // reads the machine and the queue again while home is up (#33)
  readStatus: null, // home's read of the machine and the queue, while home is up
};

async function call(path, { method = "GET", body, headers: extra = {}, timeoutMs = 10000 } = {}) {
  const headers = method === "GET" ? { ...extra } : { ...FROM_IPHONE, ...extra };
  // A picture's grey levels go as they are (#45); every other body is JSON.
  const raw = body instanceof Uint8Array;
  if (body !== undefined) headers["Content-Type"] = raw ? "application/octet-stream" : "application/json";
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  let response;
  try {
    response = await fetch(`${API}${path}`, {
      method,
      headers,
      body: body === undefined || raw ? body : JSON.stringify(body),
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

// The live brew panel (#36): only this phone's own person can stop their brew.
const live = livePanel({
  $,
  doc: document,
  call,
  lang: () => state.lang,
  viewer: () => state.phone?.profile?.id ?? null,
  stopPath: (brewId) => `/phone/brews/${encodeURIComponent(brewId)}/stop`,
  // A phone that isn't signed in sees no one's brew.
  // The water test's own view has the one button it needs.
  shown: () => state.phone !== null && !water.testing(),
});

// This person's last cups, to say how one tasted or change it (#178). The hub knows
// whose phone this is, so it never gives another person's.
const tastePath = (brewId) => `/phone/brews/${encodeURIComponent(brewId)}/taste`;
const cups = cupsList({ call, $, lang: () => state.lang, cupsPath: () => "/phone/cups", tastePath });

// The phone's Back button goes back inside the app.
const shownView = backButton({ $ });

function show(view) {
  for (const name of VIEWS) $(name).hidden = name !== view;
  live.redraw();
  shownView(view);
}

// Each view takes a function that gives its words, so a language switch can
// show it again without asking the hub.
function showProblem(view) {
  state.redraw = () => {
    const { title, message } = view(state.lang);
    $("problem-title").textContent = title;
    $("problem-message").textContent = message;
  };
  state.redraw();
  $("who").hidden = true;
  show("problem");
}

function problem(status, data) {
  return showProblem((lang) => problemView(status, data, lang));
}

function unreachable() {
  return showProblem((lang) => unreachableView(lang));
}

function showSignIn(message = null) {
  state.phone = null;
  chat.forget();
  taste.forget();
  state.redraw = () => {
    $("signin-message").textContent = message ? message(state.lang) : "";
  };
  state.redraw();
  $("who").hidden = true;
  $("signin-message").hidden = message === null;
  $("signin-button").disabled = false;
  show("signin");
}

async function showHome(thisPhone) {
  stopPolling();
  stopStatus();
  state.brew = null;
  state.phone = thisPhone;
  showLanguage(profileLanguage(thisPhone, state.lang));
  let machine = undefined; // not read yet
  let queue = null; // who is brewing and who waits (#33), once read
  // This phone's own recipes, in the order it last chose (#46). Never a picker.
  const recipes = showRecipes({
    call,
    $,
    profileId: thisPhone.profile.id,
    lang: () => state.lang,
    onBrew(recipe) {
      state.once = { recipe, change: null };
      openCheck({ turn: false });
    },
    onAdjust: openAdjust,
    onSend: (recipe) => sent.send(recipe),
  });
  // The recipe waiting on the Pi for this person (#179).
  const sent = showSent({ call, $, lang: () => state.lang, onStale: recipes.load });
  // This person's own coffee by recipe and by bean (#56).
  const insights = showInsights({ call, $, profileId: thisPhone.profile.id, lang: () => state.lang });
  // This person's last cups, to say how one tasted or change it (#178).
  cups.load();
  // The recipes this person made in Finjan, and the editor (#42).
  const made = showMadeRecipes({
    call,
    $,
    profileId: thisPhone.profile.id,
    profileName: thisPhone.profile.name,
    lang: () => state.lang,
    show,
    home: start,
  });
  // The shared beans: the bag in use, every bag, and adding one (#51).
  const beans = showBeans({
    call,
    $,
    profileId: thisPhone.profile.id,
    lang: () => state.lang,
    show,
    home: start,
    onFirstRecipe(bag) {
      stopStatus();
      state.redraw = first.redraw;
      first.open(bag);
    },
  });
  // The shared waters, and the one each brew is noted with (#54).
  const waters = showWaters({ call, $, profileId: thisPhone.profile.id, lang: () => state.lang });
  // The water left in the tank, and how many of the usual it allows (#166).
  const tank = showTank({
    call,
    $,
    profileId: thisPhone.profile.id,
    usual: () => thisPhone.usual,
    lang: () => state.lang,
  });
  // What the Pi's screensaver shows, for everyone (decision 0084).
  const saver = showScreensaver({ call, $, profileId: thisPhone.profile.id, lang: () => state.lang });
  // The hour after which Finjan suggests decaf to this person (#78).
  const rinseSetting = showRinseSetting({ call, $, profile: thisPhone.profile, lang: () => state.lang });
  const cutOff = showCutOff({ call, $, profile: thisPhone.profile, lang: () => state.lang });
  // Looking after the machine: what is due, and when each task was last done (#58).
  const care = showCare({
    call,
    $,
    profileId: thisPhone.profile.id,
    lang: () => state.lang,
    show,
    home: start,
    onSaved: () => supplies.load(),
  });
  // Paper filters, grinder tablets and descaler, and the shopping list (#169).
  const supplies = showSupplies({
    call,
    $,
    profileId: thisPhone.profile.id,
    lang: () => state.lang,
    show,
    home: start,
    onSaved: () => care.load(),
  });
  // A friend's recipe, from an xBloom share link or its QR code (#45).
  const shared = showSharedRecipes({
    call,
    $,
    profileId: thisPhone.profile.id,
    lang: () => state.lang,
    show,
    home: start,
    openEditor: made.openEditor,
  });
  openEditor = (recipe) => {
    state.redraw = made.redraw;
    made.openEditor(recipe);
  };
  // A starting recipe for a bag of beans, from its origin, roast and past ratings (#94).
  const first = showFirstRecipe({
    call,
    $,
    profileId: thisPhone.profile.id,
    lang: () => state.lang,
    show,
    home: start,
    openEditor,
  });
  state.redraw = () => {
    $("hello").textContent = hello(thisPhone, state.lang);
    const usual = usualView(thisPhone, state.lang);
    $("usual-name").textContent = usual.name;
    $("usual-note").textContent = usual.note;
    $("brew").hidden = !usual.canBrew;
    $("phone-note").textContent = phoneNote(thisPhone, state.lang);
    $("machine").textContent =
      machine === undefined
        ? t(state.lang, "machine.checking")
        : machineLine(machine, state.lang, queue);
    recipes.redraw();
    sent.redraw();
    insights.redraw();
    cups.redraw();
    made.redraw();
    beans.redraw();
    waters.redraw();
    care.redraw();
    supplies.redraw();
    cutOff.redraw();
    rinseSetting.redraw();
    tank.redraw();
    saver.redraw();
    shared.redraw();
  };
  $("who").textContent = thisPhone.profile.name;
  $("open-setup").hidden = thisPhone.profile.admin !== true;
  $("who").hidden = false;
  $("signout").hidden = false;
  $("signout-confirm").hidden = true;
  state.redraw();
  show("home");
  const homeRedraw = state.redraw;
  // Read the machine and the queue now, and again while home stays up, so the
  // line shows whose brew is running and who waits (#33).
  let reading = false;
  const readStatus = async () => {
    if (reading) return;
    reading = true;
    state.statusTimer = null;
    try {
      const [machineAnswer, queueAnswer] = await Promise.all([call("/machine"), call("/queue")]);
      machine = machineAnswer.ok ? machineAnswer.data : null;
      queue = queueAnswer.ok ? queueAnswer.data : null;
    } catch {
      machine = null;
      queue = null;
    } finally {
      reading = false;
    }
    if (state.redraw !== homeRedraw || $("home").hidden) return;
    sent.refresh();
    state.redraw();
    // Only while the app is on screen: a phone in a pocket reads nothing, and
    // reads again as soon as it is opened.
    if (onScreen()) state.statusTimer = setTimeout(readStatus, STATUS_MS);
  };
  state.readStatus = readStatus;
  await readStatus();
}

function onScreen() {
  return globalThis.document?.visibilityState === "visible";
}

function stopStatus() {
  state.readStatus = null;
  if (state.statusTimer) {
    clearTimeout(state.statusTimer);
    state.statusTimer = null;
  }
}

// Back on screen with home up: read who is brewing at once, then keep reading.
function backOnScreen() {
  if (!onScreen() || !state.readStatus || state.statusTimer) return;
  state.readStatus();
}

// --- Language (#31) ---------------------------------------------------------

function showLanguage(lang) {
  state.lang = applyLanguage(document, lang);
  // The switch names the other language, in that language.
  $("language").lang = otherLanguage(state.lang);
  if (state.redraw) state.redraw();
  live.redraw();
  state.rating?.redraw();
  state.taste?.redraw();
}

async function switchLanguage() {
  const language = otherLanguage(state.lang);
  // The page changes at once; a signed-in phone keeps it in its profile.
  showLanguage(language);
  $("language-note").hidden = true;
  if (!state.phone) return;
  let saved = false;
  try {
    const answer = await call(`/profiles/${state.phone.profile.id}/language`, {
      method: "PUT",
      body: { language },
    });
    saved = answer.ok;
  } catch {
    saved = false;
  }
  if (!saved) {
    $("language-note").textContent = t(state.lang, "language.not_saved");
    $("language-note").hidden = false;
  }
}

// --- Brew my usual (#34), with one Confirm (#251) ---------------------------

/** The recipe being brewed: one changed for this cup, or the usual. */
const brewing = () => state.once?.recipe ?? state.phone?.usual ?? null;
const brewingName = () => brewing()?.name ?? "";

// --- Another dose or ratio for one cup (#171) -------------------------------

let openEditor = () => {}; // the recipe editor, once home has made it

const adjust = adjustPanel({
  call,
  $,
  lang: () => state.lang,
  profileId: () => state.phone?.profile?.id ?? "",
  onBrew: (recipe, change) => {
    state.once = { recipe, change };
    openCheck({ turn: false });
  },
  // The editor opens on the changed settings, to name and save as a new recipe.
  onSave: ({ name, settings }) => openEditor({ id: null, name, settings }),
});

function openAdjust(recipe, dose = null) {
  stopStatus();
  state.redraw = adjust.redraw;
  show("adjust");
  return adjust.open(recipe, dose);
}

// A suggestion after this person's caffeine cut-off (#78).
const decaf = decafNote({ call, $, lang: () => state.lang, onUsed: () => loadCup() });

// The filter rinse (#160): its own tap, and Confirm waits until the water has stopped.
const rinse = rinsePanel({
  call,
  $,
  lang: () => state.lang,
  path: () => "/phone/rinse",
  newKey: newIdempotencyKey,
  requestView,
  errorView: brewErrorView,
  onBusy: (busy) => {
    if (!state.turn) $("check-brew").disabled = busy; // a queued brew's own turn: no rinse runs
  },
});

// The water test (decision 0081).
const water = waterTest({
  call,
  $,
  lang: () => state.lang,
  path: "/phone/water-test",
  newKey: newIdempotencyKey,
  requestView,
  errorView: brewErrorView,
  stop: live.tapStop,
  onClose: () => start(),
});

function openWaterTest() {
  stopStatus();
  state.redraw = water.redraw;
  show("water-test");
  water.open();
  live.redraw();
}

/** Read what a saved recipe brews, to show it, and offer what is left when the bag in use is short for the usual. */
async function loadCup() {
  $("check-bag").hidden = true;
  const { once } = state;
  const recipe = brewing();
  // A changed cup, a card and a test cup come with what they may show.
  if (!recipe || !state.phone || state.turn || once?.change || once?.card || once?.testCup) return;
  try {
    const answer = await call(adjustPath(state.phone.profile.id, recipe.id));
    if (!answer.ok || !answer.data) return;
    recipe.settings = answer.data.settings;
    if ($("check").hidden || brewing() !== recipe) return;
    state.redraw();
    const dose = answer.data.bag_dose_g ?? null;
    if (dose === null || once || state.turn) return;
    $("check-bag").textContent = t(state.lang, "adjust.bag", { grams: formatGrams(dose, state.lang) });
    $("check-bag").onclick = () => openAdjust(recipe, dose);
    $("check-bag").hidden = false;
  } catch {
    // Confirm never waits for this: the recipe still brews as saved.
  }
}

function stopPolling() {
  state.pollVersion += 1;
  if (state.pollTimer !== null) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

function openCheck({ turn }) {
  state.turn = turn;
  state.checkShownAt = performance.now();
  state.redraw = () => {
    const cup = brewing() ? cupLine(brewing(), state.lang) : "";
    $("check-cup").textContent = cup;
    $("check-cup").hidden = cup === "";
    if (!$("check-note").hidden) $("check-note").textContent = t(state.lang, "pi.sending");
    $("ready-cup-text").textContent = cupInPlace(brewing()?.ice_g, state.lang);
    decaf.redraw();
    rinse.redraw();
  };
  state.redraw();
  for (const id of ["check-title", "check-first"]) $(id).hidden = !turn;
  $("check-recipe").textContent = brewingName();
  $("check-change").textContent = state.once?.change ? changeLine(state.once.recipe.settings ?? state.once.change, state.lang) : "";
  $("check-change").hidden = !state.once?.change;
  $("check-brew").disabled = false;
  // A queued brew's turn has a time to answer by: leaving would let it run out.
  $("check-back").hidden = turn;
  $("check-note").hidden = true;
  show("check");
  loadCup();
  const recipe = brewing();
  if (recipe && state.phone) decaf.load(state.phone.profile.id, recipe.id);
  else decaf.hide();
  rinse.open(state.phone?.profile, turn ? null : recipe); // no rinse in the middle of a turn
}

// The progress screen takes a function that gives its view, so a language
// switch shows it again without asking the hub.
function renderProgress(shownIn) {
  state.redraw = () => {
    const shown = shownIn(state.lang);
    $("progress").className = `view result ${shown.kind}`;
    $("result-title").textContent = shown.title;
    $("result-message").textContent = shown.message;
    $("result-detail").textContent = shown.lines.join(" · ");
    $("result-detail").hidden = shown.lines.length === 0;
    $("brew-anyway").hidden = !shown.brewAnyway;
    $("brew-retry").hidden = !shown.retry;
    $("done").hidden = !shown.over;
    $("done").textContent = t(state.lang, shown.kind === "finished" ? "pi.done" : "pi.back");
  };
  state.redraw();
  $("result-recipe").textContent = brewingName();
  show("progress");
}

function followRequest(request) {
  state.brew.requestId = request.request_id;
  const shown = requestView(request, state.lang);
  stopPolling();
  if (shown.asking) {
    if ($("check").hidden || !state.turn) openCheck({ turn: true });
    // The hub still waits for the answer, so Confirm may be tapped, or tapped again.
    $("check-brew").disabled = false;
    $("check-note").hidden = true;
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
    return;
  }
  renderProgress((lang) => requestView(request, lang));
  if (isOver(request)) offerRating(request.brew);
  else state.pollTimer = setTimeout(pollRequest, POLL_MS);
}

// After a finished brew, one tap rates the cup or skips it (#55), and four more scores
// say how it tasted (#178). Nothing waits on either.
function offerRating(brew) {
  if (state.rating && state.rating.brewId === brew?.id) return;
  state.rating?.hide();
  state.rating = showRating({ call, $, brew, lang: () => state.lang });
  if (canRate(brew)) state.taste = offerTaste({ call, $, brew, lang: () => state.lang, path: tastePath(brew.id) });
}

function dropRating() {
  state.rating?.hide();
  state.rating = null;
  state.taste?.hide();
  state.taste = null;
}

function brewError(answer) {
  const recipe = brewing();
  return renderProgress((lang) => brewErrorView(answer.status, answer.data, lang, recipe));
}

// The low-water warning (#39, NFR-23): the person goes ahead for this one brew.
// It is a new brew request, so it gets a new key; the warned one never started.
function brewAnyway() {
  if (!state.brew) return undefined;
  state.turn = false;
  state.brew = { key: newIdempotencyKey(), ready: brewAnywayAnswer(state.brew.ready) };
  return sendBrew();
}

async function pollRequest() {
  state.pollTimer = null;
  if (!state.brew || state.brew.requestId === undefined) return undefined;
  const version = state.pollVersion;
  try {
    const answer = await call(`/queue/${state.brew.requestId}`);
    if (version !== state.pollVersion) return undefined;
    if (answer.ok && answer.data) return followRequest(answer.data);
    return brewError(answer);
  } catch {
    // Reading again is safe: it never starts a brew. Keep the last view.
    if (version === state.pollVersion) state.pollTimer = setTimeout(pollRequest, POLL_MS);
    return undefined;
  }
}

async function sendBrew() {
  stopPolling();
  dropRating();
  renderProgress((lang) => ({
    kind: "starting",
    title: t(lang, "view.starting"),
    message: t(lang, state.once ? "pi.sending" : "app.asking_usual"),
    lines: [],
    over: false,
  }));
  try {
    const { ready } = state.brew;
    const once = state.once;
    if (once?.card) {
      const answer = await call(`/phone/cards/${once.card}/confirm`, {
        method: "POST",
        body: { ready },
        headers: { "Idempotency-Key": state.brew.key },
        timeoutMs: START_TIMEOUT_MS,
      });
      if (!answer.ok) return brewError(answer);
      chat.confirmed(once.card);
      return followRequest(answer.data.brew);
    }
    const path = once?.testCup?.path ?? (once ? "/phone/brews" : "/phone/usual/brews");
    const answer = await call(path, {
      method: "POST",
      body: once && !once.testCup ? { recipe_id: once.recipe.id, one_time: once.change, ready } : { ready },
      headers: { "Idempotency-Key": state.brew.key },
      timeoutMs: START_TIMEOUT_MS,
    });
    if (answer.status === 202 && answer.data) return followRequest(answer.data);
    return brewError(answer);
  } catch {
    return renderProgress((lang) => brewUnreachableView(lang));
  }
}

async function answerTurn() {
  if (!state.brew || state.brew.requestId === undefined) return undefined;
  stopPolling();
  $("check-brew").disabled = true;
  $("check-note").hidden = false;
  $("check-note").textContent = t(state.lang, "pi.sending");
  try {
    const answer = await call(`/queue/${state.brew.requestId}/ready`, {
      method: "POST",
      body: ALL_IN_PLACE,
      timeoutMs: START_TIMEOUT_MS,
    });
    if (answer.ok && answer.data) return followRequest(answer.data);
    return brewError(answer);
  } catch {
    // Confirm stays locked until a read shows that the hub still waits for the answer.
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
    return undefined;
  }
}

/** A new brew, with everything in place. Its key is its own: a retry sends the same one. */
function brewConfirmed() {
  state.turn = false;
  state.brew = { key: newIdempotencyKey(), ready: ALL_IN_PLACE };
  return sendBrew();
}

function tapConfirm() {
  // The first tap leaves this view or locks Confirm, so a double tap is one brew.
  if ($("check").hidden || $("check-brew").disabled) return undefined;
  // Nor may a double tap on a recipe press the Confirm that opens under the finger.
  if (tooSoon(state.checkShownAt)) return undefined;
  return state.turn ? answerTurn() : brewConfirmed();
}

const setup = { profiles: [], busy: false, notice: null, error: null };

function currentSetupProfile() {
  return setup.profiles.find((profile) => profile.id === $("setup-profile").value);
}

function setupStatus() {
  const profile = currentSetupProfile();
  if (!profile) return;
  const key = profile.connected ? "setup.configured" : "setup.not_configured";
  const last = profile.last_success_at
    ? t(state.lang, "setup.last_sync", {
        time: new Date(profile.last_success_at).toLocaleString(state.lang),
      })
    : t(state.lang, "setup.no_sync");
  $("setup-sync-status").textContent = [t(state.lang, key), last].join(" · ");
  $("setup-sync-error").textContent = profile.sync_error
    ? t(state.lang, "setup.sync_failed", { reason: profile.sync_error })
    : "";
  $("setup-sync-error").hidden = !profile.sync_error;
  $("setup-message").textContent = setup.notice ? t(state.lang, setup.notice) : "";
  $("setup-save-error").textContent = setup.error ?? "";
  $("setup-save-error").hidden = !setup.error;
}

function setupFields() {
  $("setup-name").value = currentSetupProfile()?.name ?? "";
  $("setup-email").value = "";
  $("setup-password").value = "";
  setup.notice = null;
  setup.error = null;
  setupStatus();
}

function setupOptions(selected) {
  $("setup-profile").replaceChildren(
    ...setup.profiles.map((profile) => {
      const option = document.createElement("option");
      option.value = profile.id;
      option.textContent = profile.name;
      return option;
    }),
  );
  $("setup-profile").value = selected;
  setupFields();
}

// Kept while the app is open, so going home and back doesn't lose the conversation (#69).
const chat = showChat({
  call,
  $,
  lang: () => state.lang,
  problem,
  // The card shows what must be in place, so its Confirm starts the brew (decision 0085).
  onBrew(card) {
    if ($("chat").hidden) return undefined; // the second tap of a double tap
    state.once = {
      recipe: { id: card.recipe_id, name: card.name, water_ml: card.water_ml, ice_g: card.recipe?.ice_g, settings: card.recipe },
      change: card.one_time,
      card: card.id,
    };
    // While a filter rinse runs, the Confirm screen says so and waits for it.
    return rinse.running() ? openCheck({ turn: false }) : brewConfirmed();
  },
  onSaved: () => taste.load(),
  onOpen: (skill) => ({ picks: openPicks, report: openReport, dial_in: openDialIn })[skill](),
});
const taste = showTaste({ call, $, lang: () => state.lang, problem });

function openChat() {
  if (!state.phone) return;
  stopStatus();
  chat.open(state.phone.profile.id);
  taste.open(state.phone.profile.id);
  state.redraw = () => {
    chat.redraw();
    taste.redraw();
  };
  show("chat");
}

// Three test cups of a bean (#93). Each one goes through the usual Confirm screen, and
// its result leads back here, to rate it and see the next.
const dialIn = showDialIn({
  call,
  $,
  lang: () => state.lang,
  problem,
  onBrew(next) {
    state.once = { recipe: { id: next.recipe_id, name: next.name, water_ml: next.water_ml, ice_g: next.recipe.ice_g, settings: next.recipe }, testCup: { path: "/phone/dial-in/brews", back: openDialIn } };
    openCheck({ turn: false });
  },
});

function openDialIn() {
  if (!state.phone) return undefined;
  stopStatus();
  stopPolling();
  dropRating();
  state.brew = null;
  state.once = null;
  state.turn = false;
  state.redraw = dialIn.redraw;
  show("dial-in");
  return dialIn.open(state.phone.profile.id);
}

// The blind taste test (#102). Each cup goes through the usual Confirm screen and leads back here.
const blindTest = showBlindTest({
  call,
  $,
  lang: () => state.lang,
  problem,
  onBrew(next) {
    state.once = { recipe: { id: next.recipe_id, name: next.name, water_ml: next.water_ml }, testCup: { path: "/phone/blind-test/brews", back: openBlindTest } };
    openCheck({ turn: false });
  },
});

function openBlindTest() {
  if (!state.phone) return undefined;
  stopStatus();
  stopPolling();
  dropRating();
  state.brew = null;
  state.once = null;
  state.turn = false;
  state.redraw = blindTest.redraw;
  show("blind-test");
  return blindTest.open(state.phone.profile.id);
}

// What should I brew? (#95). A pick brews as saved, through the usual Confirm screen.
const picks = showPicks({
  call,
  $,
  lang: () => state.lang,
  onBrew(pick) {
    state.once = { recipe: { id: pick.recipe_id, name: pick.name, water_ml: pick.water_ml, ice_g: pick.ice_g }, change: null, pick: true };
    openCheck({ turn: false });
  },
});

function openPicks() {
  if (!state.phone) return undefined;
  stopStatus();
  state.once = null;
  state.redraw = picks.redraw;
  show("picks");
  return picks.open(state.phone.profile.id);
}

const report = showReport({ call, $, lang: () => state.lang });

function openReport() {
  if (!state.phone) return undefined;
  stopStatus();
  state.redraw = report.redraw;
  show("report");
  return report.open(state.phone.profile.id);
}

const connect = showConnect({ call, $, lang: () => state.lang });

function openConnect() {
  if (!state.phone) return undefined;
  stopStatus();
  state.redraw = connect.redraw;
  show("connect");
  return connect.open();
}

async function openSetup() {
  const viewer = state.phone;
  if (!viewer?.profile?.admin || $("open-setup").disabled) return;
  $("open-setup").disabled = true;
  try {
    const { ok, status, data } = await call("/phone/setup");
    if (state.phone !== viewer || $("home").hidden) return;
    if (!ok) return problem(status, data);
    setup.profiles = data.profiles;
    setupOptions(setup.profiles[0]?.id ?? "");
    stopStatus();
    const ai = showAi({ call, $, lang: () => state.lang, problem });
    state.redraw = () => {
      setupStatus();
      ai.redraw();
    };
    show("setup");
  } catch {
    if (state.phone === viewer && !$("home").hidden) unreachable();
  } finally {
    $("open-setup").disabled = false;
  }
}

function setupBusy(busy) {
  setup.busy = busy;
  for (const id of [
    "setup-profile", "setup-name-save", "setup-account-save", "setup-back",
    "setup-name", "setup-email", "setup-password",
  ]) $(id).disabled = busy;
}

async function saveSetup(event, setting) {
  event.preventDefault();
  const profile = currentSetupProfile();
  if (setup.busy || !profile) return;
  const body = setting === "name"
    ? { name: $("setup-name").value.trim() }
    : { email: $("setup-email").value.trim(), password: $("setup-password").value };
  $("setup-password").value = "";
  setupBusy(true);
  setup.notice = "setup.saving";
  setup.error = null;
  setupStatus();
  try {
    const { ok, status, data } = await call(
      `/phone/setup/${encodeURIComponent(profile.id)}/${setting}`,
      { method: "PUT", body, timeoutMs: 60000 },
    );
    if (status === 401 || status === 403) return problem(status, data);
    if (ok) {
      setup.profiles = setup.profiles.map((old) => (old.id === profile.id ? data : old));
      setupOptions(profile.id);
    }
    setup.notice = ok ? "setup.saved" : "setup.save_failed";
    if (data?.error?.code === "owner_setup_invalid") setup.error = data.error.message;
  } catch {
    setup.notice = "setup.check_saved";
  } finally {
    setupBusy(false);
    setupStatus();
  }
}

async function start() {
  stopPolling();
  dropRating();
  state.brew = null;
  state.once = null;
  state.turn = false;
  show("loading");
  try {
    const answer = await call("/phone");
    if (answer.ok) return showHome(answer.data);
    if (answer.data?.error?.code === "phone_not_signed_in") return showSignIn();
    return problem(answer.status, answer.data);
  } catch {
    return unreachable();
  }
}

async function signIn(event) {
  event.preventDefault();
  const code = cleanCode($("code").value);
  if (!codeIsComplete(code)) return showSignIn((lang) => t(lang, "app.code_short"));
  $("signin-button").disabled = true;
  $("signin-message").hidden = true;
  try {
    const answer = await call("/phone/sign-in", { method: "POST", body: { code } });
    $("code").value = "";
    if (answer.ok) return showHome(answer.data);
    if (answer.data?.error?.code === "sign_in_code_wrong") {
      const { error } = answer.data;
      return showSignIn((lang) => errorMessage(error, lang));
    }
    return problem(answer.status, answer.data);
  } catch {
    return unreachable();
  }
}

async function signOut() {
  $("signout-yes").disabled = true;
  try {
    const answer = await call("/phone", { method: "DELETE" });
    $("signout-yes").disabled = false;
    if (answer.ok || answer.data?.error?.code === "phone_not_signed_in") return showSignIn();
    return problem(answer.status, answer.data);
  } catch {
    $("signout-yes").disabled = false;
    return unreachable();
  }
}

$("language").addEventListener("click", switchLanguage);
if (typeof globalThis.document?.addEventListener === "function") {
  globalThis.document.addEventListener("visibilitychange", backOnScreen);
}
$("brew").addEventListener("click", () => {
  if (state.phone?.usual) openCheck({ turn: false });
});
$("check-brew").addEventListener("click", tapConfirm);
$("check-back").addEventListener("click", () => {
  if (state.once?.testCup) return state.once.testCup.back();
  if (state.once?.pick) return openPicks();
  if (!state.once?.card) return start();
  state.once = null;
  return openChat();
});
$("adjust-back").addEventListener("click", start);
// The same key again: the hub gives back the first request, never a second brew.
$("brew-retry").addEventListener("click", sendBrew);
$("brew-anyway").addEventListener("click", brewAnyway);
$("done").addEventListener("click", () => (state.once?.testCup ? state.once.testCup.back() : start()));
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
$("open-setup").addEventListener("click", openSetup);
$("open-chat").addEventListener("click", openChat);
$("chat-back").addEventListener("click", start);
$("open-dial-in").addEventListener("click", openDialIn);
$("dial-in-back").addEventListener("click", start);
$("open-blind-test").addEventListener("click", openBlindTest);
$("blind-test-back").addEventListener("click", () => {
  blindTest.leave();
  start();
});
$("open-picks").addEventListener("click", openPicks);
$("picks-back").addEventListener("click", start);
$("open-report").addEventListener("click", openReport);
$("report-back").addEventListener("click", start);
$("open-connect").addEventListener("click", openConnect);
$("connect-back").addEventListener("click", start);
$("open-water-test").addEventListener("click", openWaterTest);
$("setup-profile").addEventListener("change", setupFields);
$("setup-name-form").addEventListener("submit", (event) => saveSetup(event, "name"));
$("setup-account-form").addEventListener("submit", (event) => saveSetup(event, "xbloom"));
$("setup-back").addEventListener("click", start);
$("retry").addEventListener("click", start);

showLanguage(state.lang);
live.start();
start();
