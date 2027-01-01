// Signing this phone in, once, with the 6-digit code from the Pi (decision 0026).

import { type SubmitEvent, useState } from "react";

import { hubText } from "@i18n/strings.js";

import { api, FROM_IPHONE, type HubError, type Schemas } from "@/api/client";
import { LanguageButton, Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useWords } from "@/words";

const CODE_DIGITS = 6;

interface Props {
  onSignedIn: (phone: Schemas["ThisPhone"]) => void;
  /** Any trouble but a wrong code: an answer from the hub, or null when it gave none. */
  onProblem: (error: HubError | null) => void;
}

export function SignInPage({ onSignedIn, onProblem }: Props) {
  const { lang, t } = useWords();
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState<"short" | HubError | null>(null);

  async function signIn(event: SubmitEvent) {
    event.preventDefault();
    if (code.length !== CODE_DIGITS) return setWrong("short");
    setBusy(true);
    setWrong(null);
    try {
      const { data, error } = await api.POST("/api/v1/phone/sign-in", {
        params: { header: FROM_IPHONE },
        body: { code },
      });
      if (data) return onSignedIn(data);
      if (error.error.code !== "sign_in_code_wrong") return onProblem(error.error);
      setWrong(error.error);
      setCode("");
      setBusy(false);
    } catch {
      onProblem(null);
    }
  }

  const message =
    wrong === "short" ? t("app.code_short") : wrong && hubText(lang, `hub.${wrong.code}`, wrong.message);
  return (
    <Page title={t("app.signin_title")} end={<LanguageButton />}>
      <p>{t("app.signin_note")}</p>
      <form noValidate onSubmit={signIn} className="flex flex-col gap-3.5">
        <label htmlFor="code" className="text-[15px] font-medium text-muted-foreground">
          {t("app.code_label")}
        </label>
        <Input
          id="code"
          dir="ltr"
          className="min-h-14 text-center text-[28px] tracking-[0.3em] tabular-nums"
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          enterKeyHint="go"
          value={code}
          // The code may come with a space in it, from a message.
          onChange={(event) =>
            setCode(event.target.value.replace(/[^0-9]/g, "").slice(0, CODE_DIGITS))
          }
          aria-invalid={wrong !== null}
          aria-describedby="code-message"
        />
        <p id="code-message" role="alert" className="text-destructive empty:hidden">
          {message}
        </p>
        <Button type="submit" size="lg" disabled={busy}>
          {t("app.signin_button")}
        </Button>
      </form>
    </Page>
  );
}
