// Connect Claude (#247, decision 0083): one line to run on a computer, and the computers
// connected. The line holds a one-time code, which the computer swaps for its own secret.

import { useState } from "react";

import { formatClock, formatDay } from "@i18n/strings.js";

import { ask, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type HubError, type Schemas } from "@/api/client";
import { Card, Note, Outcome, SmallHeading, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { readComputers, SETTINGS } from "@/pages/settings/reads";
import { useProblem, useWords } from "@/words";

const NAMES: Partial<Record<Schemas["AiName"], string>> = { claude: "Claude", codex: "Codex" };

export function ConnectPage() {
  const { lang, t } = useWords();
  const problem = useProblem();
  const { found, again } = useRead(readComputers);
  const [made, setMade] = useState<Schemas["SignInCode"]>();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<HubError | null>();

  async function make() {
    setBusy(true);
    setFailed(undefined);
    const answer = await ask(
      api.POST("/api/v1/phone/computers/code", { params: { header: FROM_IPHONE } }),
    );
    if ("data" in answer) setMade(answer.data);
    else setFailed(answer.error);
    setBusy(false);
  }

  async function remove(id: number) {
    setBusy(true);
    setFailed(undefined);
    const answer = await ask(
      api.DELETE("/api/v1/phone/computers/{computer_id}", {
        params: { path: { computer_id: id }, header: FROM_IPHONE },
      }),
    );
    if ("error" in answer) setFailed(answer.error);
    setBusy(false);
    again(); // one already gone is an error too: the list says what is left
  }

  const when = (time: string) => `${formatDay(time, lang)}, ${formatClock(time)}`;
  const computers = found && "data" in found ? found.data.phones : undefined;
  return (
    <Page title={t("connect.title")} back={SETTINGS}>
      <p>{t("connect.note")}</p>
      {failed !== undefined && <Outcome good={false}>{problem(failed)}</Outcome>}
      {made && (
        <Card>
          <Note>{t("connect.run")}</Note>
          <code dir="ltr" className="font-mono text-sm break-all select-all">
            {`curl -s ${globalThis.location.origin}/connect | bash -s ${made.code}`}
          </code>
          <Note>{t("connect.until", { time: formatClock(made.expires_at) })}</Note>
          <Button size="lg" onClick={again}>
            {t("connect.check")}
          </Button>
        </Card>
      )}
      {/* Still here with a line made: that one works once, and not for long. */}
      <Button
        size="lg"
        variant={made ? "outline" : "default"}
        disabled={busy}
        onClick={() => void make()}
      >
        {t("connect.make")}
      </Button>
      <SmallHeading>{t("connect.computers")}</SmallHeading>
      {found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {computers?.length === 0 && <Note>{t("connect.none")}</Note>}
      {computers?.map((computer) => (
        <Card key={computer.id} className="flex-row items-center justify-between">
          <p className="min-w-0">
            {t("connect.computer", {
              ai: (computer.ai && NAMES[computer.ai]) ?? "",
              since: when(computer.signed_in_at),
              seen: when(computer.last_seen_at),
            })}
          </p>
          <Button variant="outline" disabled={busy} onClick={() => void remove(computer.id)}>
            {t("water.remove")}
          </Button>
        </Card>
      ))}
    </Page>
  );
}
