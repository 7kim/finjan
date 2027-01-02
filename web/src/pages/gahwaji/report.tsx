// My report (#96): this person's last full week, Monday to Sunday, counted by the hub with no AI.

import { useCallback } from "react";

import { reportLines } from "@i18n/report_lines.js";
import { plainDay } from "@i18n/strings.js";

import { ask, useRead } from "@/api/ask";
import { api } from "@/api/client";
import { Card, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { useWords } from "@/words";

export function ReportPage({ profileId, back }: { profileId: string; back: string }) {
  const { lang, t } = useWords();
  const read = useCallback(
    () =>
      ask(
        api.GET("/api/v1/profiles/{profile_id}/insights", {
          params: { path: { profile_id: profileId }, query: { period: "last_week" } },
        }),
      ),
    [profileId],
  );
  const { found, again } = useRead(read);
  const week = found && "data" in found ? found.data : undefined;
  const days = week && {
    from: plainDay(week.first_day, lang),
    to: plainDay(week.last_day, lang),
  };
  return (
    <Page title={t("skill.report")} back={back} note={days ? t("report.days", days) : ""}>
      {found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {week && (
        <Card className="gap-0 divide-y py-1">
          {reportLines(week, lang).map((line) => (
            <p key={line} dir="auto" className="py-2.5">
              {line}
            </p>
          ))}
        </Card>
      )}
    </Page>
  );
}
