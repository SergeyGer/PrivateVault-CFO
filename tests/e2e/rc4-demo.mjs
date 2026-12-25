#!/usr/bin/env node
/**
 * rc.4 real-demo acceptance + screenshots (AC-11).
 *
 * Drives the isolated synthetic demo (or its public tunnel URL) with Chromium,
 * verifies access restrictions, demo-mode restrictions, privacy evidence,
 * decision trace, scenario changes and benchmark/security evidence, and
 * captures exact-viewport screenshots.
 *
 * Usage:
 *   RC4_BASE_URL=http://127.0.0.1:28000 RC4_MODE=local \
 *     node tests/e2e/rc4-demo.mjs
 *   RC4_BASE_URL=https://<quick-tunnel>.trycloudflare.com RC4_MODE=public \
 *     node tests/e2e/rc4-demo.mjs
 *
 * The harness also accepts the legacy RC3_* environment names.
 *
 * The script only reads stored evidence and runs the documented local
 * Scenario Lab calculation. It never uploads a real file, never enables live
 * cloud and never runs benchmark/security writes.
 */
import { chromium } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..', '..');
const envRaw = (name) => process.env[`RC4_${name}`] ?? process.env[`RC3_${name}`];
const env = (name, fallback) => envRaw(name) ?? fallback;
const BASE = env('BASE_URL', 'http://127.0.0.1:28000').replace(/\/$/, '');
const USERNAME = env('USERNAME', 'demo');
const PASSWORD = env('PASSWORD', 'synthetic-demo-2026');
const MODE = env('MODE', 'local') === 'public' ? 'public' : 'local';
const OUT = path.resolve(
  ROOT,
  envRaw('OUT_DIR') ??
    (MODE === 'public' ? 'evidence/v1.0.0-rc.4/public-demo/screenshots' : 'docs/screenshots/rc4'),
);
const ACCEPTANCE = path.resolve(
  ROOT,
  envRaw('ACCEPTANCE_JSON') ??
    (MODE === 'public'
      ? 'evidence/v1.0.0-rc.4/public-demo/acceptance.json'
      : 'evidence/v1.0.0-rc.4/screenshots/local-acceptance.json'),
);
const MANIFEST = path.resolve(ROOT, envRaw('MANIFEST') ?? path.join(OUT, 'manifest.json'));
const TIMEOUT = Number(envRaw('TIMEOUT_MS') ?? (MODE === 'public' ? 60000 : 45000));
const RELEASE_TARGET = 'v1.0.0-rc.4';

const CAPTIONS = {
  '01-login-desktop.png':
    'Desktop sign-in screen at 1440×900: local-vault framing, synthetic-demo notice and demo-mode / synthetic-data / mock-replay badges. No credentials are shown or pre-filled.',
  '02-overview-desktop.png':
    'Overview of the seeded P10 synthetic workspace: net worth, cash flow, liquidity runway, accounts and freshness strip, with synthetic-data, demo-mode and mock/replay badges.',
  '03-statement-desktop.png':
    'Synthetic checking statement (doc-P10-eur-checking-2026-11.pdf) in Documents: extracted statement rows with masked identifiers and page-evidence actions.',
  '04-reconciliation-desktop.png':
    'Reconciliation panel for the same synthetic statement: balanced opening/closing arithmetic, 15 rows reconciled and committed.',
  '05-scenario-desktop.png':
    'Scenario Lab after loading the golden preset and running the stress test: baseline vs income-shock comparison, locally calculated metrics and cash path.',
  '06-privacy-allowed-desktop.png':
    'Privacy Inspector allowed mock/replay decision: decision metadata, provider/destination and the masked-replay capture panel with its demo/replay labels.',
  '06b-privacy-allowed-body-desktop.png':
    'Allowed outbound body of the seeded mock/replay decision: fixed request template with typed DTO bands only; no raw identifiers, names, exact balances or free text, and no headers exposed.',
  '07-privacy-blocked-desktop.png':
    'Privacy Inspector blocked mock/replay decision: FORBIDDEN_FIELD denial recorded before any provider call; no capture exists.',
  '08-audit-trace-desktop.png':
    'Audit Trail correlation trace for the allowed replay run: chain-valid evidence, advice run and gateway decision sections.',
  '09-benchmark-evidence-desktop.png':
    'Benchmark & Security Lab: stored frozen arms A–F report, labelled mock/replay with live: BLOCKED. This is stored replay evidence, not a live-provider or network-blocking test.',
  '10-security-controls-desktop.png':
    'Benchmark & Security Lab negative controls: stored ST-01–ST-16 matrix and summary; demo mode disables new runs.',
  '11-login-mobile.png':
    'Mobile sign-in screen at 390×844: synthetic-demo notice, demo/synthetic/mock-replay badges and the login form.',
  '12-overview-mobile.png':
    'Mobile Overview at 390×844: reconciled synthetic position, cash flow and persistent demo/replay badges.',
  '13-statement-mobile.png':
    'Mobile Documents: extracted rows for the synthetic checking statement.',
  '14-reconciliation-mobile.png':
    'Mobile reconciliation card: synthetic statement balances, stated vs computed closing and zero difference.',
  '15-scenario-mobile.png':
    'Mobile Scenario Lab result after the golden-preset stress run.',
  '16-privacy-allowed-mobile.png':
    'Mobile Privacy Inspector allowed decision: mock/replay badges, decision metadata and capture availability.',
  '16b-privacy-allowed-body-mobile.png':
    'Mobile allowed outbound body: typed DTO only, with no headers or raw body exposed.',
  '17-privacy-blocked-mobile.png':
    'Mobile Privacy Inspector blocked decision: FORBIDDEN_FIELD reason and no capture.',
  '18-audit-trace-mobile.png':
    'Mobile Audit Trail correlation trace for the allowed replay run.',
  '19-benchmark-evidence-mobile.png':
    'Mobile Benchmark & Security Lab: stored mock/replay arms evidence with live: BLOCKED labels.',
  '20-security-controls-mobile.png':
    'Mobile stored ST-01–ST-16 negative-control matrix; demo mode disables new runs.',
};

const FORBIDDEN_KEYS = new Set([
  'name',
  'names',
  'account',
  'account_number',
  'iban',
  'bic',
  'swift',
  'card',
  'card_number',
  'tax_id',
  'address',
  'email',
  'phone',
  'merchant',
  'merchant_text',
  'counterparty',
  'transaction',
  'transactions',
  'amount',
  'amounts',
  'balance',
  'balances',
  'exact_balance',
  'question',
  'raw_question',
  'embedding',
  'embeddings',
  'token',
  'tokens',
  'token_map',
  'alias',
  'user_id',
  'url',
  'text',
  'free_text',
  'notes',
]);

const ALLOWED_STATES = new Set(['RESPONSE_VALIDATED', 'ALLOWED', 'SENT']);

fs.mkdirSync(OUT, { recursive: true });
fs.mkdirSync(path.dirname(ACCEPTANCE), { recursive: true });
fs.mkdirSync(path.dirname(MANIFEST), { recursive: true });

function nowIso() {
  return new Date().toISOString();
}

function sha256(data) {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function gitInfo() {
  const info = { head: null, branch: null, dirty: null, dirty_files: null, worktree_sha256: null };
  try {
    info.head = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: ROOT, encoding: 'utf8' }).trim();
    info.branch = execFileSync('git', ['rev-parse', '--abbrev-ref', 'HEAD'], { cwd: ROOT, encoding: 'utf8' }).trim();
    const status = execFileSync('git', ['status', '--porcelain'], { cwd: ROOT, encoding: 'utf8' })
      .split('\n')
      .filter(Boolean);
    info.dirty = status.length > 0;
    info.dirty_files = status.length;
    const diff = execFileSync('git', ['diff', '--binary', 'HEAD'], { cwd: ROOT, encoding: 'buffer', maxBuffer: 128 * 1024 * 1024 });
    info.worktree_sha256 = sha256(diff);
  } catch (error) {
    info.error = error instanceof Error ? error.name : 'git_error';
  }
  return info;
}

function errorInfo(payload) {
  if (payload && typeof payload === 'object' && payload.error && typeof payload.error === 'object') {
    return { code: payload.error.code ?? null, message: payload.error.message ?? null };
  }
  return null;
}

function escapeRegex(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

async function gotoLogin(page) {
  let lastError = null;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: TIMEOUT });
      await page.getByRole('button', { name: /Unlock vault/i }).waitFor({ state: 'visible', timeout: 20000 });
      return;
    } catch (error) {
      lastError = error;
      await page.waitForTimeout(1500);
    }
  }
  throw lastError ?? new Error('Login screen did not become reachable');
}

async function login(page) {
  await gotoLogin(page);
  const unlock = page.getByRole('button', { name: /Unlock vault/i });
  await page.locator('input[name="username"]').fill(USERNAME);
  await page.locator('input[name="password"]').fill(PASSWORD);
  await unlock.click();
  await page.getByRole('heading', { level: 1, name: /Your financial position/i }).waitFor({ timeout: TIMEOUT });
  await page.locator('.hero-panel').waitFor({ state: 'visible', timeout: TIMEOUT }).catch(() => undefined);
  await page.waitForTimeout(350);
}

async function apiGet(context, urlPath) {
  const response = await context.request.get(`${BASE}${urlPath}`, { timeout: TIMEOUT });
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  return { status: response.status(), body, error: errorInfo(body) };
}

async function apiPost(context, urlPath, { data, headers, multipart } = {}) {
  const response = await context.request.post(`${BASE}${urlPath}`, {
    data,
    headers,
    multipart,
    timeout: TIMEOUT,
  });
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  return { status: response.status(), body, error: errorInfo(body) };
}

async function getCsrf(context) {
  const cookies = await context.cookies(BASE);
  const csrf = cookies.find((cookie) => cookie.name === 'pvcfo_csrf')?.value ?? null;
  const session = cookies.find((cookie) => cookie.name === 'pvcfo_session') ?? null;
  return {
    csrf,
    sessionPresent: Boolean(session),
    sessionHttpOnly: session ? Boolean(session.httpOnly) : null,
    sessionSecure: session ? Boolean(session.secure) : null,
    sessionSameSite: session ? session.sameSite : null,
    csrfHttpOnly: cookies.find((cookie) => cookie.name === 'pvcfo_csrf')?.httpOnly ?? null,
    cookieNames: cookies.map((cookie) => cookie.name).sort(),
  };
}

function scanForbiddenKeys(value, prefix = '', out = []) {
  if (Array.isArray(value)) {
    value.forEach((item, index) => scanForbiddenKeys(item, `${prefix}[${index}]`, out));
    return out;
  }
  if (value && typeof value === 'object') {
    for (const [key, item] of Object.entries(value)) {
      if (FORBIDDEN_KEYS.has(key)) out.push(prefix ? `${prefix}.${key}` : key);
      scanForbiddenKeys(item, prefix ? `${prefix}.${key}` : key, out);
    }
  }
  return out;
}

async function statusCodes(context, viewportName) {
  const anon = await context.browser().newContext({ viewport: { width: 390, height: 844 } });
  let anonSession = null;
  try {
    const live = await anon.request.get(`${BASE}/health/live`, { timeout: TIMEOUT });
    const ready = await anon.request.get(`${BASE}/health/ready`, { timeout: TIMEOUT });
    let readyJson = null;
    try {
      readyJson = await ready.json();
    } catch {
      readyJson = null;
    }
    const overviewAnon = await apiGet(anon, '/v1/overview');
    const privacyAnon = await apiGet(anon, '/v1/privacy/decisions');
    const sessionAnon = await apiGet(anon, '/v1/auth/session');
    const rootAnon = await anon.request.get(`${BASE}/`, { timeout: TIMEOUT });

    const demoStatus = await apiGet(context, '/v1/demo/status');
    const privacyStatus = await apiGet(context, '/v1/privacy/status');
    const session = await apiGet(context, '/v1/auth/session');
    const overview = await apiGet(context, '/v1/overview');
    const csrf = await getCsrf(context);
    const csrfMissing = await apiPost(context, '/v1/benchmarks/run', { data: { quick: true } });
    const csrfPresent = csrf.csrf
      ? await apiPost(context, '/v1/benchmarks/run', {
          data: { quick: true },
          headers: { 'X-CSRF-Token': csrf.csrf, 'Content-Type': 'application/json' },
        })
      : { status: null, error: { code: 'NO_CSRF_COOKIE' } };
    const uploaded = csrf.csrf
      ? await apiPost(context, '/v1/imports', {
          headers: { 'X-CSRF-Token': csrf.csrf },
          multipart: {
            file: {
              name: 'rc4-synthetic-demo-guard-test.pdf',
              mimeType: 'application/pdf',
              buffer: Buffer.from('%PDF-1.4\n% synthetic guard test only\n%%EOF\n'),
            },
            kind: 'statement',
          },
        })
      : { status: null, error: { code: 'NO_CSRF_COOKIE' } };
    const marketRefresh = csrf.csrf
      ? await apiPost(context, '/v1/market/refresh', {
          data: {},
          headers: { 'X-CSRF-Token': csrf.csrf, 'Content-Type': 'application/json' },
        })
      : { status: null, error: { code: 'NO_CSRF_COOKIE' } };
    const hybridAdvice = csrf.csrf
      ? await apiPost(context, '/v1/advice/preview', {
          data: { intent: 'spending_summary', mode: 'strict_hybrid' },
          headers: { 'X-CSRF-Token': csrf.csrf, 'Content-Type': 'application/json' },
        })
      : { status: null, error: { code: 'NO_CSRF_COOKIE' } };

    const anonPrivacyText = JSON.stringify(privacyAnon.body ?? {});
    const anonOverviewText = JSON.stringify(overviewAnon.body ?? {});
    anonSession = {
      authenticated: sessionAnon.body?.authenticated,
      hasWorkspace: Boolean(sessionAnon.body?.workspace),
    };

    return {
      viewport: viewportName,
      generated_at: nowIso(),
      health: {
        live: { status: live.status() },
        ready: {
          status: ready.status(),
          service: readyJson?.service ?? null,
          version: readyJson?.version ?? null,
          mode: readyJson?.mode ?? null,
          provider: readyJson?.provider ?? null,
          demo_mode: readyJson?.demo_mode ?? null,
        },
      },
      public_root: { status: rootAnon.status() },
      anonymous: {
        overview: {
          status: overviewAnon.status,
          code: overviewAnon.error?.code ?? null,
          ledger_data_present: /net_worth|netWorth|accounts|transactions/i.test(anonOverviewText),
        },
        privacy_decisions: {
          status: privacyAnon.status,
          code: privacyAnon.error?.code ?? null,
          data_present: /"run_id"|"decision_id"|"items"\s*:\s*\[/.test(anonPrivacyText),
        },
        auth_session: anonSession,
      },
      authenticated: {
        session: {
          status: session.status,
          authenticated: session.body?.authenticated,
          demo_mode: session.body?.demo_mode,
          provider_label: session.body?.provider_label,
          mode: session.body?.mode,
          effective_mode: session.body?.effective_mode,
          as_of: session.body?.as_of,
          synthetic_data: session.body?.workspace?.synthetic_data,
          workspace_is_demo: session.body?.workspace?.is_demo,
        },
        overview: { status: overview.status },
        demo_status: {
          status: demoStatus.status,
          demo_mode: demoStatus.body?.demo_mode,
          synthetic_data: demoStatus.body?.synthetic_data,
          restrictions: demoStatus.body?.restrictions ?? [],
          provider_label: demoStatus.body?.provider_label,
        },
        privacy_status: {
          status: privacyStatus.status,
          mode: privacyStatus.body?.mode,
          effective_mode: privacyStatus.body?.effective_mode,
          provider: privacyStatus.body?.provider,
          hybrid_enabled: privacyStatus.body?.hybrid_enabled,
          gateway_available: privacyStatus.body?.gateway_available,
        },
        cookies: {
          session_present: csrf.sessionPresent,
          session_http_only: csrf.sessionHttpOnly,
          session_secure: csrf.sessionSecure,
          session_same_site: csrf.sessionSameSite,
          csrf_present: Boolean(csrf.csrf),
          csrf_http_only: csrf.csrfHttpOnly,
          cookie_names: csrf.cookieNames,
        },
        csrf_missing: { status: csrfMissing.status, code: csrfMissing.error?.code ?? null },
        demo_guards: {
          benchmark_run: { status: csrfPresent.status, code: csrfPresent.error?.code ?? null },
          upload: { status: uploaded.status, code: uploaded.error?.code ?? null },
          market_refresh: { status: marketRefresh.status, code: marketRefresh.error?.code ?? null },
          hybrid_advice: { status: hybridAdvice.status, code: hybridAdvice.error?.code ?? null },
        },
      },
    };
  } finally {
    await anon.close();
  }
}

async function privacyEvidence(context) {
  const list = await apiGet(context, '/v1/privacy/decisions?limit=100');
  const items = Array.isArray(list.body?.items) ? list.body.items : [];
  const allowedItem = items.find((item) => ALLOWED_STATES.has(String(item.state))) ?? null;
  const blockedItem =
    items.find((item) => item.run_id === 'demo-replay-blocked-forbidden-field') ??
    items.find((item) => String(item.state) === 'DENIED') ??
    null;
  assert(allowedItem?.run_id, 'No allowed replay decision is seeded in the demo.');
  assert(blockedItem?.run_id, 'No blocked replay decision is seeded in the demo.');
  const allowedDetail = await apiGet(context, `/v1/privacy/decisions/${encodeURIComponent(allowedItem.run_id)}`);
  const blockedDetail = await apiGet(context, `/v1/privacy/decisions/${encodeURIComponent(blockedItem.run_id)}`);
  const capture = allowedDetail.body?.capture ?? null;
  const body = capture?.body && typeof capture.body === 'object' ? capture.body : null;
  const messages = Array.isArray(body?.messages) ? body.messages : [];
  let dto = null;
  try {
    dto = messages[1]?.content ? JSON.parse(messages[1].content) : null;
  } catch {
    dto = null;
  }
  const forbiddenKeys = dto ? scanForbiddenKeys(dto) : ['DTO_UNPARSEABLE'];
  const allowedPayload = {
    available: Boolean(capture?.available),
    masked_replay: Boolean(capture?.masked_replay),
    headers_exposed: capture && typeof capture.headers === 'object' ? Object.keys(capture.headers).length : null,
    body_keys: body ? Object.keys(body).sort() : [],
    message_count: messages.length,
    typed_dto: dto,
    typed_dto_fields: dto ? Object.keys(dto).sort() : [],
    forbidden_keys_present: forbiddenKeys,
    body_sha256: capture?.body_sha256 ?? null,
    capture_digest: capture?.capture_digest ?? null,
  };
  const blocked = {
    run_id: blockedItem.run_id,
    state: blockedItem.state,
    reasons: blockedItem.reasons ?? [],
    capture_available: blockedDetail.body?.capture?.available ?? null,
    capture_reason: blockedDetail.body?.capture?.reason ?? null,
    seeded_attempt:
      blockedItem.run_id === 'demo-replay-blocked-forbidden-field'
        ? { forbidden_field_name: 'merchant', expected_reason: 'FORBIDDEN_FIELD' }
        : null,
  };
  const trace = await apiGet(context, `/v1/audit/${encodeURIComponent(allowedItem.run_id)}`);
  const audit = trace.body ?? {};
  return {
    decision_counts: items.reduce((acc, item) => {
      const state = String(item.state ?? 'UNKNOWN');
      acc[state] = (acc[state] ?? 0) + 1;
      return acc;
    }, {}),
    allowed: {
      run_id: allowedItem.run_id,
      state: allowedItem.state,
      provider: allowedItem.provider,
      intent: allowedItem.intent,
      decision_at: allowedItem.decision_at,
      capture: allowedPayload,
    },
    blocked,
    decision_trace: {
      status: trace.status,
      chain_valid: audit.chain?.valid ?? null,
      chain_events: audit.chain?.event_count ?? null,
      run_state: audit.run?.gateway?.state ?? null,
      run_status: audit.run?.status ?? null,
      run_mode: audit.run?.mode ?? null,
      gateway_state: audit.gateway_decision?.state ?? null,
      gateway_reasons: audit.gateway_decision?.reasons ?? [],
      event_types: Array.isArray(audit.events) ? audit.events.map((event) => event.event_type) : [],
    },
  };
}

async function evidencePages(context) {
  const benchmarks = await apiGet(context, '/v1/benchmarks');
  const benchmark = benchmarks.body ?? {};
  const controls = await apiGet(context, '/v1/security/controls');
  const controlBody = controls.body ?? {};
  return {
    benchmark: {
      status: benchmarks.status,
      available: benchmark.available ?? null,
      label: benchmark.label ?? null,
      live_status: benchmark.live_status ?? null,
      generated_at: benchmark.generated_at ?? null,
      arms: Array.isArray(benchmark.arms) ? benchmark.arms.length : null,
      metrics: benchmark.metrics ? Object.keys(benchmark.metrics).sort() : [],
    },
    security_controls: {
      status: controls.status,
      available: controlBody.available ?? null,
      release: controlBody.release ?? null,
      generated_at: controlBody.generated_at ?? null,
      summary: controlBody.summary ?? null,
      evidence_path: controlBody.evidence_path ?? null,
    },
  };
}

async function scrollToTop(page, locator, offset) {
  // The app sets `html { scroll-behavior: smooth; }`. For deterministic
  // screenshots we force instant scrolling and then offset for the sticky bar.
  await page.evaluate(() => {
    document.documentElement.style.setProperty('scroll-behavior', 'auto', 'important');
    document.body.style.setProperty('scroll-behavior', 'auto', 'important');
  });
  await locator.evaluate((element) =>
    element.scrollIntoView({ block: 'start', inline: 'nearest', behavior: 'instant' }),
  );
  await page.evaluate((delta) => window.scrollBy({ top: -delta, behavior: 'instant' }), offset);
  await page.waitForTimeout(180);
}

async function resetTableScroll(page) {
  await page.evaluate(() => {
    document.querySelectorAll('.rows-wrap, .table-wrap').forEach((node) => {
      node.scrollLeft = 0;
    });
  });
}

async function shutdownDemoBrowserHints(page) {
  await page.addStyleTag({
    content: [
      '.skip-link{display:none !important}',
      'nextjs-portal{display:none !important}',
    ].join(''),
  });
}

async function capture(page, spec, viewport, screenshots) {
  await resetTableScroll(page);
  const file = path.join(OUT, spec.name);
  await page.screenshot({ path: file, fullPage: false, animations: 'disabled' });
  const bytes = fs.readFileSync(file);
  screenshots.push({
    file: spec.name,
    relative_path: path.relative(ROOT, file).split(path.sep).join('/'),
    caption: CAPTIONS[spec.name] ?? spec.caption ?? '',
    viewport,
    image: { width: viewport.width, height: viewport.height },
    bytes: bytes.length,
    sha256: sha256(bytes),
    captured_at: nowIso(),
  });
  console.log(`[shot] ${spec.name} (${viewport.width}x${viewport.height}, ${bytes.length} bytes)`);
}

async function captureViewport(browser, viewportName, viewport, screenshots, allEvidence) {
  const context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
    deviceScaleFactor: 1,
    isMobile: viewport.mobile,
    hasTouch: viewport.mobile,
    locale: 'en-GB',
    timezoneId: 'Europe/Berlin',
  });
  const page = await context.newPage();
  const pageErrors = [];
  const consoleErrors = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });

  try {
    /* ------------------------------------------------------------ login */
    await gotoLogin(page);
    await page.waitForTimeout(350);
    const loginText = (await page.locator('body').innerText()).replace(/\s+/g, ' ');
    const flagsText = await page.locator('.login-flags').innerText().catch(() => '');
    if (viewport.mobile) {
      await page.evaluate(() => {
        if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
        document.documentElement.style.setProperty('scroll-behavior', 'auto', 'important');
        window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' });
      });
    } else {
      await page.evaluate(() => window.scrollTo(0, 0));
    }
    await page.waitForTimeout(250);
    await capture(
      page,
      { name: viewport.mobile ? '11-login-mobile.png' : '01-login-desktop.png' },
      viewport,
      screenshots,
    );
    const uiLogin = {
      synthetic_notice: /Synthetic demo workspace/i.test(loginText),
      demo_mode_badge: /Demo mode active/i.test(flagsText),
      synthetic_data_badge: /Synthetic data/i.test(flagsText),
      replay_badge: /mock\/replay/i.test(flagsText),
      no_default_credentials_shown: !/vault-demo|change_me|password123/i.test(loginText),
      external_asset_claim: /no external fonts|no analytics|no telemetry/i.test(loginText),
    };

    await login(page);
    await shutdownDemoBrowserHints(page);
    const checks = await statusCodes(context, viewportName);
    const privacy = await privacyEvidence(context);
    const evidence = await evidencePages(context);
    const topbarText = (await page.locator('.topbar').innerText()).replace(/\s+/g, ' ');
    const uiAfterLogin = {
      overview_heading: /Your financial position/i.test(await page.getByRole('heading', { level: 1 }).innerText()),
      synthetic_data_badge: /synthetic data/i.test(topbarText),
      demo_mode_badge: /demo mode/i.test(topbarText),
      replay_badge: /mock\/replay/i.test(topbarText),
      provider_label: /mock\/replay/i.test(topbarText) ? 'mock/replay' : null,
    };
    if (viewport.mobile) {
      assert(await page.locator('.mobile-nav').isVisible(), 'Mobile navigation is not visible');
      assert(await page.locator('.sidebar').isHidden(), 'Desktop sidebar should be hidden on mobile');
    }

    /* --------------------------------------------------------- overview */
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.waitForTimeout(350);
    await capture(
      page,
      { name: viewport.mobile ? '12-overview-mobile.png' : '02-overview-desktop.png' },
      viewport,
      screenshots,
    );

    /* -------------------------------------------- statement + reconciliation */
    const imports = await apiGet(context, '/v1/imports?limit=200');
    const importItems = Array.isArray(imports.body?.items) ? imports.body.items : [];
    const statements = importItems
      .filter((item) => /eur-checking-\d{4}-\d{2}\.pdf$/i.test(String(item.filename ?? '')))
      .sort((left, right) => String(right.filename).localeCompare(String(left.filename)));
    assert(statements.length > 0, 'No synthetic checking statement import is available in the demo.');
    const statement = statements[0];
    await page.goto(`${BASE}/#/documents/${encodeURIComponent(statement.id)}`, { waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { level: 1, name: /Import, reconcile, approve/i }).waitFor({ timeout: TIMEOUT });
    await page.getByRole('heading', { name: new RegExp(escapeRegex(statement.filename)) }).waitFor({ timeout: TIMEOUT });
    const reconciliationHeading = page.locator('.docs-main').getByText(/RECONCILIATION/i).first();
    await reconciliationHeading.waitFor({ state: 'visible', timeout: TIMEOUT });
    await page.waitForTimeout(600);

    await scrollToTop(page, reconciliationHeading, viewport.mobile ? 120 : 92);
    await page.waitForTimeout(200);
    await capture(
      page,
      { name: viewport.mobile ? '14-reconciliation-mobile.png' : '04-reconciliation-desktop.png' },
      viewport,
      screenshots,
    );

    const extracted = page.locator('.docs-main').getByText(/Extracted rows/i).first();
    await extracted.waitFor({ state: 'visible', timeout: TIMEOUT });
    await scrollToTop(page, extracted, viewport.mobile ? 130 : 104);
    await page.waitForTimeout(200);
    await capture(
      page,
      { name: viewport.mobile ? '13-statement-mobile.png' : '03-statement-desktop.png' },
      viewport,
      screenshots,
    );
    const statementText = (await page.locator('.docs-main').innerText()).replace(/\s+/g, ' ');
    const uiStatement = {
      statement_filename: statement.filename,
      balanced: /BALANCED/i.test(statementText),
      difference_zero: /Difference\s*€0\.00/i.test(statementText),
      extracted_rows_visible: /Extracted statement rows/i.test(statementText),
      masked_identifiers: /••••/.test(statementText),
      row_count_text: (statementText.match(/(\d+)\s+rows\./i) ?? [null, null])[1],
    };

    /* ----------------------------------------------------------- scenario */
    await page.goto(`${BASE}/#/scenario`, { waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { level: 1, name: /Stress-test the plan/i }).waitFor({ timeout: TIMEOUT });
    await page.getByRole('button', { name: /Load golden preset/i }).click();
    await page.getByRole('button', { name: /Run stress test/i }).click();
    await page.getByText('All metrics side by side').waitFor({ timeout: TIMEOUT });
    await page.getByText('Cash stays positive through the horizon').waitFor({ timeout: TIMEOUT });
    await page.waitForTimeout(450);
    const scenarioResults = page.locator('.scenario-results');
    await scrollToTop(page, scenarioResults, viewport.mobile ? 120 : 90);
    await page.waitForTimeout(200);
    await capture(
      page,
      { name: viewport.mobile ? '15-scenario-mobile.png' : '05-scenario-desktop.png' },
      viewport,
      screenshots,
    );
    const scenarioText = (await page.locator('.scenario-results').innerText()).replace(/\s+/g, ' ');
    const uiScenario = {
      baseline_vs_stress: /Baseline vs stress/i.test(scenarioText),
      golden_ending_cash_baseline: /50,400\.00/.test(scenarioText),
      golden_ending_cash_stress: /21,900\.00/.test(scenarioText),
      cash_positive: /Cash stays positive through the horizon/i.test((await page.locator('.scenario-screen').innerText()).replace(/\s+/g, ' ')),
    };

    /* ------------------------------------------------------------ privacy */
    const allowed = privacy.allowed;
    const blocked = privacy.blocked;
    await page.goto(`${BASE}/#/privacy/${encodeURIComponent(allowed.run_id)}`, { waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { level: 1, name: /Nothing leaves without a decision/i }).waitFor({ timeout: TIMEOUT });
    await page.getByRole('heading', { name: /Gateway decision/i }).waitFor({ timeout: TIMEOUT });
    await page.locator('.capture-view').waitFor({ state: 'visible', timeout: TIMEOUT });
    await page.waitForTimeout(500);
    const capturePanelHeading = page.getByRole('heading', { name: /Actual outbound body/i });
    await scrollToTop(page, capturePanelHeading, viewport.mobile ? 120 : 86);
    await page.waitForTimeout(200);
    await capture(
      page,
      { name: viewport.mobile ? '16-privacy-allowed-mobile.png' : '06-privacy-allowed-desktop.png' },
      viewport,
      screenshots,
    );
    const bodyHeading = page.getByRole('heading', { name: /Outbound request body/i });
    await scrollToTop(page, bodyHeading, viewport.mobile ? 120 : 90);
    await page.waitForTimeout(200);
    await capture(
      page,
      { name: viewport.mobile ? '16b-privacy-allowed-body-mobile.png' : '06b-privacy-allowed-body-desktop.png' },
      viewport,
      screenshots,
    );
    const captureText = (await page.locator('.capture-view').innerText()).replace(/\s+/g, ' ');
    const uiAllowed = {
      headings: await page.locator('.privacy-detail-stack h2, .privacy-detail-stack h3').allInnerTexts(),
      mock_replay_capture_badge: /mock\/replay capture/i.test(captureText),
      demo_masked_only_badge: /demo · masked only/i.test(captureText),
      masked_replay_alert: /Demo mode: masked replay only/i.test(captureText),
      raw_body_not_exposed: /Raw captured bytes/i.test(captureText) === false,
    };

    await page.goto(`${BASE}/#/privacy/${encodeURIComponent(blocked.run_id)}`, { waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { name: /Gateway decision/i }).waitFor({ timeout: TIMEOUT });
    await page.getByText(new RegExp(escapeRegex(blocked.reasons[0] ?? 'FORBIDDEN_FIELD'), 'i')).first().waitFor({ timeout: TIMEOUT });
    await page.waitForTimeout(500);
    await scrollToTop(page, page.getByRole('heading', { name: /Gateway decision/i }), viewport.mobile ? 120 : 86);
    await page.waitForTimeout(200);
    await capture(
      page,
      { name: viewport.mobile ? '17-privacy-blocked-mobile.png' : '07-privacy-blocked-desktop.png' },
      viewport,
      screenshots,
    );
    const blockedText = (await page.locator('.privacy-detail-stack').innerText()).replace(/\s+/g, ' ');
    const uiBlocked = {
      state_visible: /BLOCKED|DENIED/i.test(blockedText),
      reason_visible: (blocked.reasons[0] ?? 'FORBIDDEN_FIELD').toString() ? new RegExp(blocked.reasons[0] ?? 'FORBIDDEN_FIELD', 'i').test(blockedText) : false,
      capture_unavailable: /Capture is not available/i.test(blockedText),
    };

    /* -------------------------------------------------------- audit trace */
    await page.goto(`${BASE}/#/audit/${encodeURIComponent(allowed.run_id)}`, { waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { level: 1, name: /Every action leaves a receipt/i }).waitFor({ timeout: TIMEOUT });
    await page.getByRole('heading', { name: /Correlation trace/i }).waitFor({ timeout: TIMEOUT });
    await page.locator('.audit-main').getByText(/Gateway decision|Advice run/i).first().waitFor({ timeout: TIMEOUT });
    await page.waitForTimeout(700);
    if (viewport.mobile) {
      await scrollToTop(page, page.locator('.audit-main'), 118);
    } else {
      await page.evaluate(() => window.scrollTo(0, 0));
    }
    await page.waitForTimeout(200);
    await capture(
      page,
      { name: viewport.mobile ? '18-audit-trace-mobile.png' : '08-audit-trace-desktop.png' },
      viewport,
      screenshots,
    );
    const auditMainText = (await page.locator('.audit-main').innerText()).replace(/\s+/g, ' ');
    const uiAudit = {
      correlation_trace_heading: true,
      advice_run_section: /Advice run/i.test(auditMainText),
      gateway_decision_section: /Gateway decision/i.test(auditMainText),
      chain_valid_visible: /Chain valid/i.test((await page.locator('body').innerText()).replace(/\s+/g, ' ')),
      run_id_visible: auditMainText.includes(allowed.run_id) || auditMainText.includes(allowed.run_id.slice(0, 12)),
    };

    /* --------------------------------------------------------- benchmarks */
    await page.goto(`${BASE}/#/benchmarks`, { waitUntil: 'domcontentloaded' });
    await page.getByRole('heading', { level: 1, name: /Benchmark & Security Lab/i }).waitFor({ timeout: TIMEOUT });
    await page.locator('.bench-table tbody tr').first().waitFor({ timeout: TIMEOUT });
    await page.locator('.controls-table tbody tr').first().waitFor({ timeout: TIMEOUT });
    await page.waitForTimeout(650);
    if (viewport.mobile) {
      await scrollToTop(page, page.locator('.bench-provenance'), 130);
    } else {
      await page.evaluate(() => window.scrollTo(0, 0));
    }
    await page.waitForTimeout(250);
    await capture(
      page,
      { name: viewport.mobile ? '19-benchmark-evidence-mobile.png' : '09-benchmark-evidence-desktop.png' },
      viewport,
      screenshots,
    );
    const benchmarkText = (await page.locator('.benchmark-screen').innerText()).replace(/\s+/g, ' ');
    const controlsPanel = page.locator('.benchmark-screen .panel').nth(1);
    await scrollToTop(page, controlsPanel, viewport.mobile ? 118 : 86);
    await page.waitForTimeout(250);
    await capture(
      page,
      { name: viewport.mobile ? '20-security-controls-mobile.png' : '10-security-controls-desktop.png' },
      viewport,
      screenshots,
    );
    const controlsText = (await controlsPanel.innerText()).replace(/\s+/g, ' ');
    const uiEvidence = {
      benchmark_mock_replay_label: /mock\/replay/i.test(benchmarkText),
      benchmark_live_blocked_label: /live:\s*BLOCKED/i.test(benchmarkText),
      arm_labels_visible: ['A', 'B', 'C', 'D', 'E', 'F'].every((arm) => new RegExp(`\\b${arm}\\b`).test(benchmarkText)),
      controls_summary_visible: /ST-01/.test(controlsText) && /\bPASS\b/i.test(controlsText),
      controls_run_buttons_disabled: await page.getByRole('button', { name: /^Run benchmark$/i }).isDisabled().catch(() => null),
    };

    allEvidence.push({
      viewport: viewportName,
      viewport_size: viewport,
      generated_at: nowIso(),
      ui: { login: uiLogin, after_login: uiAfterLogin, statement: uiStatement, scenario: uiScenario, allowed: uiAllowed, blocked: uiBlocked, audit: uiAudit, evidence: uiEvidence },
      checks,
      privacy,
      evidence,
      console_errors: consoleErrors.slice(0, 20),
      page_errors: pageErrors.slice(0, 20),
    });
  } finally {
    await context.close();
  }
}

const startedAt = nowIso();
const build = gitInfo();
const browser = await chromium.launch({ headless: true });
const screenshots = [];
const viewportEvidence = [];
const browserVersion = browser.version();

try {
  const desktop = { name: 'desktop', width: 1440, height: 900, mobile: false };
  const mobile = { name: 'mobile', width: 390, height: 844, mobile: true };
  await captureViewport(browser, desktop.name, desktop, screenshots, viewportEvidence);
  await captureViewport(browser, mobile.name, mobile, screenshots, viewportEvidence);
} finally {
  await browser.close();
}

const completedAt = nowIso();
const acceptance = {
  release_target: RELEASE_TARGET,
  artifact: 'AC-11 public demo acceptance',
  mode: MODE,
  base_url: BASE,
  ephemeral: MODE === 'public',
  started_at: startedAt,
  completed_at: completedAt,
  build,
  browser: { name: 'Chromium (Playwright)', version: browserVersion },
  principal: {
    username: USERNAME,
    password_source: envRaw('PASSWORD') ? 'environment' : 'documented synthetic demo default',
    synthetic_only: true,
  },
  viewports: viewportEvidence,
  screenshots,
  checks_summary: {
    demo_mode: viewportEvidence.every((item) => item.checks.authenticated.demo_status.demo_mode === true),
    synthetic_data: viewportEvidence.every((item) => item.checks.authenticated.demo_status.synthetic_data === true),
    anonymous_denied: viewportEvidence.every(
      (item) => item.checks.anonymous.overview.status === 401 && item.checks.anonymous.privacy_decisions.status === 401,
    ),
    anonymous_no_data_leak: viewportEvidence.every(
      (item) => item.checks.anonymous.overview.ledger_data_present === false && item.checks.anonymous.privacy_decisions.data_present === false,
    ),
    session_cookie_isolation: viewportEvidence.every((item) => item.checks.anonymous.auth_session.hasWorkspace === false),
    csrf_enforced: viewportEvidence.every((item) => item.checks.authenticated.csrf_missing.status === 403),
    demo_guards_enforced: viewportEvidence.every((item) =>
      Object.values(item.checks.authenticated.demo_guards).every((guard) => guard.status === 403 && guard.code === 'DEMO_RESTRICTED'),
    ),
    replay_labels_visible: viewportEvidence.every(
      (item) => item.ui.login.replay_badge && item.ui.after_login.replay_badge && item.ui.evidence.benchmark_mock_replay_label,
    ),
    allowed_payload_inspected: viewportEvidence.every(
      (item) =>
        item.privacy.allowed.capture.available === true &&
        item.privacy.allowed.capture.masked_replay === true &&
        item.privacy.allowed.capture.headers_exposed === 0 &&
        item.privacy.allowed.capture.forbidden_keys_present.length === 0,
    ),
    blocked_payload_inspected: viewportEvidence.every(
      (item) =>
        item.privacy.blocked.state === 'DENIED' &&
        item.privacy.blocked.reasons.includes('FORBIDDEN_FIELD') &&
        item.privacy.blocked.capture_available === false,
    ),
    decision_trace_verified: viewportEvidence.every(
      (item) =>
        item.privacy.decision_trace.status === 200 &&
        item.privacy.decision_trace.chain_valid === true &&
        item.privacy.decision_trace.run_state === 'RESPONSE_VALIDATED' &&
        item.privacy.decision_trace.gateway_state === 'RESPONSE_VALIDATED',
    ),
    benchmark_evidence_verified: viewportEvidence.every(
      (item) =>
        item.evidence.benchmark.status === 200 &&
        item.evidence.benchmark.available === true &&
        item.evidence.benchmark.label === 'mock/replay' &&
        item.evidence.benchmark.live_status === 'BLOCKED',
    ),
    security_controls_verified: viewportEvidence.every(
      (item) => item.evidence.security_controls.available === true && item.evidence.security_controls.summary?.pass === 16,
    ),
    scenario_changed_and_recomputed: viewportEvidence.every(
      (item) =>
        item.ui.scenario.baseline_vs_stress &&
        item.ui.scenario.golden_ending_cash_baseline &&
        item.ui.scenario.golden_ending_cash_stress &&
        item.ui.scenario.cash_positive,
    ),
    no_browser_errors: viewportEvidence.every(
      (item) => item.console_errors.length === 0 && item.page_errors.length === 0,
    ),
  },
  limitations: [
    'Public demo uses replay/mock evidence only. It does not run live cloud calls, benchmark runs, security-lab runs, market refresh or uploads, and it does not claim to demonstrate live network blocking.',
    'The browser sessions are isolated by cookie/CSRF per context, but all visitors share the single seeded synthetic demo workspace. Per-visitor data isolation and per-session reset are not implemented.',
    'The stored benchmark report is mock/replay; the stored ST-01–ST-16 security controls shown by the demo are read from the repository evidence directory. The evidence release is recorded in privacy/evidence data.',
    'The demo login is a public synthetic-demo credential, not a private operator credential; the demo is not intended for real financial data.',
    'Session cookies are stateless HMAC tokens. Logout clears browser cookies; no server-side session denylist is implemented.',
    'The public tunnel URL is a Cloudflare quick tunnel and is ephemeral; it should not be treated as a permanent deployment.',
    'The static capture body is the already typed/masked mock-replay request. Authorization headers are not exposed.',
  ],
  public_artifact_note:
    MODE === 'public'
      ? 'This acceptance was executed against the outbound Cloudflare quick tunnel URL recorded above. The tunnel is ephemeral and must be replaced for a durable release.'
      : 'This is the local isolated pvcfo-demo acceptance run. The public tunnel acceptance JSON is stored separately under evidence/v1.0.0-rc.4/public-demo/.',
};

const manifest = {
  generated_from: 'real isolated pvcfo-demo stack (synthetic corpus v1 profile P10, mock/replay) — not the dev mock',
  release_target: RELEASE_TARGET,
  api_version: viewportEvidence[0]?.checks.health.ready.version ?? null,
  mode: MODE,
  base_url: BASE,
  build,
  generated_at: completedAt,
  viewport_sizes: { desktop: '1440x900', mobile: '390x844' },
  auth: {
    username: USERNAME,
    password_source: 'documented public synthetic demo credential (not a private operator secret)',
  },
  data: {
    corpus: 'synthetic corpus v1, profile P10',
    as_of: viewportEvidence[0]?.checks.authenticated.session.as_of ?? null,
    provider_label: viewportEvidence[0]?.checks.authenticated.session.provider_label ?? null,
  },
  images: screenshots,
  acceptance_json: path.relative(ROOT, ACCEPTANCE).split(path.sep).join('/'),
  checks_summary: acceptance.checks_summary,
  constraints: {
    no_uploads: true,
    no_live_cloud: true,
    no_benchmark_or_control_runs: true,
    no_real_data: true,
    no_secrets_in_screenshots: true,
  },
};

fs.writeFileSync(ACCEPTANCE, JSON.stringify(acceptance, null, 2));
fs.writeFileSync(MANIFEST, JSON.stringify(manifest, null, 2));
console.log(`[done] ${screenshots.length} screenshots; acceptance=${path.relative(ROOT, ACCEPTANCE)}`);
console.log('[checks]', JSON.stringify(acceptance.checks_summary));
if (!acceptance.checks_summary.no_browser_errors) {
  for (const item of viewportEvidence) {
    if (item.console_errors.length || item.page_errors.length) {
      console.error(`[errors] ${item.viewport}`, item.console_errors.slice(0, 5), item.page_errors.slice(0, 5));
    }
  }
  process.exitCode = 1;
}
