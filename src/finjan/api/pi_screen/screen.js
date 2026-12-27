// The basic Pi touchscreen (#20): pick a synced recipe, tap Brew, see the result.
//
// It talks only to the hub API under /api/v1 (NFR-25), like every surface.
// Each tap changes the screen before any request goes out, so a tap is
// answered at once (NFR-19). A brew is never retried by itself (NFR-04):
// "Try again" appears only after the hub couldn't be reached, and it sends the
// same idempotency key, so the hub never brews twice.
//
// Every word on it is in English or Arabic, from ../i18n/strings.js (#31). The
// Pi follows the language of the profile it brews for; Arabic runs right to left.

import {
  POLL_MS,
  READY_ITEMS,
  allInPlace,
  readyAnswer,
  START_TIMEOUT_MS,
  STATUS_MS,
  busyView,
  dripperLabel,
  errorView,
  firmwareWarning,
  isOver,
  knownSort,
  newIdempotencyKey,
  RECIPE_SORTS,
  recipeDetail,
  requestView,
  sortLabel,
  sortNote,
  sortRecipes,
  unreachableView,
} from "./logic.js";
import { showRating } from "./rating.js";
import { applyLanguage, otherLanguage, t } from "../i18n/strings.js";

const API = "/api/v1";
const $ = (id) => document.getElementById(id);

// The profile the Pi brews for, and whose language it shows. Until tapping your
// name on the Pi (#32), every Pi brew is Hakim's (decisions 0016 and 0017).
const PI_PROFILE = "hakim";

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
  redraw: null, // shows the progress view again, in a new language
  recipes: [],
  sort: keptSort(),
  list: null, // the hub's last answer for the list, for its sort note
  busy: false,
  selected: null,
  brew: null, // { recipe, key, requestId, ready }
  rating: null, // the offer to rate the finished brew's cup (#55)
  pollTimer: null,
};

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

function show(id) {
  for (const section of ["home", "confirm", "turn", "progress"]) {
    $(section).hidden = section !== id;
  }
}

// --- Home: the recipe list and the busy state ---------------------------

function recipeButton(recipe) {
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
  button.addEventListener("click", () => openRecipe(recipe));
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
  list.replaceChildren(...sortRecipes(state.recipes, state.sort).map(recipeButton));
  $("no-recipes").hidden = state.recipes.length > 0;
  const note = sortNote(state.list, state.lang);
  $("sort-note").textContent = note ?? "";
  $("sort-note").hidden = note === null;
}

// The chosen button shows at once (NFR-19), and the hub's order when it answers.
function pickSort(sort) {
  state.sort = knownSort(sort);
  keepSort(state.sort);
  renderSorts();
  loadRecipes();
}

async function loadRecipes() {
  const sort = state.sort;
  try {
    const answer = await (sort === "name" ? call("/recipes") : call(`/recipes?sort=${sort}`));
    // A slower answer for an order that was changed since is dropped.
    if (answer.ok && answer.data && sort === state.sort) {
      state.recipes = answer.data.recipes;
      state.list = answer.data;
      renderRecipes();
    }
  } catch {
    // The busy line already says when the hub can't be reached.
  }
}

async function refreshStatus() {
  try {
    const [machine, queue, history] = await Promise.all([
      call("/machine"),
      call("/queue"),
      call("/brews?limit=1"),
    ]);
    const busy = busyView(machine.data, queue.data, state.lang);
    state.busy = busy.busy;
    $("busy").textContent = busy.text;
    $("busy").classList.toggle("is-busy", busy.busy);
    $("confirm-busy").hidden = !busy.busy;
    const newest = history.data && history.data.brews ? history.data.brews[0] : null;
    const warning = firmwareWarning(machine.data, newest, state.lang);
    $("firmware").textContent = warning ?? "";
    $("firmware").hidden = warning === null;
  } catch {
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
    const answer = await call("/recipes/sync", { method: "POST", timeoutMs: 60000 });
    if (answer.ok) {
      const added = answer.data ? answer.data.added : 0;
      note.textContent =
        added > 0 ? t(state.lang, "pi.synced_new", { count: added }) : t(state.lang, "pi.synced_same");
      await loadRecipes();
    } else {
      note.textContent = errorView(answer.status, answer.data, state.lang).message;
    }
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
}

function openRecipe(recipe) {
  state.selected = recipe;
  resetChecklist("confirm-ready", "brew");
  $("confirm-check").hidden = !recipe.brewable;
  $("skip-check").hidden = !recipe.brewable;
  $("confirm-name").textContent = recipe.name;
  $("confirm-name").dir = "auto";
  describeRecipe(recipe);
  $("brew").hidden = !recipe.brewable;
  $("confirm-busy").hidden = !state.busy || !recipe.brewable;
  show("confirm");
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
  $("result-warning").textContent = shown.warning ?? "";
  $("result-warning").hidden = !shown.warning;
  $("cancel").hidden = !shown.cancellable;
  $("retry").hidden = !shown.retry;
  $("done").hidden = !shown.over;
  $("done").textContent = t(state.lang, shown.kind === "finished" ? "pi.done" : "pi.back_to_recipes");
  show("progress");
}

function showError(status, body) {
  state.redraw = () => renderProgress(errorView(status, body, state.lang));
  state.redraw();
}

// After a finished brew, one tap rates the cup or skips it (#55). Nothing waits on it.
function offerRating(brew) {
  if (state.rating && state.rating.brewId === brew?.id) return;
  state.rating?.hide();
  state.rating = showRating({ call, $, brew, lang: () => state.lang });
}

function dropRating() {
  state.rating?.hide();
  state.rating = null;
}

function stopPolling() {
  if (state.pollTimer !== null) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

function showTurn() {
  if ($("turn").hidden) {
    resetChecklist("turn-ready", "turn-brew");
    $("turn-note").hidden = true;
    $("turn-recipe").textContent = state.brew ? state.brew.recipe.name : "";
    show("turn");
  }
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
  try {
    const answer = await call(`/queue/${state.brew.requestId}`);
    if (answer.ok && answer.data) {
      followRequest(answer.data);
      return;
    }
    showError(answer.status, answer.data);
  } catch {
    // Reading again is safe: it never starts a brew. Keep the last view.
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
  }
}

async function startBrew() {
  const { recipe, key } = state.brew;
  stopPolling();
  dropRating();
  const starting = () => ({
    kind: "starting",
    title: t(state.lang, "view.starting"),
    message: t(state.lang, state.busy ? "pi.queue_asking" : "pi.sending"),
    lines: [],
    warning: null,
    over: false,
  });
  state.redraw = () => renderProgress(starting());
  state.redraw();
  try {
    const answer = await call("/brews", {
      method: "POST",
      body: { recipe_id: recipe.id, ready: state.brew.ready },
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
  if (!state.brew || state.brew.requestId === undefined) return;
  stopPolling();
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
    // Reading is safe; the next read shows whether the answer got there.
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
  } finally {
    $("turn-skip").disabled = false;
  }
}

function tapBrew(override) {
  if (!state.selected || !state.selected.brewable) return;
  // One key per tap of Brew: a second tap is a second brew.
  state.brew = {
    recipe: state.selected,
    key: newIdempotencyKey(),
    ready: readyAnswer(ticked("confirm-ready"), override),
  };
  startBrew();
}

async function cancelBrew() {
  if (!state.brew || state.brew.requestId === undefined) return;
  stopPolling();
  $("cancel").hidden = true;
  $("result-message").textContent = t(state.lang, "pi.cancelling");
  try {
    const answer = await call(`/queue/${state.brew.requestId}`, { method: "DELETE" });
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
  stopPolling();
  dropRating();
  state.redraw = null;
  state.brew = null;
  state.selected = null;
  show("home");
  refreshStatus();
  loadRecipes();
}

// --- Language (#31): the profile's own, switched with one tap -------------

function showLanguage(lang) {
  state.lang = applyLanguage(document, lang);
  // The switch names the other language, in that language.
  $("language").lang = otherLanguage(state.lang);
  $("busy").textContent = t(state.lang, "machine.checking");
  renderSorts();
  renderRecipes();
  if (!$("confirm").hidden && state.selected) describeRecipe(state.selected);
  if (!$("turn").hidden) $("turn-note").hidden = true;
  if (!$("progress").hidden && state.redraw) state.redraw();
  state.rating?.redraw();
  refreshStatus();
}

async function loadLanguage() {
  try {
    const answer = await call(`/profiles/${PI_PROFILE}`);
    if (answer.ok && answer.data && answer.data.language !== state.lang) {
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
  let saved = false;
  try {
    const answer = await call(`/profiles/${PI_PROFILE}/language`, {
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

function start() {
  $("language").addEventListener("click", switchLanguage);
  $("sync").addEventListener("click", syncNow);
  $("back").addEventListener("click", backHome);
  $("done").addEventListener("click", backHome);
  $("brew").addEventListener("click", () => tapBrew(false));
  $("skip-check").addEventListener("click", () => tapBrew(true));
  $("turn-brew").addEventListener("click", () => answerTurn(false));
  $("turn-skip").addEventListener("click", () => answerTurn(true));
  watchChecklist("confirm-ready", "brew");
  watchChecklist("turn-ready", "turn-brew");
  // The same key again: the hub gives back the first request, never a second brew.
  $("retry").addEventListener("click", startBrew);
  $("cancel").addEventListener("click", cancelBrew);
  // Nothing on this screen needs a right click or a long press.
  document.addEventListener("contextmenu", (event) => event.preventDefault());

  showLanguage(state.lang);
  loadLanguage();
  loadRecipes();
  setInterval(refreshStatus, STATUS_MS);
  setInterval(() => {
    if (!$("home").hidden) loadRecipes();
  }, 60000);
}

start();
