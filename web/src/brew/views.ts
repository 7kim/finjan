// What to show for each answer about a brew (decisions 0030 and 0034), from today's app.
//
// Plain functions: the hub writes the messages, and these pick a short title and say what the
// person can do next.

import {
  estimateLines,
  formatMl,
  formatSeconds,
  hubText,
  oneTimeLines,
  queueName,
  t,
} from "@i18n/strings.js";

import type { HubError, Schemas } from "@/api/client";
import type { Language, Word } from "@/words";

type BrewRequest = Schemas["BrewRequest"];
type Brew = Schemas["Brew"];

export interface View {
  kind: "waiting" | "asking" | "starting" | "brewing" | "finished" | "stopped" | "failed";
  title: string;
  message: string;
  lines: string[];
  /** What to know about the machine after it: nothing was brewed, or look at the cup first. */
  note?: Word | undefined;
  /** For one that failed: what is in the way, for the picture and the buttons. */
  why?: "water" | "machine" | "hub" | undefined;
  /** True when the person may go ahead on low water (#39). */
  brewAnyway?: boolean;
  /**
   * What Try again does: the `same` request once more, as its answer was lost; a `new` one, as
   * the machine never started; or back to `confirm`, with the cup to empty first.
   */
  again?: "same" | "new" | "confirm";
}

const LOW_WATER_LEFT_ML = 270; // what a tank that reads low has left (decision 0039)

/** The title for each error code a brew or a ready check answer can get. */
const ERROR_TITLES: Partial<Record<string, Word>> = {
  not_ready: "title.not_ready",
  no_usual: "app.no_usual",
  not_on_standby: "title.not_on_standby",
  machine_held: "title.machine_held",
  low_water: "brew.low_title",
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

/** The title for each way a brew in history can fail. */
const FAILURE_TITLES: Record<NonNullable<Brew["failure"]>, Word> = {
  not_ready: "title.not_ready",
  not_on_standby: "title.not_on_standby",
  machine_held: "title.machine_held",
  low_water: "brew.low_title",
  low_water_warning: "title.low_water_warning",
  machine_busy: "title.machine_busy",
  machine_unavailable: "title.machine_unavailable",
  no_reply: "title.no_reply",
  machine_refused: "title.machine_refused",
  machine_error: "title.machine_error",
  driver_error: "view.failed",
  stop_failed: "view.failed",
  link_lost: "title.link_lost",
  no_local_copy: "title.recipe_not_found",
  not_brewable: "title.recipe_not_brewable",
  limits: "title.recipe_not_brewable",
  recipe_not_supported: "title.recipe_not_supported",
};

// The machine refused or was never asked, and is as it was: asking again is a fresh start.
const ASK_AGAIN = new Set([
  "not_on_standby",
  "machine_held",
  "low_water",
  "low_water_warning",
  "machine_busy",
  "machine_unavailable",
]);

// The hub turned it down before it asked the machine. After any other code the machine may have
// begun, so the person has to look.
const NEVER_BEGAN = new Set([
  ...ASK_AGAIN,
  "not_ready", // a turn nobody answered: the cup before it may still be there
  "no_local_copy",
  "not_brewable",
  "limits",
  "recipe_not_brewable",
  "recipe_not_found",
  "recipe_not_supported",
  "recipe_outside_limits",
]);

function why(code: string): View["why"] {
  if (code === "low_water" || code === "low_water_warning") return "water";
  return code === "machine_unavailable" || code === "machine_held" ? "machine" : undefined;
}

/** True once a request has left the queue: nothing more will change. */
export const isOver = ({ status }: BrewRequest) =>
  status === "done" || status === "cancelled" || status === "not_started";

/** The low-water warning, with the water the brew needs when that is what it lacks. */
function lowWaterWarning(english: string | null, waterMl: number | null, lang: Language): string {
  // Without the amount when the recipe alone would fit: a filter rinse took the rest (#160).
  return waterMl !== null && waterMl > LOW_WATER_LEFT_ML
    ? hubText(lang, "hub.low_water_warning_ml", english, { ml: formatMl(waterMl, lang) })
    : hubText(lang, "hub.low_water_warning", english);
}

/** An error answer to a brew or to a Confirm. `error` is null when the hub gave no answer. */
export function errorView(error: HubError | null, waterMl: number | null, lang: Language): View {
  if (error === null) {
    return {
      kind: "failed",
      title: t(lang, "view.unreachable"),
      message: t(lang, "app.brew_unreachable"),
      lines: [],
      why: "hub",
      again: "same",
    };
  }
  const warning = error.code === "low_water_warning";
  return {
    kind: "failed",
    title: t(lang, ERROR_TITLES[error.code] ?? "view.error"),
    message: warning
      ? lowWaterWarning(error.message, waterMl, lang)
      : hubText(lang, `hub.${error.code}`, error.message),
    lines: error.details.map(String), // the hub's detail lines stay as it wrote them
    why: why(error.code),
    brewAnyway: warning,
    note: NEVER_BEGAN.has(error.code) ? "brew.nothing" : "brew.look",
    again: ASK_AGAIN.has(error.code) ? "new" : "confirm",
  };
}

function failureMessage(brew: Brew, lang: Language): string {
  if (brew.failure === "low_water_warning") {
    return lowWaterWarning(brew.message, brew.water_needed_ml, lang);
  }
  if (brew.failure === "low_water" && brew.water_needed_ml !== null) {
    return hubText(lang, "hub.low_water_ml", brew.message, {
      ml: formatMl(brew.water_needed_ml, lang),
    });
  }
  if (lang === "en") return brew.message ?? t(lang, "view.failed_message");
  return hubText(lang, `hub.failure.${brew.failure}`, null);
}

function brewView(brew: Brew, lang: Language): View {
  const view = (
    kind: View["kind"],
    title: Word,
    message: string,
    rest: Partial<View> = {},
  ): View => ({
    kind,
    title: t(lang, title),
    message,
    lines: [],
    ...rest,
  });
  switch (brew.status) {
    case "requested":
      return view("starting", "view.starting", t(lang, "pi.sending"));
    case "started":
      return view("brewing", "view.brewing", t(lang, "view.brewing_message"));
    case "finished": {
      const lines: string[] = [];
      if (brew.grams !== null) {
        lines.push(t(lang, "view.weight", { value: formatMl(Math.round(brew.grams), lang) }));
      }
      if (brew.seconds !== null) {
        lines.push(t(lang, "view.time", { value: formatSeconds(brew.seconds) }));
      }
      lines.push(...oneTimeLines(brew, lang), ...estimateLines(brew, lang));
      return view("finished", "brew.finished", "", { lines });
    }
    case "stopped": {
      const key =
        brew.stop_reason === "whole_beans"
          ? "hub.stopped_whole_beans"
          : brew.stop_reason === "person"
            ? "hub.stopped_by_person"
            : "view.stopped_message";
      return view("stopped", "view.stopped", hubText(lang, key, brew.message), {
        note: "brew.look",
      });
    }
    case "interrupted":
      return view(
        "failed",
        "view.interrupted",
        hubText(lang, "view.interrupted_message", brew.message),
        {
          note: "brew.look",
          again: "confirm",
        },
      );
    default: {
      const failure = brew.failure;
      const began = brew.started_at !== null || failure === null || !NEVER_BEGAN.has(failure);
      return view(
        "failed",
        failure ? FAILURE_TITLES[failure] : "view.failed",
        failureMessage(brew, lang),
        {
          lines: brew.machine_reasons.map((reason) => t(lang, "view.machine_reason", { reason })),
          why: failure ? why(failure) : undefined,
          brewAnyway: failure === "low_water_warning",
          note: began ? "brew.look" : "brew.nothing",
          again: !began && ASK_AGAIN.has(failure) ? "new" : "confirm",
        },
      );
    }
  }
}

/** This phone's own brew request, from the queue's answer. */
export function requestView(request: BrewRequest, lang: Language): View {
  const view = (kind: View["kind"], title: Word, message: string, lines: string[] = []): View => ({
    kind,
    title: t(lang, title),
    message,
    lines,
  });
  switch (request.status) {
    case "waiting": {
      const place =
        request.position === 1 || request.position === null
          ? t(lang, "view.waiting_next")
          : t(lang, "view.waiting_place", { position: request.position });
      // Whose brew has the machine while this one waits (#33).
      const name = queueName(request.brewing_now, lang);
      return view(
        "waiting",
        "view.waiting",
        place,
        name ? [t(lang, "busy.brewing_for", { name })] : [],
      );
    }
    case "running":
      // A queued brew's turn came: it asks for a Confirm of its own (FR-02, #28).
      if (request.ready_check_answer_by)
        return view("asking", "pi.turn_title", t(lang, "pi.turn_note"));
      if (request.brew) {
        // Its last words come when the queue has let it go: until then it is still brewing.
        const found = brewView(request.brew, lang);
        return found.kind === "starting" || found.kind === "brewing"
          ? found
          : view("brewing", "view.brewing", t(lang, "view.brewing_message"));
      }
      return view("starting", "view.starting", t(lang, "pi.sending"));
    case "cancelled":
      return view(
        "stopped",
        "view.cancelled",
        hubText(lang, "view.cancelled_message", request.message),
      );
    default:
      if (request.status === "done" && request.brew) return brewView(request.brew, lang);
      return {
        ...view(
          "failed",
          "view.not_started",
          hubText(lang, "view.not_started_message", request.message),
        ),
        // Held back in the queue, or lost as the hub restarted: both may have left a cup.
        note: "brew.look",
        again: "confirm",
      };
  }
}
