// One brew from this phone: what to brew, its one Confirm, and its request until it is over.
//
// It is kept above the tabs, so a brew goes on while the person looks at another page. Every
// request has its own key: one sent again because its answer was lost never brews twice.

import {
  createContext,
  type ReactNode,
  use,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { ask, type Result } from "@/api/ask";
import { api, FROM_IPHONE, type HubError, type Schemas, waitUpTo } from "@/api/client";
import { type Change, readSettings, type Settings } from "@/brew/recipe";
import { type Rinsing, useRinse } from "@/brew/rinse";
import { isOver } from "@/brew/views";
import { replaceWith } from "@/route";

export type BrewRequest = Schemas["BrewRequest"];
export type ReadyAnswer = Schemas["ReadyAnswer"];

/** How long a brew's first answer may take: the hub asks the machine before it gives one. */
export const START_MS = 20_000;
const POLL_MS = 1000;

/** A second tap this soon is the first one's double, not an answer to the page it opened. */
const DOUBLE_TAP_MS = 700;

/** Turns away a tap on a page that has only just come up under the finger. */
export function useSettled(): (tap: () => void) => void {
  const shown = useRef(Infinity);
  useEffect(() => {
    shown.current = performance.now();
  }, []);
  return useCallback((tap) => {
    if (performance.now() - shown.current >= DOUBLE_TAP_MS) tap();
  }, []);
}

/** What Confirm says: everything is in place (decision 0085), and a person said it. */
const ALL_IN_PLACE: ReadyAnswer = {
  said_by: "person",
  in_place: ["beans", "filter", "water", "cup"],
  override: false,
  brew_on_low_water: false,
};

/** The recipe to brew, as far as Confirm shows it. */
export interface Cup {
  id: string;
  name: string;
  water_ml: number | null;
  ice_g: number;
}

/** Something to confirm: a recipe as saved, or with a change for one cup. */
export interface Plan {
  cup: Cup;
  /** What it brews, when it isn't the recipe as saved. */
  settings?: Settings;
  /** Ask the hub for it. `key` is this brew's own. */
  send: (key: string, ready: ReadyAnswer) => Promise<Result<BrewRequest>>;
}

/** A saved recipe as it is, or with the change that gave `settings`. */
export function recipePlan(
  { id, name, water_ml, ice_g }: Cup,
  changed?: { change: Change; settings: Settings },
): Plan {
  const settings = changed?.settings;
  return {
    cup: settings
      ? { id, name, water_ml: settings.water_ml, ice_g: settings.settings.ice_g }
      : { id, name, water_ml, ice_g },
    ...(settings && { settings }),
    send: (key, ready) =>
      ask(
        api.POST("/api/v1/phone/brews", {
          params: { header: { ...FROM_IPHONE, "Idempotency-Key": key } },
          body: { recipe_id: id, ready, one_time: changed?.change ?? null },
          fetch: waitUpTo(START_MS),
        }),
      ),
  };
}

/**
 * A key no other brew has. Safari has no `randomUUID` on plain HTTP, which is how the tailnet
 * serves the app, so it is made from random bytes.
 */
export function newKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return `iphone-${Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("")}`;
}

interface Run {
  key: string;
  ready: ReadyAnswer;
  /** What it brews. A brew found in the queue has it once its recipe is read. */
  plan?: Plan;
  /** True for one found in the queue, which may be a dial-in's cup with its own grind. */
  found?: boolean;
  /** The newest answer, or undefined while the first is on its way. */
  request?: BrewRequest | undefined;
  /** What went wrong instead: the hub's error, or null for no answer. */
  failed?: HubError | null;
  /** True from a Confirm at its turn until the hub takes it. */
  answering?: boolean;
}

/** A brew of a recipe: a filter rinse or a blind test's cup is followed on its own page. */
export const isCup = ({ recipe_id: id }: BrewRequest) =>
  !id.startsWith("rinse-") && !id.startsWith("blind-");

/** This person's own brew in the queue, if there is one. */
export function ownBrew(
  queue: Schemas["BrewQueueState"] | null,
  profileId: string,
): BrewRequest | undefined {
  const all = queue ? [queue.running, ...queue.waiting] : [];
  return all.filter((one) => one !== null).find((one) => one.profile === profileId && isCup(one));
}

/** A cup's scores, as tapped. */
export interface Opinion {
  score?: number;
  taste?: Schemas["CupTaste"];
}

interface Brewing {
  /** What Confirm shows. The running brew has its own. */
  plan: Plan | undefined;
  run: Run | undefined;
  rinsing: Rinsing;
  /** Open Confirm for this, in the place of the page that is open when it is a second try. */
  check: (plan: Plan, options?: { inPlace?: boolean }) => void;
  /** Ask for a plan's brew, as a new one. */
  confirm: (plan: Plan, options?: { onLowWater?: boolean }) => void;
  /** Send the same request again, as its answer was lost. */
  sendAgain: () => void;
  /** Everything is in place, at this brew's turn. */
  answerTurn: () => void;
  /** Leave the queue. */
  cancel: () => void;
  /** Follow a request this person already has in the queue. */
  follow: (request: BrewRequest) => void;
  /** Done with it. */
  close: () => void;
  /** What this person said about the cup that is ready, for when they come back to it. */
  opinion: Opinion;
  keepOpinion: (said: Opinion) => void;
}

const BrewContext = createContext<Brewing | null>(null);

export function useBrew(): Brewing {
  const brewing = use(BrewContext);
  if (brewing === null) throw new Error("useBrew is used outside <BrewProvider>");
  return brewing;
}

/** Where a brew is followed, and where it is confirmed. */
export const CUP = "brew/cup";
export const CHECK = "brew/check";

export function BrewProvider({ children }: { children: ReactNode }) {
  const [plan, setPlan] = useState<Plan>();
  const [run, setRun] = useState<Run>();
  const rinsing = useRinse();
  // An answer for a run that isn't the one shown any more is dropped.
  const current = useRef("");

  const [opinion, setOpinion] = useState<Opinion>({});
  const start = useCallback((next: Run | undefined) => {
    current.current = next?.key ?? "";
    setRun(next);
    setOpinion({});
  }, []);

  /** Show what the hub said about a run, unless another has taken its place. */
  const change = useCallback((key: string, next: (now: Run) => Run) => {
    if (current.current === key) setRun((now) => now && next(now));
  }, []);
  const keep = useCallback(
    (key: string, request: BrewRequest) =>
      change(key, (now) => ({ ...now, request, answering: false })),
    [change],
  );
  const send = useCallback(
    async (next: Plan, key: string, ready: ReadyAnswer) => {
      start({ key, ready, plan: next });
      const answer = await next.send(key, ready);
      if ("data" in answer) keep(key, answer.data);
      else change(key, (now) => ({ ...now, failed: answer.error }));
    },
    [start, keep, change],
  );
  const follow = useCallback(
    (found: BrewRequest) => {
      const key = newKey();
      start({ key, ready: ALL_IN_PLACE, request: found, found: true });
      void (async () => {
        const asked = found.one_time;
        const read = await readSettings(found.profile, found.recipe_id, asked);
        if ("error" in read) return;
        const { name, water_ml, settings } = read.data;
        const cup = { id: found.recipe_id, name, water_ml, ice_g: settings.ice_g };
        const changed = asked ? { change: asked, settings: read.data } : undefined;
        change(key, (now) => ({ ...now, plan: recipePlan(cup, changed) }));
      })();
    },
    [start, change],
  );

  // Read the request until it is over. Reading never starts anything, so after a lost answer
  // or a hub that is starting up it only reads again.
  const request = run?.request;
  const key = run?.key;
  const id = request && !isOver(request) ? request.request_id : undefined;
  useEffect(() => {
    if (id === undefined || key === undefined) return;
    let timer: number | undefined;
    let closed = false;
    async function read(request_id: number, mine: string) {
      const answer = await ask(
        api.GET("/api/v1/queue/{request_id}", { params: { path: { request_id } } }),
      );
      if (closed) return;
      if ("data" in answer) {
        change(mine, (now) => ({ ...now, request: answer.data }));
        // An earlier one of this person's may have its turn first, and only they can answer.
        if (answer.data.status === "waiting") {
          const queue = await ask(api.GET("/api/v1/queue"));
          const first = "data" in queue ? ownBrew(queue.data, answer.data.profile) : undefined;
          if (closed) return;
          if (first?.ready_check_answer_by && first.request_id !== request_id) return follow(first);
        }
      } else if (answer.error?.code === "brew_request_not_found") {
        // The hub started again, and its queue with it.
        const { error } = answer;
        return change(mine, (now) => ({ ...now, request: undefined, failed: error }));
      }
      later(request_id, mine);
    }
    function later(request_id: number, mine: string) {
      timer = window.setTimeout(() => void read(request_id, mine), POLL_MS);
    }
    later(id, key);
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, [id, key, change, follow]);

  // Its turn came while another page was open: the hub waits for the answer, but not for long.
  const asking = request?.status === "running" && Boolean(request.ready_check_answer_by);
  useEffect(() => {
    if (asking && globalThis.location.hash !== `#${CUP}`) globalThis.location.hash = CUP;
  }, [asking]);

  const value = useMemo<Brewing>(
    () => ({
      plan,
      run,
      rinsing,
      check: (next, { inPlace = false } = {}) => {
        setPlan(next);
        // A brew under way goes on, and is followed, until another is confirmed.
        if (id === undefined) start(undefined);
        if (inPlace) replaceWith(CHECK);
        else globalThis.location.hash = CHECK;
      },
      confirm: (next, { onLowWater = false } = {}) => {
        void send(next, newKey(), { ...ALL_IN_PLACE, brew_on_low_water: onLowWater });
      },
      sendAgain: () => {
        if (run?.plan) void send(run.plan, run.key, run.ready);
      },
      answerTurn: () => {
        if (!run?.request || run.answering) return;
        const { request_id } = run.request;
        setRun({ ...run, answering: true });
        void (async () => {
          const answer = await ask(
            api.POST("/api/v1/queue/{request_id}/ready", {
              params: { path: { request_id }, header: FROM_IPHONE },
              body: ALL_IN_PLACE,
              fetch: waitUpTo(START_MS),
            }),
          );
          if ("data" in answer) keep(run.key, answer.data);
          // Refused or no answer: the next read says how it stands.
          else change(run.key, (now) => ({ ...now, answering: false }));
        })();
      },
      cancel: () => {
        if (!run?.request) return;
        const { request_id } = run.request;
        void (async () => {
          const answer = await ask(
            api.DELETE("/api/v1/phone/queue/{request_id}", {
              params: { path: { request_id }, header: FROM_IPHONE },
            }),
          );
          // Refused, as its turn came first, or no answer: the next read says how it stands.
          if ("data" in answer) keep(run.key, answer.data);
        })();
      },
      follow,
      close: () => start(undefined),
      opinion,
      keepOpinion: (said) => setOpinion((now) => ({ ...now, ...said })),
    }),
    [plan, run, id, rinsing, opinion, send, start, keep, change, follow],
  );
  return <BrewContext value={value}>{children}</BrewContext>;
}
