import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, isAbortError, isApiError } from '../api';
import { AnswerChart } from '../components/charts';
import { Icon } from '../components/icons';
import {
  Alert,
  Badge,
  Button,
  Digest,
  EmptyState,
  ErrorState,
  Field,
  KeyValueGrid,
  LoadingBlock,
  PageIntro,
  Panel,
  PrettyJson,
  StatusBadge,
  StructuredValue,
} from '../components/ui';
import {
  auditIdFromUrl,
  cx,
  describeDetails,
  displayScalar,
  errorText,
  formatDateTime,
  formatMoney,
  formatNumber,
  humanizeEnum,
  liquidityBandLabel,
  humanizeKey,
  modeLabel,
  providerDisplayLabel,
  safeRouteId,
  shortId,
} from '../format';
import { formatCountdown, useAsync, useDocumentTitle, useSecondsRemaining } from '../hooks';
import type {
  AdviceIntent,
  AdviceIntentsResponse,
  AdviceMode,
  AdviceRun,
  AdviceRunListResponse,
  AdviceRunSummary,
  AnswerChart as AnswerChartType,
  AnswerMetric,
  AnswerScenario,
  AnswerTable,
  ConsentInfo,
  Destination,
  DisclosureBudget,
  EvidenceRef,
  Goal,
  LocalAnswer,
  PreviewResponse,
  Reason,
  RunRequest,
  SessionInfo,
} from '../types';
import './AdvisorScreen.css';

type ModeId = 'local_only' | 'strict_hybrid' | 'controlled_hybrid';

interface ModeView {
  id: ModeId;
  label: string;
  description: string;
  enabled: boolean;
  requiresConsent: boolean;
  provider: string;
  reason: string | null;
}

const MODE_FALLBACKS: Record<ModeId, { label: string; description: string }> = {
  local_only: {
    label: 'Local Only',
    description: 'Deterministic answers computed from your ledger. No disclosure, no consent, no network.',
  },
  strict_hybrid: {
    label: 'Strict Hybrid',
    description:
      'Only the policy’s typed feature set is previewed and may be sent. The response is validated locally.',
  },
  controlled_hybrid: {
    label: 'Controlled Hybrid',
    description:
      'Adds bounded extra typed features chosen by policy. Still typed-only, consent-gated and locally verified.',
  },
};

const FALLBACK_SCENARIOS = [
  'BASE',
  'INCOME_SHOCK',
  'EXPENSE_SHOCK',
  'PLANNED_PURCHASE',
  'FX_SHOCK',
  'ASSET_DRAWDOWN',
  'RATE_CHANGE',
  'STRESS',
];

function makeIdempotencyKey(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `web-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }
}

function hasParam(intent: AdviceIntent | undefined, name: string): boolean {
  return Boolean(intent?.params?.some((param) => param.name === name));
}

function paramDefault(intent: AdviceIntent | undefined, name: string): number | null {
  const param = intent?.params?.find((entry) => entry.name === name);
  return typeof param?.default === 'number' ? param.default : null;
}

function buildModes(
  data: AdviceIntentsResponse | null,
  session: SessionInfo,
  intent: AdviceIntent | undefined,
): ModeView[] {
  const apiModes = data?.modes ?? [];
  const hybridAvailable = session.hybrid_enabled !== false;
  return (Object.keys(MODE_FALLBACKS) as ModeId[]).map((id) => {
    const apiMode: AdviceMode | undefined = apiModes.find((entry) => entry.id === id);
    const fallback = MODE_FALLBACKS[id];
    let enabled = id === 'local_only' ? true : Boolean(apiMode ? apiMode.enabled : hybridAvailable) && hybridAvailable;
    let reason: string | null = null;
    if (!enabled) {
      reason =
        id !== 'local_only' && !hybridAvailable
          ? 'Hybrid modes are disabled on this instance (PVC_FO_HYBRID_ENABLED=false).'
          : apiMode?.reason ?? apiMode?.disabled_reason ?? 'This mode is not enabled for this workspace.';
    }
    if (enabled && id !== 'local_only' && intent?.modes && !intent.modes.includes(id)) {
      enabled = false;
      reason = 'This intent does not support this mode.';
    }
    return {
      id,
      label: apiMode?.label || fallback.label,
      description: apiMode?.description || fallback.description,
      enabled,
      requiresConsent: Boolean(apiMode?.requires_consent ?? id !== 'local_only'),
      provider: id === 'local_only' ? 'none' : apiMode?.provider ?? (data?.provider?.name ?? 'mock'),
      reason,
    };
  });
}

function reasonCodes(reasons: Array<string | Reason> | undefined): string[] {
  if (!reasons) return [];
  return reasons
    .map((reason) => (typeof reason === 'string' ? reason : reason.code ?? ''))
    .filter((code): code is string => Boolean(code));
}

function reasonList(reasons: Reason[] | undefined): string[] {
  if (!reasons) return [];
  return reasons.map((reason) => {
    const code = reason.code ?? 'REASON';
    return reason.message ? `${code}: ${reason.message}` : code;
  });
}

function uniqueStrings(...lists: Array<Array<string | null | undefined> | undefined>): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const list of lists) {
    for (const item of list ?? []) {
      if (!item) continue;
      const trimmed = item.trim();
      if (!trimmed || seen.has(trimmed)) continue;
      seen.add(trimmed);
      result.push(trimmed);
    }
  }
  return result;
}

/* ------------------------------------------------------------ result bits */

function metricValue(metric: AnswerMetric): string {
  if (metric.formatted) return metric.formatted;
  if (typeof metric.amount_minor === 'number') return formatMoney(metric.amount_minor, metric.currency ?? 'EUR');
  const value = metric.value;
  if (value === null || value === undefined) return '—';
  if (typeof value === 'number') {
    if (metric.unit === 'pct' || metric.unit === 'percent') return `${formatNumber(value, 2)}%`;
    if (metric.unit) return `${formatNumber(value, 2)} ${metric.unit}`;
    return formatNumber(value, 2);
  }
  if (typeof value === 'string') {
    if (value.includes('_') || (metric.key ?? '').includes('band')) {
      if ((metric.key ?? '').includes('runway') || (metric.key ?? '').includes('liquidity')) {
        return liquidityBandLabel(value);
      }
      return humanizeEnum(value);
    }
    return value;
  }
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return MetricValueText(value);
}

function MetricCards({ metrics }: { metrics: AnswerMetric[] }) {
  const visible = metrics.filter((metric) => metric && typeof metric === 'object');
  if (visible.length === 0) return null;
  return (
    <div className="metric-cards">
      {visible.map((metric, index) => {
        const value = metricValue(metric);
        return (
          <div className="metric-card" key={metric.key ?? `${metric.label ?? 'metric'}-${index}`}>
            <span className="metric-card-label">{metric.label ?? humanizeKey(metric.key ?? 'Metric')}</span>
            <strong className="metric-card-value">{value}</strong>
          </div>
        );
      })}
    </div>
  );
}

function MetricValueText(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return String(value);
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return JSON.stringify(value);
}

function renderCell(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function AnswerTables({ tables }: { tables: AnswerTable[] | undefined }) {
  const list = (tables ?? []).filter((table) => table && typeof table === 'object');
  if (list.length === 0) return null;
  return (
    <div className="stack">
      {list.map((table, index) => {
        const rows = Array.isArray(table.rows) ? table.rows : [];
        const columns = Array.isArray(table.columns) && table.columns.length > 0 ? table.columns : null;
        const width = Math.max(columns?.length ?? 0, ...rows.map((row) => (Array.isArray(row) ? row.length : 0)), 0);
        return (
          <div className="answer-table-block" key={`${table.title ?? 'table'}-${index}`}>
            <h4 className="subheading">{table.title ?? `Table ${index + 1}`}</h4>
            <div className="table-wrap">
              <table className="data-table compact no-min">
                <caption className="sr-only">{table.title ?? `Advisor table ${index + 1}`}</caption>
                <thead>
                  <tr>
                    {(columns ?? Array.from({ length: width }, (_, col) => `Column ${col + 1}`)).map((column, col) => (
                      <th key={`${column}-${col}`} scope="col">
                        {column}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.length === 0 ? (
                    <tr className="table-empty">
                      <td colSpan={Math.max(1, columns?.length ?? width)}>No rows returned.</td>
                    </tr>
                  ) : (
                    rows.map((row, rowIndex) => (
                      <tr key={rowIndex}>
                        {(Array.isArray(row) ? row : [row]).map((cell, cellIndex) => (
                          <td key={cellIndex}>{renderCell(cell)}</td>
                        ))}
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function ScenarioCards({ scenarios }: { scenarios: AnswerScenario[] | undefined }) {
  const list = (scenarios ?? []).filter((scenario) => scenario && typeof scenario === 'object');
  if (list.length === 0) return null;
  return (
    <div className="grid cols-2 scenario-cards">
      {list.map((scenario, index) => {
        const metrics = scenario.metrics && typeof scenario.metrics === 'object' ? scenario.metrics : {};
        const entries = Object.entries(metrics);
        return (
          <div className="scenario-card" key={scenario.id ?? index}>
            <div className="row spread">
              <span className="cell-title">{humanizeEnum(scenario.id ?? `Scenario ${index + 1}`)}</span>
              <Badge tone="neutral">{scenario.id ?? `#${index + 1}`}</Badge>
            </div>
            {entries.length > 0 ? (
              <dl className="scenario-card-grid">
                {entries.map(([key, value]) => (
                  <div key={key}>
                    <dt>{humanizeKey(key)}</dt>
                    <dd>
                      {/_minor$/.test(key) && typeof value === 'number'
                        ? formatMoney(value, 'EUR')
                        : displayScalar(value)}
                    </dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="inline-note">No metrics were included for this scenario.</p>
            )}
          </div>
        );
      })}
    </div>
  );
}

function AnswerCharts({ charts }: { charts: AnswerChartType[] | undefined }) {
  const list = (charts ?? []).filter((chart) => chart && typeof chart === 'object');
  if (list.length === 0) return null;
  return (
    <div className="advisor-chart-grid">
      {list.map((chart, index) => (
        <AnswerChart key={`${chart.title ?? 'chart'}-${index}`} chart={chart} />
      ))}
    </div>
  );
}

function EvidenceList({ evidence }: { evidence: EvidenceRef[] | undefined }) {
  const list = (evidence ?? []).filter((item) => item && typeof item === 'object');
  if (list.length === 0) return null;
  return (
    <ul className="evidence-list">
      {list.map((item, index) => (
        <li className="evidence-card" key={`${item.kind ?? 'evidence'}-${item.id ?? index}`}>
          <div className="row spread">
            <span className="row evidence-head">
              <Badge tone="blue">{humanizeEnum(item.kind ?? 'evidence')}</Badge>
              <strong>{item.label ?? item.id ?? 'Evidence item'}</strong>
            </span>
            <span className="muted small">{item.date ?? ''}</span>
          </div>
          {item.external_tx_id ? (
            <p className="evidence-ref">
              <span className="mono">{item.external_tx_id}</span>
            </p>
          ) : null}
          {item.snippet ? <p className="evidence-snippet">{item.snippet}</p> : null}
        </li>
      ))}
    </ul>
  );
}

function TextList({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="answer-list-block">
      <h4 className="subheading">{title}</h4>
      <ul className="bullet-list">
        {items.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

interface GatewayMeta {
  label: string;
  tone: 'emerald' | 'amber' | 'red' | 'blue' | 'neutral';
  description: string;
}

function gatewayMeta(state: string | undefined, status: string | undefined): GatewayMeta {
  const upper = (state ?? '').toUpperCase();
  switch (upper) {
    case 'RESPONSE_VALIDATED':
      return {
        label: 'Cloud proposal accepted',
        tone: 'emerald',
        description: 'AI proposes. Code verifies. Only the locally recomputed values are treated as truth.',
      };
    case 'DENIED':
      return {
        label: 'Cloud request denied — nothing was sent',
        tone: 'amber',
        description: 'The privacy gateway refused the request. The deterministic local answer is shown.',
      };
    case 'DEGRADED_LOCAL':
      return {
        label: 'Cloud degraded — local fallback',
        tone: 'amber',
        description: 'The provider was unavailable or returned no usable response. The local answer is shown.',
      };
    case 'REJECTED_RESPONSE':
      return {
        label: 'Cloud proposal rejected',
        tone: 'red',
        description: 'The provider response failed validation. The local deterministic answer is shown instead.',
      };
    default:
      if ((status ?? '').toUpperCase() === 'REJECTED_PROPOSAL') {
        return {
          label: 'Cloud proposal rejected',
          tone: 'red',
          description: 'The provider response failed validation. The local deterministic answer is shown instead.',
        };
      }
      if ((status ?? '').toUpperCase() === 'DENIED') {
        return {
          label: 'Cloud request denied — nothing was sent',
          tone: 'amber',
          description: 'The privacy gateway refused the request. The deterministic local answer is shown.',
        };
      }
      if ((status ?? '').toUpperCase() === 'COMPLETED_DEGRADED') {
        return {
          label: 'Cloud degraded — local fallback',
          tone: 'amber',
          description: 'The provider was unavailable. The local answer is shown.',
        };
      }
      return {
        label: 'No gateway decision recorded',
        tone: 'neutral',
        description: 'No verified cloud proposal is available for this run; the local answer stands.',
      };
  }
}

function isHybridRun(run: AdviceRun): boolean {
  if (run.local_only === true) return false;
  return Boolean(run.gateway) || (run.mode !== undefined && run.mode !== 'local_only');
}

function RunResult({ run }: { run: AdviceRun }) {
  const answer = (run.answer ?? (run as { local_answer?: LocalAnswer }).local_answer) as LocalAnswer | undefined;
  const hybrid = isHybridRun(run);
  const metrics = answer?.metrics ?? answer?.metric_cards ?? [];
  const recommendations = answer?.recommendations ?? [];
  const assumptions = uniqueStrings(answer?.assumptions, run.assumptions);
  const limitations = uniqueStrings(answer?.limitations);
  const evidence = answer?.evidence ?? [];
  const gateway = run.gateway ?? null;
  const meta = gatewayMeta(gateway?.state, run.status);
  const fallbackReason = run.fallback_reason ? humanizeEnum(run.fallback_reason) : null;
  const auditId = auditIdFromUrl(run.audit_url) ?? safeRouteId(run.id);
  const privacyId = safeRouteId(run.id);

  return (
    <div className="run-result stack">
      <div className="result-hero">
        <div className="result-hero-top">
          <div className="row">
            <Badge tone="emerald" dot>
              Locally calculated
            </Badge>
            {hybrid ? (
              <Badge tone="gold" dot>
                AI proposes. Code verifies.
              </Badge>
            ) : (
              <Badge tone="blue" dot>
                Local-only answer
              </Badge>
            )}
          </div>
          <div className="row">
            <StatusBadge kind="run" value={run.status} />
            <Badge tone="neutral">{modeLabel(run.mode)}</Badge>
          </div>
        </div>
        <p className="eyebrow">
          {humanizeEnum(run.intent ?? 'advice')} · run {shortId(run.id, 10, 4)}
        </p>
        <h2 className="result-headline">{answer?.headline ?? 'Your local answer is ready'}</h2>
        {answer?.summary || run.narrative || answer?.narrative ? (
          <p className="result-summary">{answer?.summary || run.narrative || answer?.narrative}</p>
        ) : null}
        {run.degraded ? (
          <Alert tone="warning" title="Local fallback was used">
            <p>
              {fallbackReason ? `Fallback reason: ${fallbackReason}. ` : ''}
              The cloud step could not be completed, so the locally computed answer is shown. No cloud-supplied numbers
              are used.
            </p>
          </Alert>
        ) : null}
        {run.status === 'denied' ? (
          <Alert tone="warning" title="Cloud request denied — local answer shown">
            <p>Nothing was sent to the provider, or the request was refused by policy. The local answer above stands.</p>
          </Alert>
        ) : null}
        {run.status === 'rejected_proposal' ? (
          <Alert tone="warning" title="Cloud proposal rejected — local answer shown">
            <p>The provider’s proposal failed local validation and was discarded. Only local calculations are shown.</p>
          </Alert>
        ) : null}
        <div className="result-meta">
          <span>
            <Icon name="clock" size={13} /> {formatDateTime(run.completed_at ?? run.created_at)}
          </span>
          {run.policy?.policy_id ? (
            <span>
              <Icon name="shield" size={13} /> {run.policy.policy_id} v{run.policy.policy_version ?? '—'}
            </span>
          ) : null}
          <span>
            <Icon name="local" size={13} /> Snapshot {run.snapshot_digest ? shortId(run.snapshot_digest, 10, 4) : 'not reported'}
          </span>
        </div>
        <div className="row result-links">
          {auditId ? (
            <a className="btn secondary sm" href={`#/audit/${encodeURIComponent(auditId)}`}>
              <Icon name="audit" size={14} />
              <span>Open audit trail</span>
            </a>
          ) : null}
          {hybrid && privacyId ? (
            <a className="btn ghost sm" href={`#/privacy/${encodeURIComponent(privacyId)}`}>
              <Icon name="privacy" size={14} />
              <span>Privacy decision</span>
            </a>
          ) : null}
        </div>
      </div>

      {metrics.length > 0 ? (
        <section aria-label="Key figures">
          <h3 className="result-section-title">Key figures</h3>
          <MetricCards metrics={metrics} />
        </section>
      ) : null}

      {(answer?.charts?.length ?? 0) > 0 ? (
        <section aria-label="Charts">
          <h3 className="result-section-title">Charts</h3>
          <AnswerCharts charts={answer?.charts} />
        </section>
      ) : null}

      {(answer?.tables?.length ?? 0) > 0 ? (
        <section aria-label="Tables">
          <h3 className="result-section-title">Details</h3>
          <AnswerTables tables={answer?.tables} />
        </section>
      ) : null}

      {(answer?.scenarios?.length ?? 0) > 0 ? (
        <section aria-label="Scenarios">
          <h3 className="result-section-title">Scenarios</h3>
          <ScenarioCards scenarios={answer?.scenarios} />
        </section>
      ) : null}

      {hybrid ? (
        <section className="gateway-panel" aria-label="Cloud proposal">
          <div className="row spread">
            <h3 className="result-section-title">Cloud proposal</h3>
            <Badge tone={meta.tone} dot>
              {meta.label}
            </Badge>
          </div>
          <p className="gateway-desc">{meta.description}</p>
          <KeyValueGrid
            columns={3}
            items={[
              {
                label: 'Gateway state',
                value: gateway?.state ? <code className="hash">{gateway.state}</code> : '—',
              },
              {
                label: 'Provider / model',
                value: gateway?.provider || gateway?.model_id ? (
                  <>
                    {gateway?.provider ?? '—'}
                    {gateway?.model_id ? <span className="muted"> · {gateway.model_id}</span> : null}
                  </>
                ) : (
                  '—'
                ),
              },
              { label: 'Gateway decision', value: gateway?.decision_id ?? '—', mono: true },
              {
                label: 'Capture digest',
                value: gateway?.capture_digest ? <Digest value={gateway.capture_digest} /> : '—',
              },
              {
                label: 'Policy',
                value: run.policy?.policy_id ? `${run.policy.policy_id} v${run.policy.policy_version ?? '—'}` : gateway?.policy_id ?? '—',
              },
              {
                label: 'Decided at',
                value: formatDateTime(gateway?.decision_at),
              },
            ]}
          />
          {reasonCodes(gateway?.reasons).length > 0 ? (
            <div className="reason-row">
              <span className="subheading">Reason codes</span>
              <div className="row">
                {reasonCodes(gateway?.reasons).map((code) => (
                  <Badge key={code} tone={meta.tone === 'emerald' ? 'neutral' : meta.tone}>
                    {code}
                  </Badge>
                ))}
              </div>
            </div>
          ) : null}
          {run.validation ? (
            <div className="validation-block">
              <h4 className="subheading">Local validation</h4>
              <KeyValueGrid
                columns={3}
                items={[
                  {
                    label: 'Proposal valid',
                    value: run.validation.valid === true ? (
                      <Badge tone="emerald" dot>
                        Valid
                      </Badge>
                    ) : run.validation.valid === false ? (
                      <Badge tone="red" dot>
                        Invalid
                      </Badge>
                    ) : (
                      'Not reported'
                    ),
                  },
                  {
                    label: 'Proposal received',
                    value:
                      run.proposal?.received === undefined
                        ? 'Not reported'
                        : run.proposal.received
                          ? 'Yes'
                          : 'No',
                  },
                  {
                    label: 'Rejection reasons',
                    value:
                      uniqueStrings(run.validation.rejection_reasons, run.proposal?.rejection_reasons).length > 0
                        ? uniqueStrings(run.validation.rejection_reasons, run.proposal?.rejection_reasons).join(', ')
                        : 'None',
                  },
                ]}
              />
              {(run.validation.constraints_checked?.length ?? 0) > 0 ? (
                <div className="reason-row">
                  <span className="subheading">Constraints checked</span>
                  <div className="row">
                    {run.validation.constraints_checked?.map((constraint) => (
                      <Badge key={constraint} tone="neutral">
                        {constraint}
                      </Badge>
                    ))}
                  </div>
                </div>
              ) : null}
              {run.validation.recalculated && Object.keys(run.validation.recalculated).length > 0 ? (
                <details className="run-details">
                  <summary>Locally recalculated values (the numbers that count)</summary>
                  <StructuredValue value={run.validation.recalculated} />
                </details>
              ) : null}
            </div>
          ) : null}
          {run.proposal?.proposal ? (
            <details className="run-details">
              <summary>Provider proposal (untrusted, shown for comparison only)</summary>
              <PrettyJson value={run.proposal.proposal} />
            </details>
          ) : null}
          {run.feature_dto ? (
            <details className="run-details">
              <summary>Typed features sent</summary>
              <PrettyJson value={run.feature_dto} />
            </details>
          ) : null}
        </section>
      ) : (
        <section className="gateway-panel local-gateway" aria-label="Local-only fallback">
          <div className="row spread">
            <h3 className="result-section-title">Cloud proposal</h3>
            <Badge tone="neutral" dot>
              Local-only fallback · no gateway call
            </Badge>
          </div>
          <p className="gateway-desc">
            This answer was computed locally. No consent was requested and no typed features were sent to a provider.
            You can preview a hybrid disclosure from the composer if hybrid modes are enabled.
          </p>
        </section>
      )}

      {recommendations.length > 0 ? (
        <section aria-label="Recommendations">
          <h3 className="result-section-title">What you could do</h3>
          <ul className="rec-list">
            {recommendations.map((item, index) => (
              <li key={index}>
                <Icon name="checkCircle" size={16} />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <div className="grid cols-2 answer-lists">
        {assumptions.length > 0 ? <TextList title="Assumptions" items={assumptions} /> : null}
        {limitations.length > 0 ? <TextList title="Limitations" items={limitations} /> : null}
      </div>

      {evidence.length > 0 ? (
        <section aria-label="Evidence">
          <h3 className="result-section-title">Evidence</h3>
          <EvidenceList evidence={evidence} />
        </section>
      ) : null}

      <details className="run-details">
        <summary>Raw run record (local view)</summary>
        <PrettyJson value={run} />
      </details>
    </div>
  );
}

/* ------------------------------------------------------- preview panel */

function LocalAnswerCompact({ answer }: { answer: LocalAnswer | null | undefined }) {
  if (!answer) return null;
  const metrics = answer.metrics ?? answer.metric_cards ?? [];
  return (
    <div className="local-preview stack stack-sm">
      {answer.headline ? <h3 className="local-preview-headline">{answer.headline}</h3> : null}
      {answer.summary ? <p className="inline-note">{answer.summary}</p> : null}
      <MetricCards metrics={metrics} />
    </div>
  );
}

function featureValueText(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (Array.isArray(value)) return value.map((entry) => (typeof entry === 'string' ? entry : JSON.stringify(entry))).join(', ');
  if (typeof value === 'object') return JSON.stringify(value);
  return String(value);
}

interface DisclosurePreviewProps {
  preview: PreviewResponse;
  mode: ModeId;
  intentLabel: string;
  session: SessionInfo;
  running: boolean;
  onAllow: () => void;
  onLocal: () => void;
  onSwitchLocal: () => void;
}

function DisclosurePreview({
  preview,
  mode,
  intentLabel,
  session,
  running,
  onAllow,
  onLocal,
  onSwitchLocal,
}: DisclosurePreviewProps) {
  const local = preview.local_only === true;
  const required = preview.local_only_required === true;
  const consent: ConsentInfo | null = preview.consent ?? null;
  const destination: Destination | null = preview.destination ?? null;
  const policy = preview.policy ?? null;
  const disclosure: DisclosureBudget | null = preview.disclosure ?? null;
  const remaining = useSecondsRemaining(consent?.expires_at);
  const expired = remaining === 0 && Boolean(consent?.expires_at);
  const features = preview.features ?? null;
  const featureEntries = features ? Object.entries(features) : [];
  const live = Boolean((session.live_cloud_enabled || destination?.provider !== 'mock') && destination && destination.provider !== 'mock');
  const providerText =
    destination?.label ??
    providerDisplayLabel(session.provider_label, session.cloud_provider, session.live_cloud_enabled ?? false);
  const canAllow =
    !local && !required && Boolean(consent?.token) && Boolean(preview.preview_id) && !expired && !running;

  if (local || required) {
    return (
      <Panel
        kicker="Disclosure preview"
        title={required ? 'Local-only required for this snapshot' : 'No disclosure — computed locally'}
        subtitle={
          required
            ? 'The privacy compiler refused to build a feature set from the current data. You can still run the deterministic local answer.'
            : 'This preview stayed on this machine. No consent is required and nothing is sent to a provider.'
        }
        actions={<Badge tone={required ? 'amber' : 'emerald'} dot>{required ? 'Hybrid paused' : 'No egress'}</Badge>}
      >
        <div className="stack">
          {required ? (
            <Alert tone="warning" title="Why hybrid is unavailable">
              {reasonList(preview.reasons).length > 0 ? (
                <ul className="plain-list">
                  {reasonList(preview.reasons).map((line, index) => (
                    <li key={index}>{line}</li>
                  ))}
                </ul>
              ) : (
                <p>Not enough reliable data to compile the typed features this intent requires.</p>
              )}
            </Alert>
          ) : (
            <Alert tone="info" title="Nothing leaves this machine">
              <p>
                Local previews compute the answer directly from your ledger. Choose a hybrid mode if you want to see a
                disclosure preview first; nothing runs automatically.
              </p>
            </Alert>
          )}
          <KeyValueGrid
            columns={3}
            items={[
              { label: 'Intent', value: intentLabel },
              { label: 'Mode', value: modeLabel(preview.mode ?? mode) },
              { label: 'Snapshot digest', value: <Digest value={preview.snapshot_digest} /> },
            ]}
          />
          <LocalAnswerCompact answer={preview.local_answer} />
          {local && mode !== 'local_only' ? (
            <Alert tone="info" title="Your selected mode was not used">
              <p>Switch the mode to Local Only to keep this explicit, or run locally without changing the mode.</p>
            </Alert>
          ) : null}
          <div className="btn-row">
            <Button variant="primary" icon="play" onClick={onLocal} loading={running} disabled={running}>
              Run locally
            </Button>
            {mode !== 'local_only' ? (
              <Button variant="ghost" onClick={onSwitchLocal} disabled={running}>
                Switch to Local Only
              </Button>
            ) : null}
          </div>
        </div>
      </Panel>
    );
  }

  return (
    <Panel
      kicker="Disclosure preview"
      title="What would leave this machine"
      subtitle="Read the exact typed features, destination and budget before deciding. Nothing is sent until you press “Allow & run”."
      actions={<Badge tone={live ? 'red' : 'violet'} dot>{live ? 'live destination' : 'mock/replay'}</Badge>}
    >
      <div className="stack">
        <Alert
          tone={live ? 'warning' : 'info'}
          title={live ? `Live cloud destination: ${providerText}` : `Mock/replay provider: ${providerText}`}
        >
          <p>
            {live
              ? 'If you allow this run, the typed feature JSON below and nothing else would be sent to the live provider.'
              : 'This is deterministic replay on this machine. The destination is a local mock and no network egress occurs — the preview still shows exactly what a live provider would receive.'}
          </p>
        </Alert>

        <KeyValueGrid
          columns={3}
          items={[
            { label: 'Policy', value: policy?.policy_id ?? '—', mono: true },
            { label: 'Policy version', value: policy?.policy_version ?? '—', mono: true },
            {
              label: 'Policy digest',
              value: policy?.policy_digest ? (
                <span className="row nowrap">
                  <Digest value={policy.policy_digest} />
                </span>
              ) : (
                '—'
              ),
              hint: policy?.policy_digest ? policy.policy_digest : undefined,
            },
            {
              label: 'Destination',
              value: (
                <span className="row nowrap">
                  {destination?.label ?? '—'}
                  <Badge tone={live ? 'red' : 'violet'}>{live ? 'live' : 'mock/replay'}</Badge>
                </span>
              ),
              hint: destination?.host ? `${destination.host}${destination.path ?? ''}` : undefined,
            },
            { label: 'Purpose', value: preview.purpose ? humanizeEnum(preview.purpose) : '—', mono: true },
            {
              label: 'Provider',
              value: (
                <span className="row nowrap">
                  {destination?.provider ?? session.cloud_provider ?? 'mock'}
                  <Badge tone={live ? 'red' : 'violet'}>{providerText}</Badge>
                </span>
              ),
            },
            {
              label: 'Feature digest',
              value: preview.feature_digest ? <Digest value={preview.feature_digest} /> : '—',
              hint: preview.feature_digest ?? undefined,
            },
            {
              label: 'Typed feature size',
              value:
                typeof preview.feature_bytes === 'number' ? `${preview.feature_bytes} bytes` : '—',
            },
            { label: 'Snapshot digest', value: <Digest value={preview.snapshot_digest} /> },
            {
              label: 'Disclosure budget',
              value:
                disclosure && typeof disclosure.distinct_used === 'number' && typeof disclosure.limit === 'number'
                  ? `${disclosure.distinct_used} of ${disclosure.limit} distinct digests · ${disclosure.window_hours ?? '—'}h window`
                  : disclosure && typeof disclosure.max_distinct_per_window === 'number'
                    ? `${disclosure.max_distinct_per_window} distinct digests per ${disclosure.window_hours ?? '—'}h window`
                    : 'Not reported',
              hint:
                disclosure?.would_be_new === true
                  ? 'This would count as a new disclosure.'
                  : disclosure?.reused === true
                    ? 'This feature digest was already disclosed in the window.'
                    : disclosure?.note ?? undefined,
            },
            {
              label: 'Consent',
              value: expired ? (
                <Badge tone="red" dot>
                  Expired — preview again
                </Badge>
              ) : (
                <Badge tone="emerald" dot>
                  {consent?.status ? humanizeEnum(consent.status) : 'Prepared'} · {consent?.expires_at ? formatDateTime(consent.expires_at) : '—'}
                </Badge>
              ),
              hint:
                remaining !== null
                  ? expired
                    ? 'The consent token is no longer valid.'
                    : `Expires in ${formatCountdown(remaining)} · single-run authorization`
                  : undefined,
            },
          ]}
        />

        <div className="feature-block">
          <h3 className="subheading">Exact typed features</h3>
          {featureEntries.length === 0 ? (
            <p className="inline-note">No features were returned for this preview.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table compact no-min feature-table">
                <caption className="sr-only">Typed features that would be disclosed</caption>
                <thead>
                  <tr>
                    <th scope="col">Field</th>
                    <th scope="col">Value</th>
                  </tr>
                </thead>
                <tbody>
                  {featureEntries.map(([key, value]) => (
                    <tr key={key}>
                      <td className="mono feature-key">{key}</td>
                      <td className="mono feature-value">{featureValueText(value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {features ? (
            <details className="run-details">
              <summary>View feature JSON</summary>
              <PrettyJson value={features} ariaLabel="Typed feature DTO JSON" />
            </details>
          ) : null}
        </div>

        {preview.warnings && preview.warnings.length > 0 ? (
          <Alert tone="warning" title="Preview notes">
            <ul className="plain-list">
              {preview.warnings.map((warning, index) => (
                <li key={index}>{warning}</li>
              ))}
            </ul>
          </Alert>
        ) : null}

        <div className="consent-bar">
          <div className="consent-bar-copy">
            <p className="consent-title">
              <Icon name="shield" size={16} /> Consent for this disclosure
            </p>
            <p className="inline-note">
              “Allow &amp; run” authorizes only this preview’s feature digest for one run. Free-text questions, account
              identifiers and raw documents are never part of the feature set.
            </p>
          </div>
          <div className="btn-row">
            <Button
              variant="gold"
              size="lg"
              icon="shield"
              onClick={onAllow}
              loading={running}
              disabled={!canAllow}
              title={
                expired
                  ? 'Consent expired — preview again.'
                  : !consent?.token
                    ? 'No consent token was issued for this preview.'
                    : 'Authorize this exact typed feature set and run.'
              }
            >
              Allow &amp; run
            </Button>
            <Button variant="secondary" size="lg" onClick={onLocal} disabled={running}>
              Run locally instead
            </Button>
          </div>
        </div>
        {expired ? (
          <Alert tone="warning" title="Consent expired">
            <p>Preview the disclosure again to obtain a fresh consent token. Nothing was sent.</p>
          </Alert>
        ) : null}
        {preview.local_answer ? (
          <details className="run-details">
            <summary>Deterministic local answer for comparison (always computed)</summary>
            <LocalAnswerCompact answer={preview.local_answer} />
          </details>
        ) : null}
        {preview.preview_id ? (
          <p className="inline-note mono">Preview id · {preview.preview_id}</p>
        ) : null}
      </div>
    </Panel>
  );
}

/* ------------------------------------------------------------- main */

export interface AdvisorScreenProps {
  session: SessionInfo;
  selectedRunId: string | null;
  navigate: (to: string) => void;
}

export function AdvisorScreen({ session, selectedRunId, navigate }: AdvisorScreenProps) {
  useDocumentTitle('Advisor');
  const intentsState = useAsync<AdviceIntentsResponse>((signal) => api.adviceIntents(signal), []);
  const runsState = useAsync<AdviceRunListResponse>(
    (signal) => api.adviceRuns(20, signal),
    [],
  );
  const goalsState = useAsync((signal) => api.goals(signal), []);
  const detailState = useAsync<AdviceRun>(
    (signal) => api.adviceRunDetail(selectedRunId ?? '', signal),
    [selectedRunId],
    { enabled: Boolean(selectedRunId) },
  );

  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const [intentId, setIntentId] = useState('spending_summary');
  const [mode, setMode] = useState<ModeId>('local_only');
  const [question, setQuestion] = useState('');
  const [months, setMonths] = useState('3');
  const [horizon, setHorizon] = useState('6');
  const [goalId, setGoalId] = useState('');
  const [scenarioIds, setScenarioIds] = useState<string[]>(['BASE', 'INCOME_SHOCK']);

  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [previewError, setPreviewError] = useState<unknown>(null);
  const [previewing, setPreviewing] = useState(false);
  const [run, setRun] = useState<AdviceRun | null>(null);
  const [runError, setRunError] = useState<unknown>(null);
  const [running, setRunning] = useState(false);
  const idempotencyKeyRef = useRef<string | null>(null);
  const previewAbortRef = useRef<AbortController | null>(null);
  const runAbortRef = useRef<AbortController | null>(null);

  useEffect(
    () => () => {
      previewAbortRef.current?.abort();
      runAbortRef.current?.abort();
    },
    [],
  );

  const intents = useMemo(() => intentsState.data?.intents ?? [], [intentsState.data]);
  const intent = intents.find((entry) => entry.id === intentId);
  const modes = useMemo(
    () => buildModes(intentsState.data ?? null, session, intent),
    [intentsState.data, session, intent],
  );
  const horizons = useMemo(() => {
    const configured = intentsState.data?.horizons;
    if (Array.isArray(configured) && configured.length > 0) return configured;
    const fromParam = intent?.params?.find((param) => param.name === 'horizon_months')?.enum;
    if (Array.isArray(fromParam)) {
      const numbers = fromParam.filter((value): value is number => typeof value === 'number');
      if (numbers.length > 0) return numbers;
    }
    return [3, 6, 12, 24];
  }, [intentsState.data, intent]);
  const allScenarioIds = useMemo(() => {
    const configured = intentsState.data?.scenario_ids;
    return Array.isArray(configured) && configured.length > 0 ? configured : FALLBACK_SCENARIOS;
  }, [intentsState.data]);
  const goals: Goal[] = goalsState.data?.goals ?? goalsState.data?.items ?? [];
  const providerLabel = providerDisplayLabel(
    intentsState.data?.provider?.label ?? session.provider_label,
    intentsState.data?.provider?.name ?? session.cloud_provider,
    intentsState.data?.provider?.live ?? session.live_cloud_enabled ?? false,
  );
  const providerLive = Boolean(
    intentsState.data?.provider?.live ?? (session.live_cloud_enabled && providerLabel !== 'mock/replay'),
  );

  const needsMonths = hasParam(intent, 'months') || intentId === 'spending_summary' || intentId === 'recurring_payments';
  const needsHorizon =
    !needsMonths ||
    hasParam(intent, 'horizon_months') ||
    ['liquidity_forecast', 'goal_feasibility', 'fx_exposure', 'portfolio_scenario'].includes(intentId);
  const needsGoal = intentId === 'goal_feasibility' || hasParam(intent, 'goal_id');
  const needsScenarios =
    hasParam(intent, 'scenario_ids') ||
    ['liquidity_forecast', 'goal_feasibility', 'portfolio_scenario'].includes(intentId);

  /* keep intent selection and params valid once metadata arrives */
  useEffect(() => {
    if (intents.length === 0) return;
    if (!intents.some((entry) => entry.id === intentId)) {
      setIntentId(intents[0]?.id ?? 'spending_summary');
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intentsState.data]);

  useEffect(() => {
    const selected = intentsState.data?.intents?.find((entry) => entry.id === intentId);
    if (!selected) return;
    setMonths(String(paramDefault(selected, 'months') ?? 3));
    setHorizon(String(paramDefault(selected, 'horizon_months') ?? 6));
    setGoalId('');
    setScenarioIds(['BASE', 'INCOME_SHOCK'].filter((id) => allScenarioIds.includes(id)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intentId, intentsState.data]);

  /* opening a historical run clears any preview from the composer */
  useEffect(() => {
    if (selectedRunId) {
      setPreview(null);
      setPreviewError(null);
    }
  }, [selectedRunId]);

  /* if the route changes to another saved run, stop showing the in-memory one */
  useEffect(() => {
    if (selectedRunId && run && run.id !== selectedRunId) setRun(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRunId]);

  const clearPreview = useCallback(() => {
    previewAbortRef.current?.abort();
    previewAbortRef.current = null;
    setPreview(null);
    setPreviewError(null);
    setPreviewing(false);
    idempotencyKeyRef.current = null;
  }, []);

  const refreshRuns = useCallback(() => {
    api
      .adviceRuns(20)
      .then((response) => {
        if (mounted.current) runsState.setData(response);
      })
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const invalidatePreview = useCallback(() => {
    clearPreview();
    setRunError(null);
  }, [clearPreview]);

  const selectIntent = (next: string) => {
    if (next === intentId) return;
    setIntentId(next);
    invalidatePreview();
  };

  const selectMode = (next: ModeId) => {
    if (next === mode) return;
    const target = modes.find((entry) => entry.id === next);
    if (target && !target.enabled) return;
    setMode(next);
    invalidatePreview();
  };

  const toggleScenario = (id: string) => {
    setScenarioIds((current) => {
      if (current.includes(id)) return current.filter((entry) => entry !== id);
      if (current.length >= 4) return current;
      return [...current, id];
    });
    invalidatePreview();
  };

  const buildParams = (): { params: Record<string, string | number | string[]>; error: string | null } => {
    const params: Record<string, string | number | string[]> = {};
    if (needsMonths) {
      const value = Number(months);
      if (!Number.isInteger(value) || value < 1 || value > 12) {
        return { params, error: 'Months must be a whole number between 1 and 12.' };
      }
      params.months = value;
    }
    if (needsHorizon) {
      const value = Number(horizon);
      if (!horizons.includes(value)) {
        return { params, error: 'Choose a horizon from the supported options.' };
      }
      params.horizon_months = value;
    }
    if (needsGoal && goalId) params.goal_id = goalId;
    if (needsScenarios && scenarioIds.length > 0) params.scenario_ids = scenarioIds;
    return { params, error: null };
  };

  const handlePreview = async (event?: FormEvent<HTMLFormElement>) => {
    event?.preventDefault();
    const built = buildParams();
    if (built.error) {
      setPreviewError(new Error(built.error));
      return;
    }
    const controller = new AbortController();
    previewAbortRef.current?.abort();
    runAbortRef.current?.abort();
    previewAbortRef.current = controller;
    setPreviewing(true);
    setPreviewError(null);
    setPreview(null);
    setRun(null);
    setRunError(null);
    if (selectedRunId) navigate('advisor');
    try {
      const data = await api.advicePreview(
        {
          intent: intentId,
          ...(question.trim() ? { question: question.trim() } : {}),
          params: built.params,
          mode,
          ...(mode !== 'local_only' ? { grant_consent: true } : {}),
        },
        controller.signal,
      );
      if (controller.signal.aborted) return;
      setPreview(data);
      idempotencyKeyRef.current = makeIdempotencyKey();
    } catch (error) {
      if (isAbortError(error)) return;
      setPreviewError(error);
    } finally {
      if (previewAbortRef.current === controller) {
        previewAbortRef.current = null;
        if (mounted.current) setPreviewing(false);
      }
    }
  };

  const finishRun = (result: AdviceRun) => {
    setRun(result);
    setPreview(null);
    setRunError(null);
    idempotencyKeyRef.current = null;
    refreshRuns();
    if (safeRouteId(result.id)) navigate(`advisor/${encodeURIComponent(result.id)}`);
  };

  const executeRun = async (payload: RunRequest, label: 'allow' | 'local') => {
    const controller = new AbortController();
    runAbortRef.current?.abort();
    runAbortRef.current = controller;
    setRunning(true);
    setRunError(null);
    try {
      const key = idempotencyKeyRef.current ?? makeIdempotencyKey();
      idempotencyKeyRef.current = key;
      const result = await api.adviceRun(payload, key, controller.signal);
      if (controller.signal.aborted) return;
      finishRun(result);
    } catch (error) {
      if (isAbortError(error)) return;
      setRunError(error);
      if (label === 'allow') setPreviewError(null);
    } finally {
      if (runAbortRef.current === controller) {
        runAbortRef.current = null;
        if (mounted.current) setRunning(false);
      }
    }
  };

  const handleLocalRun = () => {
    const built = buildParams();
    if (built.error) {
      setRunError(new Error(built.error));
      return;
    }
    if (selectedRunId) navigate('advisor');
    void executeRun(
      {
        intent: intentId,
        ...(question.trim() ? { question: question.trim() } : {}),
        params: built.params,
        mode: 'local_only',
      },
      'local',
    );
  };

  const handleAllowRun = () => {
    if (!preview || preview.local_only || preview.local_only_required) return;
    if (!preview.consent?.token || !preview.preview_id) {
      setRunError(new Error('This preview has no usable consent token. Preview the disclosure again.'));
      return;
    }
    const built = buildParams();
    if (built.error) {
      setRunError(new Error(built.error));
      return;
    }
    void executeRun(
      {
        intent: intentId,
        ...(question.trim() ? { question: question.trim() } : {}),
        params: built.params,
        mode,
        consent_token: preview.consent.token,
        preview_id: preview.preview_id,
      },
      'allow',
    );
  };

  const switchToLocal = () => {
    setMode('local_only');
    invalidatePreview();
  };

  const previewErrorDetails = previewError instanceof Error && 'details' in previewError
    ? (previewError as { details?: unknown }).details
    : undefined;
  const runErrorDetails = runError instanceof Error && 'details' in runError
    ? (runError as { details?: unknown }).details
    : undefined;
  const displayedRun = run ?? (selectedRunId ? detailState.data : null);
  const selectedModeView = modes.find((entry) => entry.id === mode);
  const recentRuns: AdviceRunSummary[] = runsState.data?.items ?? runsState.data?.runs ?? [];

  if (intentsState.loading && !intentsState.data) {
    return (
      <div className="screen">
        <PageIntro kicker="Advisor · typed, consent-gated" title="Advice that shows its working" />
        <div className="grid cols-2-1">
          <Panel>
            <LoadingBlock label="Loading advice intents…" lines={8} />
          </Panel>
          <Panel>
            <LoadingBlock label="Loading results…" lines={5} />
          </Panel>
        </div>
      </div>
    );
  }

  if (intentsState.error && !intentsState.data) {
    return (
      <div className="screen">
        <PageIntro
          kicker="Advisor · typed, consent-gated"
          title="Advice that shows its working"
          lede="Typed, deterministic advice with an explicit disclosure preview before any hybrid run."
        />
        <ErrorState error={intentsState.error} onRetry={intentsState.reload} title="Could not load the advisor" />
      </div>
    );
  }

  return (
    <div className="screen advisor-screen">
      <PageIntro
        kicker="Advisor · typed, consent-gated"
        title="Advice that shows its working"
        lede="Start with a deterministic local answer. Hybrid modes show the exact typed features, destination and budget first — and never run without your explicit consent."
        actions={
          <>
            <Badge tone="emerald" dot>
              Locally calculated
            </Badge>
            <Badge tone={providerLive ? 'red' : 'violet'} dot>
              Provider · {providerLabel}
            </Badge>
          </>
        }
      />

      {intents.length === 0 ? (
        <Panel>
          <EmptyState icon="advisor" title="No advice intents are registered">
            <p>This API has not exposed any typed intents yet. Nothing can be run until it does.</p>
          </EmptyState>
        </Panel>
      ) : (
        <div className="advisor-layout">
          {/* ------------------------------------------------ composer */}
          <div className="advisor-side">
            <Panel
              kicker="Compose"
              title="Ask your ledger"
              subtitle="Typed intents only. Free-text questions stay local and are never part of a cloud disclosure."
              actions={
                <Badge tone={mode === 'local_only' ? 'blue' : providerLive ? 'red' : 'violet'} dot>
                  {modeLabel(mode)}
                </Badge>
              }
            >
              <form className="advisor-form stack" onSubmit={handlePreview} noValidate>
                <fieldset>
                  <legend className="subheading">Intent</legend>
                  <div className="choice-grid intent-grid">
                    {intents.map((entry) => (
                      <button
                        key={entry.id}
                        type="button"
                        className="choice-card"
                        aria-pressed={intentId === entry.id}
                        onClick={() => selectIntent(entry.id)}
                        disabled={previewing || running}
                      >
                        <span className="choice-card-title">{entry.label ?? humanizeEnum(entry.id)}</span>
                        <span className="choice-card-desc">{entry.description ?? 'Typed intent'}</span>
                      </button>
                    ))}
                  </div>
                </fieldset>

                <fieldset>
                  <legend className="subheading">Mode</legend>
                  <div className="choice-grid mode-grid" role="group" aria-label="Advice mode">
                    {modes.map((entry) => {
                      const disabled = !entry.enabled || previewing || running;
                      return (
                        <button
                          key={entry.id}
                          type="button"
                          className="choice-card mode-card"
                          aria-pressed={mode === entry.id}
                          onClick={() => selectMode(entry.id)}
                          disabled={disabled}
                          aria-disabled={!entry.enabled || undefined}
                        >
                          <span className="choice-card-title">
                            {entry.label}
                            {entry.id === 'local_only' ? (
                              <Badge tone="blue">no egress</Badge>
                            ) : (
                              <Badge tone={providerLive ? 'red' : 'violet'}>{entry.requiresConsent ? 'consent' : 'typed'}</Badge>
                            )}
                          </span>
                          <span className="choice-card-desc">{entry.description}</span>
                          {entry.reason ? (
                            <span className="choice-card-reason">{entry.reason}</span>
                          ) : entry.id !== 'local_only' ? (
                            <span className="choice-card-meta muted">Provider: {entry.provider === 'mock' ? 'mock/replay' : entry.provider}</span>
                          ) : (
                            <span className="choice-card-meta muted">No provider involved</span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                  {selectedModeView && !selectedModeView.enabled ? (
                    <p className="inline-note mode-note">{selectedModeView.reason}</p>
                  ) : (
                    <p className="inline-note mode-note">
                      {mode === 'local_only'
                        ? 'Local Only never prepares a disclosure.'
                        : `Hybrid preview uses the ${providerLabel} provider. Nothing runs until you explicitly allow it.`}
                    </p>
                  )}
                </fieldset>

                <fieldset>
                  <legend className="subheading">Parameters</legend>
                  <div className="form-grid">
                    {needsMonths ? (
                      <Field label="Months" hint="1–12, default 3">
                        <input
                          className="input"
                          type="number"
                          min={1}
                          max={12}
                          step={1}
                          value={months}
                          onChange={(event) => {
                            setMonths(event.target.value);
                            invalidatePreview();
                          }}
                          disabled={previewing || running}
                        />
                      </Field>
                    ) : null}
                    {needsHorizon ? (
                      <Field label="Horizon" hint="Forecast window in months">
                        <select
                          className="select"
                          value={horizon}
                          onChange={(event) => {
                            setHorizon(event.target.value);
                            invalidatePreview();
                          }}
                          disabled={previewing || running}
                        >
                          {horizons.map((value) => (
                            <option key={value} value={String(value)}>
                              {value} months
                            </option>
                          ))}
                        </select>
                      </Field>
                    ) : null}
                    {needsGoal ? (
                      <Field
                        label="Goal (optional)"
                        hint={
                          goalsState.error
                            ? 'Goals could not be loaded; you can still run without one.'
                            : goals.length === 0
                              ? 'No goals are available; this intent will still run.'
                              : 'Used to compute goal-specific bands locally.'
                        }
                        className={needsHorizon ? 'span-2' : undefined}
                      >
                        <select
                          className="select"
                          value={goalId}
                          onChange={(event) => {
                            setGoalId(event.target.value);
                            invalidatePreview();
                          }}
                          disabled={previewing || running || goals.length === 0}
                        >
                          <option value="">No specific goal</option>
                          {goals.map((goal) => (
                            <option key={goal.goal_id} value={goal.goal_id}>
                              {goal.name ?? goal.goal_id}
                            </option>
                          ))}
                        </select>
                      </Field>
                    ) : null}
                    {needsScenarios ? (
                      <Field
                        label={`Scenarios (up to 4${scenarioIds.length > 0 ? ` · ${scenarioIds.length} selected` : ''})`}
                        className="span-2"
                        hint="Typed scenario identifiers included in the forecast features. Leave empty to use the policy default."
                      >
                        <div className="chip-row" role="group" aria-label="Scenarios">
                          {allScenarioIds.map((id) => {
                            const selected = scenarioIds.includes(id);
                            const disabled = previewing || running || (!selected && scenarioIds.length >= 4);
                            return (
                              <button
                                key={id}
                                type="button"
                                className="chip"
                                aria-pressed={selected}
                                onClick={() => toggleScenario(id)}
                                disabled={disabled}
                              >
                                {selected ? <Icon name="check" size={12} /> : null}
                                {humanizeEnum(id)}
                              </button>
                            );
                          })}
                        </div>
                      </Field>
                    ) : null}
                    <Field
                      label="Question (optional, stays local)"
                      className="span-2"
                      hint="Shown in your local answer and audit. Never included in the typed features or sent to a provider."
                    >
                      <textarea
                        className="textarea"
                        rows={3}
                        maxLength={500}
                        value={question}
                        onChange={(event) => setQuestion(event.target.value)}
                        disabled={previewing || running}
                        placeholder="For example: Can I afford a sabbatical next year?"
                      />
                    </Field>
                  </div>
                </fieldset>

                <div className="advisor-submit-row">
                  <Button
                    type="submit"
                    variant="primary"
                    size="lg"
                    icon="eye"
                    loading={previewing}
                    disabled={previewing || running}
                  >
                    Preview disclosure
                  </Button>
                  {mode === 'local_only' ? (
                    <Button
                      variant="secondary"
                      size="lg"
                      icon="play"
                      onClick={handleLocalRun}
                      loading={running}
                      disabled={running || previewing}
                    >
                      Run locally
                    </Button>
                  ) : null}
                </div>
                <p className="inline-note">
                  Preview is free and sends nothing. {mode === 'local_only'
                    ? 'Local runs never leave this machine.'
                    : 'Hybrid runs are never started automatically: you must review the preview and press “Allow & run”.'}
                </p>
              </form>
            </Panel>

            <Panel
              kicker="History"
              title="Recent runs"
              subtitle="Local audit references. Open a run to revisit its answer and evidence."
              actions={
                <Button
                  variant="quiet"
                  size="sm"
                  icon="refresh"
                  onClick={() => runsState.reload()}
                  aria-label="Refresh recent runs"
                >
                  Refresh
                </Button>
              }
            >
              {runsState.loading && !runsState.data ? (
                <LoadingBlock label="Loading recent runs…" lines={3} />
              ) : runsState.error ? (
                <ErrorState error={runsState.error} onRetry={runsState.reload} compact title="Could not load recent runs" />
              ) : recentRuns.length === 0 ? (
                <EmptyState icon="advisor" title="No advice runs yet" compact>
                  <p>Your first local or hybrid run will appear here with its audit link.</p>
                </EmptyState>
              ) : (
                <ul className="run-list">
                  {recentRuns.map((entry) => {
                    const active = entry.id === selectedRunId || entry.id === displayedRun?.id;
                    return (
                      <li key={entry.id}>
                        <a
                          className={cx('run-item', active && 'active')}
                          href={`#/advisor/${encodeURIComponent(entry.id)}`}
                          aria-current={active ? 'true' : undefined}
                        >
                          <span className="run-item-main">
                            <span className="cell-title">
                              {humanizeEnum(entry.intent ?? 'advice')}
                              <span className="muted"> · {modeLabel(entry.mode)}</span>
                            </span>
                            <span className="cell-sub">
                              {formatDateTime(entry.created_at ?? entry.completed_at)} · {shortId(entry.id, 10, 4)}
                            </span>
                          </span>
                          <StatusBadge kind="run" value={entry.status} />
                        </a>
                      </li>
                    );
                  })}
                </ul>
              )}
            </Panel>
          </div>

          {/* ------------------------------------------- preview/result */}
          <div className="advisor-main" aria-live="polite">
            {previewing ? (
              <Panel kicker="Preview" title="Building the disclosure preview…">
                <LoadingBlock label="Compiling typed features and local answer…" lines={6} />
              </Panel>
            ) : null}

            {previewError ? (
              <Alert tone="danger" title="Preview did not complete">
                <p>{errorText(previewError)}</p>
                {describeDetails(previewErrorDetails).length > 0 ? (
                  <ul className="error-details">
                    {describeDetails(previewErrorDetails).map((line, index) => (
                      <li key={index}>{line}</li>
                    ))}
                  </ul>
                ) : null}
                <div className="alert-actions">
                  {mode !== 'local_only' ? (
                    <Button size="sm" variant="secondary" icon="local" onClick={switchToLocal}>
                      Switch to Local Only
                    </Button>
                  ) : null}
                  <Button size="sm" variant="ghost" icon="refresh" onClick={() => void handlePreview()}>
                    Try preview again
                  </Button>
                </div>
              </Alert>
            ) : null}

            {preview && !previewing ? (
              <DisclosurePreview
                preview={preview}
                mode={mode}
                intentLabel={intent?.label ?? humanizeEnum(intentId)}
                session={session}
                running={running}
                onAllow={handleAllowRun}
                onLocal={handleLocalRun}
                onSwitchLocal={switchToLocal}
              />
            ) : null}

            {running ? (
              <Panel kicker="Run" title={mode === 'local_only' ? 'Computing your local answer…' : 'Running the consented disclosure…'}>
                <LoadingBlock
                  label={mode === 'local_only' ? 'Computing locally…' : 'Awaiting the gateway decision and local verification…'}
                  lines={6}
                />
              </Panel>
            ) : null}

            {runError ? (
              <Alert tone="danger" title="The run did not complete">
                <p>{errorText(runError)}</p>
                {describeDetails(runErrorDetails).length > 0 ? (
                  <ul className="error-details">
                    {describeDetails(runErrorDetails).map((line, index) => (
                      <li key={index}>{line}</li>
                    ))}
                  </ul>
                ) : null}
                <div className="alert-actions">
                  {isApiError(runError) && ['SNAPSHOT_CHANGED', 'CONSENT_EXPIRED', 'CONSENT_INVALID', 'CONSENT_REVOKED', 'CONSENT_REQUIRED'].includes(runError.code) ? (
                    <Button size="sm" variant="secondary" icon="eye" onClick={() => void handlePreview()} disabled={previewing}>
                      Preview again for a fresh consent
                    </Button>
                  ) : null}
                  {mode !== 'local_only' ? (
                    <Button size="sm" variant="ghost" icon="local" onClick={switchToLocal}>
                      Switch to Local Only
                    </Button>
                  ) : null}
                </div>
              </Alert>
            ) : null}

            {selectedRunId && !run && detailState.loading && !detailState.data ? (
              <Panel kicker="Saved run" title="Loading run detail">
                <LoadingBlock label="Loading the saved run…" lines={6} />
              </Panel>
            ) : null}
            {selectedRunId && !run && detailState.error && !detailState.data ? (
              <Panel>
                <ErrorState
                  error={detailState.error}
                  onRetry={detailState.reload}
                  title="Could not load this run"
                />
              </Panel>
            ) : null}

            {displayedRun ? (
              <Panel
                kicker={`Result · ${humanizeEnum(displayedRun.intent ?? 'advice')}`}
                title="Answer, verification and evidence"
              >
                <RunResult run={displayedRun} />
              </Panel>
            ) : null}

            {!previewing && !preview && !previewError && !running && !runError && !displayedRun && !selectedRunId ? (
              <Panel kicker="Result" title="Nothing has run yet">
                <EmptyState icon="advisor" title="Your answer will appear here">
                  <p>
                    Choose an intent and mode, then <strong>Preview disclosure</strong>. Local Only runs immediately
                    from the preview; hybrid modes wait for your explicit <strong>Allow &amp; run</strong>.
                  </p>
                  <ol className="how-list">
                    <li>Pick a typed intent — no arbitrary prompts reach a provider.</li>
                    <li>Review the typed features, destination, policy and disclosure budget.</li>
                    <li>Run locally, or allow the exact preview and let local code verify any cloud proposal.</li>
                  </ol>
                </EmptyState>
              </Panel>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}

