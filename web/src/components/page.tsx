// One page: its title row, then what is on it. The tab bar is below, in App.

import type { ReactNode } from "react";

import { BackIcon, SettingsIcon } from "@/components/icons";
import { Button, buttonVariants } from "@/components/ui/button";
import { goBack } from "@/route";
import { useWords } from "@/words";

interface Props {
  title: string;
  /** The line under the title. It is read out when it changes. */
  note?: string;
  /** Where a page's Back button leads: its tab, or the page it was opened from. */
  back?: string;
  /** What is at the end of the title row, such as the Settings button. */
  end?: ReactNode;
  children?: ReactNode;
}

export function Page({ title, note, back, end, children }: Props) {
  const { t } = useWords();
  return (
    <main className="mx-auto flex min-h-0 w-full max-w-[480px] flex-1 flex-col gap-3.5 overflow-y-auto px-5 pt-5 pb-3.5">
      <header className="flex min-h-12 items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-3">
          {back && (
            <Button
              variant="outline"
              size="icon"
              aria-label={t("pi.back")}
              onClick={() => goBack(back)}
            >
              <BackIcon className="size-6 rtl:-scale-x-100" />
            </Button>
          )}
          <div className="min-w-0">
            <Heading>{title}</Heading>
            <p role="status" className="text-[15px] text-pretty text-muted-foreground">
              {note}
            </p>
          </div>
        </div>
        {end}
      </header>
      {children}
    </main>
  );
}

/** A page's title. The padding keeps the letters' tails inside the coloured part. */
export function Heading({ children }: { children: string }) {
  return (
    <h1 className="-mb-[0.14em] bg-heading-fill bg-clip-text pb-[0.14em] font-serif text-[34px] leading-[1.05] font-semibold break-words text-transparent lining-nums rtl:leading-[1.3]">
      <bdi>{children}</bdi>
    </h1>
  );
}

export function SettingsLink() {
  const { t } = useWords();
  return (
    <a
      href="#machine/settings"
      aria-label={t("settings.title")}
      className={buttonVariants({ variant: "outline", size: "icon" })}
    >
      <SettingsIcon className="size-6" />
    </a>
  );
}

/** The switch names the other language, in that language. */
export function LanguageButton() {
  const { lang, t, setLanguage } = useWords();
  const other = lang === "en" ? "ar" : "en";
  return (
    <Button
      variant="outline"
      lang={other}
      aria-label={t("language.switch_label")}
      onClick={() => void setLanguage(other)}
    >
      {t("language.switch")}
    </Button>
  );
}
