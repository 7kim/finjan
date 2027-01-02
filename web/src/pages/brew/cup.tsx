// A brew from Confirm to the rated cup: in the queue, its turn, the live brew, and how it ended.

import { useEffect, useState } from "react";

import { liveView, stopNote } from "@i18n/live.js";

import { ask } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { type BrewRequest, ownBrew, useBrew, useSettled } from "@/brew/brew";
import { type Live, useLive } from "@/brew/live";
import { Ring, type RingProps } from "@/brew/ring";
import { errorView, isOver, requestView, type View } from "@/brew/views";
import { Facts } from "@/components/facts";
import { DropIcon, MachineIcon, WarningIcon } from "@/components/icons";
import { Note, Outcome } from "@/components/list";
import { Page } from "@/components/page";
import { Screen, Trouble } from "@/components/screen";
import { Button } from "@/components/ui/button";
import { InPlace } from "@/pages/brew/check";
import { RatePage } from "@/pages/brew/rate";
import { goBack, replaceWith } from "@/route";
import { useWords } from "@/words";

export function CupPage({ profile }: { profile: Schemas["Profile"] }) {
  const { lang, t } = useWords();
  const { run, follow, check, close, confirm, sendAgain, answerTurn, cancel } = useBrew();
  // A dial-in's cup has a grind of its own, so it can't be asked for again from here.
  const other = run?.found && run.request?.brew?.one_time && !run.request.one_time;
  const plan = other ? undefined : run?.plan;

  // Opened with nothing to follow, such as after the app was closed: find the brew again.
  useEffect(() => {
    if (run) return;
    let closed = false;
    void (async () => {
      const answer = await ask(api.GET("/api/v1/queue"));
      if (closed) return;
      const mine = "data" in answer ? ownBrew(answer.data, profile.id) : undefined;
      if (mine) follow(mine);
      else replaceWith("brew");
    })();
    return () => {
      closed = true;
    };
  }, [run, follow, profile.id]);

  const request = run?.request;
  // Kept here, so the stream stays open from the grinder to the last drop.
  const on = request !== undefined && !isOver(request);
  if (!run) return <Screen title={t("app.opening")} />;
  if (run.failed === undefined && !request)
    return <Screen title={t("view.starting")}>{t("pi.sending")}</Screen>;
  const view = request
    ? requestView(request, lang)
    : errorView(run.failed ?? null, plan?.cup.water_ml ?? null, lang);

  function done() {
    close();
    goBack("brew");
  }
  switch (view.kind) {
    case "waiting":
      return (
        <Screen
          title={view.title}
          actions={
            <Button variant="outline" onClick={cancel}>
              {t("brew.cancel")}
            </Button>
          }
        >
          <p>{view.message}</p>
          {view.lines.map((line) => (
            <Note key={line}>{line}</Note>
          ))}
          <Note>{t("brew.wait_note")}</Note>
        </Screen>
      );
    case "asking":
      return (
        <TurnPage
          name={profile.name}
          message={view.message}
          ice={plan?.cup.ice_g ?? 0}
          waiting={run.answering ?? false}
          onReady={answerTurn}
        />
      );
    case "starting":
    case "brewing":
      return on ? <Streamed request={request} view={view} profile={profile} /> : null;
    case "finished":
      return request?.brew ? (
        <RatePage brew={request.brew} lines={view.lines} onDone={done} />
      ) : null;
    default:
      return (
        <Ended
          view={view}
          onClose={done}
          onAnyway={view.brewAnyway && plan ? () => confirm(plan, { onLowWater: true }) : undefined}
          onAgain={
            view.again === "same"
              ? sendAgain
              : !plan || view.again === undefined
                ? undefined
                : view.again === "new"
                  ? () => confirm(plan)
                  : () => check(plan, { inPlace: true })
          }
        />
      );
  }
}

interface TurnProps {
  name: string;
  message: string;
  ice: number;
  /** True while the hub starts the machine. */
  waiting: boolean;
  onReady: () => void;
}

/** The machine is theirs, and the hub waits a while for this. An unanswered turn runs out. */
function TurnPage({ name, message, ice, waiting, onReady }: TurnProps) {
  const { t } = useWords();
  const settled = useSettled();
  return (
    <Screen
      title={t("brew.turn", { name })}
      actions={
        <>
          <InPlace ice={ice} />
          <Button size="lg" disabled={waiting} onClick={() => settled(onReady)}>
            {waiting ? t("view.starting") : t("brew.turn_ready")}
          </Button>
        </>
      }
    >
      <p>{message}</p>
    </Screen>
  );
}

interface EndedProps {
  view: View;
  onClose: () => void;
  onAnyway: (() => void) | undefined;
  onAgain: (() => void) | undefined;
}

/** It failed, never started, or was stopped. */
function Ended({ view, onClose, onAnyway, onAgain }: EndedProps) {
  const { t } = useWords();
  const Icon = view.why === "water" ? DropIcon : view.why ? MachineIcon : WarningIcon;
  return (
    <Screen
      title={view.title}
      icon={
        view.kind === "failed" && (
          <Trouble>
            <Icon />
          </Trouble>
        )
      }
      actions={
        <>
          <Button
            variant={onAgain ? "outline" : "default"}
            size={onAgain ? "default" : "lg"}
            onClick={onClose}
          >
            {onAgain ? t("brew.not_now") : t("pi.done")}
          </Button>
          {onAnyway && (
            <Button variant="outline" onClick={onAnyway}>
              {t("action.brew_anyway")}
            </Button>
          )}
          {onAgain && (
            <Button size="lg" onClick={onAgain}>
              {t("action.try_again")}
            </Button>
          )}
        </>
      }
    >
      <p className="text-lg text-pretty">{view.message}</p>
      {view.lines.map((line) => (
        <Note key={line}>{line}</Note>
      ))}
      {view.note && <Note>{t(view.note)}</Note>}
    </Screen>
  );
}

interface StreamedProps {
  request: BrewRequest;
  view: View;
  profile: Schemas["Profile"];
}

/** The hub's stream is open only while a brew runs. */
function Streamed(props: StreamedProps) {
  return <LivePage {...props} live={useLive()} />;
}

/** What the live brew shows, from the words both apps and the Pi share (decision 0036). */
interface LiveWords {
  recipe: string;
  canStop: boolean;
  stale: boolean;
  staleTitle: string;
  staleMessage: string;
  ring: (Omit<RingProps, "children"> & { poured: string; total: string }) | null;
  state: string | null;
  pour: string | null;
  rows: { label: string; value: string }[];
}

function LivePage({
  request,
  view,
  profile,
  live: { status, lost },
}: StreamedProps & { live: Live }) {
  const { lang, t } = useWords();
  const brewId = request.brew?.id;
  // The stream may still hold the brew before this one.
  const mine = status !== undefined && status.brew_id === brewId ? status : undefined;
  const live = liveView(mine, lang, { viewer: profile.id, lost } as object) as LiveWords | null;
  if (live === null || brewId === undefined)
    return <Screen title={view.title}>{view.message}</Screen>;
  const { ring } = live;
  return (
    <Page title={live.recipe} note={profile.name}>
      {live.stale && (
        <div role="alert" className="my-auto flex flex-col gap-2 text-center">
          <p className="text-xl font-semibold text-warning">{live.staleTitle}</p>
          <p className="text-pretty">{live.staleMessage}</p>
        </div>
      )}
      {ring && (
        <div className="my-auto">
          <Ring parts={ring.parts} busy={ring.busy}>
            <span className="text-[15px] text-muted-foreground">{t("live.water")}</span>
            <span className="text-[clamp(56px,24cqh,101px)] leading-none font-medium tabular-nums">
              {ring.poured}
            </span>
            <span className="text-[17px] text-muted-foreground">{ring.total}</span>
            <span role="status" className="text-[19px] font-semibold text-balance">
              {live.state}
            </span>
            {live.pour && <span className="text-[15px] text-muted-foreground">{live.pour}</span>}
          </Ring>
        </div>
      )}
      {live.rows.length > 0 && (
        <Facts big of={live.rows.map(({ label, value }) => [value, label])} />
      )}
      {live.canStop && <StopButton key={brewId} brewId={brewId} />}
    </Page>
  );
}

/** One stop for one tap. Nothing sends it again by itself. */
function StopButton({ brewId }: { brewId: number }) {
  const { lang, t } = useWords();
  const [note, setNote] = useState<{ text: string; again: boolean } | "stopping">();
  async function stop() {
    setNote("stopping");
    const answer = await ask(
      api.POST("/api/v1/phone/brews/{brew_id}/stop", {
        params: { path: { brew_id: brewId }, header: FROM_IPHONE },
      }),
    );
    const heard =
      "data" in answer
        ? { ok: true }
        : answer.error && { ok: false, data: { error: answer.error } };
    setNote(stopNote(heard, lang));
  }
  const sent = note !== undefined && (note === "stopping" || !note.again);
  return (
    <div className="flex flex-col gap-2">
      {note !== undefined && (
        <Outcome good={sent}>{note === "stopping" ? t("live.stopping") : note.text}</Outcome>
      )}
      {!sent && (
        <Button variant="destructive" size="lg" onClick={() => void stop()}>
          {t("live.stop")}
        </Button>
      )}
    </div>
  );
}
