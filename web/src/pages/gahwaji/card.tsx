// One of Gahwaji's cards (#71): what would happen, in full, with Confirm and Stop, then what
// became of it and Undo.

import { useCallback } from "react";

import { adjustLine, cardLines, stepLines } from "@i18n/chat_lines.js";
import { decafLine } from "@i18n/decaf.js";
import { howLines } from "@i18n/recipe_lines.js";
import { cupInPlace, formatGrams, formatMl, formatNumber, iceLine } from "@i18n/strings.js";

import { useRead } from "@/api/ask";
import type { Schemas } from "@/api/client";
import { CUP, useBrew, useSettled } from "@/brew/brew";
import { type Card as Offer, type Turn, useChat } from "@/chat/chat";
import { CupIcon, ListIcon, PlusIcon } from "@/components/icons";
import { Card, Note } from "@/components/list";
import { Button, buttonVariants } from "@/components/ui/button";
import { readDecaf, TankLeft } from "@/pages/brew/check";
import { useWords, type Word } from "@/words";

interface Props {
  turn: Turn;
  card: Offer;
  profile: Schemas["Profile"];
}

export function OfferCard({ turn, card, profile }: Props) {
  const { lang, t } = useWords();
  const Icon = card.action === "brew" ? CupIcon : card.action === "save_recipe" ? ListIcon : PlusIcon;
  const change = adjustLine(card, lang);
  const waiting = turn.fate === "waiting";
  const brews = card.action === "brew";
  return (
    <Card className="gap-2">
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Icon className="size-4.5 shrink-0 text-primary" />
        <span dir="auto">
          {card.changes
            ? t("card.change", { name: card.changes })
            : t(card.then_brew ? "card.save_and_brew" : `card.${card.action}`)}
        </span>
      </p>
      <h2 className="-mb-[0.14em] bg-heading-fill bg-clip-text pb-[0.14em] font-serif text-[32px] leading-none font-semibold break-words text-transparent lining-nums rtl:leading-[1.3]">
        <bdi>{card.name}</bdi>
      </h2>
      {change && <p className="font-medium">{change}</p>}
      {card.recipe ? (
        <Recipe card={card} tankOf={brews && waiting ? profile.id : undefined} />
      ) : (
        cardLines(card, lang).map((line) => (
          <p key={line} dir="auto" className="text-base">
            {line}
          </p>
        ))
      )}
      {stepLines(card, lang).map((line) => (
        <p key={line} className="text-base">
          {line}
        </p>
      ))}
      {waiting ? (
        brews && card.recipe_id !== null ? (
          <BrewButtons turn={turn} card={card} recipeId={card.recipe_id} profileId={profile.id} />
        ) : (
          <SaveButtons key={card.id} turn={turn} />
        )
      ) : (
        <Became turn={turn} card={card} />
      )}
    </Card>
  );
}

/** The cup in figures, then how it is brewed. */
function Recipe({ card, tankOf }: { card: Offer; tankOf: string | undefined }) {
  const { lang, t } = useWords();
  const { recipe, water_ml: water } = card;
  if (!recipe) return null;
  const rows: [Word, string][] = [
    [
      recipe.dripper === "tea" ? "brew.tea" : "brew.coffee",
      t("card.ratio", {
        grams: formatGrams(recipe.dose_g ?? 0, lang),
        ratio: formatNumber(recipe.ratio ?? 0),
      }),
    ],
    ["brew.water", formatMl(water ?? 0, lang)],
  ];
  const how: string[] = [
    t(`dripper.${recipe.dripper}` as Word),
    ...howLines(recipe, lang),
    ...(recipe.ice_g > 0 ? [iceLine(recipe.ice_g, lang)] : []),
  ];
  return (
    <>
      <dl className="flex flex-col gap-1.5 text-base">
        {rows.map(([word, value]) => (
          <div key={word} className="flex justify-between gap-2.5">
            <dt className="text-muted-foreground first-letter:uppercase">{t(word)}</dt>
            <dd className="text-end">
              <bdi>{value}</bdi>
            </dd>
          </div>
        ))}
        {tankOf !== undefined && (
          <div className="flex justify-between gap-2.5">
            <dt className="text-muted-foreground">{t("tank.title")}</dt>
            <dd>
              <TankLeft profileId={tankOf} />
            </dd>
          </div>
        )}
      </dl>
      <ul className="flex flex-col gap-1 text-sm text-muted-foreground">
        {how.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
    </>
  );
}

interface ButtonsProps {
  onConfirm: () => void;
  onStop: () => void;
}

/** A tap meant for what was here before the card came, or before it moved, is no yes. */
function ConfirmOrStop({ onConfirm, onStop }: ButtonsProps) {
  const { t } = useWords();
  const { waiting } = useChat();
  const settled = useSettled();
  return (
    <div className="grid grid-cols-[1fr_1.6fr] gap-2.5">
      <Button variant="outline" disabled={Boolean(waiting)} onClick={onStop}>
        {t("card.stop")}
      </Button>
      <Button className="text-lg" disabled={Boolean(waiting)} onClick={() => settled(onConfirm)}>
        {t("card.confirm")}
      </Button>
    </div>
  );
}

function SaveButtons({ turn }: { turn: Turn }) {
  const { confirm, stop } = useChat();
  return <ConfirmOrStop onConfirm={() => confirm(turn)} onStop={() => stop(turn)} />;
}

interface BrewButtonsProps {
  turn: Turn;
  card: Offer;
  recipeId: string;
  profileId: string;
}

/** Its Confirm starts the brew, so it says what has to be in place first (decision 0085). */
function BrewButtons({ turn, card, recipeId, profileId }: BrewButtonsProps) {
  const { lang, t } = useWords();
  const { stop, brewPlan } = useChat();
  const { confirm, check, rinsing } = useBrew();
  const read = useCallback(() => readDecaf(profileId, recipeId), [profileId, recipeId]);
  const { found } = useRead(read);
  const late = decafLine(found && "data" in found ? found.data : null, lang);
  const inPlace = [t("ready.beans"), t("ready.filter"), cupInPlace(card.recipe?.ice_g ?? 0, lang)];

  function brew() {
    const plan = brewPlan(turn);
    if (!plan) return;
    // The Confirm page waits for a filter rinse, and then says to empty the cup.
    if (rinsing.rinse.at !== "offer") return check(plan);
    confirm(plan);
    globalThis.location.hash = CUP;
  }
  return (
    <>
      {late && <p className="text-base">{late}</p>}
      <div className="text-base">
        <h3 className="font-medium">{t("ready.legend")}</h3>
        <p>{inPlace.join(" · ")}</p>
      </div>
      <ConfirmOrStop
        key={`${card.id} ${late ?? ""}`}
        onConfirm={brew}
        onStop={() => stop(turn)}
      />
    </>
  );
}

const SAVED: Partial<Record<Offer["action"], { word: Word; to?: string }>> = {
  brew: { word: "card.confirmed_brew" },
  save_recipe: { word: "card.saved_recipe", to: "recipes" },
  add_beans: { word: "card.saved_beans" },
};

function Became({ turn, card }: { turn: Turn; card: Offer }) {
  const { t } = useWords();
  const { undo, waiting } = useChat();
  const { fate, canUndo } = turn;
  const saved = SAVED[card.action];
  const word: Word =
    fate === "confirmed"
      ? (saved?.word ?? "card.confirmed")
      : fate === "closed"
        ? "hub.card_closed"
        : fate === "unsynced" || fate === "undone"
          ? `card.${fate}`
          : "card.stopped";
  const good = fate === "confirmed";
  return (
    <>
      {good ? (
        <p role="status" className="text-[15px] font-medium text-good">
          {t(word)}
        </p>
      ) : (
        <Note>{t(word)}</Note>
      )}
      {canUndo && (
        <Button variant="outline" disabled={Boolean(waiting)} onClick={() => undo(turn)}>
          {t("card.undo")}
        </Button>
      )}
      {good && saved?.to && (
        <a href={`#${saved.to}`} className={buttonVariants({ variant: "outline" })}>
          {t("tab.recipes")}
        </a>
      )}
    </>
  );
}
