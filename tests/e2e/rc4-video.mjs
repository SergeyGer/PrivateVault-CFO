#!/usr/bin/env node
/**
 * Record the real isolated demo for the 60-second AC-12 video.
 *
 * The recording is a 1920x1080 Playwright WebM of the authenticated synthetic
 * demo. It starts at the app boot screen. A magenta pre-roll marker is placed
 * over the loaded overview and then removed; the editing step trims to the
 * first non-marker frame so the final UI footage starts on the loaded
 * overview, with no boot/loading flash and no marker in the delivered video.
 *
 * A synthetic cursor overlay is injected for clarity. Scene boundaries are
 * absolute wall-clock offsets from the marker removal and are aligned with the
 * final narration. No credentials, real data or live provider traffic appear.
 *
 * Usage:
 *   RC4_BASE_URL=http://127.0.0.1:28000 node tests/e2e/rc4-video.mjs
 *   (the legacy RC3_* environment names are also accepted)
 *
 * Outputs:
 *   /tmp/pvcfo-video/ui.webm (raw WebM with boot/marker pre-roll)
 *   /tmp/pvcfo-video-timeline.json (marker/timeline metadata)
 */
import { chromium } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const env = (name, fallback) => process.env[`RC4_${name}`] ?? process.env[`RC3_${name}`] ?? fallback;
const BASE = env('BASE_URL', 'http://127.0.0.1:28000').replace(/\/$/, '');
const USERNAME = env('USERNAME', 'demo');
const PASSWORD = env('PASSWORD', 'synthetic-demo-2026');
const STATE = env('VIDEO_STATE', '/tmp/pvcfo-video-state.json');
const OUT_DIR = env('VIDEO_DIR', '/tmp/pvcfo-video');
const OUT_WEBM = env('VIDEO_OUT', path.join(OUT_DIR, 'ui.webm'));
const TIMELINE = env('VIDEO_TIMELINE', '/tmp/pvcfo-video-timeline.json');

const ready = await fetch(`${BASE}/health/ready`)
  .then((response) => response.json())
  .catch(() => null);

// Relative to the marker-removal point (t0). This is the 49.5 s UI portion.
const SCENE = {
  overview: 0,
  documents: 9.5,
  privacyAllowed: 17.0,
  privacyBlocked: 26.5,
  audit: 31.0,
  scenario: 35.0,
  benchmarks: 40.5,
  end: 49.5,
};

fs.mkdirSync(OUT_DIR, { recursive: true });
fs.rmSync(OUT_WEBM, { force: true });

function iso() {
  return new Date().toISOString();
}

async function ensureLoginState(browser) {
  const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 }, locale: 'en-GB' });
  const page = await ctx.newPage();
  await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.getByRole('button', { name: /Unlock vault/i }).waitFor({ state: 'visible', timeout: 30000 });
  await page.locator('input[name="username"]').fill(USERNAME);
  await page.locator('input[name="password"]').fill(PASSWORD);
  await page.getByRole('button', { name: /Unlock vault/i }).click();
  await page.getByRole('heading', { level: 1, name: /Your financial position/i }).waitFor({ timeout: 45000 });
  const importsResponse = await ctx.request.get(`${BASE}/v1/imports?limit=200`);
  const imports = await importsResponse.json();
  const statements = (imports.items ?? [])
    .filter((item) => /eur-checking-\d{4}-\d{2}\.pdf$/i.test(String(item.filename ?? '')))
    .sort((left, right) => String(right.filename).localeCompare(String(left.filename)));
  const statement = statements[0];
  if (!statement) throw new Error('No synthetic checking statement found for the video.');
  const decisionsResponse = await ctx.request.get(`${BASE}/v1/privacy/decisions?limit=100`);
  const decisions = (await decisionsResponse.json()).items ?? [];
  const allowed = decisions.find((item) => ['RESPONSE_VALIDATED', 'ALLOWED', 'SENT'].includes(String(item.state)));
  const blocked =
    decisions.find((item) => item.run_id === 'demo-replay-blocked-forbidden-field') ??
    decisions.find((item) => String(item.state) === 'DENIED');
  if (!allowed?.run_id || !blocked?.run_id) throw new Error('Seeded privacy evidence is missing.');
  await ctx.storageState({ path: STATE });
  await ctx.close();
  return { statement, allowed, blocked };
}

async function addMarker(page) {
  await page.evaluate(() => {
    const marker = document.createElement('div');
    marker.id = 'pvcfo-video-marker';
    Object.assign(marker.style, {
      position: 'fixed',
      left: '0',
      top: '0',
      width: '80px',
      height: '80px',
      background: '#ff00ff',
      zIndex: '2147483646',
      pointerEvents: 'none',
    });
    document.body.appendChild(marker);
  });
}

async function removeMarker(page) {
  await page.evaluate(() => document.getElementById('pvcfo-video-marker')?.remove());
}

async function installCursor(page) {
  await page.evaluate(() => {
    if (document.getElementById('pvcfo-video-cursor')) return;
    const cursor = document.createElement('div');
    cursor.id = 'pvcfo-video-cursor';
    cursor.innerHTML =
      '<svg viewBox="0 0 28 28" width="28" height="28" aria-hidden="true"><path d="M4 3L4 22L9.2 16.9L13.1 25.4L16.8 23.8L12.8 14.8L20.4 14.6Z" fill="#ffffff" stroke="#07100c" stroke-width="1.9" stroke-linejoin="round"/></svg>';
    Object.assign(cursor.style, {
      position: 'fixed',
      left: '0',
      top: '0',
      width: '28px',
      height: '28px',
      zIndex: '2147483647',
      pointerEvents: 'none',
      opacity: '0',
      transform: 'translate3d(960px, 520px, 0)',
      transition: 'opacity 250ms ease, scale 80ms ease',
      filter: 'drop-shadow(0 3px 7px rgba(0,0,0,0.65))',
    });
    document.body.appendChild(cursor);
    window.addEventListener(
      'mousemove',
      (event) => {
        cursor.style.transform = `translate3d(${event.clientX - 3}px, ${event.clientY - 3}px, 0)`;
        cursor.style.opacity = '1';
      },
      { passive: true },
    );
    window.addEventListener('mousedown', () => {
      cursor.style.scale = '0.84';
    }, true);
    window.addEventListener('mouseup', () => {
      cursor.style.scale = '1';
    }, true);
    requestAnimationFrame(() => {
      cursor.style.opacity = '1';
    });
  });
}

async function moveTo(page, locator, dx = 0, dy = 0) {
  const box = await locator.boundingBox();
  if (!box) return;
  await page.mouse.move(box.x + box.width / 2 + dx, box.y + box.height / 2 + dy, { steps: 5 });
  await page.waitForTimeout(150);
}

async function smoothScrollTo(page, locator, offset = 100) {
  const y = await locator.evaluate(
    (element, off) => element.getBoundingClientRect().top + window.scrollY - off,
    offset,
  );
  await page.evaluate((target) => window.scrollTo({ top: Math.max(0, target), behavior: 'smooth' }), y);
  await page.waitForTimeout(600);
}

async function jumpTo(page, locator) {
  const y = await locator.evaluate((element) => element.getBoundingClientRect().top + window.scrollY - 92);
  await page.evaluate((target) => window.scrollTo({ top: Math.max(0, target), behavior: 'instant' }), y);
  await page.waitForTimeout(250);
}

const browser = await chromium.launch({ headless: true });
let context = null;
let page = null;
const actions = [];

try {
  const { statement, allowed, blocked } = await ensureLoginState(browser);

  const contextStarted = Date.now();
  context = await browser.newContext({
    viewport: { width: 1920, height: 1080 },
    deviceScaleFactor: 1,
    locale: 'en-GB',
    timezoneId: 'Europe/Berlin',
    storageState: STATE,
    recordVideo: { dir: OUT_DIR, size: { width: 1920, height: 1080 } },
  });
  page = await context.newPage();

  // Load the overview first. The boot screen and skeleton are discarded by
  // trimming to the end of the magenta marker.
  await page.goto(`${BASE}/#/overview`, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.getByRole('heading', { level: 1, name: /Your financial position/i }).waitFor({ timeout: 45000 });
  await page.locator('.hero-panel').waitFor({ state: 'visible', timeout: 45000 });
  await page.waitForTimeout(250);
  const dataReadyAt = Date.now();
  await addMarker(page);
  const markerAddedAt = Date.now();
  await page.waitForTimeout(500);
  await installCursor(page);
  await moveTo(page, page.getByRole('heading', { level: 1, name: /Your financial position/i }));
  await removeMarker(page);
  const t0 = Date.now();
  console.log('[record] marker_removed=t0', new Date(t0).toISOString(), 'dataReadyOffsetMs', dataReadyAt - contextStarted);

  const waitUntil = async (offset) => {
    const target = t0 + offset * 1000;
    const remaining = target - Date.now();
    if (remaining > 0) await page.waitForTimeout(remaining);
  };
  const mark = (name) => {
    const entry = { name, at: iso(), offset_s: Number(((Date.now() - t0) / 1000).toFixed(3)) };
    actions.push(entry);
    console.log(`[mark] ${name} t=${entry.offset_s}s`);
  };

  mark('record_start');

  // ---------------------------------------------------------- overview
  await waitUntil(0.3);
  await moveTo(page, page.locator('.hero-panel'));
  await waitUntil(1.4);
  await page.evaluate(() => window.scrollTo({ top: 260, behavior: 'smooth' }));
  await page.waitForTimeout(600);
  await page.mouse.move(1180, 690, { steps: 5 });
  await waitUntil(2.8);
  await page.mouse.move(980, 760, { steps: 5 });
  await waitUntil(4.2);
  await page.mouse.move(1460, 120, { steps: 5 });
  await waitUntil(5.8);
  await page.mouse.move(980, 330, { steps: 5 });
  await waitUntil(SCENE.overview + 9.4);

  // --------------------------------------------------------- documents
  await waitUntil(SCENE.documents);
  mark('documents');
  await page.goto(`${BASE}/#/documents/${encodeURIComponent(statement.id)}`, { waitUntil: 'domcontentloaded' });
  await page.getByRole('heading', { name: new RegExp(statement.filename.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')) }).waitFor({ timeout: 30000 });
  const reconciliation = page.locator('.docs-main').getByText(/RECONCILIATION/i).first();
  await reconciliation.waitFor({ state: 'visible', timeout: 30000 });
  await page.waitForTimeout(350);
  await moveTo(page, reconciliation);
  await waitUntil(11.4);
  const extracted = page.locator('.docs-main').getByText(/Extracted rows/i).first();
  await smoothScrollTo(page, extracted, 120);
  await moveTo(page, page.locator('.docs-main table tbody tr').first(), 30, 0);
  await waitUntil(SCENE.privacyAllowed - 0.1);

  // ------------------------------------------------------ privacy allowed
  await waitUntil(SCENE.privacyAllowed);
  mark('privacy_allowed');
  await page.goto(`${BASE}/#/privacy/${encodeURIComponent(allowed.run_id)}`, { waitUntil: 'domcontentloaded' });
  await page.getByRole('heading', { name: /Gateway decision/i }).waitFor({ timeout: 30000 });
  await page.locator('.capture-view').waitFor({ state: 'visible', timeout: 30000 });
  await page.waitForTimeout(450);
  const captureHeading = page.getByRole('heading', { name: /Actual outbound body/i });
  await smoothScrollTo(page, captureHeading, 92);
  await moveTo(page, page.getByText(/DEMO · MASKED ONLY/i).first());
  await waitUntil(20.4);
  const bodyHeading = page.getByRole('heading', { name: /Outbound request body/i });
  await smoothScrollTo(page, bodyHeading, 92);
  await page.mouse.move(1060, 720, { steps: 5 });
  await waitUntil(22.2);
  await page.mouse.move(1150, 760, { steps: 5 });
  await waitUntil(SCENE.privacyBlocked - 0.2);

  // ------------------------------------------- privacy blocked + audit
  await waitUntil(SCENE.privacyBlocked);
  mark('privacy_blocked');
  await page.goto(`${BASE}/#/privacy/${encodeURIComponent(blocked.run_id)}`, { waitUntil: 'domcontentloaded' });
  await page.getByRole('heading', { name: /Gateway decision/i }).waitFor({ timeout: 30000 });
  await page.getByText(/FORBIDDEN_FIELD/i).first().waitFor({ timeout: 30000 });
  await smoothScrollTo(page, page.getByRole('heading', { name: /Gateway decision/i }), 92);
  await moveTo(page, page.getByText(/FORBIDDEN_FIELD/i).first());
  await waitUntil(SCENE.audit - 0.1);

  await waitUntil(SCENE.audit);
  mark('audit');
  await page.goto(`${BASE}/#/audit/${encodeURIComponent(allowed.run_id)}`, { waitUntil: 'domcontentloaded' });
  await page.getByRole('heading', { level: 1, name: /Every action leaves a receipt/i }).waitFor({ timeout: 30000 });
  await page.getByRole('heading', { name: /Correlation trace/i }).waitFor({ timeout: 30000 });
  await page.waitForTimeout(450);
  await moveTo(page, page.getByText(/GATEWAY DECISION INCLUDED/i).first());
  await waitUntil(SCENE.scenario - 0.2);

  // ---------------------------------------------------------- scenario
  await waitUntil(SCENE.scenario);
  mark('scenario');
  await page.goto(`${BASE}/#/scenario`, { waitUntil: 'domcontentloaded' });
  await page.getByRole('heading', { level: 1, name: /Stress-test the plan/i }).waitFor({ timeout: 30000 });
  await page.getByRole('button', { name: /Load golden preset/i }).click();
  await page.getByRole('button', { name: /Run stress test/i }).click();
  await page.getByText('All metrics side by side').waitFor({ timeout: 30000 });
  await page.getByText('Cash stays positive through the horizon').waitFor({ timeout: 30000 });
  await page.waitForTimeout(300);
  await moveTo(page, page.locator('.scenario-results').getByText(/Cash stays positive/i).first());
  await waitUntil(SCENE.benchmarks - 0.2);

  // --------------------------------------------------------- benchmarks
  await waitUntil(SCENE.benchmarks);
  mark('benchmarks');
  await page.goto(`${BASE}/#/benchmarks`, { waitUntil: 'domcontentloaded' });
  await page.getByRole('heading', { level: 1, name: /Benchmark & Security Lab/i }).waitFor({ timeout: 30000 });
  await page.locator('.bench-table tbody tr').first().waitFor({ timeout: 30000 });
  await page.waitForTimeout(300);
  await moveTo(page, page.getByText(/LIVE: BLOCKED/i).first());
  await waitUntil(43.2);
  await moveTo(page, page.locator('.bench-table tbody tr').nth(2));
  await waitUntil(45.5);
  const controlsPanel = page.locator('.benchmark-screen .panel').nth(1);
  await jumpTo(page, controlsPanel);
  await moveTo(page, controlsPanel.getByText(/PASS 16/i).first());
  await waitUntil(SCENE.end);
  mark('end');

  await page.waitForTimeout(250);
  const video = page.video();
  await context.close();
  context = null;
  const sourcePath = await video.path();
  fs.copyFileSync(sourcePath, OUT_WEBM);

  const summary = {
    generated_at: iso(),
    base_url: BASE,
    target_release: 'v1.0.0-rc.4',
    viewport: '1920x1080',
    recorded_from: 'real isolated pvcfo-demo stack (synthetic corpus v1 profile P10, mock/replay)',
    build: {
      api_version: ready?.version ?? null,
      demo_mode: ready?.demo_mode ?? null,
      provider: ready?.provider ?? null,
      image: 'pvcfo-api:local (isolated project pvcfo-demo)',
      note: 'Recorded from the current rc.4 release-candidate worktree and rebuilt isolated demo image; see docs/video-script.md.',
    },
    prelude: {
      context_started: new Date(contextStarted).toISOString(),
      data_ready_at: new Date(dataReadyAt).toISOString(),
      marker_added_at: new Date(markerAddedAt).toISOString(),
      marker_removed_at: new Date(t0).toISOString(),
      marker_remove_offset_ms: t0 - contextStarted,
      note: 'The editing step trims the raw WebM to the first non-marker frame after the magenta pre-roll marker.',
    },
    timeline_anchor_t0: new Date(t0).toISOString(),
    planned_scene_offsets_s: SCENE,
    actions,
    seeded_evidence: {
      statement: statement.filename,
      allowed_run_id: allowed.run_id,
      blocked_run_id: blocked.run_id,
    },
    output: OUT_WEBM,
  };
  fs.writeFileSync(TIMELINE, JSON.stringify(summary, null, 2));
  console.log(JSON.stringify(summary, null, 2));
} finally {
  if (context) await context.close();
  await browser.close();
}
