// The hub's API v1, typed from docs/api/openapi.json: `npm run api` writes schema.d.ts.

import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];
export type HubError = Schemas["ErrorBody"];

/** Sent with every change, so the activity log knows it came from a phone. The types ask for it. */
export const FROM_IPHONE = { "Finjan-Surface": "iphone" } as const;

/** How long the app waits for an answer, in ms. With Tailscale off, none ever comes. */
const TIMEOUT_MS = 10_000;

/** Each call gives `data` or `error`, and throws when the hub couldn't be reached. */
export const api = createClient<paths>({
  baseUrl: globalThis.location.origin,
  cache: "no-store",
  fetch: (request) => globalThis.fetch(request, { signal: AbortSignal.timeout(TIMEOUT_MS) }),
});
