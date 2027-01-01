// Settings: the language, and signing this phone out. The rest of the page is #263.

import { useState } from "react";

import { formatDay } from "@i18n/strings.js";

import type { Schemas } from "@/api/client";
import { LanguageButton, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useWords } from "@/words";

interface Props {
  phone: Schemas["ThisPhone"];
  onSignOut: () => Promise<void>;
}

export function SettingsPage({ phone, onSignOut }: Props) {
  const { lang, t, notSaved } = useWords();
  return (
    <Page title={t("settings.title")} back="machine">
      <section className="flex min-h-12 items-center justify-between gap-3">
        <h2 className="font-medium">{t("settings.language")}</h2>
        <LanguageButton />
      </section>
      <p role="status" className="text-[15px] text-muted-foreground empty:hidden">
        {notSaved && t("language.not_saved")}
      </p>
      <h2 className="font-medium">{t("app.this_phone")}</h2>
      <p className="text-[15px] text-muted-foreground">
        {t("app.phone_note", {
          name: phone.profile.name,
          day: formatDay(phone.phone.signed_in_at, lang),
        })}
      </p>
      <SignOut onSignOut={onSignOut} />
    </Page>
  );
}

/** Signing out takes a second tap: getting back in needs a new code from the Pi. */
function SignOut({ onSignOut }: Pick<Props, "onSignOut">) {
  const { t } = useWords();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!asking) {
    return (
      <Button variant="outline" onClick={() => setAsking(true)}>
        {t("app.signout")}
      </Button>
    );
  }
  return (
    <>
      <p role="alert">{t("app.signout_confirm")}</p>
      <Button variant="outline" onClick={() => setAsking(false)}>
        {t("app.signout_no")}
      </Button>
      <Button
        variant="destructive"
        disabled={busy}
        onClick={() => {
          setBusy(true);
          void onSignOut();
        }}
      >
        {t("app.signout_yes")}
      </Button>
    </>
  );
}
