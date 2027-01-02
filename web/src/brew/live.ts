// The running brew, as the hub streams it (decisions 0022 and 0036).

import { useEffect, useState } from "react";

import { STREAM_PATH } from "@i18n/live.js";

import type { Schemas } from "@/api/client";

export type LiveStatus = Schemas["LiveBrewStatus"];

export interface Live {
  /** The newest status, or undefined before the first. */
  status: LiveStatus | undefined;
  /** True while the phone can't hear the hub: what it last said may be old. */
  lost: boolean;
}

export function useLive(): Live {
  const [live, setLive] = useState<Live>({ status: undefined, lost: false });
  useEffect(() => {
    const source = new EventSource(STREAM_PATH);
    source.addEventListener("message", (event: MessageEvent<string>) => {
      const status = JSON.parse(event.data) as LiveStatus;
      setLive({ status, lost: false });
    });
    // The browser connects again by itself; the first event back is the status now.
    source.addEventListener("error", () => setLive((now) => ({ ...now, lost: true })));
    return () => source.close();
  }, []);
  return live;
}
