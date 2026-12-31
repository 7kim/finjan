// What the recipe editor on the iPhone shows and sends (#42). Plain functions with no page.
//
// A person makes a recipe or changes one they made in Finjan. The phone only
// reads what was typed and sends it: the hub runs the machine limits check on
// every save (NFR-01, decision 0006), and its answer names each field that
// failed, which the editor shows next to that field. So no limit is written
// here. Every word comes from ../i18n/strings.js, in English or Arabic (#31).

import { formatDay, formatGrams, formatNumber, iceLine, pickLanguage, t } from "../i18n/strings.js";

/** The cup types and pour patterns the hub takes, as it names them. */
export const DRIPPERS = ["omni", "other", "xpod", "tea"];
export const PATTERNS = ["spiral", "ring", "center"];
/** How a temperature is given: whole degrees, or one of the machine's two settings. */
export const TEMPERATURE_KINDS = ["degrees", "room temperature", "boiling point"];

/** The settings of one pour, as the editor holds them: the text typed in each field. */
export function newPour(water = "100") {
  return {
    water_ml: water,
    temperature_kind: "degrees",
    temperature: "93",
    pattern: "spiral",
    flow_ml_s: "3",
    pause_s: "0",
    agitate_before: false,
    agitate_after: false,
  };
}

/**
 * A new recipe's starting values: a 15 g Omni brew at 1:16 in three pours, a
 * bloom and two more. Each is inside the limits, so a person can save it as it is.
 */
export function newForm() {
  return {
    name: "",
    dripper: "omni",
    dose_g: "15",
    ratio: "16",
    ice_g: "0",
    grind: "60",
    grinder_speed_rpm: "100",
    pours: [{ ...newPour("40"), pause_s: "30" }, newPour("100"), newPour("100")],
    bypass_on: false,
    bypass: { water_ml: "20", temperature_kind: "degrees", temperature: "93" },
  };
}

const text = (value) => (value === null || value === undefined ? "" : String(value));

function temperatureForm(value) {
  if (typeof value === "string" && TEMPERATURE_KINDS.includes(value)) {
    return { temperature_kind: value, temperature: "93" };
  }
  return { temperature_kind: "degrees", temperature: text(value) };
}

/** The editor's values for a recipe the hub gave back (``MadeRecipe``). */
export function formFromRecipe(made) {
  const settings = made.settings;
  const bypass = settings.bypass;
  return {
    name: text(made.name),
    dripper: DRIPPERS.includes(settings.dripper) ? settings.dripper : "omni",
    dose_g: text(settings.dose_g),
    ratio: text(settings.ratio),
    ice_g: text(settings.ice_g ?? 0),
    grind: text(settings.grind),
    grinder_speed_rpm: text(settings.grinder_speed_rpm),
    pours: settings.pours.map((pour) => ({
      water_ml: text(pour.water_ml),
      ...temperatureForm(pour.temperature),
      pattern: PATTERNS.includes(pour.pattern) ? pour.pattern : "spiral",
      flow_ml_s: text(pour.flow_ml_s),
      pause_s: text(pour.pause_s),
      agitate_before: Boolean(pour.agitate_before),
      agitate_after: Boolean(pour.agitate_after),
    })),
    bypass_on: Boolean(bypass),
    bypass: bypass
      ? { water_ml: text(bypass.water_ml), ...temperatureForm(bypass.temperature) }
      : { water_ml: "20", temperature_kind: "degrees", temperature: "93" },
  };
}

const EASTERN_DIGITS = /[\u0660-\u0669\u06f0-\u06f9]/g;

/**
 * The number typed, or ``null`` when it isn't one. Arabic-Indic digits and the
 * Arabic decimal mark count too, since an Arabic keyboard may type them.
 */
export function parseNumber(typed) {
  const western = text(typed)
    .trim()
    .replace(EASTERN_DIGITS, (digit) => String(digit.charCodeAt(0) & 0xf))
    .replace(/[\u066b,]/g, ".");
  if (!/^[+-]?(\d+\.?\d*|\.\d+)$/.test(western)) return null;
  return Number(western);
}

/** The field's id on the page: ``pours.0.water_ml`` is ``field-pours-0-water_ml``. */
export function fieldId(field) {
  return `field-${field.replaceAll(".", "-")}`;
}

/** Where the problem with a field shows: ``error-pours-0-water_ml``. */
export function errorId(field) {
  return `error-${field.replaceAll(".", "-")}`;
}

function temperatureDraft(at, kind, typed, problems) {
  if (kind !== "degrees") return kind;
  const number = parseNumber(typed);
  if (number === null) problems.push({ field: `${at}temperature`, key: typed.trim() ? "editor.not_number" : "editor.required" });
  return number;
}

/**
 * The recipe to send to the hub (``RecipeDraft``), and the fields the phone can
 * see are not filled in or not numbers. Limits are the hub's to check, so a
 * number outside them goes to the hub as it is.
 */
export function draftFromForm(form) {
  const problems = [];
  const number = (field, typed) => {
    const value = parseNumber(typed);
    if (value === null) {
      problems.push({ field, key: text(typed).trim() ? "editor.not_number" : "editor.required" });
    }
    return value;
  };
  const name = text(form.name).trim();
  if (!name) problems.push({ field: "name", key: "editor.required" });
  const draft = {
    name,
    dripper: form.dripper,
    dose_g: number("dose_g", form.dose_g),
    ratio: number("ratio", form.ratio),
    ice_g: number("ice_g", form.ice_g),
    grind: number("grind", form.grind),
    grinder_speed_rpm: number("grinder_speed_rpm", form.grinder_speed_rpm),
    pours: form.pours.map((pour, index) => {
      const at = `pours.${index}.`;
      return {
        water_ml: number(`${at}water_ml`, pour.water_ml),
        temperature: temperatureDraft(at, pour.temperature_kind, text(pour.temperature), problems),
        pattern: pour.pattern,
        flow_ml_s: number(`${at}flow_ml_s`, pour.flow_ml_s),
        pause_s: number(`${at}pause_s`, pour.pause_s),
        agitate_before: Boolean(pour.agitate_before),
        agitate_after: Boolean(pour.agitate_after),
      };
    }),
    bypass: null,
  };
  if (form.bypass_on) {
    draft.bypass = {
      water_ml: number("bypass.water_ml", form.bypass.water_ml),
      temperature: temperatureDraft(
        "bypass.",
        form.bypass.temperature_kind,
        text(form.bypass.temperature),
        problems,
      ),
    };
  }
  return { draft, problems };
}

/** The words for the problems the phone found itself, by field. */
export function localProblems(problems, lang = "en") {
  return new Map(problems.map(({ field, key }) => [field, t(lang, key)]));
}

/**
 * What the editor shows for the hub's answer to a save that didn't work.
 *
 * ``fields`` maps each field to the words shown next to it. A limit the recipe
 * failed shows the hub's own line: in English as it is, in Arabic after
 * Finjan's Arabic words, as the hub's detail lines do on every screen (decision
 * 0029). ``message`` is the line over the Save button.
 */
export function saveProblem(answer, lang = "en") {
  const error = answer?.data?.error;
  const fields = new Map();
  const arabic = pickLanguage(lang) === "ar";
  if (error?.code === "recipe_outside_limits" || error?.code === "invalid_request") {
    for (const found of error.fields ?? []) {
      let words;
      if (error.code === "invalid_request") words = t(lang, "editor.invalid");
      else words = arabic ? `${t(lang, "editor.outside_limits")}\n${found.message}` : found.message;
      const before = fields.get(found.field);
      fields.set(found.field, before ? `${before}\n${words}` : words);
    }
  }
  if (fields.size > 0) return { fields, message: t(lang, "editor.fix_fields") };
  if (error?.code === "recipe_not_found") return { fields, message: t(lang, "editor.not_found") };
  return { fields, message: t(lang, "editor.not_saved") };
}

/** The editor's title: a new recipe, or a change to one. */
export function editorTitle(recipeId, lang = "en") {
  return t(lang, recipeId === null ? "editor.new_title" : "editor.change_title");
}

/** The hub path for this profile's recipes made in Finjan, or one of them. */
export function madePath(profileId, recipeId = null) {
  const base = `/profiles/${encodeURIComponent(profileId)}/made-recipes`;
  return recipeId === null ? base : `${base}/${encodeURIComponent(recipeId)}`;
}

/** The line under a made recipe's name in the list. */
const XBLOOM_STATES = ["written", "waiting", "failed", "no_account"];

/**
 * Where a recipe made in Finjan stands in the person's own xBloom app (#44), from
 * the hub's ``xbloom.state``. Empty when the hub didn't say.
 */
export function madeXBloomLine(made, lang = "en") {
  const state = made.xbloom?.state;
  return XBLOOM_STATES.includes(state) ? t(lang, `app.made_xbloom_${state}`) : "";
}

export function madeLine(made, lang = "en") {
  const dripper = DRIPPERS.includes(made.settings?.dripper) ? made.settings.dripper : "unknown";
  return t(lang, `dripper.${dripper}`);
}

// --- A recipe's versions (#43) ---------------------------------------------

/** The hub path for every version of one of this profile's recipes made in Finjan. */
export function versionsPath(profileId, recipeId) {
  return `${madePath(profileId, recipeId)}/versions`;
}

/** The hub path that restores one version, which becomes the newest. */
export function restorePath(profileId, recipeId, number) {
  return `${versionsPath(profileId, recipeId)}/${encodeURIComponent(number)}/restore`;
}

/** A day and time such as 27 Dec 2026, 07:00, in Western digits and a 24-hour clock. */
export function formatWhen(when, lang = "en") {
  const locale = pickLanguage(lang) === "ar" ? "ar-AE-u-nu-latn" : "en-GB";
  const time = new Date(when).toLocaleTimeString(locale, {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  return t(lang, "history.when", { day: formatDay(when, lang), time });
}

const SURFACES = ["pi", "iphone", "gahwaji", "mcp", "widget", "alexa", "schedule"];

/**
 * What one version shows: its number, whether it is the one in use, who saved
 * it, from where and when, the version it restored, a short summary of its
 * settings, and whether it can be restored. ``names`` maps a profile id to the
 * name to show; an id it doesn't know shows as it is.
 */
export function versionView(version, { newest, lang = "en", names = {} }) {
  const who = names[version.saved_by] ?? version.saved_by;
  const when = formatWhen(version.saved_at, lang);
  const saved = SURFACES.includes(version.surface)
    ? t(lang, "history.saved", { when, who, surface: t(lang, `surface.${version.surface}`) })
    : t(lang, "history.saved_before", { when, who });
  const settings = version.settings ?? {};
  const summary = [
    t(lang, "history.summary", {
      dose: formatGrams(settings.dose_g ?? 0, lang),
      ratio: formatNumber(settings.ratio ?? 0),
      grind: settings.grind ?? 0,
    }),
    t(lang, "history.pours", { count: (settings.pours ?? []).length }),
    ...(settings.ice_g > 0 ? [iceLine(settings.ice_g, lang)] : []),
  ].join(pickLanguage(lang) === "ar" ? "، " : ", ");
  return {
    number: version.number,
    title: t(lang, "history.version", { number: version.number }),
    name: version.name,
    saved,
    restoredFrom:
      version.restored_from == null
        ? null
        : t(lang, "history.restored_from", { number: version.restored_from }),
    summary,
    current: newest,
    canRestore: !newest,
  };
}

/** What a restore that didn't work says: Finjan's words, then the hub's own lines. */
export function restoreProblem(answer, lang = "en") {
  const error = answer?.data?.error;
  if (error?.code === "recipe_outside_limits") {
    const lines = (error.fields ?? []).map((found) => found.message);
    return [t(lang, "history.outside_limits"), ...lines].join("\n");
  }
  if (error?.code === "recipe_version_not_found" || error?.code === "recipe_not_found") {
    return t(lang, "history.not_found");
  }
  return t(lang, "history.not_restored");
}
