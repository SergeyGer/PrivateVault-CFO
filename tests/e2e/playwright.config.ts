import { defineConfig, devices } from '@playwright/test';

/**
 * E2E tests target the REAL app served by the FastAPI backend. They are not
 * wired to the dev mock (see apps/web/mock/README.md for mock preview). Start
 * the backend and the built UI, then:
 *
 *   E2E_BASE_URL=http://127.0.0.1:8000 E2E_USERNAME=... E2E_PASSWORD=... npm test
 */
const baseURL = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:8000';

export default defineConfig({
  testDir: './specs',
  outputDir: './test-results',
  timeout: 75_000,
  expect: { timeout: 12_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { outputFolder: 'playwright-report', open: 'never' }]],
  use: {
    baseURL,
    headless: true,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'off',
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
    locale: 'en-GB',
    timezoneId: 'Europe/Berlin',
    ignoreHTTPSErrors: false,
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } },
    },
  ],
});
