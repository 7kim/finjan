// Dial in a bean (#93): three test cups that differ only in grind, a rating after each, and the
// best saved as the bean's own recipe. The hub plans the cups and keeps where it stands, so a
// dial-in left half way goes on here.

import { useCallback, useId, useState } from "react";

import { startingRecipes } from "@i18n/dial_in_lines.js";
import { formatGrams, formatNumber } from "@i18n/strings.js";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type HubError, type Schemas, waitUpTo } from "@/api/client";
import { type Plan, START_MS, useBrew } from "@/brew/brew";
import { Card, Note, Outcome, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { Scores } from "@/pages/brew/rate";
import { useProblem, useWords } from "@/words";

type State = Schemas["DialInState"];
type DialIn = Schemas["DialIn"];

interface Stand {
  dialIn: DialIn | null;
  /** The bag in use. */
  bag: Schemas["BeanBag"] | undefined;
  recipes: Schemas["ListedRecipe"][];
}

async function readStand(profileId: string): Promise<Result<Stand>> {
  const [stock, list, found] = await Promise.all([
    ask(api.GET("/api/v1/beans")),
    ask(
      api.GET("/api/v1/profiles/{profile_id}/recipes", {
        params: { path: { profile_id: profileId } },
      }),
    ),
    ask(api.GET("/api/v1/phone/dial-in")),
  ]);
  // Without all three, what shows could be wrong.
  if ("error" in stock) return stock;
  if ("error" in list) return list;
  if ("error" in found) return found;
  return {
    data: {
      dialIn: found.data.dial_in,
      bag: stock.data.bags.find((bag) => bag.in_use),
      recipes: startingRecipes(list.data.recipes),
    },
  };
}

/** The next test cup, which the hub picks. Its Confirm is the usual one. */
function cupPlan({ recipe_id: id, name, recipe, water_ml }: NonNullable<DialIn["next"]>): Plan {
  return {
    cup: { id, name, water_ml, ice_g: recipe.ice_g },
    settings: { name, settings: recipe, water_ml, pours: [], problems: [], bag_dose_g: null },
    send: (key, ready) =>
      ask(
        api.POST("/api/v1/phone/dial-in/brews", {
          params: { header: { ...FROM_IPHONE, "Idempotency-Key": key } },
          body: { ready },
          fetch: waitUpTo(START_MS),
        }),
      ),
  };
}

export function DialInPage({ profileId, back }: { profileId: string; back: string }) {
  const { lang, t } = useWords();
  const problem = useProblem();
  const read = useCallback(() => readStand(profileId), [profileId]);
  const { found, show, again } = useRead(read);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<HubError | null>();
  const [saved, setSaved] = useState<string>();
  const stand = found && "data" in found ? found.data : undefined;

  /** One change at a time. What the hub refused may have moved on elsewhere, so read it again. */
  async function change(work: () => Promise<Result<State | undefined>>) {
    if (busy || !stand) return;
    setBusy(true);
    setFailed(undefined);
    setSaved(undefined);
    const answer = await work();
    if ("error" in answer) setFailed(answer.error);
    if ("data" in answer && answer.data) show({ ...stand, dialIn: answer.data.dial_in });
    else await again();
    setBusy(false);
  }
  const params = { header: FROM_IPHONE };
  const start = (recipe_id: string) =>
    change(() => ask(api.POST("/api/v1/phone/dial-in", { params, body: { recipe_id } })));
  const stop = () => change(() => ask(api.DELETE("/api/v1/phone/dial-in", { params })));
  const rate = (brew_id: number, score: number) =>
    change(async () => {
      const answer = await ask(
        api.PUT("/api/v1/phone/brews/{brew_id}/rating", {
          params: { ...params, path: { brew_id } },
          body: { score },
        }),
      );
      return "data" in answer ? { data: undefined } : answer;
    });
  const save = () =>
    change(async () => {
      const answer = await ask(api.POST("/api/v1/phone/dial-in/recipe", { params }));
      if ("error" in answer) return answer;
      setSaved(answer.data.name);
      return { data: undefined };
    });

  return (
    <Page title={t("skill.dial_in")} back={back} note={stand?.dialIn?.bean ?? stand?.bag?.name ?? ""}>
      <p className="text-pretty">{t("dial_in.about")}</p>
      {saved !== undefined && <Outcome good>{t("dial_in.saved", { name: saved })}</Outcome>}
      {failed !== undefined && (
        <Outcome good={false}>{problem(failed, "chat.no_reply")}</Outcome>
      )}
      {found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {stand &&
        (stand.dialIn ? (
          <Cups
            found={stand.dialIn}
            bagId={stand.bag?.id}
            busy={busy}
            onRate={(id, score) => void rate(id, score)}
            onSave={() => void save()}
            onStop={() => void stop()}
          />
        ) : !stand.bag ? (
          <p>{t("dial_in.no_bag")}</p>
        ) : stand.recipes.length === 0 ? (
          <p>{t("dial_in.no_recipe")}</p>
        ) : (
          <>
            <Note>
              {t("dial_in.bag", {
                name: stand.bag.name,
                grams: formatGrams(stand.bag.grams_left, lang),
              })}
            </Note>
            <Start recipes={stand.recipes} busy={busy} onStart={(id) => void start(id)} />
          </>
        ))}
    </Page>
  );
}

interface StartProps {
  recipes: Stand["recipes"];
  busy: boolean;
  onStart: (recipeId: string) => void;
}

function Start({ recipes, busy, onStart }: StartProps) {
  const { t } = useWords();
  const id = useId();
  const [picked, setPicked] = useState(recipes[0]!.id);
  return (
    <>
      <div className="flex flex-col gap-1.5">
        <label htmlFor={id} className="font-medium">
          {t("dial_in.from")}
        </label>
        <Select id={id} value={picked} onChange={(event) => setPicked(event.target.value)}>
          {recipes.map((recipe) => (
            <option key={recipe.id} value={recipe.id}>
              {recipe.name}
            </option>
          ))}
        </Select>
      </div>
      <Button size="lg" className="mt-auto" disabled={busy} onClick={() => onStart(picked)}>
        {t("dial_in.start")}
      </Button>
    </>
  );
}

interface CupsProps {
  found: DialIn;
  bagId: number | undefined;
  busy: boolean;
  onRate: (brewId: number, score: number) => void;
  onSave: () => void;
  onStop: () => void;
}

function Cups({ found, bagId, busy, onRate, onSave, onStop }: CupsProps) {
  const { t } = useWords();
  const { check } = useBrew();
  const { cups, next, best, of } = found;
  const last = cups.at(-1);
  const words = { number: cups.length, all: of };
  return (
    <>
      <Card className="gap-0 divide-y py-1">
        {cups.map((cup, at) => (
          <div key={cup.grind} className="flex min-h-11 items-center justify-between gap-3">
            <span className="font-medium">
              {t("dial_in.cup", { number: at + 1, grind: formatNumber(cup.grind) })}
            </span>
            <span className="text-end text-muted-foreground">
              {cup.score !== null
                ? t("dial_in.score", { score: cup.score })
                : t(cup.brew_id === null ? "dial_in.to_brew" : "dial_in.to_rate")}
            </span>
          </div>
        ))}
      </Card>
      {best !== null && (
        <Card>
          <h2 className="font-serif text-[30px] leading-tight font-semibold">
            {t("dial_in.best_is", { grind: formatNumber(cups[best]!.grind) })}
          </h2>
          <Note>{t("dial_in.saves_new")}</Note>
        </Card>
      )}
      {!next && best === null && typeof last?.brew_id === "number" && (
        <Card className="px-2.5 min-[380px]:px-4">
          <h2 className="font-semibold">{t("dial_in.rate", words)}</h2>
          <Scores
            label={t("dial_in.rate", words)}
            value={last.score}
            onPick={(score) => onRate(last.brew_id!, score)}
          />
        </Card>
      )}
      {next && bagId !== found.bag_id && <p>{t("dial_in.other_bag", { name: found.bean })}</p>}
      <div className="mt-auto flex flex-col gap-2.5">
        <Note>{t("dial_in.stop_note")}</Note>
        <Button variant="outline" disabled={busy} onClick={onStop}>
          {t("dial_in.stop")}
        </Button>
        {next && bagId === found.bag_id && (
          <Button size="lg" disabled={busy} onClick={() => check(cupPlan(next))}>
            {t("dial_in.brew_cup", words)}
          </Button>
        )}
        {best !== null && (
          <Button size="lg" disabled={busy} onClick={onSave}>
            {t("dial_in.save")}
          </Button>
        )}
      </div>
    </>
  );
}
