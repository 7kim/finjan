// What Settings reads from the hub, for its own lines and for the page behind each.

import { ask, type Result } from "@/api/ask";
import { api, type Schemas } from "@/api/client";

/** The address of Settings. Its pages are one step further. */
export const SETTINGS = "machine/settings";

export const AI_NAMES: Record<Schemas["AiConnection"]["ai"], string> = { gemini: "Gemini", claude: "Claude" };

export type SaverMode = Schemas["ScreensaverMode"];

export async function readSaver(): Promise<Result<SaverMode>> {
  const answer = await ask(api.GET("/api/v1/idle"));
  return "data" in answer ? { data: answer.data.screensaver.mode } : answer;
}

export const readNotes = () => ask(api.GET("/api/v1/phone/taste-notes"));
export const readComputers = () => ask(api.GET("/api/v1/phone/computers"));
export const readGuestMenu = () => ask(api.GET("/api/v1/guest/menu"));
export const readAi = () => ask(api.GET("/api/v1/phone/ai"));
export const readSetup = () => ask(api.GET("/api/v1/phone/setup"));
