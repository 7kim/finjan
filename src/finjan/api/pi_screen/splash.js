// The startup animation (#225, decision 0071): one of Omar's two clips with an example
// coffee under the name, once each time the Pi's browser starts.
//
// It only covers the screen, which loads and works underneath, and it always goes: when
// its five seconds are over, on a tap, when a brew runs, or when anything here fails.
// screen.css takes it away too, in case this script never runs.

import { t } from "../i18n/strings.js";

export const SPLASH_MS = 5000; // from the page's own start, not from the first frame

const CLIPS = ["celestial-orbit", "first-roast"];

// Examples from the kit, not what is in the machine: the coffee, then its process.
export const COFFEES = [
  ["splash.ethiopia_geisha", "splash.washed"],
  ["splash.panama_geisha", "splash.honey"],
  ["splash.colombia_pink_bourbon", "splash.natural"],
  ["splash.kenya_sl28", "splash.washed"],
  ["splash.kenya_sl34", "splash.washed"],
  ["splash.brazil_yellow_bourbon", "splash.natural"],
  ["splash.el_salvador_pacamara", "splash.honey"],
  ["splash.costa_rica_villa_sarchi", "splash.honey"],
  ["splash.rwanda_red_bourbon", "splash.washed"],
  ["splash.guatemala_caturra", "splash.washed"],
  ["splash.peru_typica", "splash.washed"],
  ["splash.yemen_udaini", "splash.natural"],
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

function pick() {
  let last = null;
  try {
    if (globalThis.sessionStorage.getItem(SHOWN_KEY)) return null;
    globalThis.sessionStorage.setItem(SHOWN_KEY, "1");
    last = JSON.parse(globalThis.localStorage.getItem(LAST_KEY));
  } catch {
    // A browser that keeps nothing still gets an animation, picked at random.
  }
  const next = nextSplash(last);
  try {
    globalThis.localStorage.setItem(LAST_KEY, JSON.stringify(next));
  } catch {
    // The same coffee may come twice in a row then.
  }
  return next;
}

/** Make a line fit its width in the artwork: closer letters first, then smaller ones. */
function fit(line, { max, size, tracking }, lang) {
  let px = size;
  let gap = lang === "ar" ? 0 : tracking; // Arabic letters join, so they are never spaced
  const wide = () => {
    line.style.fontSize = `${px}px`;
    line.style.letterSpacing = `${gap}px`;
    return line.getComputedTextLength() > max;
  };
  while (wide() && gap > 0.5) gap -= 0.25;
  while (wide() && px > 19) px -= 0.5;
}

/**
 * Start the animation, or take its cover away at once. `end` takes it away early, and
 * `write` puts its words in another language.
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
    if (box.hidden || !coffee) return;
    const lines = [
      [$("splash-coffee"), coffee[0], { max: 286, size: 27, tracking: 2.65 }],
      [$("splash-process"), coffee[1], { max: 178, size: 24, tracking: 3.7 }],
    ];
    for (const [line, key] of lines) line.textContent = t(language, key);
    const fitAll = () => {
      for (const [line, , room] of lines) fit(line, room, language);
    };
    fitAll();
    globalThis.document.fonts?.ready.then(fitAll);
  };

  // The tap ends on the cover, so it presses nothing under it. A swipe or a long press
  // sends no click, so the cover goes a moment after the finger lifts.
  box.addEventListener("click", end);
  box.addEventListener("pointerup", () => setTimeout(end, 400));
  film.addEventListener("error", end);

  try {
    const left = SPLASH_MS - elapsed();
    const still = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const next = left > 0 && !still ? pick() : null;
    if (!next) {
      end();
      return { end, write };
    }
    timer = setTimeout(end, left);
    coffee = COFFEES[next.coffee];
    box.classList.add(CLIPS[next.clip]);
    film.addEventListener("playing", () => box.classList.add("is-playing"));
    film.src = `splash/${CLIPS[next.clip]}.mp4`;
    write(lang);
    film.play().catch(end);
  } catch {
    end();
  }
  return { end, write };
}
