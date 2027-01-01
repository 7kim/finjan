// When the app can't open: Tailscale is off, the hub can't be reached, or it answered an error.

import { hubText } from "@i18n/strings.js";

import type { HubError } from "@/api/client";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useWords } from "@/words";

interface Props {
  /** What the hub answered, or null when it couldn't be reached. */
  error: HubError | null;
  onRetry: () => void;
}

export function ProblemPage({ error, onRetry }: Props) {
  const { lang, t } = useWords();
  const title =
    error === null
      ? "view.unreachable"
      : error.code === "not_over_tailscale"
        ? "app.tailscale"
        : "view.error";
  return (
    <Page title={t(title)}>
      <p>{error ? hubText(lang, `hub.${error.code}`, error.message) : t("app.unreachable")}</p>
      <Button size="lg" onClick={onRetry}>
        {t("action.try_again")}
      </Button>
    </Page>
  );
}
