// The Brew tab: the greeting and the machine's state. Brewing from it is #256.

import { useEffect, useState } from "react";

import { queueLine } from "@i18n/strings.js";

import { api, type Schemas } from "@/api/client";
import { Page, SettingsLink } from "@/components/page";
import { useWords } from "@/words";

/** How often the machine and the queue are read again while the app is on screen, in ms. */
const STATUS_MS = 3000;

interface Status {
  machine: Schemas["MachineState"] | null;
  queue: Schemas["BrewQueueState"] | null;
}

async function readStatus(): Promise<Status> {
  try {
    const [machine, queue] = await Promise.all([api.GET("/api/v1/machine"), api.GET("/api/v1/queue")]);
    return { machine: machine.data ?? null, queue: queue.data ?? null };
  } catch {
    return { machine: null, queue: null };
  }
}

/** The machine and its queue, or undefined until they are first read. */
function useStatus(): Status | undefined {
  const [status, setStatus] = useState<Status>();
  useEffect(() => {
    let timer: number | undefined;
    let closed = false;
    async function read() {
      clearTimeout(timer);
      const found = await readStatus();
      if (closed) return;
      setStatus(found);
      clearTimeout(timer);
      if (document.visibilityState === "visible") timer = window.setTimeout(read, STATUS_MS);
    }
    const shown = () => {
      if (document.visibilityState === "visible") void read();
    };
    void read();
    document.addEventListener("visibilitychange", shown);
    return () => {
      closed = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", shown);
    };
  }, []);
  return status;
}

function useMachineLine(): string {
  const { lang, t } = useWords();
  const status = useStatus();
  if (status === undefined) return t("machine.checking");
  const { machine, queue } = status;
  if (machine === null) return t("app.machine_unread");
  // Whose brew it is, and who waits (#33).
  if (machine.busy || queue?.busy) return queueLine(queue, lang) ?? t("busy.brewing");
  if (machine.connected) return t("busy.free");
  switch (machine.link) {
    case "connecting":
      return t("link.connecting");
    case "held_elsewhere":
    case "not_found":
    case "failed":
      return t("link.unreachable");
    default:
      return t("link.disconnected");
  }
}

export function BrewPage({ name }: { name: string }) {
  const { t } = useWords();
  return <Page title={t("app.hello", { name })} note={useMachineLine()} end={<SettingsLink />} />;
}
