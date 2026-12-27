// What the iPhone web app shows for each answer from the hub (#30).
//
// Plain functions with no page, so `node --test` can check them.

export const CODE_DIGITS = 6;

/** The digits of what was typed, without spaces or anything else. */
export function cleanCode(typed) {
  return String(typed ?? "").replace(/[^0-9]/g, "");
}

/** True once a whole code has been typed. */
export function codeIsComplete(code) {
  return new RegExp(`^[0-9]{${CODE_DIGITS}}$`).test(code);
}

/** What the app shows when the hub couldn't be reached at all. */
export function unreachableView() {
  return {
    title: "Can't reach Finjan",
    message:
      "Check that Tailscale is on on this phone and that the Pi is plugged in, then try again.",
  };
}

/** What the app shows for an error answer it has no special screen for. */
export function problemView(status, body) {
  const error = body?.error;
  if (error?.code === "not_over_tailscale") {
    return { title: "Turn on Tailscale", message: error.message };
  }
  return {
    title: "Something went wrong",
    message: error?.message ?? `Finjan answered ${status}. Try again.`,
  };
}

/** The line under the greeting about the machine. */
export function machineLine(machine) {
  if (!machine) return "Finjan couldn't read the machine just now.";
  if (!machine.connected) return "The machine isn't connected right now.";
  if (machine.busy) return "The machine is busy brewing.";
  return "The machine is ready.";
}

/** The note about this phone, with the day it signed in. */
export function phoneNote(thisPhone) {
  const day = new Date(thisPhone.phone.signed_in_at).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
  return `This is ${thisPhone.profile.name}'s phone, signed in on ${day}.`;
}

// --- Brew my usual (#34) ------------------------------------------------------
//
// The hub writes the plain messages (NFR-24); these only pick a short title and
// lay the rest out, as the Pi touchscreen's logic does (decision 0030).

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
 * The ready check answer the app sends. A person tapped it on their own phone, so
 * it is always said by a person; ``override`` skips the check for this one brew.
 */
export function readyAnswer(ticked, override = false) {
  const inPlace = READY_ITEMS.filter((item) => ticked.includes(item));
  return override
    ? { said_by: "person", in_place: inPlace, override: true }
    : { said_by: "person", in_place: inPlace };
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
 * What the home screen shows about the profile's usual: its name, a note, and
 * whether the Brew button works.
 */
export function usualView(thisPhone) {
  const usual = thisPhone?.usual ?? null;
  if (!usual) {
    return {
      name: "No usual yet",
      note: "Pick one of your recipes as your usual on the Pi, then brew it from here.",
      canBrew: false,
    };
  }
  if (!usual.brewable) {
    const reason = usual.not_brewable_reason ? ` ${usual.not_brewable_reason}` : "";
    return {
      name: usual.name,
      note: `This recipe can't brew.${reason}`,
      canBrew: false,
    };
  }
  return { name: usual.name, note: "Tap Brew, then tick the ready check.", canBrew: true };
}

const OVER = new Set(["done", "cancelled", "not_started"]);

/** True once a brew request has left the queue: nothing more will change. */
export function isOver(request) {
  return OVER.has(request.status);
}

const ERROR_TITLES = {
  not_ready: "Not ready to brew",
  no_usual: "No usual yet",
  not_on_standby: "Go back to the home screen",
  machine_held: "Another device is connected",
  low_water: "Water needed",
  machine_busy: "The machine is busy",
  machine_unavailable: "Can't reach the machine",
  machine_no_reply: "The machine didn't answer",
  machine_refused: "The machine refused the brew",
  recipe_not_brewable: "This recipe can't brew",
  recipe_outside_limits: "This recipe can't brew",
  recipe_not_supported: "This recipe can't brew yet",
  ready_check_not_asked: "Not asking any more",
  ready_check_needs_a_person: "Only a person can say that",
};

const FAILURE_TITLES = {
  not_ready: "Not ready to brew",
  not_on_standby: "Go back to the home screen",
  machine_held: "Another device is connected",
  low_water: "Water needed",
  machine_busy: "The machine is busy",
  machine_unavailable: "Can't reach the machine",
  no_reply: "The machine didn't answer",
  machine_refused: "The machine refused the brew",
  machine_error: "The machine stopped the brew",
  link_lost: "Lost the link to the machine",
  not_brewable: "This recipe can't brew",
  limits: "This recipe can't brew",
  recipe_not_supported: "This recipe can't brew yet",
};

function view(kind, title, message, extra = {}) {
  return { kind, title, message, detail: "", over: true, asking: false, ...extra };
}

/** What to show for an error answer to a brew or a ready check answer. */
export function brewErrorView(status, body) {
  const error = body?.error;
  if (!error || typeof error.message !== "string") {
    return view("failed", "Something went wrong", `Finjan answered ${status}. Try again.`);
  }
  const detail = Array.isArray(error.details) ? error.details.map(String).join(" ") : "";
  return view("failed", ERROR_TITLES[error.code] ?? "Something went wrong", error.message, {
    detail,
    code: error.code,
  });
}

/** What to show when the hub couldn't be reached while brewing; Try again sends the same key. */
export function brewUnreachableView() {
  return view(
    "failed",
    "Can't reach Finjan",
    "Check that Tailscale is on, then try again. Finjan never brews the same tap twice.",
    { retry: true },
  );
}

/** Seconds as m:ss, such as 3:05. */
export function formatSeconds(seconds) {
  const whole = Math.max(0, Math.round(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

/** What to show for one brew from history. */
export function brewView(brew) {
  switch (brew.status) {
    case "requested":
      return view("starting", "Starting", "Sending the recipe to the machine.", { over: false });
    case "started":
      return view("brewing", "Brewing", "The machine has started. Your coffee is on its way.", {
        over: false,
      });
    case "finished": {
      const parts = [];
      if (typeof brew.grams === "number") parts.push(`${Math.round(brew.grams * 10) / 10} g`);
      if (typeof brew.seconds === "number") parts.push(formatSeconds(brew.seconds));
      return view("finished", "Finished", "Your coffee is ready.", { detail: parts.join(", ") });
    }
    case "stopped":
      return view("stopped", "Stopped", brew.message ?? "The brew was stopped before it finished.");
    case "interrupted":
      return view(
        "failed",
        "Interrupted",
        brew.message ?? "Finjan restarted before this brew ended. Check the machine.",
      );
    default: {
      const reasons = Array.isArray(brew.machine_reasons) ? brew.machine_reasons : [];
      const title = FAILURE_TITLES[brew.failure] ?? "The brew failed";
      return view("failed", title, brew.message ?? "The brew failed.", {
        detail: reasons.map((reason) => `The machine's reason: ${reason}`).join(" "),
      });
    }
  }
}

/** What to show for this phone's brew request, from the queue's answer. */
export function requestView(request) {
  switch (request.status) {
    case "waiting": {
      const place =
        request.position === 1
          ? "It's next, after the brew that is running now."
          : `It's number ${request.position} in the queue.`;
      return view("waiting", "Waiting its turn", `The machine is busy. ${place}`, { over: false });
    }
    case "running":
      if (request.ready_check_answer_by) {
        // A queued brew's turn came: it asks the ready check again (FR-02, #28).
        return view(
          "asking",
          "Your turn: ready check",
          "Put in fresh beans, a filter, water and a cup, then tick each one.",
          { over: false, asking: true },
        );
      }
      if (request.brew) return { ...brewView(request.brew), over: false };
      return view("starting", "Starting", "Sending the recipe to the machine.", { over: false });
    case "cancelled":
      return view("stopped", "Cancelled", request.message ?? "This brew was cancelled.");
    case "not_started":
      return view("failed", "Didn't start", request.message ?? "This brew didn't start.");
    default:
      if (request.brew) return { ...brewView(request.brew), over: true };
      return view("failed", "Didn't start", request.message ?? "This brew didn't start.");
  }
}
