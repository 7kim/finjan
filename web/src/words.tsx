// The words on the screen: today's one catalog (decision 0029), in the app's language.

import { createContext, type ReactNode, use, useCallback, useLayoutEffect, useMemo } from "react";

import { applyLanguage, hubText, otherLanguage, type STRINGS, t as text } from "@i18n/strings.js";

import type { HubError } from "@/api/client";

/** A key of the catalog. One that isn't in it fails the type check. */
export type Word = keyof (typeof STRINGS)["en"];
export type Language = keyof typeof STRINGS;

interface Words {
  lang: Language;
  t: (word: Word, params?: Record<string, string | number>) => string;
  /** Show the app in this language, and keep it for this phone's person. False if it wasn't kept. */
  setLanguage: (language: Language) => Promise<boolean>;
}

const WordsContext = createContext<Words | null>(null);

export function useWords(): Words {
  const words = use(WordsContext);
  if (words === null) throw new Error("useWords is used outside <WordsProvider>");
  return words;
}

/** A language's own name, in that language: what the other one's switch says. */
export const languageName = (lang: Language) => text(otherLanguage(lang), "language.switch");

/** What went wrong, in words: the hub's own error, or `silent` when it gave no answer. */
export function useProblem() {
  const { lang, t } = useWords();
  return useCallback(
    (error: HubError | null, silent: Word = "app.unreachable") =>
      error ? hubText(lang, `hub.${error.code}`, error.message) : t(silent),
    [lang, t],
  );
}

type Props = Omit<Words, "t"> & { children: ReactNode };

export function WordsProvider({ lang, setLanguage, children }: Props) {
  // The page's language, direction and title.
  useLayoutEffect(() => void applyLanguage(document, lang), [lang]);
  const words = useMemo<Words>(
    () => ({ lang, setLanguage, t: (word, params) => text(lang, word, params) }),
    [lang, setLanguage],
  );
  return <WordsContext value={words}>{children}</WordsContext>;
}

/** The phone's own language before it signs in: Arabic or English, else English. */
export function phoneLanguage(languages: readonly string[]): Language {
  for (const tag of languages) {
    const base = tag.toLowerCase().split("-")[0];
    if (base === "ar" || base === "en") return base;
  }
  return "en";
}
