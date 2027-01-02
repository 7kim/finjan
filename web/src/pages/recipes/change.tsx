// Change this cup (#171, #174): another dose, ratio or ice, to brew once or keep as a new recipe.
//
// The hub does the maths and checks the machine's limits (decision 0052): each tap asks it again.

import { type ReactNode, useCallback, useState } from "react";

import { formatGrams, formatMl, formatNumber } from "@i18n/strings.js";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { recipePlan, useBrew } from "@/brew/brew";
import { type Change, readSettings, type Settings } from "@/brew/recipe";
import { PressButton } from "@/components/choice";
import { Facts } from "@/components/facts";
import { Card, Note, Outcome, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useProblem, useWords, type Word } from "@/words";

const STEP: Change = { dose_g: 1, ratio: 0.5, ice_percent: 5 };
const RANGE: Record<keyof Change, [least: number, most: number]> = {
  dose_g: [1, 100],
  ratio: [0.5, 100],
  ice_percent: [10, 60],
};
const USUAL_ICE = 40; // percent of the water
const LONGEST_NAME = 170; // leaves room for what is added to it

/** What was tapped is kept in the history, so Back from Confirm finds it again. */
interface Kept {
  changed?: { id: string; change: Change };
}
const keptState = () => globalThis.history.state as Kept | null;
const keptChange = (id: string) => {
  const kept = keptState()?.changed;
  return kept?.id === id ? kept.change : undefined;
};

const asSaved = ({ settings }: Settings): Change => ({
  dose_g: settings.dose_g ?? 0,
  ratio: settings.ratio ?? 0,
  ice_percent: 0,
});

interface Props {
  id: string;
  profileId: string;
}

export function ChangePage({ id, profileId }: Props) {
  const { lang, t } = useWords();
  const problem = useProblem();
  const { check } = useBrew();
  const [tapped, setTapped] = useState(() => keptChange(id));
  const saved = useRead(useCallback(() => readSettings(profileId, id), [profileId, id]));
  const own = saved.found && "data" in saved.found ? saved.found.data : undefined;
  const read = useCallback(async () => {
    if (!tapped) return { data: undefined };
    const answer = await readSettings(profileId, id, tapped);
    return "data" in answer ? { data: { tapped, settings: answer.data } } : answer;
  }, [profileId, id, tapped]);
  const { found } = useRead(read);
  const [saving, setSaving] = useState(false);
  const [made, setMade] = useState<Result<Schemas["MadeRecipe"]>>();

  if (!own) {
    return (
      <Page title={t("recipes.change")} back={`recipes/${encodeURIComponent(id)}`}>
        {saved.found && "error" in saved.found && (
          <Unread error={saved.found.error} onRetry={saved.again} />
        )}
      </Page>
    );
  }
  const change = tapped ?? asSaved(own);
  const answered = found && "data" in found ? found.data : undefined;
  // The newest figures there are, and those for what is on the screen: nothing can be brewed or
  // saved from an answer to other numbers.
  const shown = answered?.settings ?? own;
  const current = answered?.tapped === tapped ? shown : undefined;

  const set = (next: Partial<Change>) => {
    const changed = { ...change, ...next };
    globalThis.history.replaceState({ ...keptState(), changed: { id, change: changed } }, "");
    setTapped(changed);
    setMade(undefined);
  };
  const step = (key: keyof Change, by: number) => {
    const [least, most] = RANGE[key];
    const value = change[key] + by * STEP[key];
    return value < least || value > most ? undefined : () => set({ [key]: value });
  };

  const problems = current?.problems ?? [];
  const ready = current !== undefined && problems.length === 0 && !saving;
  const iced = change.ice_percent > 0;
  // A recipe saved iced has its own ice, which follows the dose.
  const savedIced = own.settings.ice_g > 0;
  const ice = shown.settings.ice_g;
  const bag = current?.bag_dose_g ?? null;

  async function save(settings: Settings) {
    setSaving(true);
    setMade(undefined);
    const base = settings.name.slice(0, LONGEST_NAME);
    const answer = await saveAsNew(profileId, settings, iced ? t("adjust.iced_name", { name: base }) : base);
    setMade(answer);
    setSaving(false);
  }

  return (
    <Page
      title={t("recipes.change")}
      back={`recipes/${encodeURIComponent(id)}`}
      note={t("recipes.stays", { name: own.name })}
    >
      {/* Held while it is saved, so what is on the screen is what was saved. */}
      <fieldset disabled={saving} className="contents">
        {!savedIced && (
          <div
            role="group"
            aria-label={t("recipes.hot_or_iced")}
            className="grid grid-cols-2 gap-1 rounded-2xl border border-input p-1"
          >
            <PressButton on={!iced} plain onClick={() => iced && set({ ice_percent: 0 })}>
              {t("recipes.hot")}
            </PressButton>
            <PressButton on={iced} plain onClick={() => !iced && set({ ice_percent: USUAL_ICE })}>
              {t("recipes.iced")}
            </PressButton>
          </div>
        )}
        <Card className="gap-0 divide-y py-1">
          <Stepper
            name={t("recipes.coffee")}
            value={formatGrams(change.dose_g, lang)}
            less={["adjust.less_dose", step("dose_g", -1)]}
            more={["adjust.more_dose", step("dose_g", 1)]}
          />
          <Stepper
            name={t("adjust.ratio")}
            value={`1:${formatNumber(change.ratio)}`}
            less={["adjust.less_ratio", step("ratio", -1)]}
            more={["adjust.more_ratio", step("ratio", 1)]}
          />
          {iced && (
            <Stepper
              name={t("adjust.ice")}
              value={`${change.ice_percent}%`}
              less={["adjust.less_ice", step("ice_percent", -1)]}
              more={["adjust.more_ice", step("ice_percent", 1)]}
            />
          )}
        </Card>
        {bag !== null && bag !== change.dose_g && (
          <Button variant="outline" onClick={() => set({ dose_g: bag })}>
            {t("adjust.bag", { grams: formatGrams(bag, lang) })}
          </Button>
        )}
      </fieldset>
      <Card>
        <Facts
          of={[
            [formatMl(shown.water_ml, lang), t("recipes.poured")],
            ...(ice > 0 ? [[formatGrams(ice, lang), t("recipes.ice")] as [string, string]] : []),
          ]}
        />
      </Card>
      {iced && <Note>{t("adjust.ice_note")}</Note>}
      {problems.length > 0 && (
        <Outcome good={false}>
          {t("adjust.refused")} <bdi>{problems.join(" ")}</bdi>
        </Outcome>
      )}
      {found && "error" in found && (
        <Outcome good={false}>{problem(found.error, "adjust.unread")}</Outcome>
      )}
      <div className="mt-auto flex flex-col gap-2.5">
        {made && "data" in made && (
          <Outcome good>
            {t("adjust.saved", { name: made.data.name })} {t(`app.made_xbloom_${made.data.xbloom.state}`)}
          </Outcome>
        )}
        {made && "error" in made && (
          <Outcome good={false}>{problem(made.error, "adjust.not_saved")}</Outcome>
        )}
        <Button
          variant="outline"
          // Once is enough: another tap would save the same recipe again.
          disabled={!ready || (made !== undefined && "data" in made)}
          onClick={() => current && void save(current)}
        >
          {t("recipes.save")}
        </Button>
        <Button
          size="lg"
          disabled={!ready}
          onClick={() => {
            if (!current) return;
            const cup = { id, name: current.name, water_ml: current.water_ml, ice_g: ice };
            check(recipePlan(cup, { change, settings: current }));
          }}
        >
          {t("adjust.brew")}
        </Button>
      </div>
    </Page>
  );
}

/** Save it under `name`, or with the next free number after it. */
async function saveAsNew(
  profileId: string,
  { settings }: Settings,
  name: string,
): Promise<Result<Schemas["MadeRecipe"]>> {
  const params = { path: { profile_id: profileId } };
  const [listed, made] = await Promise.all([
    ask(api.GET("/api/v1/profiles/{profile_id}/recipes", { params })),
    // One made here isn't in the list until its sync has run.
    ask(api.GET("/api/v1/profiles/{profile_id}/made-recipes", { params })),
  ]);
  if ("error" in listed) return listed;
  if ("error" in made) return made;
  const taken = new Set([...listed.data.recipes, ...made.data.recipes].map((one) => one.name));
  let free = name;
  for (let number = 2; taken.has(free); number += 1) free = `${name} ${number}`;
  return ask(
    api.POST("/api/v1/profiles/{profile_id}/made-recipes", {
      params: { ...params, header: FROM_IPHONE },
      // The hub worked these out, so every number is there.
      body: { ...settings, name: free } as Schemas["RecipeDraft"],
    }),
  );
}

type Step = [label: Word, tap: (() => void) | undefined];

/** A number with − and + beside it. */
function Stepper({ name, value, less, more }: { name: string; value: ReactNode; less: Step; more: Step }) {
  return (
    <div className="flex items-center justify-between gap-3 py-2.5">
      <span>{name}</span>
      <span className="flex items-center gap-2">
        <StepButton step={less}>−</StepButton>
        <output aria-label={name} className="min-w-17 text-center text-[20px] font-medium tabular-nums">
          <bdi>{value}</bdi>
        </output>
        <StepButton step={more}>+</StepButton>
      </span>
    </div>
  );
}

function StepButton({ step: [label, tap], children }: { step: Step; children: string }) {
  const { t } = useWords();
  return (
    <Button
      variant="outline"
      size="icon"
      className="text-2xl"
      aria-label={t(label)}
      disabled={tap === undefined}
      onClick={tap}
    >
      {children}
    </Button>
  );
}
