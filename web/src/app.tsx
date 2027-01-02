// The phone app (#255): who this phone belongs to, then the five tabs.

import { type ReactNode, useCallback, useEffect, useState } from "react";

import { ask, SIGNED_OUT } from "@/api/ask";
import { api, FROM_IPHONE, type HubError, type Schemas } from "@/api/client";
import { BrewProvider } from "@/brew/brew";
import { ChatProvider } from "@/chat/chat";
import { Page, SettingsLink } from "@/components/page";
import { TabBar } from "@/components/tab-bar";
import { BrewPage } from "@/pages/brew";
import { GahwajiPage } from "@/pages/gahwaji";
import { ProblemPage } from "@/pages/problem";
import { RecipesPage } from "@/pages/recipes";
import { SettingsPage } from "@/pages/settings";
import { SignInPage } from "@/pages/sign-in";
import { forgetAll, type Tab, useRoute } from "@/route";
import { type Language, phoneLanguage, useWords, WordsProvider } from "@/words";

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

  const enter = useCallback((next: Session) => {
    // A signed-in phone shows its person's language.
    if (next.at === "signed-in") setLang(next.phone.profile.language);
    if (next.at === "signed-out") forgetAll(); // the next person may be someone else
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
      if (other) forgetAll(); // what was typed here was someone else's
      if (next.at === "signed-out" || other) enter(next);
      // Today's app or the Pi may have changed this person's settings.
      else if (next.at === "signed-in") setSession(next);
    };
    document.addEventListener("visibilitychange", shown);
    return () => {
      closed = true;
      document.removeEventListener("visibilitychange", shown);
    };
  }, [session, enter]);

  // The hub told a page that it doesn't know this phone any more.
  useEffect(() => {
    const signedOut = () => enter({ at: "signed-out" });
    globalThis.addEventListener(SIGNED_OUT, signedOut);
    return () => globalThis.removeEventListener(SIGNED_OUT, signedOut);
  }, [enter]);

  async function retry() {
    setSession({ at: "opening" });
    enter(await readSession());
  }

  const profileId = session.at === "signed-in" ? session.phone.profile.id : null;
  const keepProfile = useCallback((changed: Partial<Schemas["Profile"]>) => {
    setSession((now) =>
      now.at === "signed-in"
        ? { ...now, phone: { ...now.phone, profile: { ...now.phone.profile, ...changed } } }
        : now,
    );
  }, []);

  const keepUsual = useCallback((usual: Schemas["ThisPhone"]["usual"]) => {
    setSession((now) =>
      now.at === "signed-in"
        ? {
            ...now,
            phone: {
              ...now.phone,
              usual,
              profile: { ...now.phone.profile, usual_recipe_id: usual?.id ?? null },
            },
          }
        : now,
    );
  }, []);

  // The screen changes at once; a signed-in phone also keeps it in its person's profile.
  const setLanguage = useCallback(
    async (language: Language) => {
      setLang(language);
      if (profileId === null) return true;
      const answer = await ask(
        api.PUT("/api/v1/profiles/{profile_id}/language", {
          params: { path: { profile_id: profileId }, header: FROM_IPHONE },
          body: { language },
        }),
      );
      if ("data" in answer) keepProfile(answer.data);
      return "data" in answer;
    },
    [profileId, keepProfile],
  );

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
      shown = (
        // Another phone's sign-in starts afresh: a brew belongs to the person who asked for it.
        <BrewProvider key={session.phone.phone.id}>
          <ChatProvider>
            <Tabs
              phone={session.phone}
              onProfile={keepProfile}
              onUsual={keepUsual}
              onSignOut={signOut}
            />
          </ChatProvider>
        </BrewProvider>
      );
  }
  return (
    <WordsProvider lang={lang} setLanguage={setLanguage}>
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
  onProfile: (changed: Partial<Schemas["Profile"]>) => void;
  onUsual: (usual: Schemas["ThisPhone"]["usual"]) => void;
  onSignOut: () => Promise<void>;
}

function Tabs({ phone, onProfile, onUsual, onSignOut }: TabsProps) {
  const { tab, page } = useRoute();
  const [name, ...rest] = page.split("/");
  return (
    <>
      {name === "settings" ? (
        <SettingsPage
          key={page}
          at={rest.join("/")}
          phone={phone}
          onProfile={onProfile}
          onSignOut={onSignOut}
        />
      ) : tab === "brew" ? (
        <BrewPage key={page} at={page} phone={phone} />
      ) : tab === "recipes" ? (
        <RecipesPage key={page} at={page} phone={phone} onProfile={onProfile} onUsual={onUsual} />
      ) : tab === "gahwaji" ? (
        <GahwajiPage key={page} at={page} phone={phone} />
      ) : (
        <EmptyPage key={tab} tab={tab} />
      )}
      <TabBar open={tab} />
    </>
  );
}

/** A tab until its own ticket: #260 My cups, #262 Machine. */
function EmptyPage({ tab }: { tab: Tab }) {
  const { t } = useWords();
  return <Page title={t(`tab.${tab}`)} end={<SettingsLink />} />;
}
