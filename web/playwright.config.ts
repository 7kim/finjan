import { defineConfig, devices } from "@playwright/test";

const PORT = 8255;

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
    reuseExistingServer: !process.env["CI"],
  },
});
