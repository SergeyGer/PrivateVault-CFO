import { api } from '../api';
import { AllocationDonut, CashflowChart } from '../components/charts';
import { Icon } from '../components/icons';
import {
  Alert,
  Badge,
  Button,
  EmptyState,
  ErrorState,
  PageIntro,
  Panel,
  ProgressBar,
  ScreenSkeleton,
} from '../components/ui';
import {
  assetClassLabel,
  cadenceLabel,
  formatDate,
  formatDateTime,
  formatMoney,
  formatNumber,
  formatPct,
  formatRatioPct,
  liquidityBandLabel,
} from '../format';
import { useAsync, useDocumentTitle } from '../hooks';
import type { Account, Goal, MoneyValue, OverviewResponse } from '../types';

function moneyText(value: MoneyValue | undefined, fallbackCurrency: string): string {
  if (value?.formatted) return value.formatted;
  return formatMoney(value?.amount_minor, value?.currency ?? fallbackCurrency);
}

function accountBalance(account: Account): number | null {
  if (account.is_liability) {
    if (typeof account.balance_display_minor === 'number') return account.balance_display_minor;
    if (typeof account.balance_base_minor === 'number') return Math.abs(account.balance_base_minor);
    if (typeof account.balance_minor === 'number') return Math.abs(account.balance_minor);
    return null;
  }
  if (typeof account.balance_display_minor === 'number') return account.balance_display_minor;
  if (typeof account.balance_base_minor === 'number') return account.balance_base_minor;
  if (typeof account.balance_minor === 'number') return account.balance_minor;
  return null;
}

function goalShare(goal: Goal): number {
  if (typeof goal.share === 'number' && Number.isFinite(goal.share)) return goal.share;
  if (
    typeof goal.current_saved_minor === 'number' &&
    typeof goal.target_amount_minor === 'number' &&
    goal.target_amount_minor > 0
  ) {
    return goal.current_saved_minor / goal.target_amount_minor;
  }
  return 0;
}

function runwayRatio(months: number | null | undefined, band: string | undefined): number {
  if (band === 'gt_12_months') return Math.min(1, (months ?? 12) / 24);
  if (band === 'non_positive') return 0.02;
  if (typeof months === 'number' && Number.isFinite(months)) return Math.min(1, Math.max(0.02, months / 24));
  return 0;
}

function runwayTone(months: number | null | undefined, band: string | undefined): 'emerald' | 'gold' | 'amber' | 'red' {
  if (band === 'non_positive' || (typeof months === 'number' && months <= 0)) return 'red';
  if (band === 'lt_1_month' || band === '1_to_3_months' || (typeof months === 'number' && months < 3)) return 'amber';
  if (band === '3_to_6_months' || (typeof months === 'number' && months < 6)) return 'gold';
  return 'emerald';
}

export function OverviewScreen() {
  useDocumentTitle('Overview');
  const { data, error, loading, reload } = useAsync<OverviewResponse>(
    (signal) => api.overview(signal),
    [],
  );

  if (loading) {
    return (
      <div className="screen">
        <PageIntro kicker="Private ledger" title="Your financial position" />
        <ScreenSkeleton cards={4} />
      </div>
    );
  }
  if (error || !data) {
    return (
      <div className="screen">
        <PageIntro
          kicker="Private ledger"
          title="Your financial position"
          lede="Net worth, cash flow and liquidity computed from your local ledger snapshot."
        />
        <ErrorState error={error} onRetry={reload} title="Could not load your overview" />
      </div>
    );
  }

  const currency = data.base_currency ?? 'EUR';
  const accounts = data.accounts ?? [];
  const liabilities = accounts.filter((account) => account.is_liability);
  const assetAccounts = accounts.filter((account) => !account.is_liability);
  const cashflow = data.cashflow ?? [];
  const allocation = data.asset_allocation ?? [];
  const recurring = data.recurring ?? [];
  const goals = data.goals ?? [];
  const warnings = data.warnings ?? [];
  const freshness = data.data_freshness ?? {};
  const netMinor = data.net_worth?.amount_minor;
  const savingsPct = data.savings_rate_pct;
  const runwayMonths = data.liquidity_runway_months;
  const runwayBand = data.liquidity_runway_band;
  const isEmpty =
    accounts.length === 0 &&
    cashflow.length === 0 &&
    recurring.length === 0 &&
    goals.length === 0 &&
    allocation.length === 0;

  return (
    <div className="screen overview-screen">
      <PageIntro
        kicker={`Overview · as of ${formatDate(data.as_of)}`}
        title="Your financial position"
        lede="Everything here is computed from your local ledger snapshot. Stale rates and import gaps are surfaced, never smoothed over."
        actions={
          <>
            {data.synthetic_data !== false ? (
              <Badge tone="gold" dot>
                Synthetic data
              </Badge>
            ) : null}
            <a className="btn secondary md" href="#/documents">
              <Icon name="upload" size={16} />
              <span>Import document</span>
            </a>
            <Button icon="refresh" variant="ghost" onClick={reload} aria-label="Refresh overview">
              Refresh
            </Button>
          </>
        }
      />

      {warnings.length > 0 ? (
        <Alert tone="warning" title="Ledger notes">
          <ul className="plain-list">
            {warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      {isEmpty ? (
        <Panel title="An empty vault is a quiet vault" kicker="First run">
          <EmptyState
            icon="vault"
            title="No ledger data yet"
            action={
              <a className="btn primary md" href="#/documents">
                <Icon name="upload" size={16} />
                <span>Import a bank statement</span>
              </a>
            }
          >
            <p>
              Add a statement, CSV export or receipt in Documents. Extraction, masking and reconciliation all
              happen locally; nothing is shared until you explicitly consent to a typed feature preview.
            </p>
          </EmptyState>
        </Panel>
      ) : (
        <>
          {/* ------------------------------------------------ hero: net worth */}
          <section className="hero-panel" aria-labelledby="net-worth-heading">
            <div className="hero-glow" aria-hidden="true" />
            <div className="hero-main">
              <p className="eyebrow" id="net-worth-heading">
                Net worth · {currency}
              </p>
              <p className="hero-amount">{moneyText(data.net_worth, currency)}</p>
              <div className="hero-chips">
                <span className="hero-chip">
                  <span className="hero-chip-icon emerald">
                    <Icon name="trendUp" size={15} />
                  </span>
                  <span>
                    <small>Assets</small>
                    <strong>{moneyText(data.assets, currency)}</strong>
                  </span>
                </span>
                <span className="hero-chip">
                  <span className="hero-chip-icon gold">
                    <Icon name="trendDown" size={15} />
                  </span>
                  <span>
                    <small>Liabilities</small>
                    <strong>{moneyText(data.liabilities, currency)}</strong>
                  </span>
                </span>
                <span className="hero-chip">
                  <span className="hero-chip-icon blue">
                    <Icon name="coins" size={15} />
                  </span>
                  <span>
                    <small>Liquid funds</small>
                    <strong>{moneyText(data.liquid_funds, currency)}</strong>
                  </span>
                </span>
              </div>
              <p className="hero-note">
                {accounts.length > 0
                  ? `${accounts.length} account${accounts.length === 1 ? '' : 's'} · ${assetAccounts.length} asset${
                      assetAccounts.length === 1 ? '' : 's'
                    } · ${liabilities.length} liabilit${liabilities.length === 1 ? 'y' : 'ies'}`
                  : 'No accounts recorded yet'}
                {typeof data.net_worth?.stale === 'boolean' && data.net_worth.stale
                  ? ' · Conversion uses a stale FX rate'
                  : ''}
              </p>
            </div>

            <div className="hero-side">
              <div className="hero-metrics">
                <div className="hero-metric">
                  <span className="hero-metric-label">Monthly income</span>
                  <strong>{moneyText(data.monthly_income, currency)}</strong>
                </div>
                <div className="hero-metric">
                  <span className="hero-metric-label">Monthly expenses</span>
                  <strong>{moneyText(data.monthly_expenses, currency)}</strong>
                </div>
                <div className="hero-metric">
                  <span className="hero-metric-label">Net savings</span>
                  <strong className={(data.monthly_net_savings?.amount_minor ?? 0) >= 0 ? 'text-emerald' : 'text-red'}>
                    {moneyText(data.monthly_net_savings, currency)}
                  </strong>
                </div>
                <div className="hero-metric">
                  <span className="hero-metric-label">Savings rate</span>
                  <strong>{typeof savingsPct === 'number' ? formatPct(savingsPct) : '—'}</strong>
                </div>
              </div>
              <div className="hero-runway">
                <div className="hero-runway-head">
                  <span className="hero-metric-label">Liquidity runway</span>
                  <strong>
                    {typeof runwayMonths === 'number' && Number.isFinite(runwayMonths)
                      ? `${formatNumber(runwayMonths, 1)} months`
                      : 'Not enough history'}
                  </strong>
                </div>
                <ProgressBar
                  value={typeof runwayMonths === 'number' || runwayBand ? runwayRatio(runwayMonths, runwayBand) : 0}
                  label="Liquidity runway"
                  tone={runwayTone(runwayMonths, runwayBand)}
                />
                <p className="hero-runway-band">
                  {liquidityBandLabel(runwayBand)}
                  {typeof netMinor !== 'number' ? ' · net worth not reported yet' : ''}
                </p>
              </div>
            </div>
          </section>

          {/* ------------------------------------------------- data freshness */}
          <div className="freshness-strip" aria-label="Data freshness">
            <div className={`freshness-card ${freshness.fx_stale ? 'attention' : ''}`}>
              <span className="freshness-label">FX rates</span>
              <span className="freshness-value">{freshness.fx_latest_date ? formatDate(freshness.fx_latest_date) : 'No rate date'}</span>
              {freshness.fx_stale ? (
                <Badge tone="amber" dot>
                  Stale
                </Badge>
              ) : (
                <Badge tone="emerald" dot>
                  Fresh
                </Badge>
              )}
            </div>
            <div className={`freshness-card ${freshness.market_stale ? 'attention' : ''}`}>
              <span className="freshness-label">Market snapshot</span>
              <span className="freshness-value">
                {freshness.market_snapshot_date ? formatDate(freshness.market_snapshot_date) : 'Unavailable'}
              </span>
              {freshness.market_stale ? (
                <Badge tone="amber" dot>
                  Stale
                </Badge>
              ) : freshness.market_snapshot_date ? (
                <Badge tone="emerald" dot>
                  Fresh
                </Badge>
              ) : (
                <Badge tone="neutral" dot>
                  Not cached
                </Badge>
              )}
            </div>
            <div className="freshness-card">
              <span className="freshness-label">Last import</span>
              <span className="freshness-value">
                {freshness.last_import_at ? formatDateTime(freshness.last_import_at) : 'No imports yet'}
              </span>
              <a className="text-link small" href="#/documents">
                Review documents
              </a>
            </div>
            <div className="freshness-card">
              <span className="freshness-label">Recurring last seen</span>
              <span className="freshness-value">
                {freshness.recurring_last_seen ? formatDate(freshness.recurring_last_seen) : 'Not detected yet'}
              </span>
              {recurring.length > 0 ? (
                <span className="freshness-aux">{recurring.length} item{recurring.length === 1 ? '' : 's'}</span>
              ) : null}
            </div>
          </div>

          {/* ----------------------------------------------------- main grid */}
          <div className="overview-columns">
            <div className="overview-col">
              <Panel
                kicker="Cash flow"
                title="Income, spending and what is left"
                subtitle="Monthly totals from the local ledger. Hover or focus a mark, or open the table for exact values."
                actions={<Badge tone="neutral">Locally calculated</Badge>}
              >
                <CashflowChart data={cashflow} currency={currency} />
              </Panel>

              <Panel
                kicker="Accounts"
                title="Where the money sits"
                subtitle={`${accounts.length} account${accounts.length === 1 ? '' : 's'} in ${currency}. Masked identifiers only — full numbers never enter the browser.`}
                actions={
                  <span className="panel-count">{accounts.length}</span>
                }
              >
                {accounts.length === 0 ? (
                  <EmptyState icon="bank" title="No accounts on file" compact>
                    <p>Import a statement to create your first account and ledger entries.</p>
                  </EmptyState>
                ) : (
                  <ul className="account-list">
                    {accounts.map((account) => {
                      const balance = accountBalance(account);
                      const isLiability = Boolean(account.is_liability);
                      return (
                        <li className="account-row" key={account.id}>
                          <span className={`account-glyph ${isLiability ? 'liability' : ''}`} aria-hidden="true">
                            <Icon
                              name={isLiability ? 'receipt' : account.asset_class === 'cash' ? 'wallet' : 'bank'}
                              size={17}
                            />
                          </span>
                          <span className="account-info">
                            <span className="account-name-row">
                              <span className="account-name">{account.name ?? 'Unnamed account'}</span>
                              {isLiability ? (
                                <Badge tone="amber">Liability</Badge>
                              ) : (
                                <Badge tone="neutral">{assetClassLabel(account.asset_class ?? account.subtype)}</Badge>
                              )}
                              {account.fx_stale ? (
                                <Badge tone="amber" title="Converted with a stale FX rate">
                                  Stale FX
                                </Badge>
                              ) : null}
                            </span>
                            <span className="account-meta">
                              {account.institution ? `${account.institution} · ` : ''}
                              <span className="mono">{account.identifier_masked ?? 'identifier hidden'}</span>
                            </span>
                          </span>
                          <span className="account-balance">
                            <strong className={isLiability ? 'text-amber' : ''}>
                              {formatMoney(balance, account.currency ?? currency)}
                            </strong>
                            <small>
                              {account.currency ?? currency}
                              {account.fx_rate && account.fx_rate !== '1' ? ` · rate ${account.fx_rate}` : ''}
                            </small>
                          </span>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Panel>

              <Panel
                kicker="Recurring"
                title="Subscriptions and repeating commitments"
                subtitle="Detected locally from repeated transactions. Suspected items are labelled; nothing is cancelled automatically."
                actions={
                  recurring.length > 0 ? <Badge tone="neutral">{recurring.length} detected</Badge> : undefined
                }
              >
                {recurring.length === 0 ? (
                  <EmptyState icon="refresh" title="No recurring payments detected yet" compact>
                    <p>At least three similar occurrences are needed before an item is suggested.</p>
                  </EmptyState>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <caption className="sr-only">Recurring payments</caption>
                      <thead>
                        <tr>
                          <th scope="col">Merchant</th>
                          <th scope="col">Cadence</th>
                          <th scope="col" className="num">
                            Average
                          </th>
                          <th scope="col">Confidence</th>
                          <th scope="col">Next expected</th>
                          <th scope="col">Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {recurring.map((item, index) => (
                          <tr key={item.merchant_key ?? `${item.display_name ?? 'item'}-${index}`}>
                            <td>
                              <span className="cell-title">{item.display_name ?? item.merchant_key ?? 'Unknown merchant'}</span>
                              <span className="cell-sub">{item.category ? item.category : 'uncategorised'}</span>
                            </td>
                            <td>{cadenceLabel(item.cadence)}</td>
                            <td className="num">{formatMoney(item.average_amount_minor, item.currency ?? currency)}</td>
                            <td>
                              <div className="confidence">
                                <ProgressBar
                                  value={typeof item.confidence === 'number' ? item.confidence : 0}
                                  label={`Confidence for ${item.display_name ?? 'recurring item'}`}
                                  tone="emerald"
                                />
                                <span className="confidence-value">
                                  {typeof item.confidence === 'number' ? `${Math.round(item.confidence * 100)}%` : '—'}
                                </span>
                              </div>
                            </td>
                            <td>{item.next_expected_date ? formatDate(item.next_expected_date) : '—'}</td>
                            <td>
                              <Badge tone={item.status === 'confirmed' ? 'emerald' : item.status === 'dismissed' ? 'neutral' : 'gold'}>
                                {item.status ? item.status : 'suspected'}
                              </Badge>
                              <span className="cell-sub">
                                {typeof item.occurrence_count === 'number'
                                  ? `${item.occurrence_count}× seen`
                                  : ''}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Panel>
            </div>

            <div className="overview-col">
              <Panel
                kicker="Allocation"
                title="Asset mix"
                subtitle="Share of assets by class. Small positions are merged into “Other” upstream."
              >
                <AllocationDonut slices={allocation} currency={currency} />
              </Panel>

              <Panel
                kicker="Liabilities"
                title="What is owed"
                subtitle="Ledger-signed balances, shown as positive amounts owed."
                actions={
                  <span className="panel-total">{moneyText(data.liabilities, currency)}</span>
                }
              >
                {liabilities.length === 0 ? (
                  <EmptyState icon="checkCircle" title="No liabilities on file" compact>
                    <p>Loans and credit balances will appear here once they are in your ledger.</p>
                  </EmptyState>
                ) : (
                  <ul className="liability-list">
                    {liabilities.map((account) => (
                      <li key={account.id}>
                        <span>
                          <span className="cell-title">{account.name ?? 'Liability'}</span>
                          <span className="cell-sub">
                            {account.institution ?? 'Local ledger'} · {account.subtype ?? account.asset_class ?? 'liability'}
                          </span>
                        </span>
                        <span className="liability-amount">
                          {formatMoney(accountBalance(account), account.currency ?? currency)}
                          <small>{account.currency ?? currency}</small>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>

              <Panel
                kicker="Goals"
                title="What you are saving toward"
                subtitle="Progress is current savings over target; required monthly is what it takes to arrive on time."
              >
                {goals.length === 0 ? (
                  <EmptyState icon="flag" title="No goals yet" compact>
                    <p>Goals created through the local API or the Advisor will be tracked here.</p>
                  </EmptyState>
                ) : (
                  <ul className="goal-list">
                    {goals.map((goal) => {
                      const share = goalShare(goal);
                      const onTrack =
                        typeof goal.required_monthly_minor === 'number' &&
                        typeof goal.monthly_contribution_minor === 'number'
                          ? goal.monthly_contribution_minor >= goal.required_monthly_minor
                          : null;
                      return (
                        <li className="goal-card" key={goal.goal_id}>
                          <div className="goal-top">
                            <span>
                              <span className="cell-title">{goal.name ?? 'Goal'}</span>
                              <span className="cell-sub">
                                Target {formatDate(goal.target_date)} · {goal.currency ?? currency}
                              </span>
                            </span>
                            <span className="goal-pct">{formatRatioPct(share, 0)}</span>
                          </div>
                          <ProgressBar
                            value={share}
                            label={`Progress for ${goal.name ?? 'goal'}`}
                            tone={share >= 1 ? 'emerald' : onTrack === false ? 'gold' : 'emerald'}
                          />
                          <div className="goal-figures">
                            <span>
                              <small>Saved</small>
                              <strong>{formatMoney(goal.current_saved_minor, goal.currency ?? currency)}</strong>
                            </span>
                            <span>
                              <small>Target</small>
                              <strong>{formatMoney(goal.target_amount_minor, goal.currency ?? currency)}</strong>
                            </span>
                            <span>
                              <small>Monthly</small>
                              <strong>{formatMoney(goal.monthly_contribution_minor, goal.currency ?? currency)}</strong>
                            </span>
                            <span>
                              <small>Required</small>
                              <strong className={onTrack === false ? 'text-amber' : ''}>
                                {formatMoney(goal.required_monthly_minor, goal.currency ?? currency)}
                              </strong>
                            </span>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Panel>
            </div>
          </div>

          <p className="overview-footnote">
            <Icon name="local" size={14} />
            Calculated locally from snapshot{' '}
            <span className="mono">{data.as_of ? formatDate(data.as_of) : 'unknown date'}</span>. Locally calculated; nothing
            on this screen has been sent to a cloud provider.
          </p>
        </>
      )}
    </div>
  );
}

