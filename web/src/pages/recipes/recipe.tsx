// One recipe: what it brews, what it is to this person, and its Confirm.

import { useCallback, useState } from "react";

import { targetText } from "@i18n/live.js";
import { formatGrams, formatMl, formatNumber, has } from "@i18n/strings.js";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { recipePlan } from "@/brew/brew";
import { readSettings, type Settings } from "@/brew/recipe";
import { PressButton } from "@/components/choice";
import { Facts } from "@/components/facts";
import { Card, Note, Outcome, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { buttonVariants } from "@/components/ui/button";
import { BeforeBrewing, ConfirmButton, InPlace } from "@/pages/brew/check";
import type { RecipesProps } from "@/pages/recipes";
import { readMade } from "@/pages/recipes/reads";
import { readGuestMenu } from "@/pages/settings/reads";
import { useProblem, useWords, type Word } from "@/words";

const BACK = "recipes";

type Listed = Schemas["ListedRecipe"];

interface Props extends RecipesProps {
  id: string;
}

export function RecipePage({ id, phone, onProfile, onUsual }: Props) {
  const { lang, t } = useWords();
  const { profile } = phone;
  const read = useCallback(async (): Promise<Result<Found>> => readRecipe(profile.id, id), [profile.id, id]);
  const { found, again } = useRead(read);
  const made = useRead(useCallback(() => readMade(profile.id), [profile.id])).found;
  if (!found) return <Page title={t("recipes.recipe")} back={BACK} note={t("settings.opening")} />;
  if ("error" in found) {
    return (
      <Page title={t("recipes.recipe")} back={BACK}>
        <Unread error={found.error} onRetry={again} />
      </Page>
    );
  }
  const { recipe, settings } = found.data;
  if (!recipe) {
    return (
      <Page title={t("recipes.recipe")} back={BACK}>
        <p>{t("hub.recipe_not_found")}</p>
      </Page>
    );
  }
  const dripper = has(`dripper.${recipe.dripper}`) ? recipe.dripper : "unknown";
  const grind = settings?.settings.grind;
  const sub = [
    t(`dripper.${dripper}` as Word),
    grind ? t("recipes.grind", { grind: formatNumber(grind) }) : null,
  ];
  const mine =
    made && "data" in made
      ? made.data.recipes.find(({ xbloom }) => xbloom.account_recipe_id === id)
      : undefined;
  // Only one made in Finjan can be edited: the others are xBloom's own.
  const edit = mine && (
    <a href={`#recipes/made/${mine.id}`} className={buttonVariants({ variant: "outline" })}>
      {t("recipes.edit")}
    </a>
  );
  const marks = <Marks recipe={recipe} profile={profile} onProfile={onProfile} onUsual={onUsual} />;
  if (!settings) {
    return (
      <Page title={recipe.name} back={BACK} note={sub.filter(Boolean).join(" · ")}>
        <Card>
          <p>{t("pi.cant_brew")}</p>
          {recipe.not_brewable_reason && (
            <Note>
              <bdi>{recipe.not_brewable_reason}</bdi>
            </Note>
          )}
        </Card>
        {marks}
        {edit}
      </Page>
    );
  }
  const { dose_g: dose, ratio, ice_g: ice } = settings.settings;
  const plan = recipePlan(recipe);
  return (
    <Page title={recipe.name} back={BACK} note={sub.filter(Boolean).join(" · ")}>
      <Card>
        <Facts
          of={[
            [formatGrams(dose ?? 0, lang), t(dripper === "tea" ? "brew.tea" : "brew.coffee")],
            [formatMl(settings.water_ml, lang), t("brew.water")],
            [`1:${formatNumber(ratio ?? 0)}`, t("recipes.ratio")],
          ]}
        />
      </Card>
      <Pours settings={settings} />
      {mine && mine.xbloom.state !== "written" && <Note>{t("recipes.edit_waiting")}</Note>}
      {marks}
      <InPlace ice={ice} />
      <BeforeBrewing plan={plan} profile={profile} dripper={recipe.dripper} />
      <div className="mt-auto flex flex-col gap-2.5">
        {edit}
        <a
          href={`#recipes/${encodeURIComponent(id)}/change`}
          className={buttonVariants({ variant: "outline" })}
        >
          {t("recipes.change")}
        </a>
        <ConfirmButton plan={plan}>{t("recipes.brew")}</ConfirmButton>
      </div>
    </Page>
  );
}

interface Found {
  /** Not there once it has left this person's recipes. */
  recipe: Listed | undefined;
  /** Not there for a recipe the machine can't brew. */
  settings: Settings | undefined;
}

async function readRecipe(profileId: string, id: string): Promise<Result<Found>> {
  const list = await ask(
    api.GET("/api/v1/profiles/{profile_id}/recipes", {
      params: { path: { profile_id: profileId } },
    }),
  );
  if ("error" in list) return list;
  const recipe = list.data.recipes.find((one) => one.id === id);
  if (!recipe?.brewable) return { data: { recipe, settings: undefined } };
  const settings = await readSettings(profileId, id);
  return "error" in settings ? settings : { data: { recipe, settings: settings.data } };
}

/** Each pour, and what goes in the cup besides. */
function Pours({ settings: { settings } }: { settings: Settings }) {
  const { lang, t } = useWords();
  const heads = [t("recipes.pour"), t("recipe.water"), t("recipes.heat"), t("recipes.pause")];
  return (
    <Card className="gap-1.5 py-2.5">
      <table className="w-full border-collapse tabular-nums">
        <thead className="text-sm text-muted-foreground">
          <tr>
            {heads.map((head) => (
              <th key={head} scope="col" className="py-1 text-start font-normal">
                {head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {settings.pours.map((pour, at) => (
            // oxlint-disable-next-line react/no-array-index-key -- a pour is its place in the list
            <tr key={at} className="border-t">
              <th scope="row" className="py-2 text-start font-medium">
                {at + 1}
              </th>
              <td>
                <bdi>{formatMl(pour.water_ml ?? 0, lang)}</bdi>
              </td>
              <td>
                <bdi>{targetText(pour.temperature, lang)}</bdi>
              </td>
              <td>
                <bdi>{t("unit.seconds", { value: formatNumber(pour.pause_s ?? 0) })}</bdi>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {settings.bypass && (
        <Note>{t("adjust.bypass", { ml: formatMl(settings.bypass.water_ml ?? 0, lang) })}</Note>
      )}
    </Card>
  );
}

type Mark = "favourite" | "usual" | "guest";

/** Favourite, usual, and for the owner on the guest menu. Each is saved as it is tapped. */
function Marks({ recipe, profile, onProfile, onUsual }: Omit<RecipesProps, "phone"> & { recipe: Listed; profile: Schemas["Profile"] }) {
  const { t } = useWords();
  const problem = useProblem();
  const { id, brewable } = recipe;
  const { admin } = profile;
  const readMenu = useCallback(
    () => (admin ? readGuestMenu() : Promise.resolve({ error: null })),
    [admin],
  );
  const menu = useRead(readMenu);
  const [changing, setChanging] = useState<readonly Mark[]>([]);
  const [failed, setFailed] = useState<Result<never>>();
  const guests = menu.found && "data" in menu.found ? menu.found.data.recipes : undefined;
  const is: Record<Mark, boolean> = {
    favourite: profile.favourite_recipe_ids.includes(id),
    usual: profile.usual_recipe_id === id,
    guest: guests?.some((one) => one.id === id) ?? false,
  };

  async function flip(mark: Mark) {
    if (changing.includes(mark)) return; // one change of each at a time
    setChanging((now) => [...now, mark]);
    setFailed(undefined);
    const answer = await save(mark, !is[mark], profile.id, id);
    if ("error" in answer) setFailed(answer);
    else if ("most" in answer.data) menu.show(answer.data);
    // Only what this tap changed: another one's answer may have come first.
    else if (mark === "usual") onUsual(is.usual ? null : recipe);
    else onProfile({ favourite_recipe_ids: answer.data.favourite_recipe_ids });
    setChanging((now) => now.filter((one) => one !== mark));
  }

  // One that can't brew can only be taken off.
  const offered: [Mark, Word][] = [["favourite", "recipe.favourite"]];
  if (brewable || is.usual) offered.push(["usual", "recipes.my_usual"]);
  if (guests && (brewable || is.guest)) offered.push(["guest", "recipes.on_guest_menu"]);
  return (
    <>
      <div role="group" aria-label={t("recipes.marks")} className="flex gap-2">
        {offered.map(([mark, word]) => (
          <PressButton
            key={mark}
            on={is[mark] !== changing.includes(mark)}
            className="min-w-0 flex-1 px-1.5 text-[15px]"
            onClick={() => void flip(mark)}
          >
            {t(word)}
          </PressButton>
        ))}
      </div>
      {failed && "error" in failed && (
        <Outcome good={false}>{problem(failed.error, "beans.not_saved")}</Outcome>
      )}
    </>
  );
}

function save(
  mark: Mark,
  on: boolean,
  profile_id: string,
  recipe_id: string,
): Promise<Result<Schemas["Profile"] | Schemas["GuestMenu"]>> {
  const header = FROM_IPHONE;
  if (mark === "favourite") {
    const path = "/api/v1/profiles/{profile_id}/favourites/{recipe_id}";
    const options = { params: { path: { profile_id, recipe_id }, header } };
    return ask(on ? api.PUT(path, options) : api.DELETE(path, options));
  }
  if (mark === "guest") {
    const path = "/api/v1/phone/guest-menu/{recipe_id}";
    const options = { params: { path: { recipe_id }, header } };
    return ask(on ? api.PUT(path, options) : api.DELETE(path, options));
  }
  const path = "/api/v1/profiles/{profile_id}/usual";
  const params = { path: { profile_id }, header };
  return ask(on ? api.PUT(path, { params, body: { recipe_id } }) : api.DELETE(path, { params }));
}
