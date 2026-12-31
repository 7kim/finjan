// The coffee in the cup over time, beside its recipe and another cup (#172, decision 0078),
// the same on the Pi and the iPhone. In ml, with 1 g on the scale as 1 ml (decision 0081).
//
// Only what the machine reported is drawn as measured. The recipe's water is a dashed line
// and says it is no measurement, and where the machine went silent the line has a gap.

import { formatClock, formatDay, formatGrams, formatMl, formatNumber, formatSeconds, t } from "./strings.js";

const WIDTH = 360;
const HEIGHT = 220;
const AT = { left: 34, right: 352, top: 18, bottom: 196 };
// Checked for colour blindness and contrast on the panels' brown.
const LINES = {
  this: { stroke: "#c98500", "stroke-width": 2 },
  other: { stroke: "#3987e5", "stroke-width": 2 },
  planned: { stroke: "#a89a8f", "stroke-width": 1.5, "stroke-dasharray": "4 4" },
};

/** When a cup was brewed: two of one day have the same recipe more often than not. */
const brewed = (cup, lang) => `${formatDay(cup.brewed_at, lang)} ${formatClock(cup.brewed_at)}`;

const make = (tag, props) => Object.assign(document.createElement(tag), props);

function draw(tag, attributes, text = null) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, String(value));
  if (text !== null) node.textContent = text;
  return node;
}

/** Round steps for an axis up to ``most``, with about ``count`` of them. */
export function ticks(most, steps, count = 5) {
  const step = steps.find((one) => most / one <= count) ?? steps.at(-1);
  return Array.from({ length: Math.ceil(most / step) + 1 }, (_, at) => at * step);
}

/** An SVG path through the points. A point with no weight breaks the line. */
export function linePath(points, x, y) {
  let down = false;
  const parts = [];
  for (const { seconds, grams } of points) {
    if (grams !== null) parts.push(`${down ? "L" : "M"}${x(seconds).toFixed(1)} ${y(grams).toFixed(1)}`);
    down = grams !== null;
  }
  return parts.join("");
}

/** The weight the machine last reported by then, or null before the first, in a gap or after the end. */
export function weightAt(points, seconds) {
  if (points.length === 0 || seconds > points.at(-1).seconds) return null;
  return points.findLast((point) => point.seconds <= seconds)?.grams ?? null;
}

/** What made this cup: its dose, ratio, grind and score. */
export function cupFacts(graph, lang = "en") {
  const facts = [];
  if (graph.dose_g !== null) {
    facts.push(formatGrams(graph.dose_g, lang), `1:${formatNumber(graph.ratio)}`);
    facts.push(t(lang, "graph.grind", { grind: graph.grind }));
  }
  if (graph.score !== null) facts.push(t(lang, "recipe.rated", { rating: graph.score }));
  return facts.join(" · ");
}

/** The plot. ``read(seconds)`` is told where a finger or the pointer is. */
function plot(graph, other, lang, read) {
  const all = [...graph.weights, ...graph.planned, ...(other?.weights ?? [])];
  const times = ticks(Math.max(30, ...all.map((point) => point.seconds)), [15, 30, 60, 120, 300, 600]);
  const weights = ticks(Math.max(20, ...all.map((point) => point.grams ?? 0)), [10, 20, 50, 100, 200, 500]);
  const x = (seconds) => AT.left + ((AT.right - AT.left) * seconds) / times.at(-1);
  const y = (grams) => AT.bottom - ((AT.bottom - AT.top) * grams) / weights.at(-1);
  const svg = draw("svg", {
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    direction: "ltr", // time runs left to right in both languages
    role: "img",
    "aria-label": t(lang, "graph.title"),
    fill: "none",
  });
  const words = (at, text, more) => draw("text", { fill: "currentColor", "font-size": 11, ...at, ...more }, text);
  const edge = { stroke: "#5a4a3f", "stroke-width": 1 };
  for (const grams of weights) {
    svg.append(draw("line", { x1: AT.left, x2: AT.right, y1: y(grams), y2: y(grams), ...edge }));
    const label = grams === weights.at(-1) ? formatMl(Math.round(grams), lang) : String(grams);
    svg.append(words({ x: AT.left - 4, y: y(grams) + 4 }, label, { "text-anchor": "end" }));
  }
  times.forEach((seconds, at) => {
    const anchor = at === times.length - 1 ? "end" : "middle";
    svg.append(words({ x: x(seconds), y: AT.bottom + 16 }, formatSeconds(seconds), { "text-anchor": anchor }));
  });
  graph.pours.forEach((seconds, at) => {
    const mark = { x1: x(seconds), x2: x(seconds), y1: AT.bottom, y2: AT.bottom - 8 };
    svg.append(draw("line", { ...mark, ...LINES.this }));
    svg.append(words({ x: x(seconds) + 3, y: AT.bottom - 3 }, String(at + 1), { "font-size": 10 }));
  });
  svg.append(draw("path", { d: linePath(graph.planned, x, y), ...LINES.planned }));
  if (other) svg.append(draw("path", { d: linePath(other.weights, x, y), ...LINES.other }));
  svg.append(draw("path", { d: linePath(graph.weights, x, y), ...LINES.this }));
  const cross = draw("line", { y1: AT.top, y2: AT.bottom, stroke: "currentColor", "stroke-width": 1 });
  cross.setAttribute("visibility", "hidden");
  svg.append(cross);
  const moved = (event) => {
    const box = svg.getBoundingClientRect();
    const at = ((event.clientX - box.left) / box.width) * WIDTH;
    const part = Math.min(Math.max((at - AT.left) / (AT.right - AT.left), 0), 1);
    const seconds = part * times.at(-1);
    cross.setAttribute("x1", x(seconds));
    cross.setAttribute("x2", x(seconds));
    cross.setAttribute("visibility", "visible");
    read(seconds);
  };
  svg.addEventListener("pointerdown", moved);
  svg.addEventListener("pointermove", moved);
  return svg;
}

function legend(entries) {
  const list = make("ul", { className: "legend" });
  for (const [line, text] of entries) {
    const item = make("li", {});
    const swatch = draw("svg", { viewBox: "0 0 28 12", "aria-hidden": "true" });
    swatch.append(draw("line", { x1: 0, x2: 28, y1: 6, y2: 6, ...LINES[line] }));
    item.append(swatch, make("span", { dir: "auto", textContent: text }));
    list.append(item);
  }
  return list;
}

/** Each pour's start and the weight then, and the end: the same facts without the picture. */
export function pourRows(graph, lang = "en") {
  const said = (grams) => (grams === null ? t(lang, "graph.missing") : formatMl(Math.round(grams), lang));
  const rows = graph.pours.map((seconds, at) => [
    String(at + 1),
    formatSeconds(seconds),
    said(weightAt(graph.weights, seconds)),
  ]);
  const last = graph.weights.findLast((point) => point.grams !== null);
  if (last) rows.push([t(lang, "graph.end"), formatSeconds(last.seconds), said(last.grams)]);
  return rows;
}

function table(graph, lang) {
  const made = make("table", {});
  const row = (cells, tag) => {
    const line = make("tr", {});
    line.append(...cells.map((textContent) => make(tag, { textContent })));
    return line;
  };
  const head = ["graph.pour", "graph.started", "graph.weight"].map((key) => t(lang, key));
  made.append(row(head, "th"), ...pourRows(graph, lang).map((cells) => row(cells, "td")));
  return made;
}

/**
 * Read ``cup``'s graph and draw it into ``box``. ``path(brewId)`` is the page's own route and
 * ``others`` are the person's other cups that have a graph, to compare with.
 */
export async function showGraph({ box, call, lang, path, cup, others }) {
  let graph = null;
  let other = null; // the compared cup's graph
  let picked = null; // the compared cup
  let unread = false;

  async function ask(id) {
    try {
      const answer = await call(path(id));
      return answer.ok ? answer.data : null;
    } catch {
      return null;
    }
  }

  async function compare(one) {
    const mine = one === picked ? null : one;
    picked = mine;
    other = null;
    unread = false;
    redraw();
    if (mine === null) return;
    const found = await ask(mine.brew_id);
    if (picked !== mine) return; // another cup was tapped since
    other = found;
    unread = found === null;
    redraw();
  }

  const note = (textContent) => make("p", { className: "note", textContent });

  function redraw() {
    const problem = make("p", { className: "message", textContent: t(lang, "graph.unread") });
    problem.setAttribute("role", "alert");
    if (graph === null) {
      box.replaceChildren(problem);
      return;
    }
    const reading = note(t(lang, "graph.touch"));
    const svg = plot(graph, other, lang, (seconds) => {
      const said = [["this", graph], ["other", other]]
        .filter(([, one]) => one !== null)
        .map(([name, one]) => {
          const grams = weightAt(one.weights, seconds);
          return `${t(lang, `graph.${name}`)} ${grams === null ? "–" : formatMl(Math.round(grams), lang)}`;
        });
      reading.textContent = t(lang, "graph.at", { time: formatSeconds(seconds), cups: said.join(" · ") });
    });
    const named = (name, one, facts) =>
      [t(lang, `graph.${name}`), one.recipe, brewed(one, lang), cupFacts(facts, lang)]
        .filter(Boolean)
        .join(" · ");
    const lines = [["this", named("this", cup, graph)]];
    if (other) lines.push(["other", named("other", picked, other)]);
    if (graph.planned.length > 0) lines.push(["planned", t(lang, "graph.planned")]);
    const parts = [legend(lines), svg, reading, table(graph, lang), note(t(lang, "graph.about"))];
    const drawn = other ? [graph, other] : [graph];
    if (drawn.some((one) => one.weights.some((point) => point.grams === null))) {
      parts.push(note(t(lang, "graph.gap")));
    }
    if (graph.status !== "finished") parts.push(note(t(lang, "graph.ended_early")));
    if (unread) parts.push(problem);
    parts.push(note(t(lang, others.length > 0 ? "graph.compare" : "graph.alone")));
    const buttons = make("div", { className: "others" });
    buttons.append(
      ...others.map((one) => {
        const button = make("button", {
          type: "button",
          className: "button secondary",
          dir: "auto",
          textContent: `${one.recipe} · ${brewed(one, lang)}`,
        });
        button.setAttribute("aria-pressed", String(one === picked));
        button.addEventListener("click", () => compare(one));
        return button;
      }),
    );
    box.replaceChildren(...parts, buttons);
  }

  graph = await ask(cup.brew_id);
  redraw();
}
