// What adding a friend's recipe shows and sends (#45). Plain functions with no page.
//
// A person pastes an xBloom share link, or photographs its QR code. The phone
// turns the photo into one grey level per pixel and sends only that, so the hub
// reads the code with no image library. The hub reads the recipe from xBloom
// and checks it against the machine's limits; the phone shows what the hub
// says, and adds the recipe only when the person taps Add (decision 0042).
// Every word comes from ../i18n/strings.js, in English or Arabic (#31).

import { formatGrams, formatMl, formatNumber, hubText, t } from "../i18n/strings.js";

/** The widest or tallest picture the phone sends, in pixels. The hub takes up to 2000. */
export const MAX_SIDE = 1600;

/** Where this profile's previews and saves go. The profile is always the phone's own. */
export function sharedPath(profileId, preview = false) {
  const path = `/profiles/${encodeURIComponent(profileId)}/shared-recipes`;
  return preview ? `${path}/preview` : path;
}

/** Where a picture's grey levels go to have its QR code read. */
export function readQrPath(width, height) {
  return `/shared-recipes/read-qr?width=${width}&height=${height}`;
}

/** A picture's size scaled down to fit ``max`` on its longer side, never up. */
export function scaledSize(width, height, max = MAX_SIDE) {
  const scale = Math.min(1, max / Math.max(width, height));
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

/** One grey level (0 to 255) per pixel, from a canvas's red, green, blue and alpha bytes. */
export function greyLevels(rgba) {
  const grey = new Uint8Array(Math.floor(rgba.length / 4));
  for (let pixel = 0; pixel < grey.length; pixel += 1) {
    const at = pixel * 4;
    // An empty (see-through) pixel reads as white, as paper behind a code would.
    const alpha = rgba[at + 3] / 255;
    const luma = 0.299 * rgba[at] + 0.587 * rgba[at + 1] + 0.114 * rgba[at + 2];
    grey[pixel] = Math.round(luma * alpha + 255 * (1 - alpha));
  }
  return grey;
}

function dripperWord(dripper, lang) {
  return ["omni", "other", "xpod", "tea"].includes(dripper)
    ? t(lang, `dripper.${dripper}`)
    : t(lang, "dripper.unknown");
}

/** The preview's lines under the recipe's name: dripper, dose, grind, pours and bypass. */
export function previewLines(preview, lang = "en") {
  const settings = preview.settings;
  const water = settings.pours.reduce((sum, pour) => sum + (pour.water_ml ?? 0), 0);
  const lines = [
    dripperWord(settings.dripper, lang),
    t(lang, "shared.line_dose", {
      dose: formatGrams(settings.dose_g ?? 0, lang),
      ratio: formatNumber(settings.ratio ?? 0),
    }),
    settings.grind === 0
      ? t(lang, "shared.line_no_grind")
      : t(lang, "shared.line_grind", {
          grind: formatNumber(settings.grind ?? 0),
          rpm: formatNumber(settings.grinder_speed_rpm ?? 0),
        }),
    t(lang, "shared.line_pours", { count: settings.pours.length, water: formatMl(water, lang) }),
  ];
  if (settings.bypass) {
    lines.push(t(lang, "shared.line_bypass", { water: formatMl(settings.bypass.water_ml ?? 0, lang) }));
  }
  return lines;
}

/**
 * What the preview says about saving: a line in Finjan's words, then the hub's
 * own lines for each setting outside the limits or that it couldn't read, as
 * every screen shows the hub's detail lines (decision 0029).
 */
export function previewNote(preview, lang = "en") {
  if (preview.unreadable.length > 0) {
    return { canSave: false, message: t(lang, "shared.unreadable"), lines: [...preview.unreadable] };
  }
  if (preview.problems.length > 0) {
    return {
      canSave: false,
      message: t(lang, "shared.outside"),
      lines: preview.problems.map((problem) => problem.message),
    };
  }
  return { canSave: true, message: t(lang, "shared.can_save"), lines: [] };
}

/** What a refused or failed call says: Finjan's words for its code, and the hub's lines. */
export function answerProblem(answer, lang = "en") {
  const error = answer?.data?.error;
  if (!error) return { message: t(lang, "shared.unreachable"), lines: [] };
  const lines = (error.fields?.length ? error.fields.map((field) => field.message) : error.details) ?? [];
  return { message: hubText(lang, `hub.${error.code}`, error.message), lines };
}

/** The preview as a new recipe for the editor: no id, so saving it makes a new one. */
export function asNewRecipe(preview) {
  return { id: null, name: preview.name, settings: preview.settings };
}
