import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, isAbortError, isApiError } from '../api';
import { ScenarioChart } from '../components/charts';
import { Icon } from '../components/icons';
import {
  Alert,
  Badge,
  Button,
  Digest,
  EmptyState,
  Field,
  KeyValueGrid,
  LoadingBlock,
  PageIntro,
  Panel,
  StructuredValue,
} from '../components/ui';
import {
  describeDetails,
  errorText,
  formatDate,
  formatMoney,
  formatRatioPct,
  formatSignedMoney,
  humanizeKey,
  parseAmountToMinor,
} from '../format';
import { useDocumentTitle } from '../hooks';
import type {
  MonteCarloResult,
  ScenarioAdjustment,
  ScenarioBaseline,
  ScenarioEntry,
  ScenarioMonthlyRow,
  ScenarioRequest,
  ScenarioResponse,
} from '../types';
import './ScenarioScreen.css';

const HORIZONS = [3, 6, 12, 24];
const GOLDEN_HINT =
  '30,000 starting cash · 4,500 monthly income · 2,800 monthly expenses · income loss of 100% for months 1–3 · 15,000 purchase in month 6 · 12 months';

function toNumber(value: string): number | null {
  const trimmed = value.trim().replace(',', '.');
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  return Number.isFinite(parsed) ? parsed : null;
}

function metricLabel(key: string): string {
  const labels: Record<string, string> = {
    initial_cash_minor: 'Initial cash',
    end_cash_minor: 'End cash',
    min_cash_minor: 'Minimum cash',
    min_cash_month: 'Minimum cash month',
    first_shortfall_month: 'First shortfall',
    runway_months: 'Runway',
    total_income_minor: 'Total income',
    total_expenses_minor: 'Total expenses',
    one_off_outflow_minor: 'One-off outflows',
    net_change_minor: 'Net change',
    net_worth_impact_minor: 'Net worth impact',
  };
  return labels[key] ?? humanizeKey(key);
}

function formatMetric(key: string, value: unknown, currency: string): string {
  if (value === null || value === undefined) {
    if (key === 'first_shortfall_month') return 'None within horizon';
    if (key === 'runway_months') return 'Beyond horizon';
    return '—';
  }
  if (typeof value !== 'number' || !Number.isFinite(value)) return String(value);
  if (key === 'first_shortfall_month') return `Month ${value}`;
  if (key === 'runway_months') return value === 0 ? 'Immediate' : `${value} months`;
  if (key === 'min_cash_month') return `Month ${value}`;
  if (/_minor$/.test(key)) {
    return key === 'net_worth_impact_minor' || key === 'net_change_minor'
      ? formatSignedMoney(value, currency)
      : formatMoney(value, currency);
  }
  return value.toLocaleString('en-US', { maximumFractionDigits: 2 });
}

interface Verdict {
  tone: 'success' | 'danger' | 'info';
  title: string;
  lines: string[];
}

function buildVerdict(
  base: ScenarioEntry | undefined,
  stress: ScenarioEntry | undefined,
  currency: string,
): Verdict | null {
  const stressMetrics = stress?.metrics;
  if (!stressMetrics) return null;
  const firstShort = stressMetrics.first_shortfall_month;
  const stressEnd = stressMetrics.end_cash_minor;
  const baseEnd = base?.metrics?.end_cash_minor;
  const diff = typeof stressEnd === 'number' && typeof baseEnd === 'number' ? stressEnd - baseEnd : null;
  const lines: string[] = [];
  if (typeof stressEnd === 'number' && typeof baseEnd === 'number' && diff !== null) {
    lines.push(
      `Ending cash is ${formatMoney(stressEnd, currency)} under stress versus ${formatMoney(baseEnd, currency)} for the baseline (${formatSignedMoney(diff, currency)} difference).`,
    );
  }
  if (typeof firstShort === 'number') {
    return {
      tone: 'danger',
      title: `Cash turns negative in month ${firstShort}`,
      lines,
    };
  }
  const minCash = stressMetrics.min_cash_minor;
  if (typeof minCash === 'number') {
    lines.push(`Lowest cash across the horizon is ${formatMoney(minCash, currency)} including the starting month.`);
  }
  return { tone: 'success', title: 'Cash stays positive through the horizon', lines };
}

export function ScenarioScreen() {
  useDocumentTitle('Scenario Lab');
  const mounted = useRef(true);
  const abortRef = useRef<AbortController | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      abortRef.current?.abort();
    };
  }, []);

  const [horizon, setHorizon] = useState('12');
  const [baselineMode, setBaselineMode] = useState<'derived' | 'explicit'>('derived');
  const [initialCash, setInitialCash] = useState('30000');
  const [monthlyIncome, setMonthlyIncome] = useState('4500');
  const [monthlyExpenses, setMonthlyExpenses] = useState('2800');

  const [incomeOn, setIncomeOn] = useState(true);
  const [incomeStart, setIncomeStart] = useState('1');
  const [incomeDuration, setIncomeDuration] = useState('3');
  const [incomeReduction, setIncomeReduction] = useState('100');

  const [expenseOn, setExpenseOn] = useState(false);
  const [expenseStart, setExpenseStart] = useState('1');
  const [expenseDuration, setExpenseDuration] = useState('3');
  const [expenseIncrease, setExpenseIncrease] = useState('20');

  const [purchaseOn, setPurchaseOn] = useState(true);
  const [purchaseMonth, setPurchaseMonth] = useState('6');
  const [purchaseAmount, setPurchaseAmount] = useState('15000');
  const [purchaseCurrency, setPurchaseCurrency] = useState('EUR');

  const [fxOn, setFxOn] = useState(false);
  const [fxChange, setFxChange] = useState('10');
  const [drawdownOn, setDrawdownOn] = useState(false);
  const [drawdown, setDrawdown] = useState('20');
  const [rateOn, setRateOn] = useState(false);
  const [rateBps, setRateBps] = useState('100');

  const [mcOn, setMcOn] = useState(false);
  const [mcPaths, setMcPaths] = useState('5000');
  const [mcSeed, setMcSeed] = useState('42');

  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<ScenarioResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [errors, setErrors] = useState<string[]>([]);

  const applyGoldenPreset = () => {
    setHorizon('12');
    setBaselineMode('explicit');
    setInitialCash('30000');
    setMonthlyIncome('4500');
    setMonthlyExpenses('2800');
    setIncomeOn(true);
    setIncomeStart('1');
    setIncomeDuration('3');
    setIncomeReduction('100');
    setExpenseOn(false);
    setExpenseStart('1');
    setExpenseDuration('3');
    setExpenseIncrease('20');
    setPurchaseOn(true);
    setPurchaseMonth('6');
    setPurchaseAmount('15000');
    setPurchaseCurrency('EUR');
    setFxOn(false);
    setDrawdownOn(false);
    setRateOn(false);
    setMcOn(false);
    setMcPaths('5000');
    setMcSeed('42');
    setErrors([]);
    setError(null);
    setResult(null);
  };

  const buildPayload = (): { payload: ScenarioRequest | null; errors: string[] } => {
    const problems: string[] = [];
    const add = (message: string) => {
      problems.push(message);
    };

    const whole = (raw: string, label: string, min: number, max: number): number | null => {
      const value = toNumber(raw);
      if (value === null || !Number.isInteger(value) || value < min || value > max) {
        add(`${label} must be a whole number between ${min} and ${max}.`);
        return null;
      }
      return value;
    };
    const decimal = (raw: string, label: string, min: number, max: number): number | null => {
      const value = toNumber(raw);
      if (value === null || value < min || value > max) {
        add(`${label} must be a number between ${min} and ${max}.`);
        return null;
      }
      return value;
    };
    const amount = (raw: string, label: string, positive = false): number | null => {
      const minor = parseAmountToMinor(raw);
      if (minor === null || (positive ? minor <= 0 : minor < 0)) {
        add(`${label} must be a ${positive ? 'positive' : 'non-negative'} amount with up to two decimals (for example 15000.00).`);
        return null;
      }
      return minor;
    };

    const h = whole(horizon, 'Horizon', 1, 60);
    const maxMonth = h ?? 60;

    let baseline: ScenarioBaseline | undefined;
    if (baselineMode === 'explicit') {
      const cash = amount(initialCash, 'Initial cash');
      const income = amount(monthlyIncome, 'Monthly income');
      const expenses = amount(monthlyExpenses, 'Monthly expenses');
      baseline = {
        initial_cash_minor: cash ?? 0,
        monthly_income_minor: income ?? 0,
        monthly_expenses_minor: expenses ?? 0,
        currency: 'EUR',
      };
    }

    const adjustments: ScenarioAdjustment[] = [];

    if (incomeOn) {
      const start = whole(incomeStart, 'Income shock start month', 1, maxMonth);
      const duration = whole(incomeDuration, 'Income shock duration', 1, maxMonth);
      const reduction = decimal(incomeReduction, 'Income reduction', 1, 100);
      if (start !== null && duration !== null && reduction !== null) {
        adjustments.push({
          type: 'INCOME_SHOCK',
          params: { start_month: start, duration_months: duration, income_reduction_pct: reduction },
        });
      }
    }

    if (expenseOn) {
      const start = whole(expenseStart, 'Expense shock start month', 1, maxMonth);
      const duration = whole(expenseDuration, 'Expense shock duration', 1, maxMonth);
      const increase = decimal(expenseIncrease, 'Expense increase', 1, 500);
      if (start !== null && duration !== null && increase !== null) {
        adjustments.push({
          type: 'EXPENSE_SHOCK',
          params: { start_month: start, duration_months: duration, expense_increase_pct: increase },
        });
      }
    }

    if (purchaseOn) {
      const month = whole(purchaseMonth, 'Purchase month', 1, maxMonth);
      const value = amount(purchaseAmount, 'Purchase amount', true);
      const currency = purchaseCurrency.trim().toUpperCase();
      if (!/^[A-Z]{3}$/.test(currency)) add('Purchase currency must be a three-letter code such as EUR.');
      if (month !== null && value !== null && /^[A-Z]{3}$/.test(currency)) {
        adjustments.push({
          type: 'PLANNED_PURCHASE',
          params: { month, amount_minor: value, currency },
        });
      }
    }

    if (fxOn) {
      const change = decimal(fxChange, 'FX shock', -100, 100);
      if (change !== null) adjustments.push({ type: 'FX_SHOCK', params: { change_pct: change } });
    }

    if (drawdownOn) {
      const pct = decimal(drawdown, 'Asset drawdown', 0, 100);
      if (pct !== null) adjustments.push({ type: 'ASSET_DRAWDOWN', params: { drawdown_pct: pct } });
    }

    if (rateOn) {
      const bps = whole(rateBps, 'Rate change', -2000, 2000);
      if (bps !== null) adjustments.push({ type: 'RATE_CHANGE', params: { change_bps: bps } });
    }

    let seed: number | undefined;
    let paths: number | undefined;
    if (mcOn) {
      const pathsValue = whole(mcPaths, 'Monte Carlo paths', 100, 20000);
      const seedValue = whole(mcSeed, 'Monte Carlo seed', 0, 2147483647);
      if (pathsValue !== null) paths = pathsValue;
      if (seedValue !== null) seed = seedValue;
    }

    if (problems.length > 0 || h === null) return { payload: null, errors: problems };

    const payload: ScenarioRequest = {
      horizon_months: h,
      ...(baseline ? { baseline } : {}),
      scenarios: [
        { id: 'BASE', type: 'BASELINE' },
        { id: 'STRESS', type: 'STRESS', adjustments },
      ],
      ...(mcOn ? { monte_carlo: true, ...(seed !== undefined ? { seed } : {}), ...(paths !== undefined ? { paths } : {}) } : {}),
    };
    return { payload, errors: [] };
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (running) return;
    const built = buildPayload();
    setErrors(built.errors);
    setError(null);
    if (!built.payload || built.errors.length > 0) return;

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setRunning(true);
    setResult(null);
    try {
      const response = await api.scenarios(built.payload, controller.signal);
      if (controller.signal.aborted || !mounted.current) return;
      setResult(response);
    } catch (caught) {
      if (isAbortError(caught)) return;
      if (mounted.current) setError(caught);
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        if (mounted.current) setRunning(false);
      }
    }
  };

  const noShockSelected = !incomeOn && !expenseOn && !purchaseOn && !fxOn && !drawdownOn && !rateOn;
  const currency = result?.base_currency ?? 'EUR';
  const baseScenario = result?.scenarios?.find((entry) => entry.id === 'BASE' || entry.type === 'BASELINE') ?? result?.scenarios?.[0];
  const stressScenario =
    result?.scenarios?.find((entry) => entry.id === 'STRESS' || entry.type === 'STRESS') ??
    result?.scenarios?.find((entry) => entry !== baseScenario);
  const verdict = buildVerdict(baseScenario, stressScenario, currency);
  const monteCarlo: MonteCarloResult | null =
    stressScenario?.monte_carlo ?? result?.scenarios?.find((entry) => entry.monte_carlo)?.monte_carlo ?? null;
  const baselineView = result?.baseline;
  const metricKeys = Array.from(
    new Set([
      ...Object.keys(baseScenario?.metrics ?? {}),
      ...Object.keys(stressScenario?.metrics ?? {}),
    ]),
  );
  const orderedKeys = [
    'initial_cash_minor',
    'min_cash_minor',
    'min_cash_month',
    'first_shortfall_month',
    'runway_months',
    'end_cash_minor',
    'net_worth_impact_minor',
    'net_change_minor',
    'total_income_minor',
    'total_expenses_minor',
    'one_off_outflow_minor',
  ].filter((key) => metricKeys.includes(key));
  const extraKeys = metricKeys.filter((key) => !orderedKeys.includes(key));
  const comparisonKeys = [...orderedKeys, ...extraKeys];
  const monteCarloRequested = mcOn;
  const errorDetails = error instanceof Error && 'details' in error ? (error as { details?: unknown }).details : undefined;
  const apiCode = isApiError(error) ? error.code : null;
  const errorStatus = isApiError(error) ? error.status : 0;

  const baseMonthly: ScenarioMonthlyRow[] = (baseScenario?.monthly ?? []).filter((row) => row && typeof row === 'object');
  const stressMonthly: ScenarioMonthlyRow[] = (stressScenario?.monthly ?? []).filter((row) => row && typeof row === 'object');

  return (
    <div className="screen scenario-screen">
      <PageIntro
        kicker="Scenario Lab · deterministic stress testing"
        title="Stress-test the plan"
        lede="Shock income, spending, purchases, FX, asset values and rates. Each comparison is calculated locally by the deterministic engine and stays on this machine."
        actions={
          <>
            <Badge tone="emerald" dot>
              Locally calculated
            </Badge>
            <Button icon="flag" variant="secondary" onClick={applyGoldenPreset} disabled={running}>
              Load golden preset
            </Button>
          </>
        }
      />

      <div className="scenario-layout">
        {/* ------------------------------------------------------- form */}
        <form className="scenario-form" onSubmit={handleSubmit} noValidate>
          <Panel
            kicker="Stress inputs"
            title="Design the shock"
            subtitle="Months are counted from the first forecast month. Adjustments apply only to the stress scenario; the baseline always runs unchanged."
            actions={running ? <Badge tone="blue" dot>Calculating…</Badge> : undefined}
          >
            <fieldset className="scenario-fieldset" disabled={running}>
              <div className="stack stack-lg">
                <fieldset className="form-section">
                  <legend>Baseline &amp; horizon</legend>
                  <div className="choice-grid baseline-grid" role="group" aria-label="Baseline source">
                    <button
                      type="button"
                      className="choice-card"
                      aria-pressed={baselineMode === 'derived'}
                      onClick={() => setBaselineMode('derived')}
                    >
                      <span className="choice-card-title">
                        <Icon name="bank" size={15} /> Ledger-derived baseline
                      </span>
                      <span className="choice-card-desc">
                        Use liquid funds, trailing median income and expenses, holdings and debt from your snapshot.
                      </span>
                    </button>
                    <button
                      type="button"
                      className="choice-card"
                      aria-pressed={baselineMode === 'explicit'}
                      onClick={() => setBaselineMode('explicit')}
                    >
                      <span className="choice-card-title">
                        <Icon name="edit" size={15} /> Explicit baseline
                      </span>
                      <span className="choice-card-desc">
                        Enter your own starting cash, monthly income and monthly expenses. Reproducible and easy to share.
                      </span>
                    </button>
                  </div>
                  <div className="form-grid">
                    <Field label="Horizon" hint="Forecast window in months.">
                      <select className="select" value={horizon} onChange={(event) => setHorizon(event.target.value)}>
                        {HORIZONS.map((value) => (
                          <option key={value} value={String(value)}>
                            {value} months
                          </option>
                        ))}
                      </select>
                    </Field>
                  </div>
                  {baselineMode === 'explicit' ? (
                    <>
                      <div className="form-grid cols-3">
                        <Field label="Starting cash" hint="EUR, e.g. 30000.00">
                          <input
                            className="input mono"
                            inputMode="decimal"
                            value={initialCash}
                            onChange={(event) => setInitialCash(event.target.value)}
                          />
                        </Field>
                        <Field label="Monthly income" hint="EUR, e.g. 4500.00">
                          <input
                            className="input mono"
                            inputMode="decimal"
                            value={monthlyIncome}
                            onChange={(event) => setMonthlyIncome(event.target.value)}
                          />
                        </Field>
                        <Field label="Monthly expenses" hint="EUR, e.g. 2800.00">
                          <input
                            className="input mono"
                            inputMode="decimal"
                            value={monthlyExpenses}
                            onChange={(event) => setMonthlyExpenses(event.target.value)}
                          />
                        </Field>
                      </div>
                      <p className="inline-note">
                        The explicit baseline sets cash, income and expenses only; investment, FX and debt exposures stay
                        at zero. Use the ledger-derived baseline to include those balances.
                      </p>
                    </>
                  ) : (
                    <p className="inline-note">
                      The engine derives starting cash from liquid funds, recurring monthly income and expenses from
                      trailing medians, and exposures from your holdings and liabilities.
                    </p>
                  )}
                </fieldset>

                <fieldset className="form-section">
                  <legend>Income &amp; spending shocks</legend>
                  <div className="shock-card">
                    <label className="check shock-toggle">
                      <input
                        type="checkbox"
                        checked={incomeOn}
                        onChange={(event) => setIncomeOn(event.target.checked)}
                      />
                      <span>
                        <strong>Income shock</strong>
                        <span className="shock-desc">Reduce income for a window of months.</span>
                      </span>
                    </label>
                    <div className="form-grid cols-3">
                      <Field label="Start month" hint="1 = first forecast month">
                        <input
                          className="input mono"
                          type="number"
                          min={1}
                          step={1}
                          value={incomeStart}
                          onChange={(event) => setIncomeStart(event.target.value)}
                          disabled={!incomeOn}
                        />
                      </Field>
                      <Field label="Duration (months)">
                        <input
                          className="input mono"
                          type="number"
                          min={1}
                          step={1}
                          value={incomeDuration}
                          onChange={(event) => setIncomeDuration(event.target.value)}
                          disabled={!incomeOn}
                        />
                      </Field>
                      <Field label="Income reduction (%)">
                        <input
                          className="input mono"
                          type="number"
                          min={1}
                          max={100}
                          step="any"
                          value={incomeReduction}
                          onChange={(event) => setIncomeReduction(event.target.value)}
                          disabled={!incomeOn}
                        />
                      </Field>
                    </div>
                  </div>
                  <div className="shock-card">
                    <label className="check shock-toggle">
                      <input
                        type="checkbox"
                        checked={expenseOn}
                        onChange={(event) => setExpenseOn(event.target.checked)}
                      />
                      <span>
                        <strong>Expense shock</strong>
                        <span className="shock-desc">Increase recurring expenses for a window of months.</span>
                      </span>
                    </label>
                    <div className="form-grid cols-3">
                      <Field label="Start month">
                        <input
                          className="input mono"
                          type="number"
                          min={1}
                          step={1}
                          value={expenseStart}
                          onChange={(event) => setExpenseStart(event.target.value)}
                          disabled={!expenseOn}
                        />
                      </Field>
                      <Field label="Duration (months)">
                        <input
                          className="input mono"
                          type="number"
                          min={1}
                          step={1}
                          value={expenseDuration}
                          onChange={(event) => setExpenseDuration(event.target.value)}
                          disabled={!expenseOn}
                        />
                      </Field>
                      <Field label="Expense increase (%)">
                        <input
                          className="input mono"
                          type="number"
                          min={1}
                          max={500}
                          step="any"
                          value={expenseIncrease}
                          onChange={(event) => setExpenseIncrease(event.target.value)}
                          disabled={!expenseOn}
                        />
                      </Field>
                    </div>
                  </div>
                  <div className="shock-card">
                    <label className="check shock-toggle">
                      <input
                        type="checkbox"
                        checked={purchaseOn}
                        onChange={(event) => setPurchaseOn(event.target.checked)}
                      />
                      <span>
                        <strong>Planned purchase</strong>
                        <span className="shock-desc">A one-off outflow in a chosen month.</span>
                      </span>
                    </label>
                    <div className="form-grid cols-3">
                      <Field label="Month">
                        <input
                          className="input mono"
                          type="number"
                          min={1}
                          step={1}
                          value={purchaseMonth}
                          onChange={(event) => setPurchaseMonth(event.target.value)}
                          disabled={!purchaseOn}
                        />
                      </Field>
                      <Field label="Amount" hint="Major units, e.g. 15000">
                        <input
                          className="input mono"
                          inputMode="decimal"
                          value={purchaseAmount}
                          onChange={(event) => setPurchaseAmount(event.target.value)}
                          disabled={!purchaseOn}
                        />
                      </Field>
                      <Field label="Currency">
                        <input
                          className="input mono"
                          maxLength={3}
                          value={purchaseCurrency}
                          onChange={(event) => setPurchaseCurrency(event.target.value.toUpperCase())}
                          disabled={!purchaseOn}
                        />
                      </Field>
                    </div>
                  </div>
                </fieldset>

                <fieldset className="form-section">
                  <legend>Market &amp; balance-sheet shocks</legend>
                  <p className="inline-note">
                    These adjustments affect net worth and interest, not cash flow directly (unless interest changes the
                    monthly result).
                  </p>
                  <div className="shock-grid">
                    <div className="shock-card">
                      <label className="check shock-toggle">
                        <input type="checkbox" checked={fxOn} onChange={(event) => setFxOn(event.target.checked)} />
                        <span>
                          <strong>FX shock</strong>
                          <span className="shock-desc">Foreign-currency assets move.</span>
                        </span>
                      </label>
                      <Field label="FX change (%)" hint="-100 to 100">
                        <input
                          className="input mono"
                          type="number"
                          step="any"
                          value={fxChange}
                          onChange={(event) => setFxChange(event.target.value)}
                          disabled={!fxOn}
                        />
                      </Field>
                    </div>
                    <div className="shock-card">
                      <label className="check shock-toggle">
                        <input
                          type="checkbox"
                          checked={drawdownOn}
                          onChange={(event) => setDrawdownOn(event.target.checked)}
                        />
                        <span>
                          <strong>Asset drawdown</strong>
                          <span className="shock-desc">Investments fall in value.</span>
                        </span>
                      </label>
                      <Field label="Drawdown (%)" hint="0 to 100">
                        <input
                          className="input mono"
                          type="number"
                          min={0}
                          max={100}
                          step="any"
                          value={drawdown}
                          onChange={(event) => setDrawdown(event.target.value)}
                          disabled={!drawdownOn}
                        />
                      </Field>
                    </div>
                    <div className="shock-card">
                      <label className="check shock-toggle">
                        <input type="checkbox" checked={rateOn} onChange={(event) => setRateOn(event.target.checked)} />
                        <span>
                          <strong>Rate change</strong>
                          <span className="shock-desc">Interest on cash and variable debt.</span>
                        </span>
                      </label>
                      <Field label="Rate change (bps)" hint="-2000 to 2000">
                        <input
                          className="input mono"
                          type="number"
                          step={1}
                          value={rateBps}
                          onChange={(event) => setRateBps(event.target.value)}
                          disabled={!rateOn}
                        />
                      </Field>
                    </div>
                  </div>
                </fieldset>

                <fieldset className="form-section">
                  <legend>Monte Carlo</legend>
                  <label className="check">
                    <input type="checkbox" checked={mcOn} onChange={(event) => setMcOn(event.target.checked)} />
                    <span>
                      <strong>Simulate paths</strong>
                      <span className="shock-desc">
                        Estimate the probability of a shortfall using seeded random income and expense variation.
                      </span>
                    </span>
                  </label>
                  <div className="form-grid">
                    <Field label="Paths" hint="100–20,000, default 5,000">
                      <input
                        className="input mono"
                        type="number"
                        min={100}
                        max={20000}
                        step={100}
                        value={mcPaths}
                        onChange={(event) => setMcPaths(event.target.value)}
                        disabled={!mcOn}
                      />
                    </Field>
                    <Field label="Seed" hint="Deterministic; same seed → same result">
                      <input
                        className="input mono"
                        type="number"
                        min={0}
                        step={1}
                        value={mcSeed}
                        onChange={(event) => setMcSeed(event.target.value)}
                        disabled={!mcOn}
                      />
                    </Field>
                  </div>
                </fieldset>

                {errors.length > 0 ? (
                  <Alert tone="danger" title="Check these inputs">
                    <ul className="plain-list">
                      {errors.map((message, index) => (
                        <li key={index}>{message}</li>
                      ))}
                    </ul>
                  </Alert>
                ) : null}
                {noShockSelected ? (
                  <Alert tone="info" title="No shocks enabled">
                    <p>The stress scenario will have no adjustments and will match the baseline. Enable a shock to see a difference.</p>
                  </Alert>
                ) : null}

                <div className="form-actions">
                  <Button type="submit" variant="primary" size="lg" icon="play" loading={running} disabled={running}>
                    Run stress test
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="lg"
                    onClick={() => {
                      setErrors([]);
                      setError(null);
                      setResult(null);
                    }}
                    disabled={running || (!result && !error && errors.length === 0)}
                  >
                    Reset view
                  </Button>
                </div>
                <p className="inline-note">
                  “Load golden preset” fills the documented reference case: {GOLDEN_HINT}. Every result is{' '}
                  <strong>locally calculated</strong>; nothing is sent to a provider.
                </p>
              </div>
            </fieldset>
          </Panel>
        </form>

        {/* ---------------------------------------------------- results */}
        <div className="scenario-results" aria-live="polite">
          {running ? (
            <Panel kicker="Stress test" title="Calculating baseline and stress paths…">
              <LoadingBlock label="Running the deterministic scenario engine…" lines={7} />
            </Panel>
          ) : null}

          {error && !running ? (
            <Alert
              tone="danger"
              title={
                errorStatus === 422
                  ? 'Scenario inputs were not accepted'
                  : 'The scenario engine could not complete this run'
              }
            >
              <p>{errorText(error)}</p>
              {errorStatus === 422 ? (
                <p className="alert-hint">
                  The local engine validates every scenario and adjustment. Adjust the values above and try again.
                </p>
              ) : null}
              {apiCode ? (
                <p className="error-meta">
                  <code>{apiCode}</code>
                  {errorStatus ? <span> · HTTP {errorStatus}</span> : null}
                </p>
              ) : null}
              {describeDetails(errorDetails).length > 0 ? (
                <ul className="error-details">
                  {describeDetails(errorDetails).map((line, index) => (
                    <li key={index}>{line}</li>
                  ))}
                </ul>
              ) : null}
            </Alert>
          ) : null}

          {!running && !result && !error ? (
            <Panel kicker="Result" title="Your comparison will appear here">
              <EmptyState icon="scenario" title="No stress test has been run yet">
                <p>
                  Load the golden preset or design your own shock. Results compare the baseline with the stressed path
                  using a locally calculated chart and exact metrics.
                </p>
              </EmptyState>
            </Panel>
          ) : null}

          {result && !running ? (
            <>
              <Panel
                kicker={`Comparison · as of ${formatDate(result.as_of)} · ${result.horizon_months ?? '—'}-month horizon`}
                title="Baseline vs stress"
                actions={
                  <>
                    <Badge tone="emerald" dot>
                      Locally calculated
                    </Badge>
                    <Badge tone="neutral">{currency}</Badge>
                  </>
                }
              >
                <div className="stack">
                  {verdict ? (
                    <div className={`verdict verdict-${verdict.tone}`} role="status">
                      <p className="verdict-title">
                        <Icon name={verdict.tone === 'danger' ? 'alert' : 'checkCircle'} size={17} />
                        {verdict.title}
                      </p>
                      {verdict.lines.map((line, index) => (
                        <p className="verdict-text" key={index}>
                          {line}
                        </p>
                      ))}
                    </div>
                  ) : null}

                  {baseScenario && stressScenario ? (
                    <div className="scenario-kpis">
                      {[
                        { key: 'min_cash_minor', label: 'Minimum cash' },
                        { key: 'first_shortfall_month', label: 'First shortfall' },
                        { key: 'runway_months', label: 'Runway' },
                        { key: 'end_cash_minor', label: 'End cash' },
                        { key: 'net_worth_impact_minor', label: 'Net worth impact' },
                      ].map((item) => {
                        const stressValue = stressScenario.metrics?.[item.key];
                        const baseValue = baseScenario.metrics?.[item.key];
                        return (
                          <div className="scenario-kpi" key={item.key}>
                            <span className="scenario-kpi-label">{item.label}</span>
                            <strong
                              className={
                                item.key === 'first_shortfall_month' && typeof stressValue === 'number'
                                  ? 'text-red'
                                  : item.key === 'min_cash_minor' && typeof stressValue === 'number' && stressValue < 0
                                    ? 'text-red'
                                    : ''
                              }
                            >
                              {formatMetric(item.key, stressValue, currency)}
                            </strong>
                            <span className="scenario-kpi-base">
                              Baseline: {formatMetric(item.key, baseValue, currency)}
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  ) : null}

                  <div className="scenario-chart-block">
                    <h3 className="result-section-title">Ending cash path</h3>
                    {baseMonthly.length > 0 || stressMonthly.length > 0 ? (
                      <ScenarioChart
                        baseline={baseMonthly}
                        stress={stressMonthly}
                        currency={currency}
                        stressLabel="Stress"
                      />
                    ) : (
                      <EmptyState icon="scenario" title="No monthly rows were returned" compact>
                        <p>The engine returned metrics but no monthly cash path to chart.</p>
                      </EmptyState>
                    )}
                  </div>

                  {comparisonKeys.length > 0 ? (
                    <details className="scenario-metrics" open>
                      <summary>All metrics side by side</summary>
                      <div className="table-wrap">
                        <table className="data-table compact no-min">
                          <caption className="sr-only">Baseline and stress metrics</caption>
                          <thead>
                            <tr>
                              <th scope="col">Metric</th>
                              <th scope="col" className="num">
                                Baseline
                              </th>
                              <th scope="col" className="num">
                                Stress
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {comparisonKeys.map((key) => (
                              <tr key={key}>
                                <td>{metricLabel(key)}</td>
                                <td className="num">{formatMetric(key, baseScenario?.metrics?.[key], currency)}</td>
                                <td className="num">{formatMetric(key, stressScenario?.metrics?.[key], currency)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </details>
                  ) : null}
                </div>
              </Panel>

              <Panel
                kicker="Monte Carlo"
                title="Shortfall probability under uncertainty"
                subtitle={
                  monteCarlo
                    ? `Deterministic seeded simulation · ${monteCarlo.paths ?? mcPaths} paths · seed ${monteCarlo.seed ?? mcSeed}`
                    : undefined
                }
                actions={monteCarlo ? <Badge tone="emerald" dot>Locally calculated</Badge> : undefined}
              >
                {monteCarlo ? (
                  <div className="stack">
                    <div className="scenario-mc-grid">
                      <div className="scenario-kpi">
                        <span className="scenario-kpi-label">Probability of shortfall</span>
                        <strong
                          className={
                            typeof monteCarlo.probability_shortfall === 'number' && monteCarlo.probability_shortfall > 0.2
                              ? 'text-amber'
                              : ''
                          }
                        >
                          {formatRatioPct(monteCarlo.probability_shortfall, 1)}
                        </strong>
                        <span className="scenario-kpi-base">Share of paths with cash below zero</span>
                      </div>
                      <div className="scenario-kpi">
                        <span className="scenario-kpi-label">P10 end cash</span>
                        <strong>{formatMoney(monteCarlo.p10_end_cash_minor, currency)}</strong>
                        <span className="scenario-kpi-base">Unlucky path (10th percentile)</span>
                      </div>
                      <div className="scenario-kpi">
                        <span className="scenario-kpi-label">P50 end cash</span>
                        <strong>{formatMoney(monteCarlo.p50_end_cash_minor, currency)}</strong>
                        <span className="scenario-kpi-base">Median path</span>
                      </div>
                      <div className="scenario-kpi">
                        <span className="scenario-kpi-label">P90 end cash</span>
                        <strong>{formatMoney(monteCarlo.p90_end_cash_minor, currency)}</strong>
                        <span className="scenario-kpi-base">Favourable path (90th percentile)</span>
                      </div>
                    </div>
                    {monteCarlo.distribution ? (
                      <details className="scenario-raw">
                        <summary>Distribution buckets</summary>
                        <StructuredValue value={monteCarlo.distribution} />
                      </details>
                    ) : null}
                    <p className="inline-note">
                      Monte Carlo adds seeded variation around the stress path. It is still a local model with the
                      assumptions listed below — not a market forecast.
                    </p>
                  </div>
                ) : monteCarloRequested ? (
                  <Alert tone="info" title="No simulation returned">
                    <p>
                      Monte Carlo was requested, but the response did not include simulation results. The deterministic
                      comparison above is unaffected.
                    </p>
                  </Alert>
                ) : (
                  <EmptyState icon="scenario" title="Monte Carlo was not requested" compact>
                    <p>Enable “Simulate paths” in the form to estimate the probability of a shortfall.</p>
                  </EmptyState>
                )}
              </Panel>

              <Panel
                kicker="Method"
                title="Baseline, assumptions and limits"
                actions={
                  <Badge tone={result.calculated_locally === false ? 'amber' : 'emerald'} dot>
                    Locally calculated
                  </Badge>
                }
              >
                <div className="stack">
                  {baselineView ? (
                    <KeyValueGrid
                      columns={4}
                      items={[
                        {
                          label: 'Baseline source',
                          value: baselineView.derived !== false ? 'Derived from ledger' : 'Explicit inputs',
                        },
                        {
                          label: 'Starting cash',
                          value: formatMoney(baselineView.initial_cash_minor, baselineView.currency ?? currency),
                          mono: true,
                        },
                        {
                          label: 'Monthly income',
                          value: formatMoney(baselineView.monthly_income_minor, baselineView.currency ?? currency),
                          mono: true,
                        },
                        {
                          label: 'Monthly expenses',
                          value: formatMoney(baselineView.monthly_expenses_minor, baselineView.currency ?? currency),
                          mono: true,
                        },
                        {
                          label: 'Investments exposure',
                          value:
                            baselineView.investments_minor === undefined
                              ? '—'
                              : formatMoney(baselineView.investments_minor, baselineView.currency ?? currency),
                          mono: true,
                        },
                        {
                          label: 'Foreign assets',
                          value:
                            baselineView.foreign_assets_minor === undefined
                              ? '—'
                              : formatMoney(baselineView.foreign_assets_minor, baselineView.currency ?? currency),
                          mono: true,
                        },
                        {
                          label: 'Interest-bearing cash',
                          value:
                            baselineView.interest_bearing_cash_minor === undefined
                              ? '—'
                              : formatMoney(baselineView.interest_bearing_cash_minor, baselineView.currency ?? currency),
                          mono: true,
                        },
                        {
                          label: 'Variable-rate debt',
                          value:
                            baselineView.variable_rate_debt_minor === undefined
                              ? '—'
                              : formatMoney(baselineView.variable_rate_debt_minor, baselineView.currency ?? currency),
                          mono: true,
                        },
                      ]}
                    />
                  ) : null}
                  {(baselineView?.warnings?.length ?? 0) > 0 || (result.warnings?.length ?? 0) > 0 ? (
                    <Alert tone="warning" title="Baseline notes">
                      <ul className="plain-list">
                        {[...(baselineView?.warnings ?? []), ...(result.warnings ?? [])].map((warning, index) => (
                          <li key={index}>{warning}</li>
                        ))}
                      </ul>
                    </Alert>
                  ) : null}
                  <div className="grid cols-2">
                    <div className="answer-list-block">
                      <h4 className="subheading">Assumptions</h4>
                      {(result.assumptions ?? []).length > 0 ? (
                        <ul className="bullet-list">
                          {(result.assumptions ?? []).map((assumption, index) => (
                            <li key={index}>{assumption}</li>
                          ))}
                        </ul>
                      ) : (
                        <p className="inline-note">No assumptions were returned with this result.</p>
                      )}
                    </div>
                    <div className="answer-list-block">
                      <h4 className="subheading">Model limits &amp; provenance</h4>
                      <ul className="bullet-list">
                        <li>Deterministic cash-flow model; no market prediction or Monte Carlo guarantee.</li>
                        <li>Inputs digest: {result.inputs_digest ? <Digest value={result.inputs_digest} /> : 'not returned'}.</li>
                        <li>
                          Scenarios in this response:{' '}
                          <span className="mono">
                            {(result.scenarios ?? []).map((entry) => entry.id ?? '—').join(', ') || '—'}
                          </span>
                          . Percentages and month indices are validated before submission.
                        </li>
                      </ul>
                      {result.inputs_digest ? (
                        <details className="scenario-raw">
                          <summary>Inputs digest</summary>
                          <p className="evidence-snippet">
                            <span className="mono">{result.inputs_digest}</span>
                          </p>
                        </details>
                      ) : null}
                    </div>
                  </div>
                </div>
              </Panel>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}

