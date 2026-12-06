import { defineConfig, devices } from "@playwright/test";

/**
 * Captures the README screenshots (not part of CI): `npx playwright test -c playwright.screenshots.config.ts`.
 * Needs the same running stack as the E2E tests. Images go to ../docs/screenshots.
 */
const PORT = Number(process.env.E2E_PORT ?? 3100);

export default defineConfig({
  testDir: "./screenshots",
  timeout: 180_000,
  reporter: "list",
  use: {
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    baseURL: `http://localhost:${PORT}`,
    launchOptions: process.env.PW_CHROMIUM_PATH ? { executablePath: process.env.PW_CHROMIUM_PATH } : {},
  },
  webServer: {
    command: `PORT=${PORT} HOSTNAME=localhost sh scripts/serve-standalone.sh`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
