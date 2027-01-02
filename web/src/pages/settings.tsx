// Settings (#263): what is set, in four groups, and the page behind each line.

import { formatMl } from "@i18n/strings.js";

import { useRead } from "@/api/ask";
import type { Schemas } from "@/api/client";
import { Group, RowLink } from "@/components/list";
import { Page } from "@/components/page";
import { AiPage } from "@/pages/settings/ai";
import { DecafPage, hourWords, LanguagePage, RinsePage, SAVER_WORDS, SaverPage } from "@/pages/settings/choices";
import { ConnectPage } from "@/pages/settings/connect";
import { GuestMenuPage } from "@/pages/settings/guest-menu";
import { MemoryPage } from "@/pages/settings/memory";
import { PeoplePage, PersonPage } from "@/pages/settings/people";
import { AI_NAMES, readAi, readComputers, readGuestMenu, readNotes, readSaver, SETTINGS } from "@/pages/settings/reads";
import { languageName, useWords } from "@/words";

export interface SettingsProps {
  phone: Schemas["ThisPhone"];
  /** Keep what the hub saved of this person's profile. */
  onProfile: (changed: Partial<Schemas["Profile"]>) => void;
  onSignOut: () => Promise<void>;
}

/** The page at `#machine/settings/<at>`. One the app doesn't know, or not this person's, is Settings. */
export function SettingsPage({ at, ...props }: SettingsProps & { at: string }) {
  const { profile } = props.phone;
  const [name, id] = at.split("/");
  switch (name) {
    case "saver":
      return <SaverPage profileId={profile.id} />;
    case "rinse":
      return <RinsePage {...props} />;
    case "decaf":
      return <DecafPage {...props} />;
    case "memory":
      return <MemoryPage />;
    case "connect":
      return <ConnectPage />;
    case "language":
      return <LanguagePage />;
    case "people":
      return id && profile.admin ? <PersonPage id={id} {...props} /> : <PeoplePage {...props} />;
    case "guests":
      if (profile.admin) return <GuestMenuPage profileId={profile.id} />;
      break;
    case "ai":
      if (profile.admin) return <AiPage />;
  }
  return <Overview profile={profile} />;
}

/** What a read found, or undefined: a line with nothing read yet shows no value. */
function useFound<T>(read: Parameters<typeof useRead<T>>[0]): T | undefined {
  const { found } = useRead(read);
  return found && "data" in found ? found.data : undefined;
}

function Overview({ profile }: { profile: Schemas["Profile"] }) {
  const { lang, t } = useWords();
  const saver = useFound(readSaver);
  const notes = useFound(readNotes);
  const computers = useFound(readComputers);
  return (
    <Page title={t("settings.title")} back="machine">
      <Group title={t("settings.screen")}>
        <RowLink to={`${SETTINGS}/saver`} name={t("settings.saver")} value={saver && t(SAVER_WORDS[saver])} />
        {profile.admin && <GuestMenuLine />}
      </Group>
      {profile.keeps_data && (
        <Group title={t("settings.coffee")}>
          <RowLink to={`${SETTINGS}/rinse`} name={t("rinse.title")} value={profile.rinse_ml ? formatMl(profile.rinse_ml, lang) : t("rinse.off")} />
          <RowLink to={`${SETTINGS}/decaf`} name={t("decaf.label")} value={hourWords(profile.caffeine_cut_off_hour, t)} />
        </Group>
      )}
      <Group title={t("settings.gahwaji")}>
        <RowLink to={`${SETTINGS}/memory`} name={t("taste.title")} value={notes && t("settings.notes", { count: notes.notes.length })} />
        {profile.admin && <AiLine />}
        <RowLink to={`${SETTINGS}/connect`} name={t("connect.title")} value={computers?.phones.length ? t("settings.connected") : ""} />
      </Group>
      <Group title={t("settings.home")}>
        <RowLink to={`${SETTINGS}/language`} name={t("settings.language")} value={languageName(lang)} />
        <RowLink to={`${SETTINGS}/people`} name={t(profile.admin ? "settings.people" : "app.this_phone")} />
      </Group>
    </Page>
  );
}

// Lines only the owner has: the hub refuses these reads on anyone else's phone.

function GuestMenuLine() {
  const { t } = useWords();
  const menu = useFound(readGuestMenu);
  return (
    <RowLink
      to={`${SETTINGS}/guests`}
      name={t("pi.guest_settings")}
      value={menu ? t("settings.recipes", { count: menu.recipes.length }) : ""}
    />
  );
}

function AiLine() {
  const { t } = useWords();
  const setup = useFound(readAi);
  const used = setup?.connections.find((one) => one.in_use);
  return (
    <RowLink
      to={`${SETTINGS}/ai`}
      name={t("settings.ai")}
      value={used ? AI_NAMES[used.ai] : setup ? t("ai.no_key") : ""}
    />
  );
}
