// The iPhone web app (#30): opens full screen from the Home Screen and knows whose phone it is.
//
// It talks only to the hub API under /api/v1 (NFR-25), at the address it was
// opened from, so it reaches the hub the same way: over the tailnet. The phone
// signs in once with a code from the Pi (Q-12, decision 0026); from then on
// the hub knows it by its cookie, so the app never shows a profile picker.

import {
  cleanCode,
  codeIsComplete,
  machineLine,
  phoneNote,
  problemView,
  unreachableView,
} from "./logic.js";
import { showRecipes } from "./recipes.js";

const API = "/api/v1";
const $ = (id) => document.getElementById(id);
const VIEWS = ["loading", "signin", "home", "problem"];

// Every change says it comes from the iPhone, so the activity log never guesses (#27).
const FROM_IPHONE = { "Finjan-Surface": "iphone" };

class Unreachable extends Error {}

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
  $("who").textContent = thisPhone.profile.name;
  $("who").hidden = false;
  $("hello").textContent = `Hello, ${thisPhone.profile.name}`;
  $("phone-note").textContent = phoneNote(thisPhone);
  $("signout").hidden = false;
  $("signout-confirm").hidden = true;
  $("machine").textContent = "Checking the machine…";
  show("home");
  // This phone's own recipes, in the order it last chose (#46). Never a picker.
  showRecipes({ call, $, profileId: thisPhone.profile.id });
  try {
    const machine = await call("/machine");
    $("machine").textContent = machineLine(machine.ok ? machine.data : null);
  } catch {
    $("machine").textContent = machineLine(null);
  }
}

async function start() {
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
