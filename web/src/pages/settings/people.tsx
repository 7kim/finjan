// People, phones and xBloom: each person's name and xBloom login, on the owner's phone only,
// and signing this phone out, on everyone's.

import { type SubmitEvent, useState } from "react";

import { formatClock, formatDay } from "@i18n/strings.js";

import { ask, type Result, useRead } from "@/api/ask";
import { api, FROM_IPHONE, type Schemas, waitUpTo } from "@/api/client";
import { Card, Group, Note, Outcome, RowLink, SmallHeading, Unread } from "@/components/list";
import { Page } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { SettingsProps } from "@/pages/settings";
import { readSetup, SETTINGS } from "@/pages/settings/reads";
import { useProblem, useWords } from "@/words";

const PEOPLE = `${SETTINGS}/people`;
const SYNC_MS = 60_000; // a new login is tried with a whole recipe sync

export function PeoplePage({ phone, onSignOut }: SettingsProps) {
  const { lang, t } = useWords();
  const { admin, name } = phone.profile;
  return (
    <Page title={t(admin ? "settings.people" : "app.this_phone")} back={SETTINGS}>
      {admin && <People />}
      {admin && <SmallHeading>{t("app.this_phone")}</SmallHeading>}
      <Note>{t("app.phone_note", { name, day: formatDay(phone.phone.signed_in_at, lang) })}</Note>
      <SignOut onSignOut={onSignOut} />
    </Page>
  );
}

function People() {
  const { t } = useWords();
  const { found, again } = useRead(readSetup);
  if (!found) return <Note>{t("settings.opening")}</Note>;
  if ("error" in found) return <Unread error={found.error} onRetry={again} />;
  return (
    <Group title={t("setup.account")}>
      {found.data.profiles.map(({ id, name, connected }) => (
        <RowLink
          key={id}
          to={`${PEOPLE}/${id}`}
          name={name}
          value={t(connected ? "setup.configured" : "setup.not_configured")}
        />
      ))}
    </Group>
  );
}

export function PersonPage({ id, phone, onProfile }: SettingsProps & { id: string }) {
  const { t } = useWords();
  const { found, show, again } = useRead(readSetup);
  const person = found && "data" in found ? found.data.profiles.find((one) => one.id === id) : undefined;

  function keep(changed: Schemas["SetupProfile"]) {
    if (!found || !("data" in found)) return;
    show({ profiles: found.data.profiles.map((one) => (one.id === id ? changed : one)) });
    if (id === phone.profile.id) onProfile({ ...phone.profile, name: changed.name });
  }

  return (
    <Page title={person?.name ?? t("setup.profile")} back={PEOPLE} note={found ? "" : t("settings.opening")}>
      {found && "error" in found && <Unread error={found.error} onRetry={again} />}
      {person && (
        <>
          <NameForm person={person} onSaved={keep} />
          <AccountForm person={person} onSaved={keep} />
        </>
      )}
    </Page>
  );
}

interface FormProps {
  person: Schemas["SetupProfile"];
  onSaved: (person: Schemas["SetupProfile"]) => void;
}

/** One form's change: while it runs, and what became of it. */
function useChange(onSaved: FormProps["onSaved"]) {
  const { t } = useWords();
  const problem = useProblem();
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<{ good: boolean; words: string }>();
  async function run(call: Promise<Result<Schemas["SetupProfile"]>>): Promise<boolean> {
    setBusy(true);
    setOutcome({ good: true, words: t("setup.saving") });
    const answer = await call;
    const good = "data" in answer;
    if (good) onSaved(answer.data);
    // The hub's own words say what is wrong with a name or a login.
    const words = good
      ? t("setup.saved")
      : answer.error?.code === "owner_setup_invalid"
        ? answer.error.message
        : problem(answer.error, "settings.no_answer");
    setOutcome({ good, words });
    setBusy(false);
    return good;
  }
  const line = outcome && (
    <Outcome good={outcome.good}>
      <bdi>{outcome.words}</bdi>
    </Outcome>
  );
  return { busy, run, line };
}

function NameForm({ person, onSaved }: FormProps) {
  const { t } = useWords();
  const [name, setName] = useState(person.name);
  const { busy, run, line } = useChange(onSaved);
  const typed = name.trim();

  function save(event: SubmitEvent) {
    event.preventDefault();
    if (busy || !typed) return;
    void run(
      ask(
        api.PUT("/api/v1/phone/setup/{profile_id}/name", {
          params: { path: { profile_id: person.id }, header: FROM_IPHONE },
          body: { name: typed },
        }),
      ),
    );
  }

  return (
    <form noValidate autoComplete="off" onSubmit={save} className="contents">
      <Card>
        <label htmlFor="name" className="text-[15px] font-medium text-muted-foreground">
          {t("setup.name")}
        </label>
        <Input
          id="name"
          dir="auto"
          maxLength={64}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <Button type="submit" variant="outline" disabled={busy || !typed || typed === person.name}>
          {t("setup.save_name")}
        </Button>
        {line}
      </Card>
    </form>
  );
}

function AccountForm({ person, onSaved }: FormProps) {
  const { lang, t } = useWords();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, run, line } = useChange(onSaved);
  const synced = person.last_success_at;

  async function save(event: SubmitEvent) {
    event.preventDefault();
    if (busy || !email.trim() || !password) return;
    setPassword("");
    const saved = await run(
      ask(
        api.PUT("/api/v1/phone/setup/{profile_id}/xbloom", {
          params: { path: { profile_id: person.id }, header: FROM_IPHONE },
          body: { email: email.trim(), password },
          fetch: waitUpTo(SYNC_MS),
        }),
      ),
    );
    if (saved) setEmail("");
  }

  return (
    <form noValidate autoComplete="off" onSubmit={(event) => void save(event)} className="contents">
      <Card>
        <h2 className="font-medium">{t("setup.account")}</h2>
        <Note>
          {t(person.connected ? "setup.configured" : "setup.not_configured")}
          {" · "}
          {synced
            ? t("setup.last_sync", { time: `${formatDay(synced, lang)}, ${formatClock(synced)}` })
            : t("setup.no_sync")}
        </Note>
        {person.sync_error && (
          <Outcome good={false}>
            <bdi>{t("setup.sync_failed", { reason: person.sync_error })}</bdi>
          </Outcome>
        )}
        <label htmlFor="email" className="text-[15px] font-medium text-muted-foreground">
          {t("setup.email")}
        </label>
        <Input
          id="email"
          type="email"
          dir="ltr"
          maxLength={254}
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <label htmlFor="password" className="text-[15px] font-medium text-muted-foreground">
          {t("setup.password")}
        </label>
        <Input
          id="password"
          type="password"
          dir="ltr"
          maxLength={1024}
          autoComplete="new-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <Button type="submit" disabled={busy || !email.trim() || !password}>
          {t("setup.save_account")}
        </Button>
        {line}
      </Card>
    </form>
  );
}

/** Signing out takes a second tap: getting back in needs a new code from the Pi. */
function SignOut({ onSignOut }: Pick<SettingsProps, "onSignOut">) {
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
