// The cup is ready: one tap to rate it, then its taste for whoever wants to. Nothing waits on it.

import { useRef, useState } from "react";

import { TASTES } from "@i18n/cup_taste.js";

import { ask, type Result } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { useBrew } from "@/brew/brew";
import { Gem } from "@/components/icons";
import { Card, Note, Outcome } from "@/components/list";
import { Page } from "@/components/page";
import { Screen } from "@/components/screen";
import { Button } from "@/components/ui/button";
import { useWords } from "@/words";

const SCORES = [1, 2, 3, 4, 5];

type Saving = "saving" | "saved" | "failed" | undefined;

/** `value` is what was tapped last. It is saved one save at a time, so quick taps can't arrive out of order. */
function useSave<T>(save: (value: T) => Promise<Result<unknown>>, value: T | undefined, setValue: (value: T) => void) {
  const [status, setStatus] = useState<Saving>();
  const next = useRef<{ value: T } | undefined>(undefined);
  const busy = useRef(false);
  async function pick(picked: T) {
    setValue(picked); // the tap shows at once (NFR-19)
    setStatus("saving");
    next.current = { value: picked };
    if (busy.current) return;
    busy.current = true;
    let answer: Result<unknown> = { error: null };
    while (next.current) {
      const now: { value: T } = next.current;
      next.current = undefined;
      // oxlint-disable-next-line no-await-in-loop -- the next save waits for this one
      answer = await save(now.value);
    }
    busy.current = false;
    setStatus("data" in answer ? "saved" : "failed");
  }
  return { value, status, pick };
}

interface ScoresProps {
  label: string;
  value: number | null | undefined;
  onPick: (score: number) => void;
}

export function Scores({ label, value, onPick }: ScoresProps) {
  const { t } = useWords();
  return (
    <div role="group" aria-label={label} className="grid grid-cols-5 gap-1 min-[380px]:gap-2">
      {SCORES.map((score) => (
        <Button
          key={score}
          variant={score === value ? "default" : "outline"}
          aria-pressed={score === value}
          aria-label={`${label}: ${t("rating.score_label", { score })}`}
          className="min-h-13 px-0 text-xl"
          onClick={() => onPick(score)}
        >
          {score}
        </Button>
      ))}
    </div>
  );
}

interface Props {
  brew: Schemas["Brew"];
  /** Its weight, time, caffeine and cost. */
  lines: string[];
  onDone: () => void;
}

export function RatePage({ brew, lines, onDone }: Props) {
  const { t } = useWords();
  const [tasting, setTasting] = useState(false);
  const params = { path: { brew_id: brew.id }, header: FROM_IPHONE };
  const { opinion, keepOpinion } = useBrew();
  const rating = useSave(
    (score: number) => ask(api.PUT("/api/v1/phone/brews/{brew_id}/rating", { params, body: { score } })),
    opinion.score,
    (score) => keepOpinion({ score }),
  );
  const taste = useSave(
    (scores: Schemas["CupTaste"]) =>
      ask(api.PUT("/api/v1/phone/brews/{brew_id}/taste", { params, body: scores })),
    opinion.taste,
    (scores) => keepOpinion({ taste: scores }),
  );
  if (tasting) return <TastePage taste={taste} onDone={onDone} />;
  const { value, status, pick } = rating;
  return (
    <Screen
      title={t("brew.finished")}
      icon={<Gem className="size-5.5 text-good" />}
      actions={
        <>
          <Card className="px-2.5 min-[380px]:px-4">
            <h2 className="font-serif text-[26px] leading-tight font-semibold">
              {t("rating.ask")}
            </h2>
            <Scores label={t("rating.ask")} value={value} onPick={(score) => void pick(score)} />
            <div className="flex justify-between text-sm text-muted-foreground">
              <span>{t("rating.low")}</span>
              <span>{t("rating.high")}</span>
            </div>
            {status === "saving" && <Note>{t("rating.saving")}</Note>}
            {status === "saved" && (
              <Outcome good>{t("rating.saved", { score: value ?? 0 })}</Outcome>
            )}
            {status === "failed" && <Outcome good={false}>{t("rating.not_saved")}</Outcome>}
          </Card>
          {value !== undefined && (
            <Button variant="outline" onClick={() => setTasting(true)}>
              {t("brew.score_taste")}
            </Button>
          )}
          <Button size="lg" onClick={onDone}>
            {value === undefined ? t("rating.skip") : t("pi.done")}
          </Button>
        </>
      }
    >
      <p>
        <bdi>{brew.recipe_name}</bdi>
      </p>
      <Note>{lines.join(" · ")}</Note>
    </Screen>
  );
}

const NOT_SCORED: Schemas["CupTaste"] = {
  sweetness: null,
  acidity: null,
  bitterness: null,
  body: null,
};

interface TasteProps {
  taste: ReturnType<typeof useSave<Schemas["CupTaste"]>>;
  onDone: () => void;
}

function TastePage({ taste: { value, status, pick }, onDone }: TasteProps) {
  const { t } = useWords();
  const scores = value ?? NOT_SCORED;
  return (
    <Page title={t("cup_taste.ask")} note={t("cup_taste.scale")}>
      <Card className="gap-4 px-2.5 min-[380px]:px-4">
        {(TASTES as (keyof Schemas["CupTaste"])[]).map((name) => (
          <div key={name} className="flex flex-col gap-1.5">
            <h2 className="font-medium">{t(`cup_taste.${name}`)}</h2>
            <Scores
              label={t(`cup_taste.${name}`)}
              value={scores[name]}
              // The same score again takes it off.
              onPick={(score) =>
                void pick({ ...scores, [name]: scores[name] === score ? null : score })
              }
            />
          </div>
        ))}
        {status === "saving" && <Note>{t("cup_taste.saving")}</Note>}
        {status === "saved" && <Outcome good>{t("cup_taste.saved")}</Outcome>}
        {status === "failed" && <Outcome good={false}>{t("cup_taste.not_saved")}</Outcome>}
      </Card>
      <Button size="lg" className="mt-auto" onClick={onDone}>
        {t("pi.done")}
      </Button>
    </Page>
  );
}
