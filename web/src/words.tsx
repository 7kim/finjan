// The words on the screen: today's one catalog (decision 0029), in the app's language.

import { createContext, type ReactNode, use, useLayoutEffect, useMemo } from "react";

import { applyLanguage, type STRINGS, t as text } from "@i18n/strings.js";

/** A key of the catalog. One that isn't in it fails the type check. */
export type Word = keyof (typeof STRINGS)["en"];
export type Language = keyof typeof STRINGS;

interface Words {
  lang: Language;
  t: (word: Word, params?: Record<string, string | number>) => string;
  /** Show the app in the other language, and keep it for this phone's person. */
  switchLanguage: () => void;
  /** True when the hub couldn't keep the last switch. */
  notSaved: boolean;
}

const WordsContext = createContext<Words | null>(null);

export function useWords(): Words {
  const words = use(WordsContext);
  if (words === null) throw new Error("useWords is used outside <WordsProvider>");
  return words;
}

type Props = Omit<Words, "t"> & { children: ReactNode };

export function WordsProvider({ lang, switchLanguage, notSaved, children }: Props) {
  // The page's language, direction and title.
  useLayoutEffect(() => void applyLanguage(document, lang), [lang]);
  const words = useMemo<Words>(
    () => ({ lang, switchLanguage, notSaved, t: (word, params) => text(lang, word, params) }),
    [lang, switchLanguage, notSaved],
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
