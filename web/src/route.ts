// Where the app is, kept in the address: #recipes is a tab, #machine/settings a page in one.
//
// Every move is a plain link, so the browser's own history makes the back gesture work.

import { useSyncExternalStore } from "react";

export const TABS = ["brew", "recipes", "gahwaji", "cups", "machine"] as const;
export type Tab = (typeof TABS)[number];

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

/** What a page's Back button does: the same as the back gesture. */
export function goBack(tab: Tab) {
  if (globalThis.history.length > 1) globalThis.history.back();
  else globalThis.location.replace(`#${tab}`);
}
