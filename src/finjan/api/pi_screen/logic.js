// What the Pi touchscreen says, worked out from the hub API's answers (#20).
//
// Plain functions with no page or network code, so `node --test` can check
// them. The hub's core writes the plain messages (NFR-22, NFR-23, NFR-05,
// NFR-07); this file only picks a short title for each answer and lays the
// rest out, so no rule is written twice (NFR-24).

/** How often the screen reads a brew request while it waits or runs, in ms. */
export const POLL_MS = 1000;

/** How often the home screen reads the busy state and the newest brew, in ms. */
export const STATUS_MS = 3000;

/** How long the screen waits for the hub to answer a brew request, in ms. */
export const START_TIMEOUT_MS = 20000;

const START_ERROR_TITLES = {
  not_on_standby: "Go back to the home screen",
  machine_held: "Another device is connected",
  low_water: "Water needed",
  machine_busy: "The machine is busy",
  machine_unavailable: "Can't reach the machine",
  machine_no_reply: "The machine didn't answer",
  machine_refused: "The machine refused the brew",
  recipe_not_found: "Recipe not found",
  recipe_not_brewable: "This recipe can't brew",
  recipe_outside_limits: "This recipe can't brew",
  recipe_not_supported: "This recipe can't brew yet",
  not_ready: "Not ready to brew",
  ready_check_not_asked: "Not asking any more",
  sync_failed: "The sync didn't work",
};

const FAILURE_TITLES = {
  not_on_standby: "Go back to the home screen",
  machine_held: "Another device is connected",
  low_water: "Water needed",
  machine_busy: "The machine is busy",
  machine_unavailable: "Can't reach the machine",
  no_reply: "The machine didn't answer",
  machine_refused: "The machine refused the brew",
  machine_error: "The machine stopped the brew",
  link_lost: "Lost the link to the machine",
  no_local_copy: "Recipe not found",
  not_brewable: "This recipe can't brew",
  limits: "This recipe can't brew",
  recipe_not_supported: "This recipe can't brew yet",
  not_ready: "Not ready to brew",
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

/** Seconds as m:ss, such as 3:05. */
export function formatSeconds(seconds) {
  const whole = Math.max(0, Math.round(seconds));
  const minutes = Math.floor(whole / 60);
  const rest = String(whole % 60).padStart(2, "0");
  return `${minutes}:${rest}`;
}

/** Grams with at most one decimal, such as 241.5 g. */
export function formatGrams(grams) {
  return `${Math.round(grams * 10) / 10} g`;
}

function view(kind, title, message, extra = {}) {
  return { kind, title, message, lines: [], warning: null, over: true, ...extra };
}

/** What to show for an error answer to a brew or sync request. */
export function errorView(status, body) {
  const error = body && typeof body === "object" ? body.error : undefined;
  if (!error || typeof error.message !== "string") {
    return view("failed", "Something went wrong", `The hub answered with an error (${status}).`);
  }
  const title = START_ERROR_TITLES[error.code] ?? "Something went wrong";
  const lines = Array.isArray(error.details) ? error.details.map(String) : [];
  return view("failed", title, error.message, { lines, code: error.code });
}

/** What to show when the screen couldn't reach the hub at all. */
export function unreachableView() {
  return view(
    "failed",
    "Can't reach Finjan",
    "The screen couldn't reach the hub. Make sure it is running, then try again.",
    { retry: true },
  );
}

/** What to show for one brew from history. */
export function brewView(brew) {
  const warning = brew.firmware_warning ?? null;
  switch (brew.status) {
    case "requested":
      return view("starting", "Starting", "Sending the recipe to the machine.", {
        over: false,
        warning,
      });
    case "started":
      return view("brewing", "Brewing", "The machine has started. Your coffee is on its way.", {
        over: false,
        warning,
      });
    case "finished": {
      const lines = [];
      if (typeof brew.grams === "number") lines.push(`Weight: ${formatGrams(brew.grams)}`);
      if (typeof brew.seconds === "number") lines.push(`Time: ${formatSeconds(brew.seconds)}`);
      return view("finished", "Finished", "Your coffee is ready.", { lines, warning });
    }
    case "stopped":
      return view(
        "stopped",
        "Stopped",
        brew.message ?? "The brew was stopped before it finished.",
        { warning },
      );
    case "interrupted":
      return view(
        "failed",
        "Interrupted",
        brew.message ?? "Finjan restarted before this brew ended. Check the machine.",
        { warning },
      );
    default: {
      const title = FAILURE_TITLES[brew.failure] ?? "The brew failed";
      const reasons = Array.isArray(brew.machine_reasons) ? brew.machine_reasons : [];
      const lines = reasons.map((reason) => `The machine's reason: ${reason}`);
      return view("failed", title, brew.message ?? "The brew failed.", { lines, warning });
    }
  }
}

/** What to show for a brew request, from the queue's answer. */
export function requestView(request) {
  switch (request.status) {
    case "waiting": {
      const place =
        request.position === 1
          ? "It's next, after the brew that is running now."
          : `It's number ${request.position} in the queue.`;
      return view("waiting", "Waiting its turn", `The machine is busy. ${place}`, {
        over: false,
        cancellable: true,
      });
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

/** The busy line for the top of the screen, from the machine and the queue. */
export function busyView(machine, queue) {
  const busy = Boolean((machine && machine.busy) || (queue && queue.busy));
  if (!busy) return { busy: false, text: "The machine is free." };
  const waiting = queue && Array.isArray(queue.waiting) ? queue.waiting.length : 0;
  if (waiting === 0) return { busy: true, text: "The machine is busy with a brew." };
  const word = waiting === 1 ? "brew is" : "brews are";
  return { busy: true, text: `The machine is busy. ${waiting} more ${word} waiting.` };
}

/**
 * The firmware warning to keep on the home screen: the machine's own while it
 * is connected, or else the one saved with the newest brew (NFR-07).
 */
export function firmwareWarning(machine, newestBrew) {
  if (machine && machine.firmware_warning) return machine.firmware_warning;
  if (newestBrew && newestBrew.firmware_warning) return newestBrew.firmware_warning;
  return null;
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
export const RECIPE_SORTS = [
  { sort: "name", label: "Name" },
  { sort: "favourite", label: "Favourites" },
  { sort: "rating", label: "Rating" },
  { sort: "recent", label: "Recent" },
  { sort: "most_used", label: "Most used" },
];

/** A sort that was kept from last time, or the name sort if it isn't one the hub knows. */
export function knownSort(kept) {
  return RECIPE_SORTS.some((choice) => choice.sort === kept) ? kept : "name";
}

/** How many times this profile brewed a recipe, in words. */
export function brewCount(brews) {
  if (!brews) return "Not brewed yet";
  return brews === 1 ? "Brewed once" : `Brewed ${brews} times`;
}

/**
 * The line under a recipe's name: its cup type, and what the list's sort is
 * built from, so the order makes sense at a glance.
 */
export function recipeDetail(recipe, sort = "name") {
  if (!recipe.brewable) return "Can't brew: tap to see why";
  const parts = [dripperLabel(recipe.dripper)];
  if (recipe.favourite) parts.push("Favourite");
  if (sort === "recent" || sort === "most_used") parts.push(brewCount(recipe.brews));
  if (sort === "rating" && typeof recipe.rating === "number") {
    parts.push(`Rated ${recipe.rating}`);
  }
  return parts.join(" · ");
}

const DRIPPERS = { omni: "Omni dripper", other: "Other dripper", xpod: "xPod", tea: "Tea" };

/** A short label for a recipe's cup type. */
export function dripperLabel(dripper) {
  return DRIPPERS[dripper] ?? "Unknown cup type";
}
