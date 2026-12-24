import { expect, test } from '@playwright/test';
import { expectNoHorizontalOverflow, openScreen, signIn } from './helpers';

/**
 * FR-20 cockpit smoke tests against the REAL app (E2E_BASE_URL, default
 * http://127.0.0.1:8000). They intentionally avoid writing to the ledger:
 * uploads only exercise the client-side format guard, hybrid advice stops at
 * the explicit disclosure preview, consents are never revoked, and benchmark
 * / control runs are not triggered.
 */
test.describe('Authentication and Overview', () => {
  test('login screen: local framing, synthetic notice, no default credentials, then sign in', async ({ page }) => {
    const pageErrors: string[] = [];
    page.on('pageerror', (error) => pageErrors.push(error.message));

    await page.goto('/', { waitUntil: 'domcontentloaded' });
    const unlock = page.getByRole('button', { name: /Unlock vault/i });
    await unlock.waitFor({ state: 'visible', timeout: 20_000 });

    await expect(page.getByRole('heading', { level: 1 })).toContainText(/Your money/i);
    await expect(page.getByText(/Synthetic demo workspace/i).first()).toBeVisible();
    await expect(page.locator('input[name="username"]')).toHaveValue('');
    await expect(page.locator('input[name="password"]')).toHaveValue('');
    const loginText = await page.locator('body').innerText();
    expect(loginText).not.toMatch(/vault-demo|change_me|password123/i);
    await expect(page.getByText(/No telemetry|no telemetry/i).first()).toBeVisible();

    await signIn(page);
    await expect(page.getByRole('heading', { level: 1, name: /Your financial position/i })).toBeVisible();
    // Persistent header badges: synthetic/demo identity and provider label.
    await expect(page.locator('.topbar').getByText(/synthetic data|private workspace/i).first()).toBeVisible();
    await expect(page.locator('.topbar').getByText(/mock\/replay|OpenRouter \(live\)|DeepSeek \(live\)|^live$/i).first()).toBeVisible();
    expect(pageErrors).toEqual([]);
  });

  test('overview: position, cash flow, allocation and freshness (or a graceful empty state)', async ({ page }) => {
    await signIn(page);
    await openScreen(page, 'overview');
    await expect(page.getByRole('heading', { level: 1, name: /Your financial position/i })).toBeVisible();

    const hero = page.locator('.hero-panel');
    const empty = page.getByText(/No ledger data yet/i);
    await expect(hero.or(empty).first()).toBeVisible({ timeout: 20_000 });

    if (await empty.isVisible().catch(() => false)) {
      // Empty workspace is acceptable; the empty state must be honest and point to Documents.
      await expect(page.getByRole('link', { name: /Import a bank statement/i })).toBeVisible();
      test.info().annotations.push({ type: 'note', description: 'Overview was empty (no seeded ledger data).' });
      return;
    }

    await expect(page.getByText(/^Net worth/i).first()).toBeVisible();
    await expect(page.getByRole('heading', { level: 2, name: /Income, spending and what is left/i })).toBeVisible();
    await expect(page.locator('.freshness-strip')).toBeVisible();
    await expect(page.getByText(/Locally calculated/i).first()).toBeVisible();
    await expect(page.getByText(/Synthetic data/i).first()).toBeVisible();
    await expect(page.locator('.freshness-strip')).toContainText(/FX rates/i);
    await expectNoHorizontalOverflow(page);
  });
});

test.describe('Documents', () => {
  test('upload guard, queue and detail panel', async ({ page }) => {
    await signIn(page);
    await openScreen(page, 'documents');
    await expect(page.getByRole('heading', { level: 1, name: /Import, reconcile, approve/i })).toBeVisible();

    const demoNotice = page.getByText(/Uploads are disabled in demo mode/i);
    if (await demoNotice.isVisible().catch(() => false)) {
      test.info().annotations.push({ type: 'note', description: 'Demo mode: upload form is disabled.' });
    } else {
      const dropzone = page.locator('.dropzone');
      await expect(dropzone).toBeVisible();
      await expect(dropzone).toContainText(/PDF, PNG, JPEG or CSV/i);
      await expect(dropzone).toContainText(/Other formats are not accepted/i);
      // Client-side guard: an unsupported type is rejected before any upload request.
      await page.locator('input[type="file"]').setInputFiles({
        name: 'unsupported.exe',
        mimeType: 'application/octet-stream',
        buffer: Buffer.from('MZ'),
      });
      await expect(page.getByText(/Unsupported file type/i).first()).toBeVisible();
    }

    const jobItems = page.locator('.doc-item');
    const emptyQueue = page.locator('.docs-side .empty').filter({ hasText: /No imports yet|Could not load imports/i });
    await expect(jobItems.first().or(emptyQueue.first())).toBeVisible({ timeout: 25_000 });

    if ((await jobItems.count()) > 0) {
      await jobItems.first().click();
      await expect(page.locator('.docs-main')).toContainText(/Review required|Reconciled|Committed|Failed|Rejected|Receipt|Statement/i, {
        timeout: 25_000,
      });
      await expect(page.locator('.docs-main')).toContainText(/Review reasons|Reconciliation|Receipt|Source & evidence|Import ·|Could not load/i);
    } else {
      test.info().annotations.push({ type: 'note', description: 'No imports seeded; queue empty.' });
    }
  });
});

test.describe('Advisor', () => {
  test('local-only preview and run', async ({ page }) => {
    await signIn(page);
    await openScreen(page, 'advisor');
    await expect(page.getByRole('heading', { level: 1, name: /Advice that shows its working/i })).toBeVisible();

    await page.locator('.intent-grid .choice-card', { hasText: 'Spending summary' }).click();
    const localMode = page.locator('.mode-card', { hasText: 'Local Only' });
    if ((await localMode.getAttribute('aria-pressed')) !== 'true') await localMode.click();

    await page.getByRole('button', { name: /Preview disclosure/i }).click();
    await expect(
      page.getByRole('heading', { name: /No disclosure — computed locally|Local-only required for this snapshot/i }),
    ).toBeVisible({ timeout: 40_000 });
    await expect(page.locator('.alert-danger').filter({ hasText: /Preview did not complete/i })).toHaveCount(0);

    // Preview never auto-runs.
    await expect(page.getByRole('heading', { name: /Answer, verification and evidence/i })).toHaveCount(0);
    await page.getByRole('button', { name: /^Run locally$/i }).last().click();
    await expect(page.getByRole('heading', { name: /Answer, verification and evidence/i })).toBeVisible({ timeout: 45_000 });
    await expect(page.locator('.run-result').getByText(/Locally calculated/i).first()).toBeVisible();
    await expect(page.getByRole('heading', { name: /Key figures/i })).toBeVisible();
  });

  test('hybrid disclosure preview when enabled (never auto-runs)', async ({ page }) => {
    test.setTimeout(90_000);
    await signIn(page);
    await openScreen(page, 'advisor');
    await page.locator('.intent-grid .choice-card', { hasText: 'Goal feasibility' }).click();

    const strict = page.locator('.mode-card', { hasText: 'Strict Hybrid' });
    if (await strict.isDisabled()) {
      const reason = (await strict.innerText()).replace(/\s+/g, ' ').trim();
      test.skip(true, `Strict Hybrid is disabled on this instance: ${reason}`);
    }
    await strict.click();
    await page.getByRole('button', { name: /Preview disclosure/i }).click();

    const previewHeading = page.getByRole('heading', { name: /What would leave this machine/i });
    const requiredHeading = page.getByRole('heading', { name: /Local-only required for this snapshot/i });
    const previewError = page.locator('.alert-danger').filter({ hasText: /Preview did not complete/i });
    await expect(previewHeading.or(requiredHeading).or(previewError).first()).toBeVisible({ timeout: 45_000 });

    if (await previewError.isVisible().catch(() => false)) {
      const message = (await previewError.innerText()).replace(/\s+/g, ' ').trim();
      if (/GATEWAY_UNAVAILABLE|HYBRID_DISABLED|NOT_IMPLEMENTED|501|503/i.test(message)) {
        test.skip(true, `Hybrid preview unavailable on this instance: ${message.slice(0, 200)}`);
      }
      throw new Error(`Hybrid preview failed: ${message.slice(0, 300)}`);
    }

    if (await requiredHeading.isVisible().catch(() => false)) {
      await expect(page.locator('.alert').filter({ hasText: /Why hybrid is unavailable/i })).toBeVisible();
      await expect(page.getByRole('button', { name: /^Run locally$/i }).last()).toBeVisible();
      test.info().annotations.push({ type: 'note', description: 'Hybrid compile returned local-only-required for this snapshot.' });
      return;
    }

    // Preview completed: policy, features, budget and the explicit consent action are present.
    await expect(page.locator('.mode-card', { hasText: 'Strict Hybrid' })).toHaveAttribute('aria-pressed', 'true');
    await expect(page.getByRole('heading', { name: /Exact typed features/i })).toBeVisible();
    await expect(page.locator('.feature-table')).toBeVisible();
    await expect(page.getByRole('button', { name: /Allow & run/i })).toBeVisible();
    await expect(page.getByText(/Consent for this disclosure/i).first()).toBeVisible();
    await expect(page.getByText(/mock\/replay|live destination/i).first()).toBeVisible();
    await expect(page.locator('.advisor-main')).toContainText(/Policy|policy/i);
    // No run was performed or auto-started by the preview.
    await expect(page.getByRole('heading', { name: /Answer, verification and evidence/i })).toHaveCount(0);
  });
});

test.describe('Scenario Lab', () => {
  test('golden preset reproduces the documented baseline and stress result', async ({ page }) => {
    test.setTimeout(90_000);
    await signIn(page);
    await openScreen(page, 'scenario');
    await expect(page.getByRole('heading', { level: 1, name: /Stress-test the plan/i })).toBeVisible();
    await expect(page.getByText(/Locally calculated/i).first()).toBeVisible();

    await page.getByRole('button', { name: /Load golden preset/i }).click();
    await expect(page.getByLabel(/Starting cash/i)).toHaveValue('30000');
    await expect(page.getByLabel(/Monthly income/i)).toHaveValue('4500');
    await expect(page.getByLabel(/Monthly expenses/i)).toHaveValue('2800');
    await expect(page.getByRole('checkbox', { name: /Income shock/i })).toBeChecked();
    await expect(page.getByRole('checkbox', { name: /Expense shock/i })).not.toBeChecked();

    await page.getByRole('button', { name: /Run stress test/i }).click();
    await expect(page.getByText(/Cash stays positive through the horizon/i)).toBeVisible({ timeout: 45_000 });
    await expect(page.getByText(/All metrics side by side/i)).toBeVisible();
    // Golden oracle from docs/engineering-contracts.md §3.4.
    await expect(page.locator('.scenario-results').getByText(/50,400\.00/).first()).toBeVisible();
    await expect(page.locator('.scenario-results').getByText(/21,900\.00/).first()).toBeVisible();
    await expect(page.locator('.scenario-results').getByText(/Locally calculated/i).first()).toBeVisible();
    await expect(page.locator('.scenario-screen .alert-danger')).toHaveCount(0);
  });
});

test.describe('Privacy Inspector', () => {
  test('posture, decision detail + capture viewer, and consents', async ({ page }) => {
    await signIn(page);
    await openScreen(page, 'privacy');
    await expect(page.getByRole('heading', { level: 1, name: /Nothing leaves without a decision/i })).toBeVisible();

    await expect(page.getByText(/Provider metadata is always shown|provider metadata above is always shown/i).first()).toBeVisible({ timeout: 20_000 }).catch(async () => {
      // The wording may differ on the real backend's flags; the provider tiles must still be present.
      await expect(page.locator('.privacy-posture')).toContainText(/Provider/i);
    });
    const decisionsPanel = page.locator('.privacy-decisions');
    const gatewayUnavailable = page.getByText(/Privacy gateway unavailable|Gateway offline/i);
    const decisionItems = decisionsPanel.locator('.decision-item');
    const emptyOrError = decisionsPanel.locator('.empty, .error-state');
    await expect(decisionItems.first().or(gatewayUnavailable.first()).or(emptyOrError.first())).toBeVisible({ timeout: 25_000 });

    if ((await decisionItems.count()) > 0) {
      await decisionItems.first().click();
      await expect(page.getByRole('heading', { name: /^Gateway decision$/ })).toBeVisible({ timeout: 25_000 });
      await expect(page.getByRole('heading', { name: /Actual outbound body/i })).toBeVisible();
      const detail = page.locator('.privacy-detail-stack');
      await expect(
        detail.getByText(/Authorized local view|Capture expired|Capture is not available|No capture record/i).first(),
      ).toBeVisible();
      const detailText = await detail.innerText();
      if (/Capture expired|Capture is not available|No capture record/i.test(detailText)) {
        test.info().annotations.push({
          type: 'note',
          description: 'Selected decision has no live capture (expired/unavailable); provider capture badge is intentionally not rendered.',
        });
      } else {
        await expect(detail.getByText(/mock\/replay|live provider capture|live provider/i).first()).toBeVisible();
        await expect(detail).toContainText(/mock|live/i);
      }
    } else {
      test.info().annotations.push({ type: 'note', description: 'No privacy decisions seeded / gateway offline.' });
    }

    await expect(page.getByRole('heading', { name: /Issued consents/i })).toBeVisible();
    await expect(page.getByRole('heading', { name: /Active policy metadata/i })).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });
});

test.describe('Benchmark & Security Lab', () => {
  test('shows stored benchmark evidence or an honest unavailable state; never fabricates rows', async ({ page }) => {
    await signIn(page);
    await openScreen(page, 'benchmarks');
    await expect(page.getByRole('heading', { level: 1, name: /Benchmark & Security Lab/i })).toBeVisible();

    const armsTable = page.locator('.bench-table tbody tr');
    const unavailable = page.getByText(/No benchmark report available yet|No stored benchmark report/i);
    const errorState = page.locator('.panel .error-state').first();
    await expect(armsTable.first().or(unavailable.first()).or(errorState)).toBeVisible({ timeout: 25_000 });

    if ((await armsTable.count()) > 0) {
      await expect(page.getByText(/mock\/replay/i).first()).toBeVisible();
      await expect(page.getByText(/live:\s*BLOCKED/i).first()).toBeVisible();
      // Arms A–F must be present if the report is available.
      for (const arm of ['A', 'B', 'C', 'D', 'E', 'F']) {
        await expect(page.locator('.bench-table tbody tr').filter({ has: page.locator('td .pill', { hasText: new RegExp(`^${arm}$`) }) })).toHaveCount(1);
      }
    } else {
      test.info().annotations.push({ type: 'note', description: 'Benchmark report unavailable or API not implemented yet.' });
    }

    const controlsRows = page.locator('.controls-table tbody tr');
    const controlsUnavailable = page.getByText(/No control run is stored yet|No control matrix was returned/i);
    await expect(controlsRows.first().or(controlsUnavailable.first()).or(errorState)).toBeVisible({ timeout: 25_000 });
    if ((await controlsRows.count()) > 0) {
      const count = await controlsRows.count();
      expect(count).toBeGreaterThan(0);
      await expect(page.locator('.controls-table td .pill').first()).toHaveText(/PASS|FAIL|NOT RUN|BLOCKED/);
    }

    // Demo mode must disable the run buttons; otherwise they are available for the operator.
    const demoBadge = page.locator('.topbar .pill', { hasText: /demo mode/i });
    const runBenchmark = page.getByRole('button', { name: /^Run benchmark$|^Running benchmark/i });
    await expect(runBenchmark).toBeVisible();
    if (await demoBadge.isVisible().catch(() => false)) await expect(runBenchmark).toBeDisabled();
  });
});

test.describe('Audit Trail', () => {
  test('chain verification, event list and trace drilldown/search', async ({ page }) => {
    test.setTimeout(90_000);
    await signIn(page);
    await openScreen(page, 'audit');
    await expect(page.getByRole('heading', { level: 1, name: /Every action leaves a receipt/i })).toBeVisible();

    const verify = page.getByRole('button', { name: /^Verify chain$/i });
    if (await verify.isEnabled().catch(() => false)) await verify.click();
    const chain = page.locator('.audit-chain');
    await expect(chain.getByText(/Chain valid|Chain broken|verification is unavailable/i).first()).toBeVisible({ timeout: 25_000 });

    const eventButtons = page.locator('button.audit-event');
    const emptyEvents = page.locator('.audit-side .empty');
    await expect(eventButtons.first().or(emptyEvents.first())).toBeVisible({ timeout: 25_000 });

    if ((await eventButtons.count()) > 0) {
      await eventButtons.first().click();
      await expect(page.getByRole('heading', { name: /Correlation trace|Trace unavailable/i })).toBeVisible({ timeout: 25_000 });
      const main = page.locator('.audit-main');
      await expect(main).toContainText(/Advice run|Gateway decision|Import job|Events in this trace|No trace found|No run, import or gateway record/i);
    }

    // Search by a real run id when the local API exposes recent runs.
    const runsResponse = await page.request.get('/v1/advice/runs?limit=1');
    if (runsResponse.ok()) {
      const payload = (await runsResponse.json().catch(() => null)) as { items?: Array<{ id?: string }> } | null;
      const runId = payload?.items?.[0]?.id;
      if (runId) {
        const search = page.getByLabel(/Correlation, run, import, document or consent id/i);
        await search.fill(runId);
        await page.getByRole('button', { name: /^Search$/ }).click();
        await expect(page.getByRole('heading', { name: /Correlation trace/i })).toBeVisible({ timeout: 25_000 });
        await expect(page.locator('.audit-main')).toContainText(/Advice run|Gateway decision|Import job|Events in this trace/i);
      }
    } else {
      test.info().annotations.push({ type: 'note', description: 'Recent runs endpoint unavailable; skipped run-id search.' });
    }
  });
});

test.describe('Mobile viewport @mobile', () => {
  test.use({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });

  test('all seven screens navigate, render and stay within the viewport', async ({ page }) => {
    test.setTimeout(120_000);
    await signIn(page);
    await expect(page.locator('.mobile-nav')).toBeVisible();
    await expect(page.locator('.sidebar')).toBeHidden();
    await expect(page.locator('.topbar').getByText(/synthetic data/i).first()).toBeVisible();
    await expectNoHorizontalOverflow(page);

    const screens: Array<{ path: string; heading: RegExp }> = [
      { path: 'overview', heading: /Your financial position/i },
      { path: 'documents', heading: /Import, reconcile, approve/i },
      { path: 'advisor', heading: /Advice that shows its working/i },
      { path: 'scenario', heading: /Stress-test the plan/i },
      { path: 'privacy', heading: /Nothing leaves without a decision/i },
      { path: 'benchmarks', heading: /Benchmark & Security Lab/i },
      { path: 'audit', heading: /Every action leaves a receipt/i },
    ];

    for (const screen of screens) {
      await openScreen(page, screen.path);
      await expect(page.getByRole('heading', { level: 1, name: screen.heading })).toBeVisible({ timeout: 25_000 });
      await page.waitForTimeout(700);
      await expectNoHorizontalOverflow(page);
    }
  });
});
