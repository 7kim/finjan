// The startup animation (#225, decision 0071): one of Omar's two clips with an example
// coffee under the name, once each time the Pi's browser starts. First Roast also plays
// when a touch ends the screensaver (decision 0072), with the coffee that was on it (0084).
//
// It only covers the screen, which loads and works underneath, and it always goes: when
// its five seconds are over, on a tap, when a brew runs, or when anything here fails.
// screen.css takes it away too, in case this script never runs.

import { t } from "../i18n/strings.js";

export const SPLASH_MS = 5000; // from the page's own start, not from the first frame

const CLIPS = ["celestial-orbit", "first-roast"];
export const FIRST_ROAST = 1;

// Examples from the kit, not what is in the machine: the coffee, its process and its colour.
export const COFFEES = [
  ["splash.ethiopia_geisha", "splash.washed", "#d7aa68"],
  ["splash.panama_geisha", "splash.honey", "#d4a04a"],
  ["splash.colombia_pink_bourbon", "splash.natural", "#bd837a"],
  ["splash.kenya_sl28", "splash.washed", "#b67455"],
  ["splash.kenya_sl34", "splash.washed", "#ce9466"],
  ["splash.brazil_yellow_bourbon", "splash.natural", "#d8ad60"],
  ["splash.el_salvador_pacamara", "splash.honey", "#c39767"],
  ["splash.costa_rica_villa_sarchi", "splash.honey", "#d9b16e"],
  ["splash.rwanda_red_bourbon", "splash.washed", "#b17b6c"],
  ["splash.guatemala_caturra", "splash.washed", "#c58d60"],
  ["splash.peru_typica", "splash.washed", "#c9a575"],
  ["splash.yemen_udaini", "splash.natural", "#b48b65"],
];

const SHOWN_KEY = "finjan.splashShown"; // kept until the browser closes
const LAST_KEY = "finjan.splashLast"; // the last clip and coffee, kept for good

/** The other clip than last time, and any coffee but the last one. */
export function nextSplash(last, random = Math.random) {
  const known = (value, list) => Number.isInteger(value) && value >= 0 && value < list.length;
  const clip = known(last?.clip, CLIPS) ? 1 - last.clip : Math.floor(random() * CLIPS.length);
  if (!known(last?.coffee, COFFEES)) return { clip, coffee: Math.floor(random() * COFFEES.length) };
  const step = 1 + Math.floor(random() * (COFFEES.length - 1));
  return { clip, coffee: (last.coffee + step) % COFFEES.length };
}

/** How long the screensaver keeps a coffee, in ms: all 12 examples pass in an hour. */
export const COFFEE_MS = 300000;

/**
 * The coffee on the screensaver now: one of COFFEES, the bag in use, or null for none.
 * `saver` is the hub's answer: its mode and the bag. With both, the bag comes every other
 * time; with no bag there are only examples.
 */
export function featured(saver, now) {
  const turn = Math.floor(new Date(now).getTime() / COFFEE_MS);
  const bag = saver?.bag ?? null;
  const mode = saver?.mode ?? "both";
  if (mode === "bag") return bag;
  if (mode === "examples" || !bag) return COFFEES[turn % COFFEES.length];
  return turn % 2 === 0 ? bag : COFFEES[Math.floor(turn / 2) % COFFEES.length];
}

const GOLD = "#f0c997";

/** A coffee's words and colour. Only a bag is ever said to be in the machine. */
export function coffeeWords(coffee, lang) {
  if (!coffee) return { name: "", process: "", label: "", accent: GOLD };
  if (Array.isArray(coffee)) {
    return { name: t(lang, coffee[0]), process: t(lang, coffee[1]), label: "", accent: coffee[2] };
  }
  const name = coffee.name.toLowerCase();
  // A bag is often named after its origin or variety, which isn't said twice.
  const more = [coffee.origin, coffee.variety].filter((text) => text && !name.includes(text.toLowerCase()));
  const process = [...more, coffee.process].filter(Boolean).join(" · ");
  return { name: coffee.name, process, label: t(lang, "saver.in_machine"), accent: GOLD };
}

/** Write a coffee in the artwork's lines: `id`-coffee, `id`-process and `id`-label. */
export function writeCoffee($, id, coffee, lang) {
  const words = coffeeWords(coffee, lang);
  const lines = [
    [$(`${id}-coffee`), words.name, { max: 286, size: 27, tracking: 2.65 }],
    [$(`${id}-process`), words.process, { max: 230, size: 24, tracking: 3.7 }],
    [$(`${id}-label`), words.label, { max: 180, size: 19, tracking: 1.5, least: 15 }],
  ];
  $(`${id}-art`).style.color = words.accent;
  $(`${id}-glow`).style.display = words.name ? "" : "none";
  for (const [line, text, room] of lines) {
    line.textContent = text;
    fit(line, room, lang);
  }
}

/** Whether the browser just started: true once, until it closes. */
function firstTime() {
  try {
    if (globalThis.sessionStorage.getItem(SHOWN_KEY)) return false;
    globalThis.sessionStorage.setItem(SHOWN_KEY, "1");
  } catch {
    // A browser that keeps nothing still gets its animation.
  }
  return true;
}

/** The clip and coffee to start with, kept so the next start shows others. */
function pick() {
  let last = null;
  try {
    last = JSON.parse(globalThis.localStorage.getItem(LAST_KEY));
  } catch {
    // Picked at random then.
  }
  const next = nextSplash(last);
  try {
    globalThis.localStorage.setItem(LAST_KEY, JSON.stringify(next));
  } catch {
    // The same coffee may come twice in a row then.
  }
  return next;
}

/** Make a line fit its width: closer letters first, then smaller ones, then fewer. */
export function fit(line, { max, size, tracking = 0, least = 19 }, lang) {
  let px = size;
  let gap = lang === "ar" ? 0 : tracking; // Arabic letters join, so they are never spaced
  const wide = () => {
    line.style.fontSize = `${px}px`;
    line.style.letterSpacing = `${gap}px`;
    return line.getComputedTextLength?.() > max;
  };
  while (wide() && gap > 0.5) gap -= 0.25;
  while (wide() && px > least) px -= 0.5;
  while (wide() && line.textContent.length > 2) line.textContent = `${line.textContent.slice(0, -2).trimEnd()}…`;
}

/** Whether this screen asks for no movement. */
export const wantsStill = () =>
  Boolean(globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches);

/**
 * Start the animation, or take its cover away at once. `end` takes it away early,
 * `write` puts its words in another language, and `play` shows a clip with a coffee.
 */
export function startSplash({ $, lang, elapsed = () => performance.now() }) {
  const box = $("splash");
  const film = $("splash-film");
  let timer = null;
  let coffee = null;

  const end = () => {
    if (box.hidden) return;
    box.hidden = true;
    clearTimeout(timer);
    film.pause?.();
  };
  const write = (language) => {
    if (box.hidden) return;
    writeCoffee($, "splash", coffee, language);
    globalThis.document.fonts?.ready.then(() => writeCoffee($, "splash", coffee, language));
  };

  // The tap ends on the cover, so it presses nothing under it. A swipe or a long press
  // sends no click, so the cover goes a moment after the finger lifts.
  box.addEventListener("click", end);
  box.addEventListener("pointerup", () => setTimeout(end, 400));
  film.addEventListener("error", end);

  film.addEventListener("playing", () => box.classList.add("is-playing"));

  const play = (language, clip, shown, ms = SPLASH_MS) => {
    try {
      if (wantsStill()) return end();
      clearTimeout(timer);
      timer = setTimeout(end, ms);
      coffee = shown;
      box.classList.toggle("is-playing", false);
      CLIPS.forEach((name, index) => box.classList.toggle(name, index === clip));
      box.hidden = false;
      film.src = `splash/${CLIPS[clip]}.mp4`;
      write(language);
      film.play().catch(end);
    } catch {
      end();
    }
  };

  const left = SPLASH_MS - elapsed();
  if (left > 0 && firstTime()) {
    const next = pick();
    play(lang, next.clip, COFFEES[next.coffee], left);
  } else end();
  return { end, write, play };
}
