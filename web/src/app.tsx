// The phone app (#255): who this phone belongs to, then the five tabs.

import { type ReactNode, useCallback, useEffect, useState } from "react";

import { api, FROM_IPHONE, type HubError, type Schemas } from "@/api/client";
import { Page, SettingsLink } from "@/components/page";
import { TabBar } from "@/components/tab-bar";
import { BrewPage } from "@/pages/brew";
import { ProblemPage } from "@/pages/problem";
import { SettingsPage } from "@/pages/settings";
import { SignInPage } from "@/pages/sign-in";
import { type Tab, useRoute } from "@/route";
import { phoneLanguage, useWords, WordsProvider } from "@/words";

type Session =
  | { at: "opening" }
  | { at: "signed-out" }
  | { at: "problem"; error: HubError | null }
  | { at: "signed-in"; phone: Schemas["ThisPhone"] };

async function readSession(): Promise<Session> {
  try {
    const { data, error } = await api.GET("/api/v1/phone");
    if (data) return { at: "signed-in", phone: data };
    if (error.error.code === "phone_not_signed_in") return { at: "signed-out" };
    return { at: "problem", error: error.error };
  } catch {
    return { at: "problem", error: null };
  }
}

export function App() {
  const [session, setSession] = useState<Session>({ at: "opening" });
  const [lang, setLang] = useState(() => phoneLanguage(navigator.languages));
  const [notSaved, setNotSaved] = useState(false);

  const enter = useCallback((next: Session) => {
    // A signed-in phone shows its person's language.
    if (next.at === "signed-in") setLang(next.phone.profile.language);
    setSession(next);
  }, []);
  useEffect(() => void readSession().then(enter), [enter]);

  // Back on the screen: the Pi may have signed this phone out, or today's app someone else in.
  // Any other answer, or none, changes nothing.
  useEffect(() => {
    if (session.at !== "signed-in") return;
    let closed = false;
    const shown = async () => {
      if (document.visibilityState !== "visible") return;
      const next = await readSession();
      if (closed) return;
      const other = next.at === "signed-in" && next.phone.phone.id !== session.phone.phone.id;
      if (next.at === "signed-out" || other) enter(next);
    };
    document.addEventListener("visibilitychange", shown);
    return () => {
      closed = true;
      document.removeEventListener("visibilitychange", shown);
    };
  }, [session, enter]);

  async function retry() {
    setSession({ at: "opening" });
    enter(await readSession());
  }

  // The screen changes at once; a signed-in phone also keeps it in its person's profile.
  async function switchLanguage() {
    const language = lang === "en" ? "ar" : "en";
    setLang(language);
    setNotSaved(false);
    if (session.at !== "signed-in") return;
    try {
      const { error } = await api.PUT("/api/v1/profiles/{profile_id}/language", {
        params: { path: { profile_id: session.phone.profile.id }, header: FROM_IPHONE },
        body: { language },
      });
      setNotSaved(error !== undefined);
    } catch {
      setNotSaved(true);
    }
  }

  async function signOut() {
    try {
      const { error } = await api.DELETE("/api/v1/phone", { params: { header: FROM_IPHONE } });
      if (error && error.error.code !== "phone_not_signed_in") {
        return enter({ at: "problem", error: error.error });
      }
      globalThis.location.replace("#brew");
      enter({ at: "signed-out" });
    } catch {
      enter({ at: "problem", error: null });
    }
  }

  let shown: ReactNode;
  switch (session.at) {
    case "opening":
      shown = <Opening />;
      break;
    case "signed-out":
      shown = (
        <SignInPage
          onSignedIn={(phone) => enter({ at: "signed-in", phone })}
          onProblem={(error) => enter({ at: "problem", error })}
        />
      );
      break;
    case "problem":
      shown = <ProblemPage error={session.error} onRetry={() => void retry()} />;
      break;
    case "signed-in":
      shown = <Tabs phone={session.phone} onSignOut={signOut} />;
  }
  return (
    <WordsProvider lang={lang} switchLanguage={() => void switchLanguage()} notSaved={notSaved}>
      <div className="flex h-dvh flex-col pt-[env(safe-area-inset-top)] pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)]">
        {shown}
      </div>
    </WordsProvider>
  );
}

function Opening() {
  const { t } = useWords();
  return <Page title={t("brand")} note={t("app.opening")} />;
}

interface TabsProps {
  phone: Schemas["ThisPhone"];
  onSignOut: () => Promise<void>;
}

function Tabs({ phone, onSignOut }: TabsProps) {
  const { tab, page } = useRoute();
  return (
    <>
      {page === "settings" ? (
        <SettingsPage phone={phone} onSignOut={onSignOut} />
      ) : tab === "brew" ? (
        <BrewPage name={phone.profile.name} />
      ) : (
        <EmptyPage key={tab} tab={tab} />
      )}
      <TabBar open={tab} />
    </>
  );
}

/** A tab until its own ticket: #257 Recipes, #259 Gahwaji, #260 My cups, #262 Machine. */
function EmptyPage({ tab }: { tab: Tab }) {
  const { t } = useWords();
  const gear = tab === "cups" || tab === "machine";
  return <Page title={t(`tab.${tab}`)} end={gear && <SettingsLink />} />;
}
