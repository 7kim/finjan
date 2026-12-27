// The basic Pi touchscreen (#20): pick a synced recipe, tap Brew, see the result.
//
// It talks only to the hub API under /api/v1 (NFR-25), like every surface.
// Each tap changes the screen before any request goes out, so a tap is
// answered at once (NFR-19). A brew is never retried by itself (NFR-04):
// "Try again" appears only after the hub couldn't be reached, and it sends the
// same idempotency key, so the hub never brews twice.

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
  sortRecipes,
  unreachableView,
} from "./logic.js";

const API = "/api/v1";
const $ = (id) => document.getElementById(id);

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
  recipes: [],
  sort: keptSort(),
  sortNote: null,
  busy: false,
  selected: null,
  brew: null, // { recipe, key, requestId, ready }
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
  name.textContent = recipe.name;
  const detail = document.createElement("span");
  detail.className = "detail";
  detail.textContent = recipeDetail(recipe, state.sort);
  button.append(name, detail);
  button.addEventListener("click", () => openRecipe(recipe));
  const item = document.createElement("li");
  item.append(button);
  return item;
}

function renderSorts() {
  const buttons = RECIPE_SORTS.map(({ sort, label }) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "button secondary";
    button.textContent = label;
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
  $("sort-note").textContent = state.sortNote ?? "";
  $("sort-note").hidden = !state.sortNote;
}

// The list shows the new order's buttons at once, and the hub's order when it answers.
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
      state.sortNote = answer.data.sort_note ?? null;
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
    const busy = busyView(machine.data, queue.data);
    state.busy = busy.busy;
    $("busy").textContent = busy.text;
    $("busy").classList.toggle("is-busy", busy.busy);
    $("confirm-busy").hidden = !busy.busy;
    const newest = history.data && history.data.brews ? history.data.brews[0] : null;
    const warning = firmwareWarning(machine.data, newest);
    $("firmware").textContent = warning ?? "";
    $("firmware").hidden = warning === null;
  } catch {
    $("busy").textContent = "Can't reach the Finjan hub.";
    $("busy").classList.add("is-busy");
  }
}

async function syncNow() {
  const button = $("sync");
  const note = $("sync-note");
  button.disabled = true;
  button.textContent = "Syncing…";
  note.hidden = false;
  note.textContent = "Copying your recipes from your xBloom account.";
  try {
    const answer = await call("/recipes/sync", { method: "POST", timeoutMs: 60000 });
    if (answer.ok) {
      const added = answer.data ? answer.data.added : 0;
      note.textContent = added > 0 ? `Synced. ${added} new.` : "Synced. Your recipes are up to date.";
      await loadRecipes();
    } else {
      note.textContent = errorView(answer.status, answer.data).message;
    }
  } catch {
    note.textContent = unreachableView().message;
  } finally {
    button.disabled = false;
    button.textContent = "Sync recipes";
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

function openRecipe(recipe) {
  state.selected = recipe;
  resetChecklist("confirm-ready", "brew");
  $("confirm-check").hidden = !recipe.brewable;
  $("skip-check").hidden = !recipe.brewable;
  $("confirm-name").textContent = recipe.name;
  $("confirm-detail").textContent = recipe.brewable
    ? dripperLabel(recipe.dripper)
    : `This recipe can't brew. ${recipe.not_brewable_reason ?? ""}`.trim();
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
      item.textContent = line;
      return item;
    }),
  );
  $("result-warning").textContent = shown.warning ?? "";
  $("result-warning").hidden = !shown.warning;
  $("cancel").hidden = !shown.cancellable;
  $("retry").hidden = !shown.retry;
  $("done").hidden = !shown.over;
  $("done").textContent = shown.kind === "finished" ? "Done" : "Back to recipes";
  show("progress");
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
  const shown = requestView(request);
  stopPolling();
  if (shown.asking) {
    showTurn();
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
    return;
  }
  renderProgress(shown);
  if (isOver(request)) {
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
    renderProgress(errorView(answer.status, answer.data));
  } catch {
    // Reading again is safe: it never starts a brew. Keep the last view.
    state.pollTimer = setTimeout(pollRequest, POLL_MS);
  }
}

async function startBrew() {
  const { recipe, key } = state.brew;
  stopPolling();
  renderProgress({
    kind: "starting",
    title: "Starting",
    message: state.busy ? "Asking for a place in the queue." : "Sending the recipe to the machine.",
    lines: [],
    warning: null,
    over: false,
  });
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
      renderProgress(errorView(answer.status, answer.data));
      refreshStatus();
    }
  } catch {
    renderProgress(unreachableView());
  }
}

async function answerTurn(override) {
  if (!state.brew || state.brew.requestId === undefined) return;
  stopPolling();
  $("turn-brew").disabled = true;
  $("turn-skip").disabled = true;
  $("turn-note").hidden = false;
  $("turn-note").textContent = "Sending the recipe to the machine.";
  try {
    const answer = await call(`/queue/${state.brew.requestId}/ready`, {
      method: "POST",
      body: readyAnswer(ticked("turn-ready"), override),
      timeoutMs: START_TIMEOUT_MS,
    });
    if (answer.ok && answer.data) {
      followRequest(answer.data);
    } else {
      renderProgress(errorView(answer.status, answer.data));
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
  $("result-message").textContent = "Cancelling…";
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
  state.brew = null;
  state.selected = null;
  show("home");
  refreshStatus();
  loadRecipes();
}

function start() {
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

  renderSorts();
  loadRecipes();
  refreshStatus();
  setInterval(refreshStatus, STATUS_MS);
  setInterval(() => {
    if (!$("home").hidden) loadRecipes();
  }, 60000);
}

start();
