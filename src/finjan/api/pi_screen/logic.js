// What the Pi touchscreen says, worked out from the hub API's answers (#20).
//
// Plain functions with no page or network code, so `node --test` can check
// them. The hub's core writes the plain messages (NFR-22, NFR-23, NFR-05,
// NFR-07); this file only picks a short title for each answer and lays the
// rest out, so no rule is written twice (NFR-24).
//
// Every function takes the screen's language, `en` or `ar` (#31). Each text
// comes from the one catalog in ../i18n/strings.js; in Arabic a hub message
// shows as Finjan's Arabic text for its code (decision 0029).

import {
  formatClock,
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

export { formatClock, formatGrams, formatSeconds };

/** How often the screen reads a brew request while it waits or runs, in ms. */
export const POLL_MS = 1000;

/** How often the home screen reads the busy state and the newest brew, in ms. */
export const STATUS_MS = 3000;

/** How long the screen waits for the hub to answer a brew request, in ms. */
export const START_TIMEOUT_MS = 20000;

/**
 * How long a person's own screens stay up with no tap before the Pi goes back to
 * "Who's brewing?", in ms (#32), so the next person never brews as the last one.
 */
export const IDLE_MS = 90000;

/**
 * The people who tap their name on the Pi (#32, FR-49), in the hub's order: every
 * profile that keeps its own history. The guest is left to guest mode (#38, Q-03).
 */
export function people(profiles) {
  return (profiles ?? []).filter((profile) => profile.keeps_data && profile.role !== "guest");
}

// --- The screensaver and the Bluetooth link (decision 0063) ------------------

/** How long with no touch before the screensaver shows, in ms. */
export const SAVER_MS = 120000;

/** How often touches ask the hub to keep an open link for longer, in ms. */
export const KEEP_LINK_MS = 60000;

/** Opening the link can take a while when the machine is off or out of range. */
export const LINK_TIMEOUT_MS = 90000;

// Each digit is 5 by 7 lights, one number per row, with its leftmost light the highest bit.
const DIGITS = [
  [14, 17, 19, 21, 25, 17, 14],
  [4, 12, 4, 4, 4, 4, 14],
  [14, 17, 1, 2, 4, 8, 31],
  [31, 2, 4, 2, 1, 17, 14],
  [2, 6, 10, 18, 31, 2, 2],
  [31, 16, 30, 1, 1, 17, 14],
  [6, 8, 16, 30, 17, 17, 14],
  [31, 1, 2, 4, 8, 8, 8],
  [14, 17, 17, 14, 17, 17, 14],
  [14, 17, 17, 15, 1, 2, 12],
];
const DIGIT_AT = [0, 6, 14, 20]; // the first column of each digit, with the colon in 12

/**
 * The clock in lights on the drawn machine: `lit` and `unlit` are SVG paths of dots, 25
 * wide and 7 high. `clock` is such as 07:05.
 */
export function lightClock(clock) {
  const paths = { lit: "M12.5 2.5h0M12.5 4.5h0", unlit: "" };
  [...clock.replace(":", "")].forEach((digit, place) => {
    DIGITS[digit].forEach((bits, row) => {
      for (let column = 0; column < 5; column += 1) {
        const dot = `M${DIGIT_AT[place] + column + 0.5} ${row + 0.5}h0`;
        paths[(bits >> (4 - column)) & 1 ? "lit" : "unlit"] += dot;
      }
    });
  });
  return paths;
}

/** Where the screensaver sits this minute, in px, so no edge stays lit in one place. */
export function saverShift(when) {
  const minute = Math.floor(new Date(when).getTime() / 60000);
  return { x: ((minute % 5) - 2) * 5, y: ((Math.floor(minute / 5) % 7) - 3) * 4 };
}

/**
 * The link line: its words, its button's words and what the button does. Null when
 * the hub has no machine, or while a brew has it and there is nothing to choose.
 */
export function linkView(link, { connecting = false, busy = false } = {}, lang = "en") {
  if (!link || busy) return null;
  if (connecting || link === "connecting") {
    return { text: t(lang, "link.connecting"), button: null, action: null, bad: false };
  }
  if (link === "connected") {
    const button = t(lang, "link.disconnect");
    return { text: t(lang, "link.connected"), button, action: "disconnect", bad: false };
  }
  const bad = link !== "disconnected";
  const text = t(lang, bad ? "link.unreachable" : "link.disconnected");
  return { text, button: t(lang, "link.connect"), action: "connect", bad };
}

// --- The idle screen (#37, FR-05): clock, next scheduled brew, beans left ----

/** How often the idle screen's clock is redrawn, in ms. */
export const CLOCK_MS = 1000;

/** The water left in the tank, short, for the idle screen: about so much, or unknown (#166). */
export function tankLeft(tank, lang = "en") {
  if (typeof tank?.left_ml !== "number") return t(lang, "pi.idle_tank_unknown");
  return t(lang, "tank.about", { ml: formatMl(tank.left_ml, lang) });
}

/** The care tasks due now, by name, or null to leave the line out (#58). */
export function careDueLine(idle, lang = "en") {
  return names(idle?.care, "care", lang);
}

/** The supplies running low, by name, or null to leave the line out (#169). */
export function suppliesLowLine(idle, lang = "en") {
  return names(idle?.supplies_low, "supplies", lang);
}

function names(found, group, lang) {
  if (!found?.length) return null;
  return found.map((one) => t(lang, `${group}.${one}`)).join(pickLanguage(lang) === "ar" ? "، " : ", ");
}

/** Whether a brew of this recipe takes beans from the bag in use: an xPod or tea doesn't (#51). */
export function takesBeans(recipe) {
  return Boolean(recipe && recipe.brewable && ["omni", "other"].includes(recipe.dripper));
}

/**
 * The bags to choose from, the one the hub offers first and the rest oldest
 * roast first (#52). An empty bag is left out, unless it is the one in use.
 */
export function bagChoices(stock) {
  const open = (stock?.bags ?? []).filter((bag) => bag.grams_left > 0 || bag.in_use);
  const offered = open.filter((bag) => bag.id === stock.offered_bag_id);
  return [...offered, ...open.filter((bag) => bag.id !== stock.offered_bag_id)];
}

/** How often the idle screen reads the next brew and the beans left from the hub, in ms. */
export const IDLE_READ_MS = 60000;

// Western digits in both languages, as everywhere on Finjan's screens (decision 0029).
const DATE_LOCALES = { en: "en-GB", ar: "ar-AE-u-nu-latn" };


/** The day under the clock, such as Sunday 27 December, or الأحد 27 ديسمبر. */
export function formatToday(when, lang = "en") {
  return new Date(when).toLocaleDateString(DATE_LOCALES[pickLanguage(lang)], {
    weekday: "long",
    day: "numeric",
    month: "long",
  });
}

/** Whole local days from `now` to `then`: 0 today, 1 tomorrow. */
function daysAhead(now, then) {
  const start = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
  return Math.round((start(then) - start(now)) / 86400000);
}

/**
 * When the next brew starts, in words: today, tomorrow, a weekday in the next week,
 * or else its date. The time is the clock's own form.
 */
export function brewWhen(at, now, lang = "en") {
  const then = new Date(at);
  const time = formatClock(then);
  const days = daysAhead(new Date(now), then);
  if (days <= 0) return t(lang, "pi.idle_today", { time });
  if (days === 1) return t(lang, "pi.idle_tomorrow", { time });
  const locale = DATE_LOCALES[pickLanguage(lang)];
  const day =
    days < 7
      ? then.toLocaleDateString(locale, { weekday: "long" })
      : then.toLocaleDateString(locale, { day: "numeric", month: "short" });
  return t(lang, "pi.idle_on_day", { day, time });
}

/**
 * The next brew line: when, and what for whom. "Nothing scheduled" when the hub
 * has none, which is always so until the morning schedule (#65) arrives.
 */
export function nextBrewLine(idle, now, lang = "en") {
  const next = idle ? idle.next_brew : null;
  if (!next) return t(lang, "pi.idle_nothing");
  const what = t(lang, "pi.idle_brew", { recipe: next.recipe_name, name: next.profile_name });
  return `${brewWhen(next.at, now, lang)} · ${what}`;
}

/**
 * The beans left, or null to leave the beans out: the hub counts no beans until
 * bean bags (#51) arrive, and the ticket asks to leave them out until then.
 */
export function beansLine(idle, lang = "en") {
  const beans = idle ? idle.beans : null;
  if (!beans || typeof beans.grams !== "number") return null;
  const grams = formatGrams(Math.max(0, beans.grams), lang);
  return { text: beans.low ? t(lang, "pi.idle_beans_low", { grams }) : grams, low: Boolean(beans.low) };
}

/** The guest profile (#38), or null when the hub has none. */
export function guestProfile(profiles) {
  return (profiles ?? []).find((profile) => profile.role === "guest") ?? null;
}

/**
 * What a guest can pick from the guest menu (#38, FR-06): the brewable recipes
 * Hakim put on it, in his order. A guest can't fix a recipe, so one that can't
 * brew now isn't shown.
 */
export function guestRecipes(menu) {
  return (menu?.recipes ?? []).filter((recipe) => recipe.brewable);
}

/** True when the recipe is on the guest menu. */
export function onGuestMenu(menu, recipeId) {
  return (menu?.recipes ?? []).some((recipe) => recipe.id === recipeId);
}

/** The line over Hakim's guest menu settings: how many are on it, of the most. */
export function guestMenuCount(menu, lang = "en") {
  const count = (menu?.recipes ?? []).length;
  return t(lang, "pi.guest_settings_count", { count, most: menu?.most ?? count });
}

/** The person's usual, from their own recipes, or null when there is none to show. */
export function usualRecipe(person, recipes) {
  if (!person || !person.usual_recipe_id) return null;
  return recipes.find((recipe) => recipe.id === person.usual_recipe_id) ?? null;
}

// The title key for each error code a brew or sync request can answer with.
const START_ERROR_TITLES = {
  not_on_standby: "title.not_on_standby",
  machine_held: "title.machine_held",
  low_water: "title.low_water",
  low_water_warning: "title.low_water_warning",
  machine_busy: "title.machine_busy",
  machine_unavailable: "title.machine_unavailable",
  machine_no_reply: "title.no_reply",
  machine_refused: "title.machine_refused",
  recipe_not_found: "title.recipe_not_found",
  not_on_guest_menu: "title.not_on_guest_menu",
  recipe_not_brewable: "title.recipe_not_brewable",
  recipe_outside_limits: "title.recipe_not_brewable",
  recipe_not_supported: "title.recipe_not_supported",
  not_ready: "title.not_ready",
  ready_check_not_asked: "title.ready_check_not_asked",
  sync_failed: "title.sync_failed",
};

// The title key for each way a brew in history can fail.
const FAILURE_TITLES = {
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
  not_ready: "title.not_ready",
};

/** The ready check's four things, in the order the screen asks (FR-03, #28). */
export const READY_ITEMS = ["beans", "filter", "water", "cup"];

/** True once every one of the four is ticked. */
export function allInPlace(ticked) {
  return READY_ITEMS.every((item) => ticked.includes(item));
}

/**
 * The ready check answer the screen sends. A person tapped it on the Pi, so it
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

const OVER = new Set(["done", "cancelled", "not_started"]);

/** True once a brew request has left the queue: nothing more will change. */
export function isOver(request) {
  return OVER.has(request.status);
}

/** A key for one brew, sent again only when the same brew is asked for again. */
export function newIdempotencyKey(cryptoApi = globalThis.crypto) {
  if (cryptoApi && typeof cryptoApi.randomUUID === "function") {
    return cryptoApi.randomUUID();
  }
  const random = () => Math.floor(Math.random() * 0x100000000).toString(16).padStart(8, "0");
  return `pi-${Date.now().toString(16)}-${random()}${random()}`;
}

// The words for a brew Finjan itself stopped, by why (#16, #36).
const STOPPED_KEYS = {
  whole_beans: "hub.stopped_whole_beans",
  person: "hub.stopped_by_person",
};

function view(kind, title, message, extra = {}) {
  return { kind, title, message, lines: [], over: true, ...extra };
}

/**
 * What to show for an error answer to a brew or sync request. ``recipe`` is the
 * recipe the screen asked to brew, for the water it needs (#39).
 */
export function errorView(status, body, lang = "en", recipe = null) {
  const error = body && typeof body === "object" ? body.error : undefined;
  if (!error || typeof error.message !== "string") {
    return view("failed", t(lang, "view.error"), t(lang, "view.error_status", { status }));
  }
  const title = t(lang, START_ERROR_TITLES[error.code] ?? "view.error");
  const lines = Array.isArray(error.details) ? error.details.map(String) : [];
  if (error.code === "low_water_warning") {
    // The person can still go ahead: "Brew anyway" asks again with a new key (#39).
    const message = lowWaterWarning(error.message, recipe?.water_ml, lang);
    return view("warning", title, message, { lines, code: error.code, brewAnyway: true });
  }
  const message = hubText(lang, `hub.${error.code}`, error.message);
  return view("failed", title, message, { lines, code: error.code });
}

/** What to show when the screen couldn't reach the hub at all. */
export function unreachableView(lang = "en") {
  return view("failed", t(lang, "view.unreachable"), t(lang, "view.unreachable_pi"), {
    retry: true,
  });
}

/** The hub's message for a failed brew, in the screen's language. */
function failureMessage(brew, lang) {
  if (brew.failure === "low_water_warning") {
    return lowWaterWarning(brew.message, brew.water_needed_ml, lang);
  }
  if (brew.failure === "low_water" && typeof brew.water_needed_ml === "number") {
    return hubText(lang, "hub.low_water_ml", brew.message, { ml: formatMl(brew.water_needed_ml, lang) });
  }
  if (lang === "en") return brew.message ?? t(lang, "view.failed_message");
  const key = `hub.failure.${brew.failure}`;
  return hubText(lang, key, null);
}

/** What to show for one brew from history. */
export function brewView(brew, lang = "en") {
  switch (brew.status) {
    case "requested":
      return view("starting", t(lang, "view.starting"), t(lang, "pi.sending"), {
        over: false,
      });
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
      // A guest isn't told what their coffee cost the household.
      const guest = brew.profile === "guest";
      lines.push(...estimateLines(guest ? { ...brew, estimated_cost: null } : brew, lang));
      return view("finished", t(lang, "view.finished"), t(lang, "view.finished_message"), {
        lines,
      });
    }
    case "stopped": {
      const key = STOPPED_KEYS[brew.stop_reason] ?? "view.stopped_message";
      return view("stopped", t(lang, "view.stopped"), hubText(lang, key, brew.message), {
      });
    }
    case "interrupted":
      return view(
        "failed",
        t(lang, "view.interrupted"),
        hubText(lang, "view.interrupted_message", brew.message),
      );
    default: {
      const title = t(lang, FAILURE_TITLES[brew.failure] ?? "view.failed");
      const reasons = Array.isArray(brew.machine_reasons) ? brew.machine_reasons : [];
      const lines = reasons.map((reason) => t(lang, "view.machine_reason", { reason }));
      if (brew.failure === "low_water_warning") {
        return view("warning", title, failureMessage(brew, lang), {
          lines,
          brewAnyway: true,
        });
      }
      return view("failed", title, failureMessage(brew, lang), { lines });
    }
  }
}

/** What to show for a brew request, from the queue's answer. */
export function requestView(request, lang = "en") {
  switch (request.status) {
    case "waiting": {
      const place =
        request.position === 1
          ? t(lang, "view.waiting_next")
          : t(lang, "view.waiting_place", { position: request.position });
      return view("waiting", t(lang, "view.waiting"), place, {
        over: false,
        cancellable: true,
        lines: brewingNow(request, lang),
      });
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

/** Whose brew has the machine while this request waits (#33), as a line. */
function brewingNow(request, lang) {
  const name = queueName(request.brewing_now, lang);
  return name ? [t(lang, "busy.brewing_for", { name })] : [];
}

/**
 * The busy line for the top of the screen, from the machine and the queue:
 * whose brew is running and each waiting request's place (#33, FR-02).
 */
export function busyView(machine, queue, lang = "en") {
  const busy = Boolean((machine && machine.busy) || (queue && queue.busy));
  if (!busy) return { busy: false, text: t(lang, "busy.free") };
  const line = queueLine(queue, lang);
  if (line) return { busy: true, text: line };
  const waiting = queue && Array.isArray(queue.waiting) ? queue.waiting.length : 0;
  if (waiting === 0) return { busy: true, text: t(lang, "busy.brewing") };
  return { busy: true, text: t(lang, "busy.waiting", { count: waiting }) };
}

/**
 * The recipes in the order the list shows them: brewable first. By name for the
 * name sort; for any other sort (#46), in the hub's order, which only the hub
 * can work out from the profile's favourites and brews.
 */
export function sortRecipes(recipes, sort = "name") {
  const brewableFirst = (a, b) => (a.brewable === b.brewable ? 0 : a.brewable ? -1 : 1);
  if (sort !== "name") return [...recipes].sort(brewableFirst);
  return [...recipes].sort((a, b) => brewableFirst(a, b) || a.name.localeCompare(b.name));
}

/** The ways the recipe list can be sorted (#46, FR-15), as the hub names them. */
export const RECIPE_SORTS = ["name", "favourite", "rating", "recent", "most_used"];

/** A sort that was kept from last time, or the name sort if it isn't one the hub knows. */
export function knownSort(kept) {
  return RECIPE_SORTS.includes(kept) ? kept : "name";
}

/** A sort button's label, in the screen's language. */
export function sortLabel(sort, lang = "en") {
  return t(lang, `sort.${knownSort(sort)}`);
}

/**
 * The line over the list when the hub fell back to name order for this sort:
 * the hub's own words in English, Finjan's Arabic for the sort in Arabic.
 * ``null`` when there is nothing to say.
 */
export function sortNote(list, lang = "en") {
  if (!list || !list.sort_note) return null;
  return hubText(lang, `sort.note.${knownSort(list.sort)}`, list.sort_note);
}

/** How many times this profile brewed a recipe, in words. */
export function brewCount(brews, lang = "en") {
  if (!brews) return t(lang, "recipe.not_brewed");
  return t(lang, "recipe.brewed", { count: brews });
}

/**
 * The line under a recipe's name: its cup type, and what the list's sort is
 * built from, so the order makes sense at a glance.
 */
export function recipeDetail(recipe, sort = "name", lang = "en") {
  if (!recipe.brewable) return t(lang, "pi.cant_brew_tap");
  const parts = [dripperLabel(recipe.dripper, lang)];
  if (recipe.favourite) parts.push(t(lang, "recipe.favourite"));
  if (sort === "recent" || sort === "most_used") parts.push(brewCount(recipe.brews, lang));
  if (sort === "rating" && typeof recipe.rating === "number") {
    parts.push(t(lang, "recipe.rated", { rating: recipe.rating }));
  }
  return parts.join(" · ");
}

const DRIPPERS = new Set(["omni", "other", "xpod", "tea"]);

/** A short label for a recipe's cup type. */
export function dripperLabel(dripper, lang = "en") {
  return t(lang, DRIPPERS.has(dripper) ? `dripper.${dripper}` : "dripper.unknown");
}
