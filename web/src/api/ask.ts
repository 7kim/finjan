// Asking the hub from a page: one answer to show, whatever went wrong.

import { useCallback, useEffect, useRef, useState } from "react";

import type { HubError } from "@/api/client";

/** What the hub sent, or why it didn't: its own error, or null when it gave no answer. */
export type Result<T> = { data: T } | { error: HubError | null };

/** Told when the hub no longer knows this phone, such as after it was removed on the Pi. */
export const SIGNED_OUT = "finjan-signed-out";

interface Answer<T> {
  data?: T;
  error?: { error: HubError };
}

/** One call to the hub. It never throws. */
export async function ask<T>(call: Promise<Answer<T>>): Promise<Result<T>> {
  try {
    const { data, error } = await call;
    if (error === undefined) return { data: data as T };
    if (error.error.code === "phone_not_signed_in") globalThis.dispatchEvent(new Event(SIGNED_OUT));
    return { error: error.error };
  } catch {
    return { error: null };
  }
}

interface Read<T> {
  /** The newest answer, or undefined until the first is here. */
  found: Result<T> | undefined;
  /** Show what a change answered, with no new read. */
  show: (data: T) => void;
  /** Read it again. It is done once the answer shows. */
  again: () => Promise<void>;
}

/** Read something from the hub when a page opens. Keep `read` the same between renders. */
export function useRead<T>(read: () => Promise<Result<T>>): Read<T> {
  const [found, setFound] = useState<Result<T>>();
  const newest = useRef(0);
  // What to read now: `again` kept from an earlier render reads this too.
  const wanted = useRef(read);
  const load = useCallback(async () => {
    const mine = ++newest.current;
    const answer = await wanted.current();
    // A change since, or a newer read, has the last word.
    if (mine === newest.current) setFound(answer);
  }, []);
  const again = load;
  const show = useCallback((data: T) => {
    newest.current += 1;
    setFound({ data });
  }, []);
  useEffect(() => {
    wanted.current = read;
    void again();
    return () => void (newest.current += 1);
  }, [read, again]);
  return { found, show, again };
}
