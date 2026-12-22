import { expect } from '@playwright/test';
import type { Page } from '@playwright/test';

/** Credentials come from E2E_USERNAME / E2E_PASSWORD (see tests/e2e/README.md). */
export function credentials(): { username: string; password: string } {
  const username = process.env.E2E_USERNAME ?? process.env.PVC_FO_UI_USERNAME ?? '';
  const password = process.env.E2E_PASSWORD ?? process.env.PVC_FO_UI_PASSWORD ?? '';
  if (!username || !password) {
    throw new Error(
      'Set E2E_USERNAME and E2E_PASSWORD (or PVC_FO_UI_USERNAME / PVC_FO_UI_PASSWORD) before running the E2E suite.',
    );
  }
  return { username, password };
}

/**
 * Opens the app and signs in through the UI when the login screen is shown.
 * Waits for the Overview screen so callers can navigate on immediately.
 */
export async function signIn(page: Page): Promise<void> {
  const { username, password } = credentials();
  await page.goto('/', { waitUntil: 'domcontentloaded' });

  const unlock = page.getByRole('button', { name: /Unlock vault/i });
  const overviewHeading = page.getByRole('heading', { level: 1, name: /Your financial position/i });
  // The app boots asynchronously before showing either the login form or the shell.
  await Promise.race([
    unlock.waitFor({ state: 'visible', timeout: 20_000 }).catch(() => undefined),
    overviewHeading.waitFor({ state: 'visible', timeout: 20_000 }).catch(() => undefined),
  ]);

  if (await unlock.isVisible().catch(() => false)) {
    await page.locator('input[name="username"]').fill(username);
    await page.locator('input[name="password"]').fill(password);
    await unlock.click();
    try {
      await page.waitForFunction(() => window.location.hash.startsWith('#/overview'), null, { timeout: 25_000 });
    } catch (error) {
      const alert = await page.locator('.alert-danger').first().innerText().catch(() => '');
      if (alert) throw new Error(`Login failed: ${alert.replace(/\s+/g, ' ').trim()}`);
      throw error;
    }
  }
  await expect(page.getByRole('heading', { level: 1, name: /Your financial position/i })).toBeVisible({ timeout: 25_000 });
}

/** Clicks the primary navigation entry (sidebar on desktop, horizontal nav on mobile). */
export async function openScreen(page: Page, path: string): Promise<void> {
  const desktop = await page.locator('.sidebar').isVisible().catch(() => false);
  const nav = page.locator(desktop ? '.side-nav' : '.mobile-nav');
  await nav.locator(`a[href="#/${path}"]`).first().click();
  await page.waitForFunction((expected) => window.location.hash.startsWith(`#/${expected}`), path, {
    timeout: 10_000,
  });
}

/** Asserts the document does not scroll horizontally (tables may scroll inside their wrappers). */
export async function expectNoHorizontalOverflow(page: Page): Promise<void> {
  const result = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    scroll: document.documentElement.scrollWidth,
  }));
  expect(
    result.scroll,
    `page scrollWidth ${result.scroll}px exceeds viewport ${result.viewport}px`,
  ).toBeLessThanOrEqual(result.viewport + 1);
}
