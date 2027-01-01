// How long a call waits, and that its caller can stop it sooner.

import { afterEach, expect, test, vi } from "vitest";

import { api, waitUpTo } from "@/api/client";

const pause = (ms: number) => new Promise((done) => setTimeout(done, ms));
/** How a call ended: the name of its error, or undefined while it waits. */
function watch(call: Promise<unknown>) {
  const ended: { as?: string } = {};
  call.catch((error: Error) => (ended.as = error.name));
  return ended;
}

// A hub that never answers.
vi.stubGlobal("fetch", (_request: Request, { signal }: { signal: AbortSignal }) =>
  new Promise((_, reject) => {
    const stop = () => reject(signal.reason as Error);
    if (signal.aborted) stop();
    signal.addEventListener("abort", stop);
  }),
);
const limits = vi.spyOn(AbortSignal, "timeout");
afterEach(() => limits.mockClear());

test("a call waits 10 s, or as long as it asks for", async () => {
  watch(api.GET("/api/v1/phone"));
  const short = watch(api.GET("/api/v1/phone", { fetch: waitUpTo(30) }));
  const long = watch(api.GET("/api/v1/phone", { fetch: waitUpTo(20_000) }));
  await vi.waitFor(() => expect(short.as).toBe("TimeoutError"));
  expect(limits.mock.calls).toEqual([[10_000], [30], [20_000]]);
  expect(long.as).toBeUndefined();
});

test.each([{}, { fetch: waitUpTo(20_000) }])("its caller can stop it (%#)", async (own) => {
  const caller = new AbortController();
  const call = watch(api.GET("/api/v1/phone", { signal: caller.signal, ...own }));
  await pause(20);
  expect(call.as).toBeUndefined();
  caller.abort();
  await vi.waitFor(() => expect(call.as).toBe("AbortError"));
});
