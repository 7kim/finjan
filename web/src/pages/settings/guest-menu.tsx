// The guest menu (decision 0038), from the owner's phone: which recipes a guest at the Pi sees.

import { useCallback, useState } from "react";

import { formatMl } from "@i18n/strings.js";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { Switch } from "@/components/choice";
import { Note, Outcome, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { readGuestMenu, SETTINGS } from "@/pages/settings/reads";
import { useProblem, useWords } from "@/words";

export function GuestMenuPage({ profileId }: { profileId: string }) {
  const { lang, t } = useWords();
  const problem = useProblem();
  const menu = useRead(readGuestMenu);
  const recipes = useRead(
    useCallback(
      () =>
        ask(
          api.GET("/api/v1/profiles/{profile_id}/recipes", {
            params: { path: { profile_id: profileId } },
          }),
        ),
      [profileId],
    ),
  );
  const [changing, setChanging] = useState<string>();
  const [failed, setFailed] = useState<Result<never>>();

  const title = t("pi.guest_settings");
  const broken = [menu.found, recipes.found].find((found) => found && "error" in found);
  if (broken && "error" in broken) {
    return (
      <Page title={title} back={SETTINGS}>
        <Unread
          error={broken.error}
          onRetry={() => {
            menu.again();
            recipes.again();
          }}
        />
      </Page>
    );
  }
  const shown = menu.found && "data" in menu.found ? menu.found.data : undefined;
  const all = recipes.found && "data" in recipes.found ? recipes.found.data.recipes : undefined;
  if (shown === undefined || all === undefined) {
    return <Page title={title} back={SETTINGS} note={t("settings.opening")} />;
  }

  const isOn = (id: string) => shown.recipes.some((recipe) => recipe.id === id);
  // One that can't brew any more stays while it is on the menu, so it can be taken off.
  const offered = all.filter((recipe) => recipe.brewable || isOn(recipe.id));

  async function flip({ id }: Schemas["ListedRecipe"]) {
    if (changing !== undefined) return;
    setChanging(id);
    setFailed(undefined);
    const options = { params: { path: { recipe_id: id }, header: FROM_IPHONE } };
    const path = "/api/v1/phone/guest-menu/{recipe_id}";
    const answer = await ask(isOn(id) ? api.DELETE(path, options) : api.PUT(path, options));
    if ("data" in answer) menu.show(answer.data);
    else setFailed(answer);
    setChanging(undefined);
  }

  return (
    <Page
      title={title}
      back={SETTINGS}
      note={t("pi.guest_settings_count", { count: shown.recipes.length, most: shown.most })}
    >
      <Note>{t(offered.length ? "pi.guest_settings_note" : "pi.guest_no_recipes")}</Note>
      {failed && "error" in failed && <Outcome good={false}>{problem(failed.error, "beans.not_saved")}</Outcome>}
      {offered.map((recipe) => (
        <Switch
          key={recipe.id}
          on={isOn(recipe.id) !== (changing === recipe.id)}
          onChange={() => void flip(recipe)}
        >
          <bdi className="font-medium break-words">{recipe.name}</bdi>
          <span className="text-sm text-muted-foreground">
            {recipe.water_ml === null ? "" : formatMl(recipe.water_ml, lang)}
          </span>
        </Switch>
      ))}
    </Page>
  );
}
