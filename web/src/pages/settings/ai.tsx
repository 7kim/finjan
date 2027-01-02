// The hub's AI keys (#67), on the owner's phone: one set for everyone. The hub tests a key
// before it saves it, and never shows a saved one again.

import { type SubmitEvent, useState } from "react";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas, waitUpTo } from "@/api/client";
import { Choice } from "@/components/choice";
import { Card, Note, Outcome, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { AI_NAMES, readAi, SETTINGS } from "@/pages/settings/reads";
import { useProblem, useWords, type Word } from "@/words";

type Ai = Schemas["AiConnection"]["ai"];
const AIS = Object.entries(AI_NAMES) as [Ai, string][];
const ABOUT: Record<Ai, Word> = { gemini: "ai.about_gemini", claude: "ai.about_claude" };
const TEST_MS = 60_000; // the hub gives up on a slow AI before this

type Step = { doing: Word } | { done: Word } | { failed: string };

export function AiPage() {
  const { t } = useWords();
  const problem = useProblem();
  const { found, show, again } = useRead(readAi);
  const [picked, setPicked] = useState<Ai>();
  const [key, setKey] = useState("");
  const [step, setStep] = useState<Step>();

  if (found && "error" in found) {
    return (
      <Page title={t("settings.ai")} back={SETTINGS}>
        <Unread error={found.error} onRetry={again} />
      </Page>
    );
  }
  const stepWords = (now: Step) =>
    "failed" in now ? now.failed : "doing" in now ? t(now.doing) : t(now.done);
  const connections = found?.data.connections;
  const ai = picked ?? connections?.find((one) => one.in_use)?.ai ?? "gemini";
  const connection = connections?.find((one) => one.ai === ai);
  const busy = step !== undefined && "doing" in step;

  async function change(doing: Word, call: Promise<Result<Schemas["AiSetup"]>>, done: Word) {
    setPicked(ai); // stay on this AI, whichever is in use after
    setStep({ doing });
    const answer = await call;
    if ("data" in answer) show(answer.data);
    setStep("data" in answer ? { done } : { failed: problem(answer.error, "settings.no_answer") });
  }

  function save(event: SubmitEvent) {
    event.preventDefault();
    const typed = key.trim();
    setKey("");
    if (!typed || busy) return;
    const params = { path: { provider: ai }, header: FROM_IPHONE };
    void change(
      "ai.testing",
      ask(api.PUT("/api/v1/phone/ai/{provider}", { params, body: { key: typed }, fetch: waitUpTo(TEST_MS) })),
      "ai.works",
    );
  }

  function remove() {
    const params = { path: { provider: ai }, header: FROM_IPHONE };
    void change("setup.saving", ask(api.DELETE("/api/v1/phone/ai/{provider}", { params })), "ai.removed");
  }

  return (
    <Page title={t("settings.ai")} back={SETTINGS}>
      <Note>{t("settings.ai_note")}</Note>
      <Choice
        label={t("ai.provider")}
        options={AIS}
        value={ai}
        onPick={(one) => {
          if (busy) return;
          setPicked(one);
          setKey("");
          setStep(undefined);
        }}
      />
      {connection && (
        <Card>
          <p className="font-medium">
            {t(connection.connected ? (connection.in_use ? "ai.in_use" : "ai.saved") : "ai.no_key")}
          </p>
          <Note>{t(ABOUT[ai])}</Note>
          <form noValidate autoComplete="off" onSubmit={save} className="flex flex-col gap-2.5">
            <label htmlFor="ai-key" className="text-[15px] font-medium text-muted-foreground">
              {t("ai.key")}
            </label>
            <Input
              id="ai-key"
              type="password"
              dir="ltr"
              maxLength={512}
              autoComplete="off"
              autoCapitalize="off"
              spellCheck={false}
              value={key}
              onChange={(event) => setKey(event.target.value)}
            />
            <Button type="submit" size="lg" disabled={busy || key.trim() === ""}>
              {t("ai.save")}
            </Button>
          </form>
          {connection.connected && (
            <Button variant="outline" disabled={busy} onClick={remove}>
              {t("ai.remove")}
            </Button>
          )}
        </Card>
      )}
      {step && (
        <Outcome good={!("failed" in step)}>
          {stepWords(step)}
        </Outcome>
      )}
    </Page>
  );
}
