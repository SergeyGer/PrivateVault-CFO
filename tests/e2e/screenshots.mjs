import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/**
 * Capture desktop + mobile screenshots of the PrivateVault CFO cockpit.
 * Defaults target the DEV-ONLY mock (http://127.0.0.1:8010, demo/vault-demo).
 * Override with SHOT_BASE_URL, SHOT_USERNAME, SHOT_PASSWORD, SHOT_OUT.
 */
const HERE = path.dirname(fileURLToPath(import.meta.url));
const BASE = process.env.SHOT_BASE_URL ?? 'http://127.0.0.1:8010';
const USERNAME = process.env.SHOT_USERNAME ?? process.env.E2E_USERNAME ?? 'demo';
const PASSWORD = process.env.SHOT_PASSWORD ?? process.env.E2E_PASSWORD ?? 'vault-demo';
const OUT = path.resolve(process.env.SHOT_OUT ?? path.join(HERE, '..', '..', 'docs', 'screenshots'));
fs.mkdirSync(OUT, { recursive: true });

const consoleErrors = [];

async function login(page) {
  await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded' });
  const unlock = page.getByRole('button', { name: /Unlock vault/i });
  await unlock.waitFor({ state: 'visible', timeout: 15_000 }).catch(() => {});
  const needsLogin = await unlock.isVisible().catch(() => false);
  if (needsLogin) {
    await page.locator('input[name="username"]').fill(USERNAME);
    await page.locator('input[name="password"]').fill(PASSWORD);
    await page.getByRole('button', { name: /Unlock vault/i }).click();
  }
  await page.getByRole('heading', { level: 1, name: /Your financial position/i }).waitFor({ timeout: 20_000 });
  // Keep the real skip link out of full-page captures; it is off-canvas for users.
  await page.addStyleTag({ content: '.skip-link{display:none !important}' });
}

async function shot(page, name, options = {}) {
  const file = path.join(OUT, `${name}.png`);
  // Keep horizontal table scroll at the start so full-page captures show the first columns.
  await page.evaluate(() => {
    document.querySelectorAll('.rows-wrap').forEach((node) => {
      node.scrollLeft = 0;
    });
    window.scrollTo(0, 0);
  });
  await page.waitForTimeout(160);
  await page.screenshot({ path: file, fullPage: options.fullPage ?? true, animations: 'disabled' });
  console.log(`[shot] ${name}.png`);
  return file;
}

async function gotoHash(page, hash) {
  await page.goto(`${BASE}/#/${hash}`, { waitUntil: 'domcontentloaded' });
}

async function openDocuments(page) {
  await gotoHash(page, 'documents');
  await page.getByRole('heading', { level: 1, name: /Import, reconcile, approve/i }).waitFor();
  await page.locator('.docs-main').getByRole('heading', { name: /nordbank-giro-2026-11\.pdf/i }).waitFor({ timeout: 15_000 });
  await page.waitForFunction(() => {
    const img = document.querySelector('.source-image');
    return img && img.complete && img.naturalWidth > 0;
  }, null, { timeout: 15_000 }).catch(() => {});
  // Trigger the evidence action programmatically: this keeps the rows table at
  // its leftmost scroll position for the capture while exercising the same UI.
  await page.evaluate(() => {
    const button = document.querySelector('.doc-rows-table button[aria-label^="View evidence"]');
    if (button instanceof HTMLElement) button.click();
  });
  await page.waitForTimeout(450);
}

async function runAdvisorHybrid(page) {
  await gotoHash(page, 'advisor');
  await page.getByRole('heading', { level: 1, name: /Advice that shows its working/i }).waitFor();
  await page.locator('.intent-grid .choice-card', { hasText: 'Goal feasibility' }).click();
  await page.locator('.mode-card', { hasText: 'Strict Hybrid' }).click();
  await page.getByRole('button', { name: /Preview disclosure/i }).click();
  await page.getByRole('heading', { name: /What would leave this machine/i }).waitFor({ timeout: 20_000 });
  await page.getByRole('button', { name: /Allow & run/i }).waitFor();
  await page.waitForTimeout(300);
}

async function runLocalScenario(page) {
  await gotoHash(page, 'scenario');
  await page.getByRole('heading', { level: 1, name: /Stress-test the plan/i }).waitFor();
  await page.getByRole('button', { name: /Load golden preset/i }).click();
  await page.getByRole('button', { name: /Run stress test/i }).click();
  await page.getByText('All metrics side by side').waitFor({ timeout: 20_000 });
  await page.getByText('Cash stays positive through the horizon').waitFor();
  await page.waitForTimeout(250);
}

async function openPrivacy(page, preferRejected = false) {
  await gotoHash(page, 'privacy');
  await page.getByRole('heading', { level: 1, name: /Nothing leaves without a decision/i }).waitFor();
  await page.locator('.decision-list .decision-item').first().waitFor({ timeout: 20_000 });
  if (preferRejected) {
    const rejected = page.locator('.chip-row .chip', { hasText: 'Rejected' });
    if (await rejected.count()) await rejected.first().click();
    await page.waitForTimeout(200);
  }
  await page.locator('.decision-list .decision-item').first().click();
  await page.getByRole('heading', { name: /Gateway decision/i }).waitFor({ timeout: 20_000 });
  await page.waitForTimeout(350);
}

async function openBenchmarks(page) {
  await gotoHash(page, 'benchmarks');
  await page.getByRole('heading', { level: 1, name: /Benchmark & Security Lab/i }).waitFor();
  await page.locator('.bench-table tbody tr').first().waitFor({ timeout: 20_000 });
  await page.locator('.controls-table tbody tr').first().waitFor({ timeout: 20_000 });
  await page.waitForTimeout(250);
}

async function openAuditTrace(page, runId) {
  await gotoHash(page, 'audit');
  await page.getByRole('heading', { level: 1, name: /Every action leaves a receipt/i }).waitFor();
  await page.locator('.audit-event').first().waitFor({ timeout: 20_000 });
  if (runId) {
    await page.getByLabel(/Correlation, run, import, document or consent id/i).fill(runId);
    await page.getByRole('button', { name: /^Search$/ }).click();
    await page.locator('.trace-section-title', { hasText: 'Advice run' }).waitFor({ timeout: 20_000 });
  }
  await page.waitForTimeout(300);
}

const browser = await chromium.launch({ headless: true });

try {
  /* ------------------------------------------------------------ desktop */
  const desktop = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1, locale: 'en-GB' });
  const page = await desktop.newPage();
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(`desktop console: ${message.text()}`);
  });
  page.on('pageerror', (error) => consoleErrors.push(`desktop pageerror: ${error.message}`));

  await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: /Unlock vault/i }).waitFor({ timeout: 20_000 });
  await shot(page, '01-login-desktop');

  await login(page);
  await page.waitForTimeout(400);
  await shot(page, '02-overview-desktop');

  await openDocuments(page);
  await shot(page, '03-documents-desktop');

  await runAdvisorHybrid(page);
  await shot(page, '04-advisor-preview-desktop');
  await page.getByRole('button', { name: /Allow & run/i }).click();
  await page.getByRole('heading', { name: /Answer, verification and evidence/i }).waitFor({ timeout: 30_000 });
  await page.getByText('Key figures', { exact: true }).waitFor({ timeout: 30_000 });
  await page.waitForTimeout(500);
  const runId = decodeURIComponent(page.url().split('/advisor/')[1]?.split(/[?#]/)[0] ?? '');
  console.log('[flow] advisor run', runId);
  await shot(page, '05-advisor-result-desktop');

  await runLocalScenario(page);
  await shot(page, '06-scenario-desktop');

  await openPrivacy(page, false);
  await shot(page, '07-privacy-decision-desktop');
  await openPrivacy(page, true);
  await page.getByText(/Capture expired/i).first().waitFor({ timeout: 10_000 }).catch(() => {});
  await shot(page, '08-privacy-expired-desktop');

  await openBenchmarks(page);
  await shot(page, '09-benchmark-security-desktop');

  await openAuditTrace(page, runId);
  await shot(page, '10-audit-trace-desktop');

  await desktop.close();

  /* ------------------------------------------------------------- mobile */
  const mobile = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 1,
    isMobile: true,
    hasTouch: true,
    locale: 'en-GB',
  });
  const mobilePage = await mobile.newPage();
  mobilePage.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(`mobile console: ${message.text()}`);
  });
  mobilePage.on('pageerror', (error) => consoleErrors.push(`mobile pageerror: ${error.message}`));

  await mobilePage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded' });
  await mobilePage.getByRole('button', { name: /Unlock vault/i }).waitFor({ timeout: 20_000 });
  await shot(mobilePage, '11-login-mobile');

  await login(mobilePage);
  await mobilePage.waitForTimeout(400);
  await shot(mobilePage, '12-overview-mobile');

  await openDocuments(mobilePage);
  await shot(mobilePage, '13-documents-mobile');

  await runAdvisorHybrid(mobilePage);
  await shot(mobilePage, '14-advisor-preview-mobile');
  await mobilePage.getByRole('button', { name: /Allow & run/i }).click();
  await mobilePage.getByRole('heading', { name: /Answer, verification and evidence/i }).waitFor({ timeout: 30_000 });
  await mobilePage.getByText('Key figures', { exact: true }).waitFor({ timeout: 30_000 });
  await mobilePage.waitForTimeout(500);
  const mobileRunId = decodeURIComponent(mobilePage.url().split('/advisor/')[1]?.split(/[?#]/)[0] ?? '');
  await shot(mobilePage, '15-advisor-result-mobile');

  await runLocalScenario(mobilePage);
  await shot(mobilePage, '16-scenario-mobile');

  await openPrivacy(mobilePage, false);
  await shot(mobilePage, '17-privacy-decision-mobile');

  await openBenchmarks(mobilePage);
  await shot(mobilePage, '18-benchmark-security-mobile');

  await openAuditTrace(mobilePage, mobileRunId || runId);
  await shot(mobilePage, '19-audit-trace-mobile');

  await mobile.close();
} finally {
  await browser.close();
}

const manifest = {
  generated_from: 'dev mock (apps/web/mock/mock-api.mjs) — synthetic fixtures, not evidence',
  base_url: BASE,
  files: fs.readdirSync(OUT).filter((name) => name.endsWith('.png')).sort(),
};
fs.writeFileSync(path.join(OUT, 'manifest.json'), JSON.stringify(manifest, null, 2));
if (consoleErrors.length > 0) {
  console.error(`[shots] browser console/page errors detected (${consoleErrors.length}):`);
  for (const error of consoleErrors.slice(0, 20)) console.error(`  - ${error}`);
  process.exitCode = 1;
} else {
  console.log('[shots] no browser console or page errors');
}
