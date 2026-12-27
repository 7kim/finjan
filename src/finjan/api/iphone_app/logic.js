// What the iPhone web app shows for each answer from the hub (#30).
//
// Plain functions with no page, so `node --test` can check them. Each takes the
// app's language, `en` or `ar` (#31), and takes its words from ../i18n/strings.js.

import { DEFAULT_LANGUAGE, formatDay, hubText, pickLanguage, t } from "../i18n/strings.js";

export const CODE_DIGITS = 6;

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

/** The line under the greeting about the machine. */
export function machineLine(machine, lang = "en") {
  if (!machine) return t(lang, "app.machine_unread");
  if (!machine.connected) return t(lang, "app.machine_disconnected");
  if (machine.busy) return t(lang, "app.machine_busy");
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
