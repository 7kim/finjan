// The chat with Gahwaji (#69, #259). It lives only here, above the tabs: the hub keeps none of
// it, so each question goes with the turns before it. New chat and signing out forget it.
//
// What Gahwaji would do comes as a card (#71). Only a tap on Confirm does it, and the hub does
// what its own copy of the card says.

import { createContext, type ReactNode, use, useCallback, useMemo, useRef, useState } from "react";

import { chatMessages, commandText } from "@i18n/chat_lines.js";

import { ask as askHub } from "@/api/ask";
import { api, FROM_IPHONE, type HubError, type Schemas, waitUpTo } from "@/api/client";
import { newKey, type Plan, recipePlan, START_MS } from "@/brew/brew";
import { useWords } from "@/words";

/** The hub gives up on a slow AI before this. */
const ANSWER_MS = 70_000;

export type Card = Schemas["Card"];

/** What became of a card: only the person's taps change it, or the hub once it is too old. */
export type Fate = "waiting" | "confirmed" | "unsynced" | "stopped" | "undone" | "closed";

export interface Turn {
  id: number;
  role: "user" | "assistant";
  text: string;
  card?: Card | null;
  fate?: Fate;
  canUndo?: boolean;
  /** This card's own: a second try after no reply saves nothing twice. */
  key?: string;
}

interface Chat {
  turns: readonly Turn[];
  /** What the person waits for, if anything. Nothing else can be asked meanwhile. */
  waiting?: "answer" | "card" | undefined;
  /** What went wrong last: the hub's error, or null for no answer. */
  failed?: HubError | null | undefined;
  draft: string;
}

interface Chatting extends Chat {
  setDraft: (draft: string) => void;
  ask: (text: string) => void;
  confirm: (turn: Turn) => void;
  stop: (turn: Turn) => void;
  undo: (turn: Turn) => void;
  forget: () => void;
  /** A brew card as a plan, which its Confirm sends. */
  brewPlan: (turn: Turn) => Plan | undefined;
}

const EMPTY: Chat = { turns: [], draft: "" };
const ChatContext = createContext<Chatting | null>(null);

export function useChat(): Chatting {
  const chat = use(ChatContext);
  if (chat === null) throw new Error("useChat is used outside <ChatProvider>");
  return chat;
}

export function ChatProvider({ children }: { children: ReactNode }) {
  const { lang, t } = useWords();
  const [chat, setChat] = useState<Chat>(EMPTY);
  // An answer for a conversation that was forgotten since is dropped.
  const talk = useRef(0);
  const busy = useRef(false);
  const last = useRef(0);

  const change = useCallback((id: number, next: Partial<Turn>) => {
    setChat((now) => ({
      ...now,
      turns: now.turns.map((turn) => (turn.id === id ? { ...turn, ...next } : turn)),
    }));
  }, []);

  /** One request at a time. `work` gives what to change once its answer is here. */
  const during = useCallback(
    async (waiting: "answer" | "card", work: () => Promise<(now: Chat) => Chat>) => {
      if (busy.current) return;
      busy.current = true;
      const mine = talk.current;
      setChat((now) => ({ ...now, waiting, failed: undefined }));
      const next = await work();
      if (talk.current !== mine) return;
      busy.current = false;
      setChat((now) => ({ ...next(now), waiting: undefined }));
    },
    [],
  );

  const value = useMemo<Chatting>(() => {
    const withTurn = (id: number, next: Partial<Turn>) => (now: Chat) => ({
      ...now,
      turns: now.turns.map((turn) => (turn.id === id ? { ...turn, ...next } : turn)),
    });

    function ask(said: string) {
      const text = said.trim();
      if (!text || busy.current) return;
      const question: Turn = { id: ++last.current, role: "user", text };
      // A new question closes a card nobody confirmed, so an old one is never tapped by mistake.
      const before = chat.turns.map((turn) =>
        turn.fate === "waiting" ? { ...turn, fate: "stopped" as const } : turn,
      );
      const turns = [...before, question];
      setChat((now) => ({ ...now, turns, draft: "" }));
      void during("answer", async () => {
        const answer = await askHub(
          api.POST("/api/v1/phone/chat", {
            body: { messages: chatMessages(turns) as Schemas["ChatTurn"][] },
            fetch: waitUpTo(ANSWER_MS),
          }),
        );
        if ("error" in answer) {
          // The question goes back in the box, so sending again asks it once.
          return (now) => ({
            ...now,
            turns: now.turns.filter(({ id }) => id !== question.id),
            draft: text,
            failed: answer.error,
          });
        }
        const { card, did } = answer.data;
        const reply: Turn = {
          id: ++last.current,
          role: "assistant",
          text: did ? commandText(answer.data, lang) : answer.data.text,
          ...(card && { card, fate: "waiting" }),
        };
        return (now) => ({ ...now, turns: [...now.turns, reply] });
      });
    }

    function confirm({ id, card, key = newKey() }: Turn) {
      if (!card || busy.current) return;
      change(id, { key });
      void during("card", async () => {
        const answer = await askHub(
          api.POST("/api/v1/phone/cards/{card_id}/confirm", {
            params: { path: { card_id: card.id }, header: { "Idempotency-Key": key } },
            body: {},
            fetch: waitUpTo(ANSWER_MS),
          }),
        );
        if ("error" in answer) return refused(id, answer.error);
        const { next, can_undo: canUndo } = answer.data;
        if (!card.then_brew) return withTurn(id, { fate: "confirmed", canUndo });
        if (!next) return withTurn(id, { fate: "unsynced", canUndo });
        // Saved and in xBloom (#76): the brew's own card takes over, and waits for its own Confirm.
        return (now) => {
          const turns = now.turns.map((turn) => {
            if (turn.id !== id) return turn;
            const { key: _used, ...rest } = turn;
            const text = [turn.text, t("card.saved_synced")].filter(Boolean).join("\n");
            return { ...rest, text, card: next, fate: "waiting" as const };
          });
          return { ...now, turns };
        };
      });
    }

    /** The hub said no. A card it no longer knows can't be tapped again. */
    const refused = (id: number, error: HubError | null) => (now: Chat) => {
      const gone = error?.code === "card_closed" ? withTurn(id, { fate: "closed" })(now) : now;
      return { ...gone, failed: error };
    };

    function undo({ id, card }: Turn) {
      if (!card) return;
      void during("card", async () => {
        const answer = await askHub(
          api.POST("/api/v1/phone/cards/{card_id}/undo", {
            params: { path: { card_id: card.id }, header: FROM_IPHONE },
            fetch: waitUpTo(ANSWER_MS),
          }),
        );
        if ("data" in answer) return withTurn(id, { fate: "undone", canUndo: false });
        const late = answer.error?.code === "undo_too_late" || answer.error?.code === "card_closed";
        return (now) => ({
          ...(late ? withTurn(id, { canUndo: false })(now) : now),
          failed: answer.error,
        });
      });
    }

    return {
      ...chat,
      setDraft: (draft) => setChat((now) => ({ ...now, draft })),
      ask,
      confirm,
      undo,
      stop: ({ id }) => setChat((now) => ({ ...withTurn(id, { fate: "stopped" })(now), failed: undefined })),
      forget: () => {
        talk.current += 1;
        busy.current = false;
        setChat(EMPTY);
      },
      brewPlan: (turn) => brewPlan(turn, (next) => change(turn.id, next)),
    };
  }, [chat, lang, t, change, during]);
  return <ChatContext value={value}>{children}</ChatContext>;
}

/**
 * What a brew card's Confirm sends. The card keeps its own key until the hub answers, so a second
 * tap after a lost answer finds the same brew. `onChange` is told what became of the card.
 */
function brewPlan({ card, key: kept }: Turn, onChange: (next: Partial<Turn>) => void): Plan | undefined {
  if (!card?.recipe || card.recipe_id === null || card.water_ml === null) return undefined;
  const { recipe, recipe_id, name, water_ml, one_time } = card;
  const settings = { name, settings: recipe, water_ml, pours: [], problems: [], bag_dose_g: null };
  const cup = { id: recipe_id, name, water_ml, ice_g: recipe.ice_g };
  // A card brews once. To brew again, such as on low water, the same cup is asked for anew.
  const anew = recipePlan(cup, one_time ? { change: one_time, settings } : undefined);
  let own = kept ?? newKey();
  if (own !== kept) onChange({ key: own });
  let taken: string | undefined;
  return {
    cup,
    settings,
    send: async (key, ready) => {
      if (taken !== undefined && taken !== key) return anew.send(key, ready);
      const answer = await askHub(
        api.POST("/api/v1/phone/cards/{card_id}/confirm", {
          params: { path: { card_id: card.id }, header: { "Idempotency-Key": own } },
          body: { ready },
          fetch: waitUpTo(START_MS),
        }),
      );
      if ("error" in answer) {
        // Refused, so nothing began: the next try is a new one.
        if (answer.error) {
          own = newKey();
          onChange({ key: own, ...(answer.error.code === "card_closed" && { fate: "closed" }) });
        }
        return answer;
      }
      taken = key;
      onChange({ fate: "confirmed" });
      return answer.data.brew ? { data: answer.data.brew } : { error: null };
    },
  };
}
