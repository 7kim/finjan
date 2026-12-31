// The Pi touchscreen (#20, #32): tap your name, pick your usual or another of your
// recipes, pass the ready check, see the result. Brewing the usual takes three
// taps from "Who's brewing?": the name, the usual and "It's ready" (NFR-17).
//
// It talks only to the hub API under /api/v1 (NFR-25), like every surface.
// Each tap changes the screen before any request goes out, so a tap is
// answered at once (NFR-19). A brew is never retried by itself (NFR-04):
// "Try again" appears only after the hub couldn't be reached, and it sends the
// same idempotency key, so the hub never brews twice.
//
// Every word on it is in English or Arabic, from ../i18n/strings.js (#31). The
// Pi follows the language of the person who tapped their name; Arabic runs right
// to left. Each brew, cancel, sync and usual names that person's profile, so the
// cup counts for them (FR-49, decision 0032).
//
// While a brew runs, the live panel on top shows its pour, weight, time left
// and target temperature from the hub's stream, on every view, and says so
// when the machine stops reporting (#36, FR-04). The person whose brew it is,
// once they have tapped their name, gets Stop.
// "Who's brewing?" is also the idle screen (#37, FR-05): the clock, the next
// scheduled brew and the beans left sit above the names, so one tap of a name
// leaves it and the usual is still three taps away (decision 0037).
//
// Guest mode (#38, decision 0038): a Guest button on "Who's brewing?" opens a
// short menu Hakim picked, with no names, history or settings. A guest brew
// passes the same ready check and goes to the activity log as the guest's.
// Hakim picks the menu from his own screen, under Guest menu.
//
// With no touch for SAVER_MS a screensaver covers the screen (decisions 0063, 0072):
// Celestial Orbit, going round, with the clock. The first touch only takes it away,
// with First Roast, and opens the machine's Bluetooth link so the next brew starts
// sooner. It never starts a brew.
//
// Each time the browser starts, a five-second animation covers the screen once while it
// loads (#225, splash.js). A tap, a running brew or a hub that can't be reached ends it.

import {
  CLOCK_MS,
  KEEP_LINK_MS,
  LINK_TIMEOUT_MS,
  SAVER_MS,
  lightClock,
  linkView,
  saverShift,
  IDLE_MS,
  IDLE_READ_MS,
  POLL_MS,
  READY_ITEMS,
  allInPlace,
  bagChoices,
  beansLine,
  brewAnywayAnswer,
  readyAnswer,
  START_TIMEOUT_MS,
  STATUS_MS,
  busyView,
  careDueLine,
  suppliesLowLine,
  dripperLabel,
  errorView,
  formatClock,
  formatToday,
  guestMenuCount,
  guestProfile,
  guestRecipes,
  isOver,
  knownSort,
  newIdempotencyKey,
  nextBrewLine,
  onGuestMenu,
  people,
  RECIPE_SORTS,
  recipeDetail,
  requestView,
  sortLabel,
  sortNote,
  sortRecipes,
  takesBeans,
  unreachableView,
  tankLeft,
  usualRecipe,
} from "./logic.js";
import { adjustPanel, adjustPath } from "../i18n/adjust.js";
import { careList } from "../i18n/care.js";
import { cupsList, offerTaste } from "../i18n/cup_taste.js";
import { decafNote } from "../i18n/decaf.js";
import { rinsePanel } from "../i18n/rinse.js";
import { waterTest } from "../i18n/water_test.js";
import { livePanel } from "../i18n/live.js";
import { recipeLines } from "../i18n/recipe_lines.js";
import { canRate, showRating } from "./rating.js";
import { FIRST_ROAST, featured, fit, startSplash, wantsStill, writeCoffee } from "./splash.js";
import {
  applyLanguage,
  bagLine,
  bagStatus,
  changeLine,
  cupTick,
  formatDay,
  formatGrams,
  formatMl,
  formatNumber,
  otherLanguage,
  t,
  tankLines,
} from "../i18n/strings.js";

const API = "/api/v1";
const $ = (id) => document.getElementById(id);

// Whose language "Who's brewing?" shows when the screen starts: the owner's.
// After that it keeps the language of the last person who tapped their name.
const OWNER = "hakim";

// The views that belong to the person who tapped their name. With no tap for
// IDLE_MS on one of them, the screen goes back to "Who's brewing?".
const PERSON_VIEWS = new Set(["home", "confirm", "beans", "adjust", "care", "cups", "tank", "guest-home", "guest-settings", "water-test"]);

// The list's sort is kept on this screen between visits (#46, decision 0031).
const SORT_KEY = "finjan.recipeSort";

function keptSort() {
  try {
    return knownSort(globalThis.localStorage?.getItem(SORT_KEY));
  } catch {
    return "name";
  }
}

function keepSort(sort) {
  try {
    globalThis.localStorage?.setItem(SORT_KEY, sort);
  } catch {
    // A screen that can't keep it starts on the name sort next time.
  }
}

const state = {
  lang: "en",
  people: [],
  guest: null, // the guest profile, as the hub sent it (#38)
  guestMenu: null, // the hub's last answer for the guest menu
  person: null, // the profile that tapped its name, or the guest, as the hub sent it
  view: "who",
  lastTouch: Date.now(),
  doneGoesTo: "home", // where Done goes: "who" after a finished brew
  redraw: null, // shows the progress view again, in a new language
  recipes: [],
  sort: keptSort(),
  list: null, // the hub's last answer for the list, for its sort note
  busy: false,
  selected: null,
  sent: null, // the recipe waiting here from the person's iPhone (#179)
  sentOpen: null, // the same, while the confirm screen shows it
  change: null, // another dose and ratio for this one cup (#171)
  bagDose: null, // the dose that would finish the bag in use, when it is short
  tank: null, // the hub's last answer for the water in the tank (#166)
  stock: null, // the hub's last answer for the bean bags (#52)
  brew: null, // { recipe, key, requestId, ready }
  rating: null, // the offer to rate the finished brew's cup (#55)
  taste: null, // the offer to say how it tasted (#178)
  pollTimer: null,
  pollVersion: 0,
  idle: null, // the hub's last answer for the idle screen: next brew and beans left
  lastPress: Date.now(), // the last touch by a person, for the screensaver
  saverCoffee: null, // the coffee the screensaver shows, which First Roast shows next
  saverKey: null, // that coffee and its language, to write it only when it changes
  woken: false, // whether a touch has asked for the link since the screen last slept
  link: null, // where the machine's Bluetooth link stands, as the hub last said
  linking: null, // "connect" or "disconnect" while the hub works on it
  linkAsked: 0, // when the hub was last asked to open or keep the link
};

let splash = null; // the startup animation, from start()

class Unreachable extends Error {}

// Every change says it comes from the Pi, so the activity log never guesses (#27).
const FROM_PI = { "Finjan-Surface": "pi" };

async function call(path, { method = "GET", body, headers = {}, timeoutMs = 10000 } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const sent = method === "GET" ? headers : { ...FROM_PI, ...headers };
  try {
    const response = await fetch(`${API}${path}`, {
      method,
      headers: body === undefined ? sent : { "Content-Type": "application/json", ...sent },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      cache: "no-store",
    });
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    return { ok: response.ok, status: response.status, data };
  } catch {
    throw new Unreachable();
  } finally {
    clearTimeout(timer);
  }
}

// The live brew panel (#36). The Pi's screen is the one control everyone at the
// machine can reach, so it stops any running brew, from any view: the stop goes
// in the name of the person who tapped their name, or of the brew's own person
// when nobody has (on "Who's brewing?").
const live = livePanel({
  $,
  doc: document,
  call,
  lang: () => state.lang,
  viewer: () => state.brew?.profile ?? state.person?.id ?? null,
  anyoneCanStop: true,
  shown: () => !water.testing(), // the water test's own view has the one button it needs
  stopPath: (brewId, profile, owner) =>
    `/profiles/${encodeURIComponent(profile ?? owner)}/brews/${encodeURIComponent(brewId)}/stop`,
});

// Looking after the machine (#58): shared, and done in the name of whoever tapped.
const care = careList({ call, $, lang: () => state.lang, profileId: () => state.person?.id ?? null });

// The person's last cups, to say how one tasted or change it (#178).
const tastePath = (brewId) => `/brews/${encodeURIComponent(brewId)}/taste`;
const cups = cupsList({ call, $, lang: () => state.lang, cupsPath: () => mine("/cups"), tastePath });

// The water in the tank (#166), an estimate. The Pi has no keyboard, so a refill is one
// of a few amounts; a tap adds again, and the iPhone takes any amount.
const REFILLS_ML = [100, 250, 500];

function renderTank(problem = null) {
  const tank = state.tank;
  const enough = (id, recipe) => {
    const line = recipe && tank ? tankLines(tank, recipe, state.lang).join(" ") : "";
    $(id).textContent = line;
    $(id).hidden = line === "";
  };
  enough("usual-water", usualRecipe(state.person, state.recipes));
  enough("confirm-water", state.selected?.brewable ? state.selected : null);
  $("tank-line").textContent = tankLines(tank, null, state.lang).join(" ");
  $("tank-note").textContent = problem ? t(state.lang, problem) : "";
  $("tank-note").hidden = problem === null;
  if (!tank) return $("tank-buttons").replaceChildren();
  const button = (textContent, body) => {
    const made = document.createElement("button");
    Object.assign(made, { type: "button", className: "button secondary", textContent });
    made.addEventListener("click", () => {
      for (const one of $("tank-buttons").children) one.disabled = true;
      loadTank({ method: "PUT", body: { ...body, profile_id: state.person?.id ?? null } });
    });
    return made;
  };
  $("tank-buttons").replaceChildren(
    button(t(state.lang, "tank.full"), { ml: tank.full_ml, added: false }),
    ...REFILLS_ML.map((ml) =>
      button(t(state.lang, "tank.add", { ml: formatMl(ml, state.lang) }), { ml, added: true }),
    ),
  );
}

/** Read the estimate, or with ``options`` record a refill, and show the hub's answer. */
async function loadTank(options) {
  let answer = null;
  try {
    answer = await call("/tank", options);
  } catch {
    answer = null;
  }
  const taken = Boolean(answer?.ok && answer.data);
  if (taken) state.tank = answer.data;
  renderTank(taken ? null : options ? "beans.not_saved" : "tank.unread");
}

function openTank() {
  show("tank");
  loadTank();
}

function openCare() {
  show("care");
  care.load();
}

function openCups() {
  show("cups");
  cups.load();
}

function show(id) {
  state.view = id;
  state.lastTouch = Date.now();
  for (const section of ["who", "home", "guest-home", "guest-settings", "confirm", "beans", "adjust", "care", "cups", "tank", "turn", "water-test", "progress"]) {
    $(section).hidden = section !== id;
  }
  live.redraw();
}

/** The person's own path under /profiles, such as /profiles/brother. */
function mine(path = "") {
  return `/profiles/${encodeURIComponent(state.person.id)}${path}`;
}

// --- Who's brewing? (#32, FR-49): one tap of your name ---------------------

function personButton(profile) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "button primary person";
  const name = document.createElement("bdi"); // a name keeps its own direction
  name.textContent = profile.name;
  button.append(name);
  button.addEventListener("click", () => pickPerson(profile));
  const item = document.createElement("li");
  item.append(button);
  return item;
}

function renderPeople() {
  $("people").replaceChildren(...state.people.map(personButton));
  $("no-people").hidden = state.people.length > 0;
}

async function loadPeople() {
  try {
    const answer = await call("/profiles");
    if (answer.ok && answer.data) {
      state.people = people(answer.data.profiles);
      state.guest = guestProfile(answer.data.profiles);
      renderPeople();
    }
  } catch {
    // The busy line already says when the hub can't be reached.
  }
  await loadGuestMenu();
}

// --- Guest mode (#38, FR-06): a short menu Hakim picked ---------------------

/** The Guest button shows once Hakim has put a recipe a guest can brew on the menu. */
function renderGuestButton() {
  $("guest").hidden = state.guest === null || guestRecipes(state.guestMenu).length === 0;
}

async function loadGuestMenu() {
  try {
    const answer = await call("/guest/menu");
    if (answer.ok && answer.data) {
      state.guestMenu = answer.data;
      renderGuestButton();
      if (!$("guest-home").hidden) renderGuestMenu();
      if (!$("guest-settings").hidden) renderGuestChoices();
    }
  } catch {
    // The busy line already says when the hub can't be reached.
  }
}

function isGuest() {
  return Boolean(state.person && state.person.role === "guest");
}

function renderGuestMenu() {
  const shown = guestRecipes(state.guestMenu);
  $("guest-menu").replaceChildren(...shown.map((recipe) => recipeButton(recipe)));
  $("guest-empty").hidden = shown.length > 0;
}

function pickGuest() {
  if (!state.guest) return;
  // The guest keeps no language: the screen stays as it is (decision 0029).
  state.person = state.guest;
  state.recipes = [];
  state.list = null;
  // No names, history or settings while a guest uses the screen (FR-06).
  $("phones").hidden = true;
  renderGuestMenu();
  show("guest-home");
  loadGuestMenu();
}

// Hakim's guest menu settings: his own brewable recipes, each on or off the menu.

function guestChoice(recipe) {
  const on = onGuestMenu(state.guestMenu, recipe.id);
  const button = document.createElement("button");
  button.type = "button";
  button.className = on ? "recipe on-guest-menu" : "recipe";
  button.setAttribute("aria-pressed", String(on));
  const name = document.createElement("span");
  name.className = "name";
  name.dir = "auto";
  name.textContent = recipe.name;
  const detail = document.createElement("span");
  detail.className = "detail";
  detail.textContent = t(state.lang, on ? "pi.on_guest_menu" : "pi.off_guest_menu");
  button.append(name, detail);
  button.addEventListener("click", () => toggleGuestRecipe(recipe));
  const item = document.createElement("li");
  item.append(button);
  return item;
}

function renderGuestChoices() {
  const brewable = sortRecipes(state.recipes, "name").filter((recipe) => recipe.brewable);
  $("guest-choices").replaceChildren(...brewable.map(guestChoice));
  $("guest-no-recipes").hidden = brewable.length > 0;
  $("guest-count").textContent = state.guestMenu ? guestMenuCount(state.guestMenu, state.lang) : "";
}

function openGuestSettings() {
  if (!state.person || !state.person.admin) return;
  $("guest-settings-note").hidden = true;
  renderGuestChoices();
  show("guest-settings");
  loadGuestMenu();
}

async function toggleGuestRecipe(recipe) {
  if (!state.person || !state.person.admin) return;
  const method = onGuestMenu(state.guestMenu, recipe.id) ? "DELETE" : "PUT";
  const note = $("guest-settings-note");
  note.hidden = false;
  note.textContent = t(state.lang, "pi.sending");
  try {
    const answer = await call(mine(`/guest-menu/${encodeURIComponent(recipe.id)}`), { method });
    if (answer.ok && answer.data) {
      state.guestMenu = answer.data;
      note.hidden = true;
      renderGuestButton();
    } else {
      note.textContent = errorView(answer.status, answer.data, state.lang).message;
    }
  } catch {
    note.textContent = unreachableView(state.lang).message;
  }
  renderGuestChoices();
}

function greet() {
  $("hello").textContent = state.person ? t(state.lang, "pi.hello", { name: state.person.name }) : "";
  $("hello").dir = "auto";
  // Only Hakim, the owner, picks the guest menu (#38).
  $("open-guest-settings").hidden = !(state.person && state.person.admin);
}

function pickPerson(profile) {
  // The screen changes at once (NFR-19); their recipes follow from the hub.
  state.person = profile;
  state.recipes = [];
  state.list = null;
  if (profile.language && profile.language !== state.lang) {
    showLanguage(profile.language);
  }
  greet();
  renderRecipes();
  $("sync-note").hidden = true;
  $("sent-left").hidden = true;
  renderSent();
  show("home");
  loadSent();
  loadTank();
  loadPerson();
  loadRecipes();
}

/** Read the person again, for a usual or a language changed elsewhere. */
async function loadPerson() {
  const asked = state.person;
  try {
    const answer = await call(mine());
    if (answer.ok && answer.data && state.person === asked) {
      state.person = answer.data;
      if (answer.data.language !== state.lang) showLanguage(answer.data.language);
      greet();
      renderRecipes();
    }
  } catch {
    // The person stays as the names list had them.
  }
}

function backToPeople() {
  stopPolling();
  dropRating();
  state.redraw = null;
  state.brew = null;
  state.selected = null;
  state.sent = null;
  state.sentOpen = null;
  renderSent();
  state.person = null;
  state.recipes = [];
  state.list = null;
  $("language-note").hidden = true;
  $("phones").hidden = false;
  show("who");
  refreshStatus();
  loadPeople();
  loadIdle();
}

// --- The idle screen (#37, FR-05): clock, next scheduled brew, beans left ---

/** The clock and the day under it, from the Pi's own clock. */
function tickClock() {
  const now = new Date();
  const clock = formatClock(now);
  if ($("clock").textContent !== clock) $("clock").textContent = clock;
  $("clock").setAttribute("datetime", now.toISOString());
  $("today").textContent = formatToday(now, state.lang);
  if (!$("saver").hidden) renderSaver();
}

/** The next brew and the beans left, as the hub last gave them. */
function renderIdle() {
  tickClock();
  $("next-brew").textContent = nextBrewLine(state.idle, new Date(), state.lang);
  $("next-brew").dir = "auto"; // a recipe's or a person's name keeps its own direction
  const beans = beansLine(state.idle, state.lang);
  $("beans-line").hidden = beans === null;
  $("beans-left").textContent = beans ? beans.text : "";
  $("tank-left").textContent = tankLeft(state.idle?.tank, state.lang);
  const careDue = careDueLine(state.idle, state.lang);
  $("care-line").hidden = careDue === null;
  $("care-due").textContent = careDue ?? "";
  const low = suppliesLowLine(state.idle, state.lang);
  $("supplies-line").hidden = low === null;
  $("supplies-low").textContent = low ?? "";
  $("beans-left").classList.toggle("is-low", Boolean(beans && beans.low));
}

async function loadIdle() {
  try {
    const answer = await call("/idle");
    if (answer.ok && answer.data) {
      state.idle = answer.data;
      renderIdle();
    }
  } catch {
    // The busy line already says when the hub can't be reached; the clock goes on.
  }
}

/** Back to "Who's brewing?" once a person's own screens have had no tap for a while. */
function checkIdle() {
  if (PERSON_VIEWS.has(state.view) && !water.testing() && Date.now() - state.lastTouch >= IDLE_MS) {
    backToPeople();
  }
}

// --- The Bluetooth link and the screensaver (decision 0063) ----------------

function renderLink() {
  const shown = linkView(state.link, { connecting: state.linking === "connect", busy: state.busy }, state.lang);
  $("link").hidden = shown === null;
  if (shown === null) return;
  $("link-text").textContent = shown.text;
  $("link").classList.toggle("is-bad", shown.bad);
  $("link-button").hidden = shown.button === null;
  $("link-button").textContent = shown.button ?? "";
  $("link-button").disabled = state.linking !== null;
}

/** Ask the hub to open the link (or keep it for longer), or to let it go. */
async function askLink(action) {
  if (state.linking) return;
  const keeping = action === "connect" && state.link === "connected";
  state.linkAsked = Date.now();
  // Keeping an open link changes nothing on the screen, so it shows nothing.
  if (!keeping) state.linking = action;
  renderLink();
  try {
    const answer = await call(`/machine/${action}`, { method: "POST", timeoutMs: LINK_TIMEOUT_MS });
    if (answer.ok && answer.data) state.link = answer.data.link;
  } catch {
    // The busy line already says when the hub can't be reached.
  }
  if (!keeping) state.linking = null;
  renderLink();
}

/** Any touch: the first one opens the link, and later ones keep an open link for longer. */
function touched(event) {
  state.lastTouch = Date.now();
  state.lastPress = Date.now();
  // The saver wakes on its own tap, and the link's button says what it wants itself.
  if (!$("saver").hidden || event?.target?.closest?.("#link")) return;
  if (!state.woken) {
    state.woken = true;
    askLink("connect");
  } else if (state.link === "connected" && Date.now() - state.linkAsked >= KEEP_LINK_MS) {
    askLink("connect");
  }
}

function renderSaver() {
  const now = new Date();
  const { lit, unlit } = lightClock(formatClock(now));
  $("saver-lit").setAttribute("d", lit);
  $("saver-unlit").setAttribute("d", unlit);
  // The beans left stay away from the coffee's name, which may not be in the machine.
  const beans = beansLine(state.idle, state.lang);
  const left = beans ? [t(state.lang, "saver.beans", { left: beans.text })] : [];
  $("saver-next").textContent = [...left, nextBrewLine(state.idle, now, state.lang)].join(" · ");
  fit($("saver-next"), { max: 660, size: 25, least: 14 }, state.lang);
  renderCoffee(featured(state.idle?.screensaver, now));
  const { x, y } = saverShift(now);
  $("saver-face").style.transform = `translate(${x}px, ${y}px)`;
}

/** The coffee under the machine. A new one fades in once the last has faded out. */
function renderCoffee(coffee) {
  const key = JSON.stringify([coffee, state.lang]);
  if (key === state.saverKey) return;
  const first = state.saverKey === null;
  state.saverKey = key;
  state.saverCoffee = coffee;
  const put = () => writeCoffee($, "saver", coffee, state.lang);
  const write = () => {
    put();
    // Its width is only right once the font is there.
    document.fonts?.ready.then(() => state.saverKey === key && put());
  };
  const lines = $("saver-now");
  if (first || wantsStill() || !lines.animate) return write();
  lines.animate({ opacity: [1, 0] }, { duration: 900, fill: "forwards" }).onfinish = (event) => {
    write();
    lines.animate({ opacity: [0, 1] }, 900);
    event.target.cancel();
  };
}

/** Whether the screen waits on a person, or on a brew, so the screensaver stays away. */
function waitsOnSomeone() {
  if (state.busy || state.view === "turn") return true;
  if (state.view !== "progress") return false;
  // A result that is over, with nothing left to answer, may go.
  return $("done").hidden || !$("retry").hidden || !$("brew-anyway").hidden;
}

function hideSaver() {
  $("saver").hidden = true;
  $("saver-film").pause?.();
}

function checkSaver() {
  if (state.busy) {
    // A brew from any surface shows, and the wait starts again once it ends.
    hideSaver();
    state.lastPress = Date.now();
    return;
  }
  if (!$("saver").hidden || waitsOnSomeone()) return;
  if (Date.now() - state.lastPress < SAVER_MS) return;
  if (state.view !== "who") backToPeople();
  state.woken = false;
  state.saverKey = null;
  $("saver").hidden = false;
  renderSaver();
  if (wantsStill()) return;
  // At its half speed the loop is calmer, and less work for the Pi. When it can't play,
  // its picture and the clock stay.
  $("saver-film").playbackRate = 0.5;
  $("saver-film").play?.().catch(() => {});
}

function wake() {
  if ($("saver").hidden) return;
  hideSaver();
  splash.play(state.lang, FIRST_ROAST, state.saverCoffee);
  state.lastPress = Date.now();
  state.woken = true;
  askLink("connect");
}

// --- Home: the person's usual, their recipes and the busy state -----------

function recipeButton(recipe, open = () => openRecipe(recipe)) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = recipe.brewable ? "recipe" : "recipe not-brewable";
  const name = document.createElement("span");
  name.className = "name";
  name.dir = "auto"; // a recipe's own name, in whatever language it was written
  name.textContent = recipe.name;
  const detail = document.createElement("span");
  detail.className = "detail";
  detail.textContent = recipeDetail(recipe, state.sort, state.lang);
  button.append(name, detail);
  button.addEventListener("click", open);
  const item = document.createElement("li");
  item.append(button);
  return item;
}

function renderSorts() {
  const buttons = RECIPE_SORTS.map((sort) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button secondary";
    button.textContent = sortLabel(sort, state.lang);
    button.setAttribute("aria-pressed", String(sort === state.sort));
    button.addEventListener("click", () => pickSort(sort));
    return button;
  });
  $("sort").replaceChildren(...buttons);
}

function renderRecipes() {
  const list = $("recipes");
  list.replaceChildren(...sortRecipes(state.recipes, state.sort).map((recipe) => recipeButton(recipe)));
  $("no-recipes").hidden = state.recipes.length > 0;
  const note = sortNote(state.list, state.lang);
  $("sort-note").textContent = note ?? "";
  $("sort-note").hidden = note === null;
  // The usual on top, one tap from the ready check (NFR-17: 3 taps from idle).
  const usual = usualRecipe(state.person, state.recipes);
  const shown = usual === null ? [] : [recipeButton(usual)];
  for (const item of shown) item.children[0].classList.add("usual-recipe");
  $("usual").replaceChildren(...shown);
  $("no-usual").hidden = usual !== null || state.recipes.length === 0;
  renderTank();
}

// --- A recipe sent from the person's iPhone (#179, decision 0067) -----------

/** The sent recipe, in the shape the confirm screen and the water check read. */
const sentAsRecipe = (sent) => ({
  id: sent.recipe_id,
  name: sent.name,
  dripper: sent.recipe.dripper,
  brewable: true,
  water_ml: sent.water_ml,
  ice_g: sent.recipe.ice_g,
});

function renderSent() {
  const { sent } = state;
  $("sent-panel").hidden = sent === null;
  if (sent === null) return $("sent").replaceChildren();
  const item = recipeButton(sentAsRecipe(sent), () => openSent(sent));
  item.children[0].classList.add("usual-recipe");
  return $("sent").replaceChildren(item);
}

function openSent(sent) {
  $("sent-left").hidden = true;
  openRecipe(sentAsRecipe(sent), null, sent);
}

/** What waits for the person who tapped their name. Never asked for on the names or for a guest. */
async function loadSent() {
  const { person } = state;
  if (!person?.keeps_data) return;
  let answer;
  try {
    answer = await call(mine("/sent-recipe"));
  } catch {
    return; // The busy line already says when the hub can't be reached.
  }
  // By id: the person may have been read again meanwhile, or gone.
  if (!answer.ok || !answer.data || state.person?.id !== person.id) return;
  state.sent = answer.data.sent;
  renderSent();
  if (state.view !== "confirm" || state.sentOpen === null) return;
  if (state.sent?.id === state.sentOpen.id) {
    state.sentOpen = state.sent;
    describeRecipe(state.selected);
    return;
  }
  // Cancelled, replaced or out of time while it was open: it can't be brewed.
  backHome();
  $("sent-left").hidden = false;
}

// The chosen button shows at once (NFR-19), and the hub's order when it answers.
function pickSort(sort) {
  state.sort = knownSort(sort);
  keepSort(state.sort);
  renderSorts();
  loadRecipes();
}

async function loadRecipes() {
  if (!state.person) return;
  const asked = state.person.id;
  const sort = state.sort;
  // The person's own list, in their own order (#46), from their own favourites and brews.
  const path = sort === "name" ? "/recipes" : `/recipes?sort=${sort}`;
  try {
    const answer = await call(mine(path));
    // A slower answer for another person, or an order changed since, is dropped.
    if (answer.ok && answer.data && state.person && state.person.id === asked && sort === state.sort) {
      state.recipes = answer.data.recipes;
      state.list = answer.data;
      renderRecipes();
    }
  } catch {
    // The busy line already says when the hub can't be reached.
  }
}

async function refreshStatus() {
  if (state.view === "home" || state.view === "confirm") loadSent();
  try {
    const [machine, queue] = await Promise.all([call("/machine"), call("/queue")]);
    const busy = busyView(machine.data, queue.data, state.lang);
    state.busy = busy.busy;
    if (busy.busy) splash.end();
    state.link = machine.data?.link ?? null;
    renderLink();
    $("busy").textContent = busy.text;
    $("busy").classList.toggle("is-busy", busy.busy);
    $("confirm-busy").hidden = !busy.busy;
  } catch {
    splash.end();
    $("busy").textContent = t(state.lang, "pi.hub_unreachable_line");
    $("busy").classList.add("is-busy");
  }
}

async function syncNow() {
  const button = $("sync");
  const note = $("sync-note");
  button.disabled = true;
  button.textContent = t(state.lang, "pi.syncing");
  note.hidden = false;
  note.textContent = t(state.lang, "pi.sync_copying");
  try {
    if (!state.person) return;
    const answer = await call(mine("/recipes/sync"), { method: "POST", timeoutMs: 60000 });
    if (answer.ok) {
      const added = answer.data ? answer.data.added : 0;
      note.textContent =
        added > 0 ? t(state.lang, "pi.synced_new", { count: added }) : t(state.lang, "pi.synced_same");
    } else {
      note.textContent = errorView(answer.status, answer.data, state.lang).message;
    }
    // After a failure too: a sync that read part of the account saved that part (#120).
    await loadRecipes();
  } catch {
    note.textContent = unreachableView(state.lang).message;
  } finally {
    button.disabled = false;
    button.textContent = t(state.lang, "pi.sync");
  }
}

// --- Confirm: one recipe and its Brew button -----------------------------

// --- The ready check (FR-03, #28): beans, filter, water and cup ------------

// Each tick has the id `${name}-${item}`, such as confirm-ready-cup.
function boxes(name) {
  return READY_ITEMS.map((item) => $(`${name}-${item}`));
}

function ticked(name) {
  return READY_ITEMS.filter((item) => $(`${name}-${item}`).checked);
}

function resetChecklist(name, button) {
  for (const box of boxes(name)) box.checked = false;
  $(button).disabled = true;
}

function watchChecklist(name, button) {
  for (const box of boxes(name)) {
    box.addEventListener("change", () => {
      $(button).disabled = !allInPlace(ticked(name));
    });
  }
}

// The hub's reason a recipe can't brew is in English; it follows the Arabic line.
function describeRecipe(recipe) {
  $("confirm-detail").textContent = recipe.brewable
    ? dripperLabel(recipe.dripper, state.lang)
    : `${t(state.lang, "pi.cant_brew")} ${recipe.not_brewable_reason ?? ""}`.trim();
  // One sent from the iPhone shows its version and all it would brew (#179).
  const sent = state.sentOpen;
  $("confirm-newer").hidden = !sent?.newer_version;
  $("confirm-lines").hidden = sent === null;
  if (sent === null) return;
  const { version } = sent;
  $("confirm-detail").textContent = t(state.lang, "sent.version", {
    date: formatDay(version, state.lang),
    time: formatClock(version),
  });
  $("confirm-lines").replaceChildren(
    ...recipeLines(sent.recipe, sent.water_ml, state.lang).map((textContent) =>
      Object.assign(document.createElement("li"), { textContent }),
    ),
  );
}

function showMakeUsual() {
  const recipe = state.selected;
  const isUsual = Boolean(recipe && state.person && state.person.usual_recipe_id === recipe.id);
  // The guest keeps no usual (Q-03).
  const keeps = Boolean(state.person && state.person.keeps_data);
  $("make-usual").hidden = !recipe || !recipe.brewable || isUsual || !keeps || state.sentOpen !== null;
}

function openRecipe(recipe, change = null, sent = null) {
  state.selected = recipe;
  state.sentOpen = sent;
  state.change = change;
  state.bagDose = null;
  resetChecklist("confirm-ready", "brew");
  $("usual-note").hidden = true;
  showMakeUsual();
  $("confirm-check").hidden = !recipe.brewable;
  $("skip-check").hidden = !recipe.brewable;
  $("confirm-name").textContent = recipe.name;
  $("confirm-name").dir = "auto";
  describeRecipe(recipe);
  $("brew").hidden = !recipe.brewable;
  $("confirm-busy").hidden = !state.busy || !recipe.brewable;
  renderBeans();
  renderTank();
  show("confirm");
  loadBeans();
  loadTank();
  renderChange();
  loadBagDose();
  loadDecaf();
  rinse.open(state.person, recipe.brewable ? recipe : null);
}

// --- Another dose or ratio for one cup (#171) -------------------------------

const keepsCups = () => Boolean(state.selected?.brewable && state.person?.keeps_data);
// A sent recipe brews exactly as it was sent (#179).
const canAdjust = () => keepsCups() && state.sentOpen === null;

function renderChange() {
  $("open-adjust").hidden = !canAdjust();
  $("confirm-change").textContent = state.change
    ? changeLine(state.selected?.changed ?? state.change, state.lang)
    : "";
  $("confirm-ready-cup-text").textContent = cupTick(state.selected?.ice_g, state.lang);
  $("turn-ready-cup-text").textContent = cupTick(state.brew?.recipe.ice_g, state.lang);
  $("confirm-change").hidden = !state.change;
  const dose = state.change ? null : state.bagDose;
  $("confirm-bag").hidden = dose === null;
  $("confirm-bag").textContent =
    dose === null ? "" : t(state.lang, "adjust.bag", { grams: formatGrams(dose, state.lang) });
}

/** Ask whether the bag in use is short for this recipe, and what dose would finish it. */
async function loadBagDose() {
  const recipe = state.selected;
  if (!canAdjust() || state.change) return;
  let dose = null;
  try {
    const answer = await call(adjustPath(state.person.id, recipe.id));
    dose = answer.ok && answer.data ? (answer.data.bag_dose_g ?? null) : null;
  } catch {
    // Only an offer: the recipe still brews as saved.
  }
  if (state.selected !== recipe) return;
  state.bagDose = dose;
  renderChange();
}

const adjust = adjustPanel({
  call,
  $,
  lang: () => state.lang,
  profileId: () => state.person?.id ?? "",
  // Back to the ready check, which every brew passes, with the change noted there.
  onBrew: (recipe, change) => openRecipe(recipe, change),
  onSave: saveAdjusted,
});

// A suggestion after the person's caffeine cut-off (#78). Guests have none.
const decaf = decafNote({
  call,
  $,
  lang: () => state.lang,
  onUsed: (stock) => {
    state.stock = stock;
    renderBeans();
    loadBagDose();
  },
});

// The filter rinse (#160): its own tap, and then the check starts over.
const rinse = rinsePanel({
  call,
  $,
  lang: () => state.lang,
  path: (profile) => `/profiles/${encodeURIComponent(profile.id)}/rinse`,
  newKey: newIdempotencyKey,
  requestView,
  errorView,
  onBusy: (busy) => {
    resetChecklist("confirm-ready", "brew");
    for (const box of boxes("confirm-ready")) box.disabled = busy;
    $("skip-check").disabled = busy;
    refreshStatus();
  },
});

// The water test (decision 0081): from "Who's brewing?", with no name to tap.
const water = waterTest({
  call,
  $,
  lang: () => state.lang,
  path: "/water-test",
  newKey: newIdempotencyKey,
  requestView,
  errorView,
  stop: live.tapStop,
  onClose: backToPeople,
});

function openWaterTest() {
  show("water-test");
  water.open();
  live.redraw();
}

function loadDecaf() {
  if (keepsCups()) decaf.load(state.person.id, state.selected.id);
  else decaf.hide();
}

function openAdjust(dose = null) {
  if (!canAdjust()) return;
  show("adjust");
  adjust.open(state.selected, dose);
}

/** The Pi has no keyboard, so the new recipe is named after its dose and ratio. */
async function saveAdjusted(found) {
  const { dose_g: dose, ratio } = found.settings;
  const grams = formatGrams(dose, state.lang);
  const name = `${found.name.slice(0, 170)} ${grams} 1:${formatNumber(ratio)}`;
  try {
    const answer = await call(mine("/made-recipes"), {
      method: "POST",
      body: { name, ...found.settings },
    });
    return answer.ok ? ["adjust.saved", { name }] : ["adjust.not_saved"];
  } catch {
    return ["adjust.not_saved"];
  }
}

// --- The beans for this brew (#52): the bag in use, and choosing another ----

/** The bag in use on the confirm screen. A guest doesn't choose the household's beans. */
function renderBeans() {
  const bag = state.stock?.bags.find((found) => found.in_use);
  $("confirm-beans").hidden = !bag || isGuest() || !takesBeans(state.selected);
  if (!bag) return;
  $("confirm-beans-name").textContent = t(state.lang, "pi.beans_in_use", { name: bag.name });
  $("confirm-beans-status").textContent = `${bagLine(bag, state.lang)} · ${bagStatus(bag, state.lang)}`;
  $("bean-choices").replaceChildren(...bagChoices(state.stock).map(bagButton));
}

function bagButton(bag) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = bag.in_use ? "recipe on-guest-menu" : "recipe";
  button.setAttribute("aria-pressed", String(bag.in_use));
  const line = (className, text) => {
    const made = document.createElement("span");
    made.className = className;
    made.textContent = text;
    return made;
  };
  const name = line("name", bag.name);
  name.dir = "auto";
  button.append(name, line("detail", bagLine(bag, state.lang)), line("detail", bagStatus(bag, state.lang)));
  if (bag.in_use) button.append(line("detail", t(state.lang, "beans.in_use_badge")));
  else if (bag.id === state.stock.offered_bag_id) {
    button.append(line("detail", t(state.lang, "beans.offer_badge")));
  }
  button.addEventListener("click", () => chooseBag(bag));
  const item = document.createElement("li");
  item.append(button);
  return item;
}

async function loadBeans() {
  try {
    const answer = await call("/beans");
    if (answer.ok && answer.data) {
      state.stock = answer.data;
      renderBeans();
    }
  } catch {
    // The beans line stays as it was; a brew never waits for it.
  }
}

function openBeans() {
  $("beans-note").hidden = true;
  renderBeans();
  show("beans");
}

async function chooseBag(bag) {
  if (bag.in_use) return show("confirm");
  const person = state.person;
  const note = $("beans-note");
  note.hidden = false;
  note.textContent = t(state.lang, "pi.sending");
  try {
    const answer = await call("/beans/in-use", {
      method: "PUT",
      body: { bag_id: bag.id, profile_id: person.id },
    });
    if (answer.ok && answer.data) {
      state.stock = answer.data;
      renderBeans();
      // Someone may have gone back while the hub was answering.
      if (state.view === "beans" && state.person === person) show("confirm");
      loadBagDose();
      loadDecaf();
      return;
    }
    note.textContent = errorView(answer.status, answer.data, state.lang).message;
  } catch {
    note.textContent = unreachableView(state.lang).message;
  }
}

// --- Progress: starting, waiting, brewing and the result ------------------

function renderProgress(shown) {
  $("result").className = `result ${shown.kind}`;
  $("result-title").textContent = shown.title;
  $("result-recipe").textContent = state.brew ? state.brew.recipe.name : "";
  $("result-message").textContent = shown.message;
  $("result-lines").replaceChildren(
    ...shown.lines.map((line) => {
      const item = document.createElement("li");
      item.dir = "auto"; // a detail the hub wrote may be in English on an Arabic screen
      item.textContent = line;
      return item;
    }),
  );
  $("cancel").hidden = !shown.cancellable;
  $("brew-anyway").hidden = !shown.brewAnyway;
  $("retry").hidden = !shown.retry;
  $("done").hidden = !shown.over;
  $("done").textContent = t(state.lang, shown.kind === "finished" ? "pi.done" : "pi.back_to_recipes");
  state.doneGoesTo = shown.kind === "finished" ? "who" : "home";
  show("progress");
}

function showError(status, body) {
  const recipe = state.brew ? state.brew.recipe : null;
  state.redraw = () => renderProgress(errorView(status, body, state.lang, recipe));
  state.redraw();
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

function stopPolling() {
  state.pollVersion += 1;
  if (state.pollTimer !== null) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

function showTurn() {
  if ($("turn").hidden) {
    resetChecklist("turn-ready", "turn-brew");
    $("turn-recipe").textContent = state.brew ? state.brew.recipe.name : "";
    $("turn-ready-cup-text").textContent = cupTick(state.brew?.recipe.ice_g, state.lang);
    show("turn");
  }
  for (const box of boxes("turn-ready")) box.disabled = false;
  $("turn-brew").disabled = !allInPlace(ticked("turn-ready"));
  $("turn-skip").disabled = false;
  $("turn-note").hidden = true;
}

function followRequest(request) {
  state.brew.requestId = request.request_id;
  state.redraw = () => renderProgress(requestView(request, state.lang));
  const shown = requestView(request, state.lang);
  stopPolling();
  if (shown.asking) {
    showTurn();
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
    return;
  }
  renderProgress(shown);
  if (isOver(request)) {
    offerRating(request.brew);
    refreshStatus();
    return;
  }
  state.pollTimer = setTimeout(pollRequest, POLL_MS);
}

async function pollRequest() {
  state.pollTimer = null;
  if (!state.brew) return;
  const version = state.pollVersion;
  try {
    const answer = await call(`/queue/${state.brew.requestId}`);
    if (version !== state.pollVersion) return;
    if (answer.ok && answer.data) {
      followRequest(answer.data);
      return;
    }
    showError(answer.status, answer.data);
  } catch {
    // Reading again is safe: it never starts a brew. Keep the last view.
    if (version === state.pollVersion) state.pollTimer = setTimeout(pollRequest, POLL_MS);
  }
}

async function startBrew() {
  const { recipe, key, change } = state.brew;
  stopPolling();
  dropRating();
  const starting = () => ({
    kind: "starting",
    title: t(state.lang, "view.starting"),
    message: t(state.lang, state.busy ? "pi.queue_asking" : "pi.sending"),
    lines: [],
    over: false,
  });
  state.redraw = () => renderProgress(starting());
  state.redraw();
  try {
    const { sentId, ready } = state.brew;
    const path = sentId === null ? "/brews" : "/sent-recipe/brews";
    const answer = await call(`/profiles/${encodeURIComponent(state.brew.profile)}${path}`, {
      method: "POST",
      body: sentId === null
        ? { recipe_id: recipe.id, ready, ...(change && { one_time: change }) }
        : { sent_id: sentId, ready },
      headers: { "Idempotency-Key": key },
      timeoutMs: START_TIMEOUT_MS,
    });
    if (answer.status === 202 && answer.data) {
      followRequest(answer.data);
    } else {
      showError(answer.status, answer.data);
      refreshStatus();
    }
  } catch {
    state.redraw = () => renderProgress(unreachableView(state.lang));
    state.redraw();
  }
}

async function answerTurn(override) {
  if (!state.brew || state.brew.requestId === undefined || $("turn-skip").disabled) return;
  stopPolling();
  for (const box of boxes("turn-ready")) box.disabled = true;
  $("turn-brew").disabled = true;
  $("turn-skip").disabled = true;
  $("turn-note").hidden = false;
  $("turn-note").textContent = t(state.lang, "pi.sending");
  try {
    const answer = await call(`/queue/${state.brew.requestId}/ready`, {
      method: "POST",
      body: readyAnswer(ticked("turn-ready"), override),
      timeoutMs: START_TIMEOUT_MS,
    });
    if (answer.ok && answer.data) {
      followRequest(answer.data);
    } else {
      showError(answer.status, answer.data);
      refreshStatus();
    }
  } catch {
    // Keep the controls locked until a read confirms the same turn is still waiting.
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
  }
}

function tapBrew(override) {
  if (!state.person || !state.selected || !state.selected.brewable) return;
  // One key per tap of Brew: a second tap is a second brew.
  state.brew = {
    profile: state.person.id,
    recipe: state.selected,
    sentId: state.sentOpen?.id ?? null,
    change: state.change,
    key: newIdempotencyKey(),
    ready: readyAnswer(ticked("confirm-ready"), override),
  };
  startBrew();
}

// The low-water warning (#39, NFR-23): the person goes ahead for this one brew.
// It is a new brew request, so it gets a new key; the warned one never started.
function brewAnyway() {
  if (!state.brew) return;
  state.brew = {
    ...state.brew,
    key: newIdempotencyKey(),
    requestId: undefined,
    ready: brewAnywayAnswer(state.brew.ready),
  };
  startBrew();
}

async function cancelBrew() {
  if (!state.brew || state.brew.requestId === undefined) return;
  stopPolling();
  $("cancel").hidden = true;
  $("result-message").textContent = t(state.lang, "pi.cancelling");
  try {
    const path = `/profiles/${encodeURIComponent(state.brew.profile)}/queue/${state.brew.requestId}`;
    const answer = await call(path, { method: "DELETE" });
    if (answer.ok && answer.data) {
      followRequest(answer.data);
    } else {
      // Its turn may have come: show where it stands now.
      await pollRequest();
    }
  } catch {
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
  }
}

function backHome() {
  if (!state.person) {
    backToPeople();
    return;
  }
  stopPolling();
  dropRating();
  state.redraw = null;
  state.brew = null;
  state.selected = null;
  if (isGuest()) {
    // A guest goes back to the guest menu, never to anyone's recipes.
    renderGuestMenu();
    show("guest-home");
    refreshStatus();
    loadGuestMenu();
    return;
  }
  show("home");
  $("sent-left").hidden = true;
  refreshStatus();
  loadTank();
  loadRecipes();
}

/** A finished brew goes back to "Who's brewing?"; anything else to the person's recipes. */
function tapDone() {
  if (state.doneGoesTo === "who") backToPeople();
  else backHome();
}

// --- The usual (#32): picked on the Pi, from the person's own recipes ------

async function makeUsual() {
  const recipe = state.selected;
  if (!state.person || !recipe) return;
  $("make-usual").hidden = true;
  $("usual-note").hidden = false;
  $("usual-note").textContent = t(state.lang, "pi.sending");
  try {
    const answer = await call(mine("/usual"), { method: "PUT", body: { recipe_id: recipe.id } });
    if (answer.ok && answer.data) {
      state.person = answer.data;
      $("usual-note").textContent = t(state.lang, "pi.usual_saved");
      renderRecipes();
    } else {
      $("usual-note").textContent = errorView(answer.status, answer.data, state.lang).message;
      showMakeUsual();
    }
  } catch {
    $("usual-note").textContent = unreachableView(state.lang).message;
    showMakeUsual();
  }
}

// --- Language (#31): the profile's own, switched with one tap -------------

function showLanguage(lang) {
  state.lang = applyLanguage(document, lang);
  // The switch names the other language, in that language.
  $("language").lang = otherLanguage(state.lang);
  splash.write(state.lang);
  $("busy").textContent = t(state.lang, "machine.checking");
  greet();
  renderIdle();
  renderLink();
  renderSorts();
  renderRecipes();
  renderSent();
  if (!$("confirm").hidden && state.selected) describeRecipe(state.selected);
  renderBeans();
  care.redraw();
  adjust.redraw();
  decaf.redraw();
  rinse.redraw();
  water.redraw();
  renderChange();
  renderTank();
  if (!$("guest-settings").hidden) renderGuestChoices();
  if (!$("turn").hidden) $("turn-note").hidden = true;
  if (!$("progress").hidden && state.redraw) state.redraw();
  live.redraw();
  state.rating?.redraw();
  state.taste?.redraw();
  if (!$("cups").hidden) cups.redraw();
  refreshStatus();
}

async function loadLanguage() {
  try {
    const answer = await call(`/profiles/${OWNER}`);
    // Only while nobody has tapped their name yet: then their language counts.
    if (answer.ok && answer.data && !state.person && answer.data.language !== state.lang) {
      showLanguage(answer.data.language);
    }
  } catch {
    // The screen stays in the language it has; the busy line says the hub is away.
  }
}

async function switchLanguage() {
  const language = otherLanguage(state.lang);
  // The screen changes at once (NFR-19); the profile keeps it for next time.
  showLanguage(language);
  $("language-note").hidden = true;
  // Before anyone taps their name, and for a guest (who keeps no language), the
  // switch changes only the screen.
  if (!state.person || !state.person.keeps_data) return;
  let saved = false;
  try {
    const answer = await call(mine("/language"), {
      method: "PUT",
      body: { language },
    });
    saved = answer.ok;
  } catch {
    saved = false;
  }
  if (saved && state.person) state.person = { ...state.person, language };
  if (!saved) {
    $("language-note").textContent = t(state.lang, "language.not_saved");
    $("language-note").hidden = false;
  }
}

function start() {
  splash = startSplash({ $, lang: state.lang });
  $("language").addEventListener("click", switchLanguage);
  $("sync").addEventListener("click", syncNow);
  $("back").addEventListener("click", backHome);
  $("open-adjust").addEventListener("click", () => openAdjust());
  $("confirm-bag").addEventListener("click", () => openAdjust(state.bagDose));
  $("adjust-back").addEventListener("click", () => show("confirm"));
  $("open-tank").addEventListener("click", openTank);
  $("tank-back").addEventListener("click", backHome);
  $("open-cups").addEventListener("click", openCups);
  $("cups-back").addEventListener("click", backHome);
  $("open-care").addEventListener("click", openCare);
  $("care-back").addEventListener("click", backHome);
  $("change-beans").addEventListener("click", openBeans);
  $("beans-back").addEventListener("click", () => show("confirm"));
  $("not-me").addEventListener("click", backToPeople);
  $("guest").addEventListener("click", pickGuest);
  $("open-water-test").addEventListener("click", openWaterTest);
  $("guest-back").addEventListener("click", backToPeople);
  $("open-guest-settings").addEventListener("click", openGuestSettings);
  $("guest-settings-back").addEventListener("click", backHome);
  $("make-usual").addEventListener("click", makeUsual);
  $("done").addEventListener("click", tapDone);
  $("brew").addEventListener("click", () => tapBrew(false));
  $("skip-check").addEventListener("click", () => tapBrew(true));
  $("turn-brew").addEventListener("click", () => answerTurn(false));
  $("turn-skip").addEventListener("click", () => answerTurn(true));
  watchChecklist("confirm-ready", "brew");
  watchChecklist("turn-ready", "turn-brew");
  // The same key again: the hub gives back the first request, never a second brew.
  $("retry").addEventListener("click", startBrew);
  $("brew-anyway").addEventListener("click", brewAnyway);
  $("cancel").addEventListener("click", cancelBrew);
  // Nothing on this screen needs a right click or a long press.
  document.addEventListener("contextmenu", (event) => event.preventDefault());
  // Any touch keeps a person's own screens up; IDLE_MS with none goes back to the names.
  document.addEventListener("pointerdown", touched);
  // The tap that wakes the screen ends on the saver, so it presses nothing under it. A
  // swipe or a long press sends no click, so it wakes a moment after the finger lifts.
  $("saver").addEventListener("click", wake);
  $("saver").addEventListener("pointerup", () => setTimeout(wake, 400));
  $("link-button").addEventListener("click", () => {
    askLink(state.link === "connected" ? "disconnect" : "connect");
  });

  showLanguage(state.lang);
  show("who");
  live.start();
  loadLanguage();
  loadPeople();
  loadIdle();
  setInterval(refreshStatus, STATUS_MS);
  setInterval(tickClock, CLOCK_MS);
  setInterval(() => {
    if (!$("who").hidden) loadIdle();
  }, IDLE_READ_MS);
  setInterval(checkIdle, 5000);
  setInterval(checkSaver, 2000);
  setInterval(() => {
    if (!$("home").hidden) loadRecipes();
    if (!$("who").hidden) loadPeople();
  }, 60000);
}

start();
