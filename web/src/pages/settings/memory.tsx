// What Gahwaji remembers of this person's taste (#74), with Delete for each note.

import { useState } from "react";

import { ask, useRead } from "@/api/ask";
import { api, FROM_IPHONE } from "@/api/client";
import { Card, Note, Outcome, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { readNotes, SETTINGS } from "@/pages/settings/reads";
import { useWords } from "@/words";

export function MemoryPage({ back = SETTINGS }: { back?: string }) {
  const { t } = useWords();
  const { found, show, again } = useRead(readNotes);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function remove(id: number) {
    setBusy(true);
    setFailed(false);
    const answer = await ask(
      api.DELETE("/api/v1/phone/taste-notes/{note_id}", {
        params: { path: { note_id: id }, header: FROM_IPHONE },
      }),
    );
    setBusy(false);
    if ("data" in answer) return show(answer.data);
    // Gone already, such as by Undo on its card: show the list as it is now.
    if (answer.error?.code === "taste_note_not_found") return again();
    setFailed(true);
  }

  return (
    <Page title={t("taste.title")} back={back}>
      <Note>{t("taste.about")}</Note>
      {failed && <Outcome good={false}>{t("taste.not_deleted")}</Outcome>}
      {found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {found && "data" in found && found.data.notes.length === 0 && <Note>{t("taste.empty")}</Note>}
      {found &&
        "data" in found &&
        found.data.notes.map(({ id, note }) => (
          <Card key={id} className="flex-row items-center justify-between rounded-[14px] py-2 ps-3.5 pe-2 shadow-none">
            <span dir="auto" className="min-w-0 break-words">
              {note}
            </span>
            <Button
              variant="outline"
              disabled={busy}
              aria-label={t("taste.delete_one", { note })}
              onClick={() => void remove(id)}
            >
              {t("taste.delete")}
            </Button>
          </Card>
        ))}
    </Page>
  );
}
