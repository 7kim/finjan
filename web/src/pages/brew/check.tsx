// Confirm: the cup about to be brewed, and what has to be in place. Nothing brews before this.

import { useCallback, useEffect, useState } from "react";

import { decafLine } from "@i18n/decaf.js";
import { cupInPlace, tankLeft } from "@i18n/strings.js";

import { ask, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { CUP, newKey, type Plan, useBrew, useSettled } from "@/brew/brew";
import { cupFacts, readSettings } from "@/brew/recipe";
import { RinsePanel } from "@/brew/rinse";
import { Facts } from "@/components/facts";
import { Gem } from "@/components/icons";
import { Card, Note, Outcome } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { replaceWith } from "@/route";
import { useWords } from "@/words";

interface Props {
  plan: Plan;
  profile: Schemas["Profile"];
}

export function CheckPage({ plan, profile }: Props) {
  const { lang, t } = useWords();
  const { cup } = plan;
  const read = useCallback(
    () =>
      plan.settings ? Promise.resolve({ data: plan.settings }) : readSettings(profile.id, cup.id),
    [plan, profile.id, cup.id],
  );
  const { found } = useRead(read);
  const settings = found && "data" in found ? found.data : undefined;
  return (
    <Page title={cup.name} back="brew">
      {settings && (
        <Card>
          <Facts of={cupFacts(settings, lang)} />
        </Card>
      )}
      {/* The brew itself says what is wrong with the recipe: the check doesn't wait for this. */}
      {found && "error" in found && <Note>{t("adjust.unread")}</Note>}
      <InPlace ice={settings?.settings.ice_g ?? cup.ice_g} />
      <Card className="flex-row items-center justify-between">
        <h2 className="font-medium">{t("tank.title")}</h2>
        <TankLeft profileId={profile.id} />
      </Card>
      <BeforeBrewing plan={plan} profile={profile} dripper={settings?.settings.dripper} />
      <ConfirmButton plan={plan} className="sticky bottom-0 z-10 mt-auto" inPlace>
        {t("brew.confirm")}
      </ConfirmButton>
    </Page>
  );
}

/** The water left, as the hub counts it. */
export function TankLeft({ profileId }: { profileId: string }) {
  const { lang, t } = useWords();
  const read = useCallback(
    () => ask(api.GET("/api/v1/tank", { params: { query: { profile_id: profileId } } })),
    [profileId],
  );
  const { found } = useRead(read);
  if (!found) return null;
  if ("error" in found) return <Note>{t("tank.unread")}</Note>;
  return (
    <span
      className={`flex items-center gap-1.5 text-end text-base ${found.data.low ? "text-warning" : "text-good"}`}
    >
      <Gem className="size-2.5 shrink-0" />
      {tankLeft(found.data, lang)}
    </span>
  );
}

/** The pages a cup is prepared on: Confirm, a recipe, and its change. */
const SAME_CUP = /^#(brew\/check|recipes\/(?!(new|link|made)(\/|$))[^/]+(\/change)?)$/;

/** What a person may do first: take decaf instead, and rinse the filter. */
export function BeforeBrewing({ plan, profile, dripper }: Props & { dripper: string | undefined }) {
  const { rinsing } = useBrew();
  const { offer } = rinsing;
  // A rinse that ended while this was closed still shows once: the cup must be emptied. It also
  // stays on the way from a recipe's page to Confirm, as it is the same cup.
  useEffect(
    () => () => {
      if (!SAME_CUP.test(globalThis.location.hash)) offer();
    },
    [offer],
  );
  return (
    <>
      <DecafNote profileId={profile.id} recipeId={plan.cup.id} />
      <RinsePanel rinsing={rinsing} profile={profile} dripper={dripper} newKey={newKey} />
    </>
  );
}

interface ConfirmProps {
  plan: Plan;
  className?: string;
  /** Follow the brew in this page's place, so Back doesn't lead to Confirm again. */
  inPlace?: boolean;
  children: string;
}

/** The one tap that brews. It waits for a filter rinse, and ignores a double tap. */
export function ConfirmButton({ plan, className, inPlace = false, children }: ConfirmProps) {
  const { confirm, rinsing } = useBrew();
  const settled = useSettled();
  return (
    <Button
      size="lg"
      className={className}
      disabled={rinsing.rinse.at === "rinsing"}
      onClick={() =>
        settled(() => {
          confirm(plan);
          if (inPlace) replaceWith(CUP);
          else globalThis.location.hash = CUP;
        })
      }
    >
      {children}
    </Button>
  );
}

/** Beans, a filter and a cup, with its ice. */
export function InPlace({ ice }: { ice: number }) {
  const { lang, t } = useWords();
  return (
    <Card className="gap-2 text-start">
      <h2 className="font-semibold">{t("ready.legend")}</h2>
      <ul className="flex flex-col gap-2">
        {[t("ready.beans"), t("ready.filter"), cupInPlace(ice, lang)].map((line) => (
          <li key={line} className="flex items-center gap-2.5">
            <Gem className="size-2.5 shrink-0 text-good" />
            <span>{line}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

/** Whether it is late for caffeine, and what to have instead. */
export const readDecaf = (profileId: string, recipeId: string) =>
  ask(
    api.GET("/api/v1/profiles/{profile_id}/decaf", {
      params: { path: { profile_id: profileId }, query: { recipe_id: recipeId } },
    }),
  );

/** After the person's caffeine cut-off: decaf, as advice. It never stops a brew. */
function DecafNote({ profileId, recipeId }: { profileId: string; recipeId: string }) {
  const { lang, t } = useWords();
  const read = useCallback(() => readDecaf(profileId, recipeId), [profileId, recipeId]);
  const { found, again } = useRead(read);
  const [failed, setFailed] = useState(false);
  const advice = found && "data" in found ? found.data : null;
  const line = decafLine(advice, lang);
  if (line === null) return null;
  const bag = advice?.bag_id;
  async function use(bagId: number) {
    const answer = await ask(
      api.PUT("/api/v1/beans/in-use", {
        params: { header: FROM_IPHONE },
        body: { bag_id: bagId, profile_id: profileId },
      }),
    );
    setFailed("error" in answer);
    if ("data" in answer) again();
  }
  return (
    <Card>
      <p>{line}</p>
      {typeof bag === "number" && (
        <Button variant="outline" onClick={() => void use(bag)}>
          {t("beans.use")}
        </Button>
      )}
      {failed && <Outcome good={false}>{t("beans.not_saved")}</Outcome>}
    </Card>
  );
}
