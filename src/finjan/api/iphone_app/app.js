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

import {
  cleanCode,
  codeIsComplete,
  errorMessage,
  hello,
  machineLine,
  phoneLanguage,
  phoneNote,
  problemView,
  profileLanguage,
  unreachableView,
} from "./logic.js";
import { showRecipes } from "./recipes.js";
import { applyLanguage, otherLanguage, t } from "../i18n/strings.js";

const API = "/api/v1";
const $ = (id) => document.getElementById(id);
const VIEWS = ["loading", "signin", "home", "problem"];

// Every change says it comes from the iPhone, so the activity log never guesses (#27).
const FROM_IPHONE = { "Finjan-Surface": "iphone" };

class Unreachable extends Error {}

const state = {
  lang: phoneLanguage(globalThis.navigator?.languages),
  phone: null, // whose phone this is, once signed in
  redraw: null, // shows the current view again, in a new language
};

async function call(path, { method = "GET", body } = {}) {
  const headers = method === "GET" ? {} : { ...FROM_IPHONE };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(`${API}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new Unreachable();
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
  state.phone = thisPhone;
  showLanguage(profileLanguage(thisPhone, state.lang));
  let machine = undefined; // not read yet
  // This phone's own recipes, in the order it last chose (#46). Never a picker.
  const recipes = showRecipes({ call, $, profileId: thisPhone.profile.id, lang: () => state.lang });
  state.redraw = () => {
    $("hello").textContent = hello(thisPhone, state.lang);
    $("phone-note").textContent = phoneNote(thisPhone, state.lang);
    $("machine").textContent =
      machine === undefined ? t(state.lang, "machine.checking") : machineLine(machine, state.lang);
    recipes.redraw();
  };
  $("who").textContent = thisPhone.profile.name;
  $("who").hidden = false;
  $("signout").hidden = false;
  $("signout-confirm").hidden = true;
  state.redraw();
  show("home");
  try {
    const answer = await call("/machine");
    machine = answer.ok ? answer.data : null;
  } catch {
    machine = null;
  }
  if (state.phone === thisPhone) state.redraw();
}

// --- Language (#31) ---------------------------------------------------------

function showLanguage(lang) {
  state.lang = applyLanguage(document, lang);
  // The switch names the other language, in that language.
  $("language").lang = otherLanguage(state.lang);
  if (state.redraw) state.redraw();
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

async function start() {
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

showLanguage(state.lang);
start();
