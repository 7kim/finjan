import { once } from "node:events";
import { type AddressInfo, createServer } from "node:net";

import { defineConfig, devices } from "@playwright/test";

/** A port nothing uses, so runs in two worktrees at once don't share a hub. */
async function freePort(): Promise<string> {
  const server = createServer().listen(0, "127.0.0.1");
  await once(server, "listening");
  const { port } = server.address() as AddressInfo;
  server.close();
  await once(server, "close");
  return String(port);
}

// Each worker reads this file again, and gets the run's port from the environment.
const PORT = (process.env["PHONE_HUB_PORT"] ??= await freePort());

export default defineConfig({
  testDir: "tests/browser",
  // One hub, and it has one sign-in code open at a time.
  workers: 1,
  forbidOnly: Boolean(process.env["CI"]),
  reporter: "list",
  use: { ...devices["iPhone 15"], baseURL: `http://127.0.0.1:${PORT}`, locale: "en-GB" },
  // WebKit is the browser an iPhone has. Playwright has it ready only for Debian, Ubuntu, macOS
  // and Windows, so `make check` runs Chromium, which the Pi has, and CI runs both.
  projects: [
    { name: "chromium", use: { browserName: "chromium" } },
    { name: "webkit", use: { browserName: "webkit" } },
  ],
  webServer: {
    command: `uv run python -m tests.phone_hub ${PORT}`,
    cwd: "..",
    url: `http://127.0.0.1:${PORT}/api/v1/health`,
    reuseExistingServer: false,
  },
});
