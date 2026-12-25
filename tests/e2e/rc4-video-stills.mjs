#!/usr/bin/env node
/**
 * Capture the rc.4 video stills (poster, benchmark report, negative controls)
 * from the isolated synthetic demo. Uses the login state written by
 * rc4-video.mjs (`/tmp/pvcfo-video-state.json` unless RC4_VIDEO_STATE is set).
 *
 * Usage:
 *   RC4_BASE_URL=http://127.0.0.1:28000 node tests/e2e/rc4-video-stills.mjs
 */
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..', '..');
const B = (name, fallback) => process.env[`RC4_${name}`] ?? process.env[`RC3_${name}`] ?? fallback;
const BASE = B('BASE_URL', 'http://127.0.0.1:28000').replace(/\/$/, '');
const STATE = B('VIDEO_STATE', '/tmp/pvcfo-video-state.json');
const OUT = path.resolve(ROOT, B('VIDEO_ASSET_DIR', 'docs/video'));

const ready = await fetch(`${BASE}/health/ready`).then((r) => r.json()).catch(() => null);
if (!ready || ready.version !== '1.0.0rc4' || ready.demo_mode !== true) {
  console.warn('[warn] unexpected ready payload', ready);
}

const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({
  viewport: { width: 1920, height: 1080 },
  deviceScaleFactor: 1,
  locale: 'en-GB',
  storageState: STATE,
});
const page = await context.newPage();

await page.goto(`${BASE}/#/overview`, { waitUntil: 'domcontentloaded' });
await page.getByRole('heading', { level: 1, name: /Your financial position/i }).waitFor({ timeout: 45000 });
await page.locator('.hero-panel').waitFor({ state: 'visible', timeout: 45000 });
await page.waitForTimeout(900);
await page.evaluate(() => window.scrollTo(0, 0));
await page.waitForTimeout(250);
await page.screenshot({ path: path.join(OUT, 'privatevault-cfo-60s-poster.png'), fullPage: false, animations: 'disabled' });
console.log('poster captured');

await page.goto(`${BASE}/#/benchmarks`, { waitUntil: 'domcontentloaded' });
await page.getByRole('heading', { level: 1, name: /Benchmark & Security Lab/i }).waitFor({ timeout: 30000 });
await page.locator('.bench-table tbody tr').first().waitFor({ timeout: 30000 });
await page.waitForTimeout(400);
await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
await page.waitForTimeout(250);
await page.screenshot({ path: path.join(OUT, 'benchmark-report-1920x1080.png'), fullPage: false, animations: 'disabled' });
console.log('benchmark still captured');

const panel = page.locator('.benchmark-screen .panel').nth(1);
const y = await panel.evaluate((el) => el.getBoundingClientRect().top + window.scrollY - 92);
await page.evaluate((target) => window.scrollTo({ top: Math.max(0, target), behavior: 'instant' }), y);
await page.waitForTimeout(400);
await page.screenshot({ path: path.join(OUT, 'security-controls-1920x1080.png'), fullPage: false, animations: 'disabled' });
console.log('controls still captured');

fs.writeFileSync(
  path.join(OUT, 'stills-capture.json'),
  JSON.stringify(
    {
      generated_at: new Date().toISOString(),
      base_url: BASE,
      ready: { version: ready?.version, demo_mode: ready?.demo_mode, provider: ready?.provider, mode: ready?.mode },
      viewport: '1920x1080',
      outputs: ['privatevault-cfo-60s-poster.png', 'benchmark-report-1920x1080.png', 'security-controls-1920x1080.png'],
    },
    null,
    2,
  ),
);

await context.close();
await browser.close();
