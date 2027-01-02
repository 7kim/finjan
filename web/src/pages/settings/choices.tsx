// The settings that are one choice: the screensaver, the rinse, the decaf hour and the language.

import { formatMl } from "@i18n/strings.js";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas } from "@/api/client";
import { ChoicePage, type Saved } from "@/components/choice";
import { Unread } from "@/components/list";
import { Page } from "@/components/page";
import type { SettingsProps } from "@/pages/settings";
import { readSaver, type SaverMode, SETTINGS } from "@/pages/settings/reads";
import { languageName, useWords, type Word } from "@/words";

const NONE = "none";
const RINSES = [45, 60, 75] as const; // the hub's amounts, in ml
const FIRST_HOUR = 5; // the hub's earliest cut-off; one holds past midnight until then
const HOURS = Array.from({ length: 24 - FIRST_HOUR }, (_, at) => at + FIRST_HOUR);

export const SAVER_WORDS: Record<SaverMode, Word> = {
  both: "saver.both",
  bag: "saver.bag",
  examples: "saver.examples",
};
const SAVERS = Object.keys(SAVER_WORDS) as SaverMode[];

const outcome = (answer: Result<unknown>): Saved =>
  "data" in answer ? { saved: true } : { saved: false, error: answer.error };

/** An hour as a clock shows it, such as 16:00, or Never. */
export const hourWords = (hour: number | null, t: (word: Word) => string) =>
  hour === null ? t("decaf.off") : `${hour}:00`;

export function SaverPage({ profileId }: { profileId: string }) {
  const { t } = useWords();
  const { found, show, again } = useRead(readSaver);
  if (found && "error" in found) {
    return (
      <Page title={t("settings.saver")} back={SETTINGS}>
        <Unread error={found.error} onRetry={again} />
      </Page>
    );
  }
  return (
    <ChoicePage
      title={t("settings.saver")}
      back={SETTINGS}
      note={t("saver.note")}
      options={SAVERS.map((mode) => [mode, t(SAVER_WORDS[mode])] as const)}
      value={found?.data}
      done="saver.saved"
      save={async (mode) => {
        const answer = await ask(
          api.PUT("/api/v1/screensaver", {
            params: { header: FROM_IPHONE },
            body: { mode, profile_id: profileId },
          }),
        );
        if ("data" in answer) show(answer.data.mode);
        return outcome(answer);
      }}
    />
  );
}

type PersonProps = Pick<SettingsProps, "phone" | "onProfile">;

/** Keep the profile a change answered with, so every page shows it. */
function keep(answer: Result<Schemas["Profile"]>, onProfile: PersonProps["onProfile"]): Saved {
  if ("data" in answer) onProfile(answer.data);
  return outcome(answer);
}

export function RinsePage({ phone: { profile }, onProfile }: PersonProps) {
  const { lang, t } = useWords();
  return (
    <ChoicePage
      title={t("rinse.title")}
      back={SETTINGS}
      note={t("rinse.note")}
      options={[
        [NONE, t("rinse.off")],
        ...RINSES.map((ml) => [String(ml), formatMl(ml, lang)] as const),
      ]}
      value={String(profile.rinse_ml ?? NONE)}
      save={async (picked) =>
        keep(
          await ask(
            api.PUT("/api/v1/profiles/{profile_id}/filter-rinse", {
              params: { path: { profile_id: profile.id }, header: FROM_IPHONE },
              body: { ml: RINSES.find((ml) => String(ml) === picked) ?? null },
            }),
          ),
          onProfile,
        )
      }
    />
  );
}

export function DecafPage({ phone: { profile }, onProfile }: PersonProps) {
  const { t } = useWords();
  return (
    <ChoicePage
      title={t("decaf.label")}
      back={SETTINGS}
      note={t("decaf.note")}
      grid
      options={[
        [NONE, t("decaf.off")],
        ...HOURS.map((hour) => [String(hour), hourWords(hour, t)] as const),
      ]}
      value={String(profile.caffeine_cut_off_hour ?? NONE)}
      save={async (picked) =>
        keep(
          await ask(
            api.PUT("/api/v1/profiles/{profile_id}/caffeine-cut-off", {
              params: { path: { profile_id: profile.id }, header: FROM_IPHONE },
              body: { hour: picked === NONE ? null : Number(picked) },
            }),
          ),
          onProfile,
        )
      }
    />
  );
}

export function LanguagePage() {
  const { lang, t, setLanguage } = useWords();
  return (
    <ChoicePage
      title={t("settings.language")}
      back={SETTINGS}
      note={t("settings.language_note")}
      options={[
        ["en", languageName("en")],
        ["ar", languageName("ar")],
      ]}
      value={lang}
      failed="language.not_saved"
      save={async (language) =>
        (await setLanguage(language)) ? { saved: true } : { saved: false, error: null }
      }
    />
  );
}
