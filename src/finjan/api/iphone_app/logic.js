// What the iPhone web app shows for each answer from the hub (#30).
//
// Plain functions with no page, so `node --test` can check them. Each takes the
// app's language, `en` or `ar` (#31), and takes its words from ../i18n/strings.js.

import {
  DEFAULT_LANGUAGE,
  formatDay,
  estimateLines,
  formatGrams,
  formatMl,
  formatSeconds,
  hubText,
  oneTimeLines,
  pickLanguage,
  queueLine,
  queueName,
  t,
} from "../i18n/strings.js";

export const CODE_DIGITS = 6;

/** How often the home screen reads the machine and the queue again, in ms (#33). */
export const STATUS_MS = 3000;

/** The digits of what was typed, without spaces or anything else. */
export function cleanCode(typed) {
  return String(typed ?? "").replace(/[^0-9]/g, "");
}

/** True once a whole code has been typed. */
export function codeIsComplete(code) {
  return new RegExp(`^[0-9]{${CODE_DIGITS}}$`).test(code);
}

/**
 * The language before the phone knows whose it is: the phone's own, when it is
 * Arabic or English, or else English. Once signed in, the profile's language wins.
 */
export function phoneLanguage(languages) {
  for (const tag of languages ?? []) {
    const base = String(tag).toLowerCase().split("-")[0];
    if (base === "ar" || base === "en") return base;
  }
  return DEFAULT_LANGUAGE;
}

/** The language of a signed-in phone: its profile's. */
export function profileLanguage(thisPhone, fallback = DEFAULT_LANGUAGE) {
  return pickLanguage(thisPhone?.profile?.language ?? fallback);
}

/** What the app shows when the hub couldn't be reached at all. */
export function unreachableView(lang = "en") {
  return { title: t(lang, "view.unreachable"), message: t(lang, "app.unreachable") };
}

/** The hub's message for an error, in the app's language. */
export function errorMessage(error, lang = "en") {
  return hubText(lang, `hub.${error?.code}`, error?.message);
}

/** What the app shows for an error answer it has no special screen for. */
export function problemView(status, body, lang = "en") {
  const error = body?.error;
  if (error?.code === "not_over_tailscale") {
    return { title: t(lang, "app.tailscale"), message: errorMessage(error, lang) };
  }
  return {
    title: t(lang, "view.error"),
    message: error ? errorMessage(error, lang) : t(lang, "app.answered", { status }),
  };
}

/**
 * The line under the greeting about the machine. While it is busy, it names
 * whose brew is running and each waiting request's place, from the queue (#33).
 */
export function machineLine(machine, lang = "en", queue = null) {
  if (!machine) return t(lang, "app.machine_unread");
  if (!machine.connected) return t(lang, "app.machine_disconnected");
  if (machine.busy || queue?.busy) return queueLine(queue, lang) ?? t(lang, "app.machine_busy");
  return t(lang, "app.machine_ready");
}

/** The greeting, with the profile's name. */
export function hello(thisPhone, lang = "en") {
  return t(lang, "app.hello", { name: thisPhone.profile.name });
}

/** The note about this phone, with the day it signed in. */
export function phoneNote(thisPhone, lang = "en") {
  const day = formatDay(thisPhone.phone.signed_in_at, lang);
  return t(lang, "app.phone_note", { name: thisPhone.profile.name, day });
}

// --- Brew my usual (#34) ------------------------------------------------------
//
// The hub writes the plain messages (NFR-24); these only pick a short title and
// lay the rest out, with the same catalog keys as the Pi touchscreen (decision 0030).

/** How often the app reads its brew request while it waits or runs, in ms. */
export const POLL_MS = 1000;

/** How long the app waits for the hub to answer a brew, in ms. */
export const START_TIMEOUT_MS = 20000;

/** The ready check's four things, in the order the app asks (FR-03, #28). */
export const READY_ITEMS = ["beans", "filter", "water", "cup"];

/** True once every one of the four is ticked. */
export function allInPlace(ticked) {
  return READY_ITEMS.every((item) => ticked.includes(item));
}

/**
 * The ready check answer the app sends. A person tapped it on their own phone, so it
 * is always said by a person; ``override`` skips the check for this one brew.
 */
export function readyAnswer(ticked, override = false) {
  const inPlace = READY_ITEMS.filter((item) => ticked.includes(item));
  return override
    ? { said_by: "person", in_place: inPlace, override: true }
    : { said_by: "person", in_place: inPlace };
}

/**
 * The same answer after a tap of "Brew anyway" on the low-water warning (#39,
 * NFR-23): the person saw it and wants this one brew even if the tank runs out.
 */
export function brewAnywayAnswer(ready) {
  return { ...ready, brew_on_low_water: true };
}

const LOW_WATER_LEFT_ML = 270; // what a tank that reads low has left (decision 0039)

/** The low-water warning's text, with the water the brew needs when it is known. */
function lowWaterWarning(english, waterMl, lang) {
  // Without the amount when the recipe alone would fit: a filter rinse took the rest (#160).
  if (typeof waterMl === "number" && waterMl > LOW_WATER_LEFT_ML) {
    return hubText(lang, "hub.low_water_warning_ml", english, { ml: formatMl(waterMl, lang) });
  }
  return hubText(lang, "hub.low_water_warning", english);
}

/**
 * A key for one brew, sent again only when the same brew is asked for again.
 *
 * The app is reached over plain HTTP on the tailnet (decision 0026), where Safari
 * has no ``crypto.randomUUID``, so the key is made from ``getRandomValues``,
 * which Safari offers everywhere.
 */
export function newIdempotencyKey(cryptoApi = globalThis.crypto) {
  if (cryptoApi && typeof cryptoApi.randomUUID === "function") {
    try {
      return cryptoApi.randomUUID();
    } catch {
      // Not offered here: make one from random bytes below.
    }
  }
  const bytes = new Uint8Array(16);
  if (cryptoApi && typeof cryptoApi.getRandomValues === "function") {
    cryptoApi.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  }
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `iphone-${hex}`;
}

/**
 * What the home screen shows about the profile's usual: its name (null when there
 * is none), a note, and whether the Brew button works.
 */
export function usualView(thisPhone, lang = "en") {
  const usual = thisPhone?.usual ?? null;
  if (!usual) {
    return { name: t(lang, "app.no_usual"), note: t(lang, "app.no_usual_note"), canBrew: false };
  }
  if (!usual.brewable) {
    // The reason is the hub's detail line, so it stays as the hub wrote it.
    const reason = usual.not_brewable_reason ? ` ${usual.not_brewable_reason}` : "";
    return { name: usual.name, note: `${t(lang, "pi.cant_brew")}${reason}`, canBrew: false };
  }
  return { name: usual.name, note: t(lang, "app.usual_note"), canBrew: true };
}

const OVER = new Set(["done", "cancelled", "not_started"]);

/** True once a brew request has left the queue: nothing more will change. */
export function isOver(request) {
  return OVER.has(request.status);
}

// The title key for each error code a brew or a ready check answer can get.
const ERROR_TITLES = {
  not_ready: "title.not_ready",
  no_usual: "app.no_usual",
  not_on_standby: "title.not_on_standby",
  machine_held: "title.machine_held",
  low_water: "title.low_water",
  low_water_warning: "title.low_water_warning",
  machine_busy: "title.machine_busy",
  machine_unavailable: "title.machine_unavailable",
  machine_no_reply: "title.no_reply",
  machine_refused: "title.machine_refused",
  recipe_not_brewable: "title.recipe_not_brewable",
  recipe_outside_limits: "title.recipe_not_brewable",
  recipe_not_supported: "title.recipe_not_supported",
  ready_check_not_asked: "title.ready_check_not_asked",
};

// The title key for each way a brew in history can fail.
const FAILURE_TITLES = {
  not_ready: "title.not_ready",
  not_on_standby: "title.not_on_standby",
  machine_held: "title.machine_held",
  low_water: "title.low_water",
  low_water_warning: "title.low_water_warning",
  machine_busy: "title.machine_busy",
  machine_unavailable: "title.machine_unavailable",
  no_reply: "title.no_reply",
  machine_refused: "title.machine_refused",
  machine_error: "title.machine_error",
  link_lost: "title.link_lost",
  no_local_copy: "title.recipe_not_found",
  not_brewable: "title.recipe_not_brewable",
  limits: "title.recipe_not_brewable",
  recipe_not_supported: "title.recipe_not_supported",
};

// The words for a brew Finjan itself stopped, by why (#16, #36).
const STOPPED_KEYS = {
  whole_beans: "hub.stopped_whole_beans",
  person: "hub.stopped_by_person",
};

function view(kind, title, message, extra = {}) {
  return { kind, title, message, lines: [], over: true, asking: false, ...extra };
}

/**
 * What to show for an error answer to a brew or a ready check answer. ``recipe``
 * is the usual the app asked to brew, for the water it needs (#39).
 */
export function brewErrorView(status, body, lang = "en", recipe = null) {
  const error = body?.error;
  if (!error || typeof error.message !== "string") {
    return view("failed", t(lang, "view.error"), t(lang, "app.answered", { status }));
  }
  // The hub's detail lines stay as the hub wrote them.
  const lines = Array.isArray(error.details) ? error.details.map(String) : [];
  const title = t(lang, ERROR_TITLES[error.code] ?? "view.error");
  if (error.code === "low_water_warning") {
    // The person can still go ahead: "Brew anyway" asks again with a new key (#39).
    const message = lowWaterWarning(error.message, recipe?.water_ml, lang);
    return view("warning", title, message, { lines, code: error.code, brewAnyway: true });
  }
  return view("failed", title, errorMessage(error, lang), { lines, code: error.code });
}

/** What to show when the hub couldn't be reached while brewing; Try again sends the same key. */
export function brewUnreachableView(lang = "en") {
  return view("failed", t(lang, "view.unreachable"), t(lang, "app.brew_unreachable"), {
    retry: true,
  });
}

/** The hub's message for a failed brew, in the app's language. */
function failureMessage(brew, lang) {
  if (brew.failure === "low_water_warning") {
    return lowWaterWarning(brew.message, brew.water_needed_ml, lang);
  }
  if (brew.failure === "low_water" && typeof brew.water_needed_ml === "number") {
    return hubText(lang, "hub.low_water_ml", brew.message, {
      ml: formatMl(brew.water_needed_ml, lang),
    });
  }
  if (lang === "en") return brew.message ?? t(lang, "view.failed_message");
  return hubText(lang, `hub.failure.${brew.failure}`, null);
}

/** What to show for one brew from history. */
export function brewView(brew, lang = "en") {
  switch (brew.status) {
    case "requested":
      return view("starting", t(lang, "view.starting"), t(lang, "pi.sending"), { over: false });
    case "started":
      return view("brewing", t(lang, "view.brewing"), t(lang, "view.brewing_message"), {
        over: false,
      });
    case "finished": {
      const lines = [];
      if (typeof brew.grams === "number") {
        lines.push(t(lang, "view.weight", { value: formatMl(Math.round(brew.grams), lang) }));
      }
      if (typeof brew.seconds === "number") {
        lines.push(t(lang, "view.time", { value: formatSeconds(brew.seconds) }));
      }
      lines.push(...oneTimeLines(brew, lang));
      lines.push(...estimateLines(brew, lang));
      return view("finished", t(lang, "view.finished"), t(lang, "view.finished_message"), {
        lines,
      });
    }
    case "stopped": {
      const key = STOPPED_KEYS[brew.stop_reason] ?? "view.stopped_message";
      return view("stopped", t(lang, "view.stopped"), hubText(lang, key, brew.message));
    }
    case "interrupted":
      return view(
        "failed",
        t(lang, "view.interrupted"),
        hubText(lang, "view.interrupted_message", brew.message),
      );
    default: {
      const reasons = Array.isArray(brew.machine_reasons) ? brew.machine_reasons : [];
      const title = t(lang, FAILURE_TITLES[brew.failure] ?? "view.failed");
      const kind = brew.failure === "low_water_warning" ? "warning" : "failed";
      return view(kind, title, failureMessage(brew, lang), {
        lines: reasons.map((reason) => t(lang, "view.machine_reason", { reason })),
        brewAnyway: brew.failure === "low_water_warning",
      });
    }
  }
}

/** What to show for this phone's brew request, from the queue's answer. */
export function requestView(request, lang = "en") {
  switch (request.status) {
    case "waiting": {
      const place =
        request.position === 1
          ? t(lang, "view.waiting_next")
          : t(lang, "view.waiting_place", { position: request.position });
      // Whose brew has the machine while this one waits (#33).
      const name = queueName(request.brewing_now, lang);
      const lines = name ? [t(lang, "busy.brewing_for", { name })] : [];
      return view("waiting", t(lang, "view.waiting"), place, { over: false, lines });
    }
    case "running":
      if (request.ready_check_answer_by) {
        // A queued brew's turn came: it asks the ready check again (FR-02, #28).
        return view("asking", t(lang, "pi.turn_title"), t(lang, "view.asking_message"), {
          over: false,
          asking: true,
        });
      }
      if (request.brew) return { ...brewView(request.brew, lang), over: false };
      return view("starting", t(lang, "view.starting"), t(lang, "pi.sending"), { over: false });
    case "cancelled":
      return view(
        "stopped",
        t(lang, "view.cancelled"),
        hubText(lang, "view.cancelled_message", request.message),
      );
    case "not_started":
      return view(
        "failed",
        t(lang, "view.not_started"),
        hubText(lang, "view.not_started_message", request.message),
      );
    default:
      if (request.brew) return { ...brewView(request.brew, lang), over: true };
      return view(
        "failed",
        t(lang, "view.not_started"),
        hubText(lang, "view.not_started_message", request.message),
      );
  }
}
