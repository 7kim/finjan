// "What should I brew?" (#95): one to three of this person's own recipes, picked by the hub with
// no AI (decision 0068).

import { useCallback, useState } from "react";

import { bagLine, formatNumber } from "@i18n/strings.js";

import { ask, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { recipePlan, useBrew } from "@/brew/brew";
import { Card, Note, Outcome, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useWords } from "@/words";

type Pick = Schemas["Pick"];

export function PicksPage({ profileId }: { profileId: string }) {
  const { lang, t } = useWords();
  const { check } = useBrew();
  const read = useCallback(
    () =>
      ask(
        api.GET("/api/v1/profiles/{profile_id}/picks", {
          params: { path: { profile_id: profileId } },
        }),
      ),
    [profileId],
  );
  const { found, again } = useRead(read);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  /** A pick that needs another bag puts that bag in use first, as its button says. */
  async function brew(pick: Pick) {
    const plan = recipePlan({
      id: pick.recipe_id,
      name: pick.name,
      water_ml: pick.water_ml,
      ice_g: pick.ice_g,
    });
    if (!pick.bag || pick.bag.in_use) return check(plan);
    setBusy(true);
    setFailed(false);
    const answer = await ask(
      api.PUT("/api/v1/beans/in-use", {
        params: { header: FROM_IPHONE },
        body: { bag_id: pick.bag.id, profile_id: profileId },
      }),
    );
    setBusy(false);
    setFailed("error" in answer);
    // Gone to another page meanwhile: nothing opens over it.
    if ("data" in answer && globalThis.location.hash === "#brew/picks") check(plan);
  }

  return (
    <Page title={t("picks.title")} note={t("picks.about")} back="brew">
      {found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {failed && <Outcome good={false}>{t("beans.not_saved")}</Outcome>}
      {found && "data" in found && (
        <>
          {found.data.none_because && <p>{t(`picks.${found.data.none_because}`)}</p>}
          {found.data.picks.map((pick) => (
            <Card key={pick.recipe_id}>
              <h2 className="text-xl font-semibold">
                <bdi>{pick.name}</bdi>
              </h2>
              <Note>
                {pick.reasons
                  .map((reason) =>
                    reason === "rated"
                      ? t("recipe.rated", { rating: formatNumber(pick.rating) })
                      : t(`picks.${reason}`),
                  )
                  .join(" · ")}
              </Note>
              {pick.bag && (
                <Note>
                  <bdi>{pick.bag.name}</bdi>: {bagLine(pick.bag, lang)}
                </Note>
              )}
              <Button disabled={busy} onClick={() => void brew(pick)}>
                {pick.bag && !pick.bag.in_use
                  ? t("picks.use_and_brew", { name: pick.bag.name })
                  : t("pi.brew")}
              </Button>
            </Card>
          ))}
        </>
      )}
    </Page>
  );
}
