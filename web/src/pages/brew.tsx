// The Brew tab: the machine's state, your usual two taps from a brew, and what to brew instead.

import { useCallback, useEffect, useState } from "react";

import { cn } from "cn";

import { dayUsed } from "@i18n/recipe_column.js";
import { formatMl, queueLine } from "@i18n/strings.js";

import { ask, useRead } from "@/api/ask";
import { api, type Schemas } from "@/api/client";
import { CUP, ownBrew, recipePlan, useBrew } from "@/brew/brew";
import { cupFacts, readSettings } from "@/brew/recipe";
import { isOver, requestView } from "@/brew/views";
import { Facts } from "@/components/facts";
import { NextIcon } from "@/components/icons";
import { Card, Note, SmallHeading } from "@/components/list";
import { Page, SettingsLink } from "@/components/page";
import { Button, buttonVariants } from "@/components/ui/button";
import { CheckPage } from "@/pages/brew/check";
import { CupPage } from "@/pages/brew/cup";
import { PicksPage } from "@/pages/brew/picks";
import { replaceWith } from "@/route";
import { useWords } from "@/words";

/** How often the machine and the queue are read again while the app is on screen, in ms. */
const STATUS_MS = 3000;

interface Status {
  machine: Schemas["MachineState"] | null;
  queue: Schemas["BrewQueueState"] | null;
}

async function readStatus(): Promise<Status> {
  try {
    const [machine, queue] = await Promise.all([api.GET("/api/v1/machine"), api.GET("/api/v1/queue")]);
    return { machine: machine.data ?? null, queue: queue.data ?? null };
  } catch {
    return { machine: null, queue: null };
  }
}

/** The machine and its queue, or undefined until they are first read. */
function useStatus(): Status | undefined {
  const [status, setStatus] = useState<Status>();
  useEffect(() => {
    let timer: number | undefined;
    let closed = false;
    async function read() {
      clearTimeout(timer);
      const found = await readStatus();
      if (closed) return;
      setStatus(found);
      clearTimeout(timer);
      if (document.visibilityState === "visible") timer = window.setTimeout(read, STATUS_MS);
    }
    const shown = () => {
      if (document.visibilityState === "visible") void read();
    };
    void read();
    document.addEventListener("visibilitychange", shown);
    return () => {
      closed = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", shown);
    };
  }, []);
  return status;
}

function useMachineLine(status: Status | undefined): string {
  const { lang, t } = useWords();
  if (status === undefined) return t("machine.checking");
  const { machine, queue } = status;
  if (machine === null) return t("app.machine_unread");
  // Whose brew it is, and who waits (#33).
  if (machine.busy || queue?.busy) return queueLine(queue, lang) ?? t("busy.brewing");
  if (machine.connected) return t("busy.free");
  switch (machine.link) {
    case "connecting":
      return t("link.connecting");
    case "held_elsewhere":
    case "not_found":
    case "failed":
      return t("link.unreachable");
    default:
      return t("link.disconnected");
  }
}

interface Props {
  phone: Schemas["ThisPhone"];
  /** The page inside the tab: "" for the tab itself. */
  at: string;
}

export function BrewPage({ phone, at }: Props) {
  const { plan } = useBrew();
  const noPlan = at === "check" && !plan;
  // Confirm has nothing to confirm when the app opens on it.
  useEffect(() => {
    if (noPlan) replaceWith("brew");
  }, [noPlan]);
  if (at === "check" && plan) return <CheckPage plan={plan} profile={phone.profile} />;
  if (at === "cup") return <CupPage profile={phone.profile} />;
  if (at === "picks") return <PicksPage profileId={phone.profile.id} />;
  return <HomePage phone={phone} />;
}

function HomePage({ phone: { profile, usual } }: { phone: Schemas["ThisPhone"] }) {
  const { t } = useWords();
  const status = useStatus();
  const { run, follow } = useBrew();
  // Its turn came for a brew this page isn't following, such as an earlier one of two. Nobody
  // else can answer, and the machine waits for it.
  const mine = ownBrew(status?.queue ?? null, profile.id);
  const turn = mine?.ready_check_answer_by && mine.request_id !== run?.request?.request_id;
  useEffect(() => {
    if (mine && turn) follow(mine);
  }, [mine, turn, follow]);
  return (
    <Page title={t("app.hello", { name: profile.name })} note={useMachineLine(status)} end={<SettingsLink />}>
      <OwnBrew queue={status?.queue ?? null} profileId={profile.id} />
      <Usual usual={usual} profileId={profile.id} />
      <LineLink to="brew/picks" name={t("picks.title")} line={t("picks.about")} />
      <Recent usualId={usual?.id} profileId={profile.id} />
    </Page>
  );
}

/** The way back to this person's own brew, from this phone or not, until its cup is done with. */
function OwnBrew({ queue, profileId }: { queue: Schemas["BrewQueueState"] | null; profileId: string }) {
  const { lang, t } = useWords();
  const { run } = useBrew();
  // The one followed, or after a lost answer the one the hub has all the same.
  const request = (run?.request && !isOver(run.request) ? run.request : ownBrew(queue, profileId)) ?? run?.request;
  if (!request) return null;
  const view = requestView(request, lang);
  if (view.kind === "failed" || view.kind === "stopped") return null;
  return <LineLink to={CUP} name={t("brew.running")} line={view.title} />;
}

function Usual({ usual, profileId }: { usual: Schemas["ThisPhone"]["usual"]; profileId: string }) {
  const { lang, t } = useWords();
  const { check } = useBrew();
  const id = usual?.id;
  const read = useCallback(
    () => (id === undefined ? Promise.resolve({ error: null }) : readSettings(profileId, id)),
    [profileId, id],
  );
  const { found } = useRead(read);
  if (!usual) {
    return (
      <Card>
        <h2 className="text-xl font-semibold">{t("app.no_usual")}</h2>
        <Note>{t("brew.no_usual_note")}</Note>
      </Card>
    );
  }
  return (
    <Card className="gap-3">
      <SmallHeading>{t("app.usual")}</SmallHeading>
      <p className="-mb-[0.14em] bg-heading-fill bg-clip-text pb-[0.14em] font-serif text-[40px] leading-[1.05] font-semibold break-words text-transparent lining-nums rtl:leading-[1.3]">
        <bdi>{usual.name}</bdi>
      </p>
      {/* The room is kept while the figures load, so Brew doesn't move under the finger. */}
      <div className="min-h-11">{found && "data" in found && <Facts of={cupFacts(found.data, lang)} />}</div>
      {usual.brewable ? (
        <Button size="lg" onClick={() => check(recipePlan(usual))}>
          {t("pi.brew")}
        </Button>
      ) : (
        <Note>{t("pi.cant_brew")}</Note>
      )}
    </Card>
  );
}

/** The two recipes brewed last, apart from the usual. */
function Recent({ usualId, profileId }: { usualId: string | undefined; profileId: string }) {
  const { lang, t } = useWords();
  const { check } = useBrew();
  const read = useCallback(
    () =>
      ask(
        api.GET("/api/v1/profiles/{profile_id}/recipes", {
          params: { path: { profile_id: profileId }, query: { sort: "recent" } },
        }),
      ),
    [profileId],
  );
  const { found } = useRead(read);
  if (!found || "error" in found) return null;
  const { recipes, today } = found.data;
  const recent = recipes
    .filter(({ id, brewable, last_brewed_on: on }) => brewable && on !== null && id !== usualId)
    .slice(0, 2);
  if (recent.length === 0) return null;
  return (
    <>
      <SmallHeading>{t("brew.again")}</SmallHeading>
      {recent.map((recipe) => (
        <LineLink
          key={recipe.id}
          name={recipe.name}
          line={[
            recipe.water_ml !== null && formatMl(recipe.water_ml, lang),
            dayUsed(recipe.last_brewed_on, today, lang),
          ]
            .filter(Boolean)
            .join(" · ")}
          onOpen={() => check(recipePlan(recipe))}
        />
      ))}
    </>
  );
}

interface LineLinkProps {
  name: string;
  line: string;
  to?: string;
  onOpen?: () => void;
}

/** A card that leads on: a name over a quiet line. */
function LineLink({ name, line, to, onOpen }: LineLinkProps) {
  const className = cn(buttonVariants({ variant: "outline" }), "min-h-15 justify-between py-2 text-start");
  const inside = (
    <>
      <span className="flex min-w-0 flex-col gap-0.5">
        <bdi className="text-[17px]">{name}</bdi>
        <span className="text-sm font-normal text-muted-foreground">{line}</span>
      </span>
      <NextIcon className="size-5 shrink-0 rtl:-scale-x-100" />
    </>
  );
  return to ? (
    <a href={`#${to}`} className={className}>
      {inside}
    </a>
  ) : (
    <button type="button" className={className} onClick={onOpen}>
      {inside}
    </button>
  );
}
