// The filter rinse on Confirm (#160): a tap is one request, never sent again by itself, and the
// coffee brews only after a new tap.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { offersRinse } from "@i18n/rinse.js";
import { formatMl } from "@i18n/strings.js";

import { ask } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas, waitUpTo } from "@/api/client";
import { errorView, isOver, requestView, type View } from "@/brew/views";
import { Card, Outcome } from "@/components/list";
import { Button } from "@/components/ui/button";
import { type Language, useWords } from "@/words";

const POLL_MS = 1000;
/** The hub asks the machine, which may have to wake, before it answers. */
const START_MS = 40_000;

export type Rinse =
  | { at: "offer" | "rinsing" | "done" | "unreachable" }
  | { at: "failed"; words: (lang: Language) => View };

export interface Rinsing {
  rinse: Rinse;
  start: (dripper: Schemas["DripperType"], key: string) => void;
  /** Confirm closed: offer a new one next time, unless the water is running. */
  offer: () => void;
}

/** Kept above Confirm, so leaving it while the water runs loses nothing. */
export function useRinse(): Rinsing {
  const [rinse, setRinse] = useState<Rinse>({ at: "offer" });
  const closed = useRef(false);
  useEffect(() => {
    closed.current = false;
    return () => void (closed.current = true);
  }, []);
  const start = useCallback((dripper: Schemas["DripperType"], key: string) => {
    setRinse({ at: "rinsing" });
    void (async () => {
      let answer = await ask(
        api.POST("/api/v1/phone/rinse", {
          params: { header: { ...FROM_IPHONE, "Idempotency-Key": key } },
          body: { filter_empty: true, dripper },
          fetch: waitUpTo(START_MS),
        }),
      );
      // It may be running: say so, and leave the machine to the person.
      if ("error" in answer && answer.error === null) return setRinse({ at: "unreachable" });
      let newest = "data" in answer ? answer.data : undefined;
      while (newest && !isOver(newest) && !closed.current) {
        // oxlint-disable-next-line no-await-in-loop -- one read after another, until it is over
        await new Promise((done) => setTimeout(done, POLL_MS));
        // oxlint-disable-next-line no-await-in-loop
        answer = await ask(
          api.GET("/api/v1/queue/{request_id}", {
            params: { path: { request_id: newest.request_id } },
          }),
        );
        if ("data" in answer) newest = answer.data;
        else if (answer.error) break; // with no answer, read again: it never starts anything
      }
      if ("error" in answer) {
        const { error } = answer;
        setRinse({ at: "failed", words: (lang) => errorView(error, null, lang) });
      } else {
        const over = answer.data;
        const finished = requestView(over, "en").kind === "finished";
        setRinse(
          finished ? { at: "done" } : { at: "failed", words: (lang) => requestView(over, lang) },
        );
      }
    })();
  }, []);
  const offer = useCallback(
    () => setRinse((now) => (now.at === "rinsing" ? now : { at: "offer" })),
    [],
  );
  return useMemo(() => ({ rinse, start, offer }), [rinse, start, offer]);
}

interface PanelProps {
  rinsing: Rinsing;
  profile: Schemas["Profile"];
  dripper: string | undefined;
  newKey: () => string;
}

export function RinsePanel({ rinsing: { rinse, start }, profile, dripper, newKey }: PanelProps) {
  const { lang, t } = useWords();
  const offered = dripper !== undefined && offersRinse(profile, { dripper });
  if (rinse.at === "offer" && !offered) return null;
  const ml = profile.rinse_ml ?? 0;
  const wrong = rinse.at === "failed" ? rinse.words(lang) : undefined;
  return (
    <Card>
      <h2 className="font-semibold">{t("rinse.title")}</h2>
      {rinse.at === "offer" && (
        <p className="text-[15px] text-pretty text-muted-foreground">{t("rinse.offer", { ml })}</p>
      )}
      {rinse.at === "rinsing" && <Outcome good>{t("rinse.rinsing", { ml })}</Outcome>}
      {rinse.at === "done" && <Outcome good>{t("rinse.done")}</Outcome>}
      {rinse.at === "unreachable" && <Outcome good={false}>{t("rinse.unreachable")}</Outcome>}
      {wrong && (
        <Outcome good={false}>
          {wrong.title}. {wrong.message}
        </Outcome>
      )}
      {offered && rinse.at !== "rinsing" && rinse.at !== "done" && (
        <Button
          variant="outline"
          onClick={() => start(dripper as Schemas["DripperType"], newKey())}
        >
          {t("brew.rinse", { ml: formatMl(ml, lang) })}
        </Button>
      )}
    </Card>
  );
}
