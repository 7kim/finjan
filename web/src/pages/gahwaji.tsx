// The Gahwaji tab (#259): the chat, and the pages its skills open.

import { type CSSProperties, useCallback, useEffect, useRef, useState } from "react";

import { OFFLINE, PROBLEMS } from "@i18n/chat_lines.js";

import type { Schemas } from "@/api/client";
import { type Turn, useChat } from "@/chat/chat";
import { SendIcon } from "@/components/icons";
import { Note } from "@/components/list";
import { Heading } from "@/components/page";
import { Button, buttonVariants } from "@/components/ui/button";
import { OfferCard } from "@/pages/gahwaji/card";
import { DialInPage } from "@/pages/gahwaji/dial-in";
import { ReportPage } from "@/pages/gahwaji/report";
import { type Skill, SkillButtons, SkillChips, SkillForm } from "@/pages/gahwaji/skills";
import { MemoryPage } from "@/pages/settings/memory";
import { useProblem, useWords, type Word } from "@/words";

const BACK = "gahwaji";

interface Props {
  phone: Schemas["ThisPhone"];
  /** The page inside the tab: "" for the chat. */
  at: string;
}

export function GahwajiPage({ phone: { profile }, at }: Props) {
  if (at === "taste") return <MemoryPage back={BACK} />;
  if (at === "report") return <ReportPage profileId={profile.id} back={BACK} />;
  if (at === "dial-in") return <DialInPage profileId={profile.id} back={BACK} />;
  return <ChatPage profile={profile} />;
}

/** What the keyboard leaves of the screen must be this much smaller, in px, to be a keyboard. */
const KEYBOARD_PX = 120;

/**
 * Where the page fits while the keyboard is up. Safari lays the keyboard over the page and moves
 * the page under it, so without this the text box can end up hidden.
 */
function useRoomOverKeyboard(): CSSProperties | undefined {
  const [room, setRoom] = useState<CSSProperties>();
  useEffect(() => {
    const view = globalThis.visualViewport;
    if (!view) return;
    const fit = () => {
      const zoomed = view.scale > 1.05;
      const open = !zoomed && globalThis.innerHeight - view.height > KEYBOARD_PX;
      setRoom(open ? { top: view.offsetTop, height: view.height } : undefined);
    };
    fit();
    view.addEventListener("resize", fit);
    view.addEventListener("scroll", fit);
    return () => {
      view.removeEventListener("resize", fit);
      view.removeEventListener("scroll", fit);
    };
  }, []);
  return room;
}

function ChatPage({ profile }: { profile: Schemas["Profile"] }) {
  const { t } = useWords();
  const { turns, waiting, failed, ask, forget } = useChat();
  const [skill, setSkill] = useState<Skill>();
  const [menu, setMenu] = useState(false);
  const room = useRoomOverKeyboard();
  const blank = turns.length === 0;

  const say = useCallback(
    (text: string) => {
      if (!text.trim() || waiting) return; // nothing is sent, so nothing typed may go
      setSkill(undefined);
      setMenu(false);
      ask(text);
    },
    [ask, waiting],
  );
  const pick = (one: Skill) => {
    if (one.opens) globalThis.location.hash = one.opens;
    else if (one.says) say(t(one.says));
    else setSkill(one);
  };

  return (
    <main
      style={room}
      className={`mx-auto flex min-h-0 w-full max-w-[480px] flex-1 flex-col gap-3 px-5 pt-5 pb-3.5 ${room ? "fixed inset-x-0 z-20 bg-page-fill" : ""}`}
    >
      <header className="flex min-h-12 items-center justify-between gap-3">
        <div className="min-w-0">
          <Heading>{t("tab.gahwaji")}</Heading>
          <p className="text-[15px] text-muted-foreground">{t("chat.about")}</p>
        </div>
        {blank ? (
          <a href="#gahwaji/taste" className={buttonVariants({ variant: "outline" })}>
            {t("chat.my_taste")}
          </a>
        ) : (
          <Button
            variant="outline"
            onClick={() => {
              setSkill(undefined);
              setMenu(false);
              forget();
            }}
          >
            {t("chat.new")}
          </Button>
        )}
      </header>
      {blank ? (
        <div className="-mx-5 flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-5 py-1">
          {!skill && (
            <>
              <h2 className="mt-auto -mb-[0.14em] bg-heading-fill bg-clip-text pb-[0.14em] font-serif text-4xl leading-[1.05] font-semibold text-transparent rtl:leading-[1.3]">
                {t("chat.mood")}
              </h2>
              <p className="text-muted-foreground">{t("chat.start_with")}</p>
              <SkillButtons onPick={pick} />
            </>
          )}
          <p className="mt-auto pt-2 text-center text-sm text-muted-foreground">
            {t("chat.until_confirm")}
          </p>
          <details className="text-sm text-muted-foreground">
            <summary className="flex min-h-12 cursor-pointer items-center justify-center underline outline-none focus-visible:outline-3 focus-visible:outline-ring">
              {t("chat.where_it_goes")}
            </summary>
            <p className="text-pretty">{t("chat.privacy")}</p>
          </details>
        </div>
      ) : (
        <Log turns={turns} profile={profile} waiting={waiting} />
      )}
      {failed !== undefined && <Failed error={failed} />}
      {skill ? (
        <SkillForm key={skill.id} skill={skill} busy={waiting !== undefined} onSay={say} onClose={() => setSkill(undefined)} />
      ) : (
        !blank && (
          <SkillChips
            after={turns.at(-1)}
            menu={menu}
            busy={waiting !== undefined}
            onMenu={() => setMenu(true)}
            onPick={pick}
            onSay={say}
          />
        )
      )}
      <AskBox onSay={say} />
    </main>
  );
}

interface LogProps {
  turns: readonly Turn[];
  profile: Schemas["Profile"];
  waiting: "answer" | "card" | undefined;
}

function Log({ turns, profile, waiting }: LogProps) {
  const { t } = useWords();
  const newest = useRef<HTMLLIElement>(null);
  const last = turns.at(-1);
  const id = last?.id;
  const asked = last?.role === "user";
  // A question shows at the bottom, and its answer from its first line.
  useEffect(() => {
    if (id !== undefined) newest.current?.scrollIntoView?.({ block: asked ? "end" : "start" });
  }, [id, asked]);
  // A card that changed, such as with Undo on it, stays in sight.
  const fate = last?.fate;
  useEffect(() => {
    if (fate !== undefined && fate !== "waiting") newest.current?.scrollIntoView?.({ block: "nearest" });
  }, [fate]);
  return (
    <div
      role="log"
      aria-label={t("chat.log")}
      // It scrolls, so the keyboard must reach it.
      // oxlint-disable-next-line jsx-a11y/no-noninteractive-tabindex
      tabIndex={0}
      className="-mx-5 min-h-0 flex-1 overflow-y-auto px-5 py-1 outline-none focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-ring"
    >
      <ul className="flex flex-col gap-3.5">
        {turns.map((turn) => (
          <li
            key={turn.id}
            ref={turn === last ? newest : undefined}
            className={turn.role === "user" ? "flex flex-col items-end" : "flex flex-col gap-3"}
          >
            <span className="sr-only">{t(turn.role === "user" ? "chat.you" : "tab.gahwaji")}</span>
            {turn.text && (
              <div
                className={
                  turn.role === "user"
                    ? "max-w-[82%] rounded-[20px] rounded-ee-md bg-bubble px-4 py-2.5 text-bubble-foreground"
                    : "flex flex-col gap-2"
                }
              >
                <Said text={turn.text} />
              </div>
            )}
            {turn.card && <OfferCard turn={turn} card={turn.card} profile={profile} />}
          </li>
        ))}
      </ul>
      <p role="status" className="pt-3 text-[15px] text-muted-foreground empty:pt-0">
        {waiting && t(waiting === "answer" ? "chat.thinking" : "card.working")}
      </p>
    </div>
  );
}

/** Each line in its own direction, as a chat can mix Arabic and English. */
function Said({ text }: { text: string }) {
  return text
    .split("\n")
    .filter((line) => line.trim())
    .map((line, at) => (
      // oxlint-disable-next-line react/no-array-index-key -- a line is its place in the text
      <p key={at} dir="auto" className="break-words">
        {line}
      </p>
    ));
}

function Failed({ error }: { error: Parameters<ReturnType<typeof useProblem>>[0] }) {
  const { t } = useWords();
  const problem = useProblem();
  const word = (error && (PROBLEMS as Partial<Record<string, string>>)[error.code]) as
    | Word
    | undefined;
  return (
    <div role="alert" className="flex flex-col gap-1">
      <p className="text-destructive">{word ? t(word) : problem(error, "chat.no_reply")}</p>
      {word && OFFLINE.includes(word) && <Note>{t("chat.offline")}</Note>}
    </div>
  );
}

function AskBox({ onSay }: { onSay: (text: string) => void }) {
  const { t } = useWords();
  const { draft, setDraft, waiting } = useChat();
  const busy = waiting !== undefined;
  return (
    <form
      className="flex shrink-0 items-center gap-2 rounded-[28px] border border-input bg-card-fill p-1 ps-4.5 shadow-card focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-ring"
      onSubmit={(event) => {
        event.preventDefault();
        onSay(draft);
      }}
    >
      <input
        aria-label={t("chat.open")}
        placeholder={t("chat.open")}
        // Empty, it follows the app, so the words in it start on the right side.
        dir={draft ? "auto" : undefined}
        value={draft}
        maxLength={2000}
        enterKeyHint="send"
        autoComplete="off"
        disabled={busy}
        onChange={(event) => setDraft(event.target.value)}
        className="min-h-12 min-w-0 flex-1 bg-transparent text-[17px] outline-none placeholder:text-muted-foreground"
      />
      <Button type="submit" size="icon" className="rounded-full" aria-label={t("chat.send")} disabled={busy}>
        <SendIcon className="size-5.5 rtl:-scale-x-100" />
      </Button>
    </form>
  );
}
