import { useCallback, useEffect, useRef, useState } from 'react';
import { api, isAbortError } from '../api';
import { Icon } from '../components/icons';
import {
  Alert,
  Badge,
  Button,
  Digest,
  EmptyState,
  ErrorState,
  KeyValueGrid,
  LoadingBlock,
  PageIntro,
  Panel,
  PrettyJson,
  StatusBadge,
  StructuredValue,
} from '../components/ui';
import {
  cx,
  describeDetails,
  errorText,
  formatDateTime,
  humanizeEnum,
  modeLabel,
  providerDisplayLabel,
  safeRouteId,
} from '../format';
import { useAsync, useDocumentTitle } from '../hooks';
import type {
  CaptureInfo,
  ConsentListResponse,
  ConsentSummary,
  PrivacyDecisionDetailResponse,
  PrivacyDecisionsResponse,
  PrivacyPoliciesResponse,
  PrivacyStatusResponse,
  SessionInfo,
} from '../types';
import './PrivacyScreen.css';

type DecisionCategory = 'allowed' | 'blocked' | 'degraded' | 'rejected' | 'local' | 'other';

const FILTERS: Array<{ id: 'all' | DecisionCategory; label: string }> = [
  { id: 'all', label: 'All' },
  { id: 'allowed', label: 'Allowed' },
  { id: 'blocked', label: 'Blocked' },
  { id: 'degraded', label: 'Degraded' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'local', label: 'Local' },
];

function stateCategory(state: string | null | undefined): DecisionCategory {
  switch ((state ?? '').toUpperCase()) {
    case 'RESPONSE_VALIDATED':
    case 'ALLOWED':
    case 'SENT':
      return 'allowed';
    case 'DENIED':
    case 'BLOCKED':
      return 'blocked';
    case 'DEGRADED_LOCAL':
    case 'DEGRADED':
      return 'degraded';
    case 'REJECTED_RESPONSE':
    case 'REJECTED':
      return 'rejected';
    case 'LOCAL_ONLY':
    case 'LOCAL':
    case 'COMPLETED_LOCAL':
      return 'local';
    default:
      return 'other';
  }
}

function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function recordText(record: Record<string, unknown>, key: string): string | null {
  const value = record[key];
  if (typeof value === 'string' && value) return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return null;
}

function reasonCodes(reasons: unknown): string[] {
  if (!Array.isArray(reasons)) return [];
  return reasons
    .map((entry) => {
      if (typeof entry === 'string') return entry;
      if (entry && typeof entry === 'object') {
        const code = (entry as { code?: unknown }).code;
        return typeof code === 'string' ? code : null;
      }
      return null;
    })
    .filter((code): code is string => Boolean(code));
}

function reasonDetails(reasons: unknown): Array<{ code: string; message: string | null }> {
  if (!Array.isArray(reasons)) return [];
  return reasons
    .map((entry) => {
      if (typeof entry === 'string') return { code: entry, message: null };
      if (entry && typeof entry === 'object') {
        const record = entry as { code?: unknown; message?: unknown };
        if (typeof record.code === 'string') {
          return { code: record.code, message: typeof record.message === 'string' ? record.message : null };
        }
      }
      return null;
    })
    .filter((entry): entry is { code: string; message: string | null } => Boolean(entry));
}

function isExpired(expiresAt: string | undefined | null): boolean {
  if (!expiresAt) return false;
  const time = new Date(expiresAt).getTime();
  return Number.isFinite(time) && time < Date.now();
}

/* --------------------------------------------------------- capture view */

function CaptureView({
  capture,
  decision,
  session,
}: {
  capture: CaptureInfo | null | undefined;
  decision: Record<string, unknown>;
  session: SessionInfo;
}) {
  const providerLabel = providerDisplayLabel(
    session.provider_label,
    session.cloud_provider,
    session.live_cloud_enabled ?? false,
  );
  const live = Boolean(session.live_cloud_enabled) && providerLabel !== 'mock/replay';
  if (!capture) {
    return (
      <EmptyState icon="eye" title="No capture record was returned" compact>
        <p>The decision exists, but the gateway did not include an outbound capture status.</p>
      </EmptyState>
    );
  }
  if (capture.available === false) {
    const expired = capture.reason === 'capture_expired';
    return (
      <div className="capture-missing">
        <Alert
          tone={expired ? 'warning' : 'info'}
          title={expired ? 'Capture expired' : 'Capture is not available'}
        >
          <p>
            {expired
              ? 'The outbound request body was retained only for the capture TTL and has been removed. The decision record and its digests remain verifiable.'
              : 'The local API did not return the outbound body for this decision.'}
          </p>
          {capture.reason ? (
            <p className="alert-hint">
              Reason code: <code className="hash">{capture.reason}</code>
            </p>
          ) : null}
        </Alert>
        <StructuredValue value={capture} />
      </div>
    );
  }

  const body = capture.body;
  const rawText =
    body !== undefined
      ? JSON.stringify(body, null, 2)
      : typeof capture.body_raw === 'string'
        ? capture.body_raw
        : null;
  const headers = asRecord(capture.headers);
  return (
    <div className="capture-view">
      <div className="capture-note-row">
        <Badge tone="blue" dot>
          Authorized local view
        </Badge>
        <Badge tone={live ? 'red' : 'violet'} dot>
          {live ? 'live provider capture' : 'mock/replay capture'}
        </Badge>
        {session.demo_mode ? <Badge tone="amber">demo · masked only</Badge> : null}
      </div>
      {session.demo_mode ? (
        <Alert tone="info" title="Demo mode: masked replay only">
          <p>
            In demo mode the outbound body viewer shows only the already-masked replay payload. No live capture or raw
            values are exposed.
          </p>
        </Alert>
      ) : live ? (
        <Alert tone="warning" title="Live provider capture">
          <p>
            This is the exact body sent to the live provider by the privacy gateway. Raw identifiers, names and free
            text are never part of it; only the typed feature DTO is present. Authorization headers are redacted.
          </p>
        </Alert>
      ) : (
        <Alert tone="info" title="Mock/replay — no network egress">
          <p>
            The local mock provider replays deterministically and makes no network calls. This capture shows exactly
            the body shape a live provider would receive, limited to the typed feature DTO.
          </p>
        </Alert>
      )}

      <div className="capture-request">
        <div className="capture-request-head">
          <span className="capture-method">{capture.method ?? 'POST'}</span>
          <code className="capture-url">{capture.url ?? 'URL not reported'}</code>
        </div>
        <KeyValueGrid
          columns={4}
          items={[
            { label: 'Requested at', value: formatDateTime(capture.requested_at) },
            { label: 'Capture expires', value: formatDateTime(capture.expires_at) },
            {
              label: 'Body SHA-256',
              value: capture.body_sha256 ? <Digest value={capture.body_sha256} head={14} tail={8} /> : '—',
              hint: capture.body_sha256 ?? undefined,
            },
            {
              label: 'Capture digest',
              value: capture.capture_digest ? <Digest value={capture.capture_digest} head={14} tail={8} /> : '—',
              hint: capture.capture_digest ?? undefined,
            },
          ]}
        />
        <div className="capture-section">
          <div className="capture-section-head">
            <h4 className="subheading">Outbound request headers</h4>
            <span className="muted small">Authorization is redacted by the gateway before capture.</span>
          </div>
          {Object.keys(headers).length > 0 ? (
            <PrettyJson value={headers} ariaLabel="Captured outbound headers" />
          ) : (
            <p className="inline-note">No headers were captured.</p>
          )}
        </div>
        <div className="capture-section">
          <h4 className="subheading">Outbound request body</h4>
          {rawText ? (
            <PrettyJson value={rawText} ariaLabel="Actual outbound request body" />
          ) : (
            <p className="inline-note">The captured body is empty or was not JSON.</p>
          )}
          {body !== undefined && rawText ? (
            <details className="capture-raw">
              <summary>View parsed body tree</summary>
              <StructuredValue value={body} />
            </details>
          ) : null}
          {typeof capture.body_raw === 'string' && body !== undefined ? (
            <details className="capture-raw">
              <summary>Raw captured bytes</summary>
              <PrettyJson value={capture.body_raw} />
            </details>
          ) : null}
        </div>
      </div>

      {Object.keys(decision).length > 0 ? (
        <details className="capture-raw">
          <summary>Full decision record</summary>
          <StructuredValue value={decision} />
        </details>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------- consents */

interface ConsentNotice {
  tone: 'success' | 'danger' | 'info';
  title: string;
  lines: string[];
}

/* ---------------------------------------------------------------- main */

export interface PrivacyScreenProps {
  session: SessionInfo;
  selectedRunId: string | null;
  navigate: (to: string) => void;
}

export function PrivacyScreen({ session, selectedRunId, navigate }: PrivacyScreenProps) {
  useDocumentTitle('Privacy Inspector');
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const statusState = useAsync<PrivacyStatusResponse>((signal) => api.privacyStatus(signal), []);
  const policiesState = useAsync<PrivacyPoliciesResponse>((signal) => api.privacyPolicies(signal), []);
  const decisionsState = useAsync<PrivacyDecisionsResponse>(
    (signal) => api.privacyDecisions(50, signal),
    [],
  );
  const consentsState = useAsync<ConsentListResponse>((signal) => api.privacyConsents(signal), []);
  const detailState = useAsync<PrivacyDecisionDetailResponse>(
    (signal) => api.privacyDecision(selectedRunId ?? '', signal),
    [selectedRunId],
    { enabled: Boolean(selectedRunId) },
  );

  const [filter, setFilter] = useState<'all' | DecisionCategory>('all');
  const [confirmRevokeId, setConfirmRevokeId] = useState<string | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [consentNotice, setConsentNotice] = useState<ConsentNotice | null>(null);

  const status = statusState.data;
  const decisions = decisionsState.data?.items ?? [];
  const consents = consentsState.data?.items ?? [];
  const policies = policiesState.data?.policies ?? [];

  const providerLive = Boolean(status?.provider?.live ?? (session.live_cloud_enabled && providerLabelIsLive(session)));
  const providerLabel = providerDisplayLabel(
    status?.provider?.label ?? session.provider_label,
    status?.provider?.name ?? session.cloud_provider,
    providerLive,
  );
  const gatewayAvailable = status?.gateway_available !== false && decisionsState.data?.gateway_available !== false;
  const modeEffective =
    status?.effective_mode ?? status?.mode_effective ?? status?.mode ?? session.effective_mode ?? session.mode ?? 'local_only';
  const disclosureLimit = status?.disclosure?.max_distinct ?? status?.disclosure?.max_distinct_per_window;
  const disclosureWindowHours = status?.disclosure?.window_hours;
  const disclosureRequests = status?.disclosure?.max_requests ?? status?.disclosure?.max_requests_per_window;
  const counts = decisions.reduce<Record<string, number>>((acc, item) => {
    const category = stateCategory(item.state);
    acc[category] = (acc[category] ?? 0) + 1;
    return acc;
  }, {});
  const visibleDecisions = decisions.filter(
    (item) => filter === 'all' || stateCategory(item.state) === filter,
  );

  const refreshAll = () => {
    statusState.reload();
    decisionsState.reload();
    consentsState.reload();
    policiesState.reload();
    if (selectedRunId) detailState.reload();
  };

  const reloadConsents = useCallback(() => {
    api
      .privacyConsents()
      .then((response) => {
        if (mounted.current) consentsState.setData(response);
      })
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRevoke = async (consent: ConsentSummary) => {
    setRevokingId(consent.id);
    setConsentNotice(null);
    try {
      await api.revokeConsent(consent.id);
      if (!mounted.current) return;
      setConfirmRevokeId(null);
      setConsentNotice({
        tone: 'success',
        title: 'Consent revoked',
        lines: [
          `Consent ${consent.id} can no longer be used. The revocation is recorded in the privacy gateway and the audit trail.`,
        ],
      });
      reloadConsents();
    } catch (error) {
      if (isAbortError(error)) return;
      const details =
        error instanceof Error && 'details' in error ? (error as { details?: unknown }).details : undefined;
      setConsentNotice({
        tone: 'danger',
        title: 'Consent could not be revoked',
        lines: [errorText(error), ...describeDetails(details)],
      });
    } finally {
      if (mounted.current) setRevokingId(null);
    }
  };

  const detail = detailState.data;
  const decision = asRecord(detail?.decision);
  const decisionState =
    recordText(decision, 'state') ?? decisions.find((item) => item.run_id === selectedRunId)?.state ?? null;
  const decisionRunId = recordText(decision, 'run_id') ?? selectedRunId ?? '';
  const auditId = safeRouteId(decisionRunId);

  /* ------------------------------------------------------------ render */

  return (
    <div className="screen privacy-screen">
      <PageIntro
        kicker="Privacy Inspector · authorized local view"
        title="Nothing leaves without a decision"
        lede="See the active mode, the provider metadata, every gateway decision and the exact outbound body — if the capture has not expired. Mock/replay is always labelled; live is never implied."
        actions={
          <>
            <Badge tone={providerLive ? 'red' : 'violet'} dot>
              {providerLive ? 'live provider' : 'mock/replay'}
            </Badge>
            <Badge tone={gatewayAvailable ? 'emerald' : 'amber'} dot>
              Gateway {gatewayAvailable ? 'available' : 'offline'}
            </Badge>
            <Button icon="refresh" variant="secondary" onClick={refreshAll}>
              Refresh
            </Button>
          </>
        }
      />

      {statusState.error && !statusState.data ? (
        <Panel>
          <ErrorState
            error={statusState.error}
            onRetry={statusState.reload}
            title="Could not load the privacy posture"
          />
        </Panel>
      ) : null}

      {statusState.loading && !statusState.data ? (
        <Panel>
          <LoadingBlock label="Loading privacy posture…" lines={3} />
        </Panel>
      ) : null}

      {status ? (
        <div className="stack">
          <div className="privacy-posture">
            <div className="posture-tile">
              <span className="posture-tile-label">Effective mode</span>
              <strong>{modeLabel(modeEffective)}</strong>
              <Badge tone={status.hybrid_enabled ? 'gold' : 'neutral'}>
                {status.hybrid_enabled ? 'Hybrid enabled' : 'Hybrid disabled'}
              </Badge>
            </div>
            <div className="posture-tile">
              <span className="posture-tile-label">Provider</span>
              <strong>
                {status.provider?.name ?? session.cloud_provider ?? 'mock'}{' '}
                <Badge tone={providerLive ? 'red' : 'violet'}>{providerLabel}</Badge>
              </strong>
              <span className="posture-tile-sub">
                Destination: {status.destination?.label ?? status.provider?.label ?? providerLabel}
                {status.provider?.configured ? ` · configured ${status.provider.configured}` : ''}
              </span>
            </div>
            <div className="posture-tile">
              <span className="posture-tile-label">Disclosure budget</span>
              <strong>
                {disclosureLimit ?? '—'} distinct digests
                <span className="posture-tile-inline"> / {disclosureWindowHours ?? '—'}h</span>
              </strong>
              <span className="posture-tile-sub">
                Up to {disclosureRequests ?? '—'} requests per window
              </span>
            </div>
            <div className="posture-tile">
              <span className="posture-tile-label">Capture &amp; consent TTL</span>
              <strong>
                {status.capture_ttl_hours ?? '—'}h capture
                <span className="posture-tile-inline">
                  {' '}
                  · {Math.round((status.consent_ttl_seconds ?? 0) / 60)} min consent
                </span>
              </strong>
              <span className="posture-tile-sub">
                {status.capture_count ?? 0} capture{status.capture_count === 1 ? '' : 's'} stored locally
              </span>
            </div>
          </div>

          {providerLive ? (
            <Alert tone="warning" title="Live cloud egress is enabled">
              <p>
                Hybrid runs may send the typed feature DTO to the live provider named above. Raw documents, names,
                identifiers and free-text questions are never part of the disclosure. Provider metadata remains visible
                on every decision and audit record.
              </p>
            </Alert>
          ) : (
            <Alert tone="info" title="Mock/replay provider — no live network egress">
              <p>
                The configured provider is <strong>{status.provider?.name ?? 'mock'}</strong> with label{' '}
                <strong>{providerLabel}</strong>. Hybrid runs are deterministic local replays of the real flow; the
                provider metadata above is always shown so mock is never mistaken for live.
              </p>
            </Alert>
          )}

          {session.demo_mode ? (
            <Alert tone="info" title="Demo mode restrictions">
              <p>
                Demo mode exposes only the masked replay capture, blocks live egress and read-only evidence. Revoking
                consents may be restricted by the local API.
              </p>
            </Alert>
          ) : null}
          {!gatewayAvailable ? (
            <Alert tone="warning" title="Privacy gateway unavailable">
              <p>
                The gateway is offline, so decision records and outbound captures cannot be listed. Local-Only advice
                still works and no hybrid run can proceed while the gateway is down (fail closed).
              </p>
            </Alert>
          ) : null}
        </div>
      ) : null}

      <div className="privacy-layout">
        <div className="privacy-side">
          <Panel
            className="privacy-decisions"
            kicker="Gateway decisions"
            title="Decision log"
            subtitle="Every hybrid request, including denials and rejected responses. Select one to see its reasons, digests and captured outbound body."
            actions={
              decisions.length > 0 ? <Badge tone="neutral">{decisions.length} total</Badge> : undefined
            }
          >
            {decisionsState.loading && !decisionsState.data ? (
              <LoadingBlock label="Loading privacy decisions…" lines={5} />
            ) : decisionsState.error ? (
              <ErrorState
                error={decisionsState.error}
                onRetry={decisionsState.reload}
                compact
                title="Could not load decisions"
              />
            ) : !gatewayAvailable ? (
              <EmptyState icon="shieldAlert" title="Gateway offline" compact>
                <p>No decision log is available while the privacy gateway is unavailable.</p>
              </EmptyState>
            ) : decisions.length === 0 ? (
              <EmptyState icon="privacy" title="No gateway decisions yet" compact>
                <p>
                  Decisions appear here after a hybrid advice request. Local-Only runs never create a gateway
                  decision.
                </p>
                <a className="text-link small" href="#/advisor">
                  Open Advisor
                </a>
              </EmptyState>
            ) : (
              <div className="stack stack-sm">
                <div className="chip-row" role="group" aria-label="Filter decisions by state">
                  {FILTERS.map((entry) => {
                    const count = entry.id === 'all' ? decisions.length : counts[entry.id] ?? 0;
                    if (entry.id !== 'all' && count === 0) return null;
                    return (
                      <button
                        key={entry.id}
                        type="button"
                        className="chip"
                        aria-pressed={filter === entry.id}
                        onClick={() => setFilter(entry.id)}
                      >
                        {entry.label}
                        <span className="chip-count">{count}</span>
                      </button>
                    );
                  })}
                </div>
                {visibleDecisions.length === 0 ? (
                  <EmptyState icon="privacy" title="No decisions in this state" compact>
                    <p>Choose another filter to see the remaining decisions.</p>
                  </EmptyState>
                ) : (
                  <ul className="decision-list">
                    {visibleDecisions.map((item) => {
                      const id = item.run_id ?? item.decision_id ?? '';
                      const active = Boolean(selectedRunId) && item.run_id === selectedRunId;
                      const inner = (
                        <>
                          <span className="decision-item-top">
                            <span className="decision-item-title">
                              {humanizeEnum(item.intent ?? 'advice')}
                            </span>
                            <StatusBadge kind="decision" value={item.state} />
                          </span>
                          <span className="decision-item-meta">
                            {item.provider ?? 'mock'}
                            {item.model_id ? ` · ${item.model_id}` : ''} ·{' '}
                            {formatDateTime(item.decision_at)}
                          </span>
                          <span className="decision-item-meta">
                            Run <span className="mono">{item.run_id ?? '—'}</span>
                          </span>
                          {reasonCodes(item.reasons).length > 0 ? (
                            <span className="decision-item-reasons">
                              {reasonCodes(item.reasons)
                                .slice(0, 3)
                                .map((code) => (
                                  <Badge key={code} tone={stateCategory(item.state) === 'allowed' ? 'neutral' : 'amber'}>
                                    {code}
                                  </Badge>
                                ))}
                              {reasonCodes(item.reasons).length > 3 ? (
                                <span className="muted small">+{reasonCodes(item.reasons).length - 3} more</span>
                              ) : null}
                            </span>
                          ) : null}
                        </>
                      );
                      return (
                        <li key={id || `${item.decision_id ?? 'decision'}-${item.decision_at ?? ''}`}>
                          {item.run_id ? (
                            <a
                              className={cx('decision-item', active && 'active')}
                              href={`#/privacy/${encodeURIComponent(item.run_id)}`}
                              aria-current={active ? 'true' : undefined}
                            >
                              {inner}
                            </a>
                          ) : (
                            <div className="decision-item">{inner}</div>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
            )}
          </Panel>

          <Panel
            className="privacy-consents"
            kicker="Consents"
            title="Issued consents"
            subtitle="Each consent is bound to one preview digest and expires quickly. Revoking it prevents further hybrid runs using that consent."
            actions={
              <Button
                variant="quiet"
                size="sm"
                icon="refresh"
                onClick={() => consentsState.reload()}
                aria-label="Refresh consents"
              >
                Refresh
              </Button>
            }
          >
            <div aria-live="polite" className="stack stack-sm">
              {consentNotice ? (
                <Alert tone={consentNotice.tone} title={consentNotice.title}>
                  {consentNotice.lines.filter(Boolean).map((line, index) => (
                    <p key={index}>{line}</p>
                  ))}
                </Alert>
              ) : null}
              {consentsState.loading && !consentsState.data ? (
                <LoadingBlock label="Loading consents…" lines={4} />
              ) : consentsState.error ? (
                <ErrorState
                  error={consentsState.error}
                  onRetry={consentsState.reload}
                  compact
                  title="Could not load consents"
                />
              ) : consents.length === 0 ? (
                <EmptyState icon="key" title="No consents issued" compact>
                  <p>Previewing a hybrid advice request creates a short-lived consent that you can revoke here.</p>
                </EmptyState>
              ) : (
                <ul className="consent-list">
                  {consents.map((consent) => {
                    const expired = isExpired(consent.expires_at);
                    const statusValue = consent.status
                      ? expired && ['active', 'ACTIVE'].includes(consent.status)
                        ? 'expired'
                        : consent.status
                      : expired
                        ? 'expired'
                        : 'unknown';
                    const canRevoke =
                      (consent.status ?? '').toLowerCase() === 'active' && !expired && !consent.revoked_at;
                    const confirming = confirmRevokeId === consent.id;
                    return (
                      <li className="consent-item" key={consent.id}>
                        <div className="consent-top">
                          <div className="consent-title-row">
                            <span className="cell-title">{humanizeEnum(consent.intent ?? 'advice')}</span>
                            <Badge tone="neutral">{modeLabel(consent.mode)}</Badge>
                            <StatusBadge kind="consent" value={statusValue} />
                          </div>
                          <span className="mono consent-id">{consent.id}</span>
                        </div>
                        <KeyValueGrid
                          columns={2}
                          items={[
                            { label: 'Destination', value: consent.destination_id ?? '—' },
                            {
                              label: 'Policy',
                              value: consent.policy_id
                                ? `${consent.policy_id} v${consent.policy_version ?? '—'}`
                                : '—',
                            },
                            { label: 'Issued', value: formatDateTime(consent.created_at) },
                            { label: 'Expires', value: formatDateTime(consent.expires_at) },
                            { label: 'Revoked', value: consent.revoked_at ? formatDateTime(consent.revoked_at) : 'Not revoked' },
                            {
                              label: 'Feature digest',
                              value: consent.feature_digest ? <Digest value={consent.feature_digest} /> : '—',
                              hint: consent.feature_digest ?? undefined,
                            },
                          ]}
                        />
                        {consent.preview && Object.keys(consent.preview).length > 0 ? (
                          <details className="consent-preview">
                            <summary>Preview summary</summary>
                            <StructuredValue value={consent.preview} />
                          </details>
                        ) : null}
                        {confirming ? (
                          <div className="consent-confirm">
                            <Alert tone="warning" title="Revoke this consent?">
                              <p>
                                This cannot be undone. Any run that has not started yet will be refused; a new preview
                                would require your consent again.
                              </p>
                            </Alert>
                            <div className="btn-row">
                              <Button
                                variant="danger"
                                size="sm"
                                icon="x"
                                loading={revokingId === consent.id}
                                onClick={() => void handleRevoke(consent)}
                                disabled={revokingId !== null}
                              >
                                Confirm revoke
                              </Button>
                              <Button
                                variant="ghost"
                                size="sm"
                                onClick={() => setConfirmRevokeId(null)}
                                disabled={revokingId !== null}
                              >
                                Cancel
                              </Button>
                            </div>
                          </div>
                        ) : (
                          <div className="consent-actions">
                            <Button
                              variant="secondary"
                              size="sm"
                              icon="x"
                              onClick={() => {
                                setConfirmRevokeId(consent.id);
                                setConsentNotice(null);
                              }}
                              disabled={!canRevoke || revokingId !== null}
                              title={
                                canRevoke
                                  ? 'Revoke this consent locally and at the gateway.'
                                  : expired
                                    ? 'This consent has already expired.'
                                    : 'This consent is not active.'
                              }
                            >
                              Revoke
                            </Button>
                            {!canRevoke ? (
                              <span className="inline-note">
                                {expired ? 'Expired — no longer usable.' : 'Not active.'}
                              </span>
                            ) : null}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </Panel>
        </div>

        <div className="privacy-main">
          <div className="privacy-detail-stack">
          {!selectedRunId ? (
            <Panel kicker="Decision detail" title="Select a decision">
              <EmptyState icon="privacy" title="Inspect what the gateway saw">
                <p>
                  Choose a decision from the log to see its state, reason codes, policy and DTO digests, disclosure
                  usage and — while the capture is still valid — the exact outbound request body.
                </p>
                <a className="text-link small" href="#/audit">
                  Browse the audit trail
                </a>
              </EmptyState>
            </Panel>
          ) : detailState.error && !detailState.data ? (
            <Panel kicker="Decision detail" title="Decision unavailable">
              <ErrorState
                error={detailState.error}
                onRetry={detailState.reload}
                title="Could not load this decision"
              />
              <div className="btn-row detail-back-row">
                <Button variant="ghost" size="sm" icon="chevronLeft" onClick={() => navigate('privacy')}>
                  Back to all decisions
                </Button>
              </div>
            </Panel>
          ) : !detail && detailState.loading ? (
            <Panel kicker="Decision detail" title="Loading decision…">
              <LoadingBlock label="Loading decision and capture…" lines={7} />
            </Panel>
          ) : detail ? (
            <>
              <Panel
                kicker="Decision detail"
                title="Gateway decision"
                actions={
                  <>
                    <StatusBadge kind="decision" value={decisionState} />
                    <Button variant="ghost" size="sm" icon="chevronLeft" onClick={() => navigate('privacy')}>
                      All decisions
                    </Button>
                  </>
                }
              >
                <div className="stack">
                  <div className="decision-hero">
                    <div className="row spread">
                      <div>
                        <p className="eyebrow">Run</p>
                        <p className="mono decision-run-id">{decisionRunId || 'not reported'}</p>
                      </div>
                      {auditId ? (
                        <a className="btn secondary sm" href={`#/audit/${encodeURIComponent(auditId)}`}>
                          <Icon name="audit" size={14} />
                          <span>Open audit trail</span>
                        </a>
                      ) : null}
                    </div>
                    {reasonDetails(decision.reasons).length > 0 ? (
                      <div className="reason-row">
                        <span className="subheading">Reasons</span>
                        <ul className="decision-reasons">
                          {reasonDetails(decision.reasons).map((reason, index) => (
                            <li key={`${reason.code}-${index}`}>
                              <Badge tone={stateCategory(decisionState) === 'allowed' ? 'neutral' : 'amber'}>
                                {reason.code}
                              </Badge>
                              {reason.message ? <span>{reason.message}</span> : null}
                            </li>
                          ))}
                        </ul>
                      </div>
                    ) : (
                      <p className="inline-note">No denial or failure reason codes were recorded for this decision.</p>
                    )}
                  </div>

                  <KeyValueGrid
                    columns={3}
                    items={[
                      { label: 'Decision state', value: decisionState ?? '—', mono: true },
                      { label: 'Intent', value: humanizeEnum(recordText(decision, 'intent') ?? '—') },
                      {
                        label: 'Provider',
                        value: (
                          <span className="row nowrap">
                            {recordText(decision, 'provider') ?? '—'}
                            <Badge tone={providerLive ? 'red' : 'violet'}>{providerLabel}</Badge>
                          </span>
                        ),
                      },
                      { label: 'Model', value: recordText(decision, 'model_id') ?? '—', mono: true },
                      { label: 'Destination', value: recordText(decision, 'destination_id') ?? '—', mono: true },
                      {
                        label: 'Policy',
                        value: recordText(decision, 'policy_id')
                          ? `${recordText(decision, 'policy_id')} v${recordText(decision, 'policy_version') ?? '—'}`
                          : '—',
                      },
                      {
                        label: 'Policy digest',
                        value: recordText(decision, 'policy_digest') ? (
                          <Digest value={recordText(decision, 'policy_digest')} />
                        ) : (
                          '—'
                        ),
                        hint: recordText(decision, 'policy_digest') ?? undefined,
                      },
                      { label: 'DTO digest', value: recordText(decision, 'dto_digest') ? <Digest value={recordText(decision, 'dto_digest')} /> : '—' },
                      { label: 'Decision id', value: recordText(decision, 'decision_id') ?? '—', mono: true },
                      { label: 'Decision time', value: formatDateTime(recordText(decision, 'decision_at')) },
                      {
                        label: 'Capture expiry',
                        value: formatDateTime(recordText(decision, 'capture_expires_at')),
                      },
                      {
                        label: 'Latency / retries',
                        value:
                          recordText(decision, 'latency_ms') || recordText(decision, 'retries')
                            ? `${recordText(decision, 'latency_ms') ?? '—'} ms · ${recordText(decision, 'retries') ?? '0'} retries`
                            : '—',
                      },
                    ]}
                  />

                  {decision.disclosure && typeof decision.disclosure === 'object' ? (
                    <div className="disclosure-block">
                      <h3 className="subheading">Disclosure usage</h3>
                      <StructuredValue value={decision.disclosure} />
                    </div>
                  ) : null}
                </div>
              </Panel>

              <Panel
                kicker="Outbound capture"
                title="Actual outbound body"
                subtitle="Authorized local view. Captures are retained only for the configured TTL and expire automatically."
                actions={
                  <Badge tone={providerLive ? 'red' : 'violet'} dot>
                    {providerLive ? 'live' : 'mock/replay'}
                  </Badge>
                }
              >
                {detailState.loading ? (
                  <p className="inline-note" role="status">
                    Refreshing decision capture…
                  </p>
                ) : null}
                <CaptureView capture={detail.capture} decision={decision} session={session} />
                {detail.gateway_available === false ? (
                  <Alert tone="warning" title="Gateway unavailable during lookup">
                    <p>The capture could not be fetched because the privacy gateway is offline.</p>
                  </Alert>
                ) : null}
              </Panel>
            </>
          ) : null}

          </div>

          <Panel
            className="privacy-policies"
            kicker="Policies"
            title="Active policy metadata"
            subtitle="Policies are local files; the gateway receives only allow-listed typed fields, destination constraints and budgets."
            actions={
              policies.length > 0 ? <Badge tone="neutral">{policies.length} polic{policies.length === 1 ? 'y' : 'ies'}</Badge> : undefined
            }
          >
            {policiesState.loading && !policiesState.data ? (
              <LoadingBlock label="Loading policies…" lines={4} />
            ) : policiesState.error ? (
              <ErrorState
                error={policiesState.error}
                onRetry={policiesState.reload}
                compact
                title="Policy metadata unavailable"
              />
            ) : policies.length === 0 ? (
              <EmptyState icon="shield" title="No policy metadata returned" compact>
                <p>Policy files are reported by the local API. If this endpoint is not implemented yet, the posture cards above remain authoritative for the active mode.</p>
              </EmptyState>
            ) : (
              <div className="policy-grid">
                {policies.map((policy, index) => (
                  <article className="policy-card" key={policy.policy_id ?? `policy-${index}`}>
                    <div className="row spread">
                      <h3 className="policy-title">{policy.policy_id ?? 'Policy'}</h3>
                      <Badge tone="gold">v{policy.policy_version ?? '—'}</Badge>
                    </div>
                    <p className="policy-purpose">
                      {modeLabel(policy.mode)} · purpose {policy.purpose ? humanizeEnum(policy.purpose) : '—'} · schema{' '}
                      {policy.schema_version ?? '—'}
                    </p>
                    <KeyValueGrid
                      columns={2}
                      items={[
                        {
                          label: 'Policy digest',
                          value: policy.policy_digest ? <Digest value={policy.policy_digest} /> : '—',
                          hint: policy.policy_digest ?? undefined,
                        },
                        {
                          label: 'Intents',
                          value: policy.intents ? (
                            <span className="row">
                              {Object.keys(policy.intents).map((intentName) => (
                                <Badge key={intentName} tone="neutral">
                                  {humanizeEnum(intentName)}
                                </Badge>
                              ))}
                            </span>
                          ) : (
                            '—'
                          ),
                        },
                      ]}
                    />
                    <div className="policy-destinations">
                      <span className="subheading">Destinations</span>
                      {(policy.destinations ?? []).length === 0 ? (
                        <p className="inline-note">No destinations are declared for this policy.</p>
                      ) : (
                        <ul>
                          {(policy.destinations ?? []).map((destination, destIndex) => (
                            <li key={destination.id ?? `destination-${destIndex}`}>
                              <span className="row spread">
                                <span>
                                  <strong>{destination.label ?? destination.id ?? destination.provider ?? 'destination'}</strong>
                                  {destination.host ? <span className="mono"> · {destination.host}</span> : null}
                                </span>
                                <Badge tone={destination.provider === 'mock' ? 'violet' : 'amber'}>
                                  {destination.provider ?? 'unknown'}
                                </Badge>
                              </span>
                              {destination.path ? (
                                <span className="cell-sub">
                                  {destination.path}
                                  {destination.models && destination.models.length > 0
                                    ? ` · models: ${destination.models.join(', ')}`
                                    : ''}
                                </span>
                              ) : null}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                    {policy.limits ? (
                      <details className="consent-preview">
                        <summary>Policy limits</summary>
                        <StructuredValue value={policy.limits} />
                      </details>
                    ) : null}
                  </article>
                ))}
              </div>
            )}
          </Panel>
        </div>
      </div>
    </div>
  );
}

function providerLabelIsLive(session: SessionInfo): boolean {
  const label = session.provider_label;
  return !(label === 'mock/replay' || session.cloud_provider === 'mock' || !session.live_cloud_enabled);
}

