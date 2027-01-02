// Where the app is, kept in the address: #recipes is a tab, #machine/settings a page in one.
//
// Every move is a plain link, so the browser's own history makes the back gesture work.

import { useCallback, useState, useSyncExternalStore } from "react";

export const TABS = ["brew", "recipes", "gahwaji", "cups", "machine"] as const;
export type Tab = (typeof TABS)[number];

// Mark the place in the history where the app opened: what is before it isn't the app's.
globalThis.history.replaceState({ opened: true }, "");

function subscribe(changed: () => void) {
  globalThis.addEventListener("hashchange", changed);
  return () => globalThis.removeEventListener("hashchange", changed);
}

/** The tab, and the page inside it ("" for the tab itself). An unknown tab is Brew. */
export function useRoute(): { tab: Tab; page: string } {
  const hash = useSyncExternalStore(subscribe, () => globalThis.location.hash);
  const [name = "", ...rest] = hash.slice(1).split("/");
  const tab = TABS.find((one) => one === name);
  return tab ? { tab, page: rest.join("/") } : { tab: "brew", page: "" };
}

/** What a page's Back button does: the same as the back gesture, but it never leaves the app. */
export function goBack(to: string) {
  const { state } = globalThis.history as { state: { opened?: boolean } | null };
  if (!state?.opened) return globalThis.history.back();
  return replaceWith(to);
}

/** Show another page in this one's place, so Back doesn't lead here again. */
export function replaceWith(to: string) {
  // Keep the mark of where the app opened: the page this leads to may have a Back button too.
  globalThis.history.replaceState(globalThis.history.state, "", `#${to}`);
  globalThis.dispatchEvent(new HashChangeEvent("hashchange"));
}

const kept = new Map<string, unknown>();
let entries = 0;

/** This place in the history and the page shown there, as a page may take another's place. */
function here(): string {
  const state = globalThis.history.state as { entry?: string } | null;
  const entry = state?.entry ?? `${performance.now()}-${(entries += 1)}`;
  if (!state?.entry) globalThis.history.replaceState({ ...state, entry }, "");
  return `${entry} ${globalThis.location.hash}`;
}

/** What was typed or tapped on a page, there again when the person comes back to it. */
export function useKept<T>(): [T | undefined, (value: T) => void] {
  const [place] = useState(here);
  const [value, setValue] = useState(() => kept.get(place) as T | undefined);
  const keep = useCallback(
    (next: T) => {
      kept.set(place, next);
      setValue(next);
    },
    [place],
  );
  return [value, keep];
}

/** Forget what was kept on a page, as it isn't so any more. */
export function forgetKept(page: string) {
  for (const place of kept.keys()) if (place.endsWith(` #${page}`)) kept.delete(place);
}
