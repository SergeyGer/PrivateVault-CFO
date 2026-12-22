import { useEffect, useId, useState } from 'react';
import type { FormEvent } from 'react';
import { api, isApiError } from '../api';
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
  formatDateTime,
  humanizeEnum,
  humanizeKey,
  modeLabel,
  safeRouteId,
  shortHash,
} from '../format';
import { useAsync, useDocumentTitle } from '../hooks';
import type {
  AuditEvent,
  AuditListResponse,
  AuditTraceResponse,
  AuditVerifyResponse,
} from '../types';
import './AuditScreen.css';

type UnknownRecord = Record<string, unknown>;

function asRecord(value: unknown): UnknownRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as UnknownRecord)
    : null;
}

function getPath(source: unknown, path: string): unknown {
  let current: unknown = source;
  for (const part of path.split('.')) {
    if (current === null || typeof current !== 'object' || Array.isArray(current)) return undefined;
    current = (current as UnknownRecord)[part];
  }
  return current;
}

function scalarText(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  return null;
}

function pathText(source: unknown, path: string): string | null {
  return scalarText(getPath(source, path));
}

function listText(value: unknown): string | null {
  if (value === null || value === undefined) return null;
  if (Array.isArray(value)) {
    if (value.length === 0) return null;
    return value
      .map((entry) => {
        if (entry === null || entry === undefined) return '';
        if (typeof entry === 'string') return entry;
        if (typeof entry === 'number' || typeof entry === 'boolean') return String(entry);
        const record = asRecord(entry);
        if (record) {
          return scalarText(record.code) ?? scalarText(record.message) ?? JSON.stringify(record);
        }
        return String(entry);
      })
      .filter(Boolean)
      .join(', ');
  }
  if (typeof value === 'string') return value;
  if (typeof value === 'object') {
    const keys = Object.keys(value as UnknownRecord);
    return keys.length > 0 ? keys.join(', ') : null;
  }
  return scalarText(value);
}

function summaryPreview(summary: unknown): string {
  if (summary === null || summary === undefined) return '';
  if (typeof summary === 'string') return summary;
  const record = asRecord(summary);
  if (!record) return Array.isArray(summary) ? listText(summary) ?? '' : '';
  return Object.entries(record)
    .slice(0, 4)
    .map(([key, value]) => {
      const text =
        typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean'
          ? String(value)
          : value === null || value === undefined
            ? '—'
            : JSON.stringify(value);
      return `${humanizeKey(key)}: ${text.length > 48 ? `${text.slice(0, 48)}…` : text}`;
    })
    .join(' · ');
}

function EventRow({
  event,
  active,
  onOpen,
}: {
  event: AuditEvent;
  active: boolean;
  onOpen: (correlationId: string) => void;
}) {
  const correlation = safeRouteId(event.correlation_id);
  const preview = summaryPreview(event.payload_summary ?? event.payload);
  const body = (
    <>
      <span className="audit-event-seq">#{event.seq ?? '—'}</span>
      <span className="audit-event-main">
        <span className="audit-event-type">{event.event_type ?? 'event'}</span>
        <span className="audit-event-meta">
          {formatDateTime(event.created_at)} · {event.actor ?? 'system'}
          {event.correlation_id ? (
            <>
              {' '}
              · <span className="mono">{shortHash(event.correlation_id, 12, 4)}</span>
            </>
          ) : null}
        </span>
        {preview ? <span className="audit-event-summary">{preview}</span> : null}
      </span>
      {correlation ? (
        <span className="audit-event-go" aria-hidden="true">
          <Icon name="chevronRight" size={15} />
        </span>
      ) : null}
    </>
  );
  if (!correlation) {
    return <div className="audit-event static">{body}</div>;
  }
  return (
    <button
      type="button"
      className={cx('audit-event', active && 'active')}
      onClick={() => onOpen(correlation)}
      aria-current={active ? 'true' : undefined}
      aria-label={`Inspect trace for ${event.event_type ?? 'event'} ${shortHash(event.correlation_id ?? '', 12, 4)}`}
    >
      {body}
    </button>
  );
}

function TraceEvents({ events }: { events: AuditEvent[] }) {
  if (events.length === 0) {
    return (
      <EmptyState icon="audit" title="No events in this trace" compact>
        <p>No hash-chained events reference this correlation id.</p>
      </EmptyState>
    );
  }
  return (
    <ol className="trace-event-list">
      {events.map((event, index) => (
        <li className="trace-event" key={event.id ?? event.seq ?? index}>
          <div className="trace-event-head">
            <span className="audit-event-seq">#{event.seq ?? index + 1}</span>
            <span className="audit-event-type">{event.event_type ?? 'event'}</span>
            <span className="muted small">
              {formatDateTime(event.created_at)} · {event.actor ?? 'system'}
            </span>
          </div>
          {event.payload_summary !== undefined || event.payload !== undefined ? (
            <details className="audit-raw-details">
              <summary>Payload summary</summary>
              <StructuredValue value={event.payload_summary ?? event.payload} />
              {event.payload !== undefined && event.payload !== event.payload_summary ? (
                <>
                  <h5 className="subheading audit-subheading">Full payload</h5>
                  <StructuredValue value={event.payload} />
                </>
              ) : null}
            </details>
          ) : null}
          {event.event_hash ? (
            <p className="trace-event-hash">
              <span className="muted small">hash</span> <Digest value={event.event_hash} head={14} tail={8} />
              {event.prev_hash ? (
                <>
                  {' '}
                  <span className="muted small">prev</span> <Digest value={event.prev_hash} head={14} tail={8} />
                </>
              ) : null}
            </p>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

function RunSection({ run }: { run: UnknownRecord }) {
  const answer = asRecord(getPath(run, 'answer'));
  const validation = asRecord(getPath(run, 'validation'));
  const gateway = asRecord(getPath(run, 'gateway'));
  const status = pathText(run, 'status');
  const mode = pathText(run, 'mode');
  const policyDigest = pathText(run, 'policy.policy_digest');
  const snapshotDigest = pathText(run, 'snapshot_digest');
  const featureDigest = pathText(run, 'feature_digest');
  const rejectionReasons = listText(validation?.rejection_reasons ?? getPath(run, 'proposal.rejection_reasons'));
  const fallback = pathText(run, 'fallback_reason');
  const fallbackDisplay = fallback ? humanizeEnum(fallback) : null;
  const headline = pathText(answer, 'headline') ?? pathText(run, 'answer.headline');
  const summary = pathText(answer, 'summary') ?? pathText(run, 'answer.summary');
  const narrative = pathText(run, 'narrative');

  return (
    <section className="trace-section" aria-labelledby="trace-run-heading">
      <div className="row spread">
        <h3 className="trace-section-title" id="trace-run-heading">
          Advice run
        </h3>
        <div className="row">
          <StatusBadge kind="run" value={status} />
          <Badge tone="neutral">{modeLabel(mode)}</Badge>
          <Badge tone={run.degraded ? 'amber' : 'emerald'} dot>
            {run.degraded ? 'Local fallback used' : 'No fallback'}
          </Badge>
        </div>
      </div>
      <KeyValueGrid
        columns={3}
        items={[
          { label: 'Run id', value: pathText(run, 'id') ?? '—', mono: true },
          { label: 'Intent', value: humanizeEnum(pathText(run, 'intent') ?? '—') },
          { label: 'Question', value: pathText(run, 'question') ?? 'None' },
          {
            label: 'Policy',
            value: pathText(run, 'policy.policy_id')
              ? `${pathText(run, 'policy.policy_id')} v${pathText(run, 'policy.policy_version') ?? '—'}`
              : '—',
          },
          { label: 'Policy digest', value: policyDigest ? <Digest value={policyDigest} /> : '—', hint: policyDigest ?? undefined },
          { label: 'Snapshot digest', value: snapshotDigest ? <Digest value={snapshotDigest} /> : '—', hint: snapshotDigest ?? undefined },
          { label: 'Feature digest', value: featureDigest ? <Digest value={featureDigest} /> : '—', hint: featureDigest ?? undefined },
          { label: 'Consent id', value: pathText(run, 'consent_id') ?? '—', mono: true },
          {
            label: 'Model / provider',
            value: gateway?.provider || gateway?.model_id
              ? `${gateway?.provider ?? '—'} · ${gateway?.model_id ?? '—'}`
              : '—',
          },
          {
            label: 'Gateway state',
            value: gateway?.state ? <StatusBadge kind="gateway" value={pathText(gateway, 'state')} /> : 'No gateway call',
          },
          {
            label: 'Fallback',
            value: fallbackDisplay ?? (run.degraded ? 'Local fallback' : 'None'),
          },
          {
            label: 'Validator',
            value:
              validation?.valid === true ? (
                <Badge tone="emerald" dot>
                  Proposal valid
                </Badge>
              ) : validation?.valid === false ? (
                <Badge tone="red" dot>
                  Proposal rejected
                </Badge>
              ) : (
                'Not applicable'
              ),
            hint: rejectionReasons ?? undefined,
          },
          { label: 'Created', value: formatDateTime(pathText(run, 'created_at')) },
          { label: 'Completed', value: formatDateTime(pathText(run, 'completed_at')) },
          { label: 'Audit reference', value: pathText(run, 'audit_url') ?? '—', mono: true },
        ]}
      />
      {rejectionReasons ? (
        <p className="inline-note">
          Validator rejection reasons: <span className="mono">{rejectionReasons}</span>
        </p>
      ) : null}
      {headline || summary || narrative ? (
        <div className="trace-answer">
          <h4 className="subheading">Final answer (local truth)</h4>
          {headline ? <p className="trace-answer-headline">{headline}</p> : null}
          {summary ? <p className="trace-answer-text">{summary}</p> : null}
          {narrative && narrative !== summary ? <p className="trace-answer-text">{narrative}</p> : null}
        </div>
      ) : null}
      {answer ? (
        <details className="audit-raw-details">
          <summary>Final answer record</summary>
          <StructuredValue value={answer} />
        </details>
      ) : null}
      <details className="audit-raw-details">
        <summary>Raw run record</summary>
        <PrettyJson value={run} />
      </details>
    </section>
  );
}

function GatewaySection({ decision, runId }: { decision: UnknownRecord; runId: string | null }) {
  const policyDigest = pathText(decision, 'policy_digest');
  const dtoDigest = pathText(decision, 'dto_digest');
  const captureDigest = pathText(decision, 'capture_digest');
  const reasons = listText(decision.reasons);
  const auditTarget = safeRouteId(runId ?? pathText(decision, 'run_id'));
  return (
    <section className="trace-section" aria-labelledby="trace-gateway-heading">
      <div className="row spread">
        <h3 className="trace-section-title" id="trace-gateway-heading">
          Gateway decision
        </h3>
        <div className="row">
          <StatusBadge kind="gateway" value={pathText(decision, 'state')} />
          {auditTarget ? (
            <a className="btn ghost sm" href={`#/privacy/${encodeURIComponent(auditTarget)}`}>
              <Icon name="privacy" size={14} />
              <span>Open privacy decision</span>
            </a>
          ) : null}
        </div>
      </div>
      <KeyValueGrid
        columns={3}
        items={[
          { label: 'Decision id', value: pathText(decision, 'decision_id') ?? '—', mono: true },
          { label: 'Run id', value: pathText(decision, 'run_id') ?? '—', mono: true },
          { label: 'Decision time', value: formatDateTime(pathText(decision, 'decision_at')) },
          { label: 'Provider', value: pathText(decision, 'provider') ?? '—' },
          { label: 'Model', value: pathText(decision, 'model_id') ?? '—', mono: true },
          {
            label: 'Policy',
            value: pathText(decision, 'policy_id')
              ? `${pathText(decision, 'policy_id')} v${pathText(decision, 'policy_version') ?? '—'}`
              : '—',
          },
          { label: 'Policy digest', value: policyDigest ? <Digest value={policyDigest} /> : '—', hint: policyDigest ?? undefined },
          { label: 'DTO digest', value: dtoDigest ? <Digest value={dtoDigest} /> : '—', hint: dtoDigest ?? undefined },
          { label: 'Capture digest', value: captureDigest ? <Digest value={captureDigest} /> : '—', hint: captureDigest ?? undefined },
        ]}
      />
      {reasons ? (
        <p className="inline-note">
          Reason codes: <span className="mono">{reasons}</span>
        </p>
      ) : null}
      {decision.disclosure !== undefined ? (
        <details className="audit-raw-details">
          <summary>Disclosure usage</summary>
          <StructuredValue value={decision.disclosure} />
        </details>
      ) : null}
      <details className="audit-raw-details">
        <summary>Raw gateway decision</summary>
        <PrettyJson value={decision} />
      </details>
    </section>
  );
}

function ImportSection({ importRecord }: { importRecord: UnknownRecord }) {
  const document = asRecord(importRecord.document);
  const reasons = listText(importRecord.review_reasons);
  return (
    <section className="trace-section" aria-labelledby="trace-import-heading">
      <div className="row spread">
        <h3 className="trace-section-title" id="trace-import-heading">
          Import job
        </h3>
        <StatusBadge kind="import" value={pathText(importRecord, 'status')} />
      </div>
      <KeyValueGrid
        columns={3}
        items={[
          { label: 'Job id', value: pathText(importRecord, 'id') ?? '—', mono: true },
          { label: 'Filename', value: pathText(document, 'filename') ?? pathText(importRecord, 'filename') ?? '—' },
          { label: 'Kind', value: pathText(document, 'kind') ?? pathText(importRecord, 'kind') ?? '—' },
          { label: 'Document id', value: pathText(document, 'id') ?? pathText(importRecord, 'document_id') ?? '—', mono: true },
          { label: 'Error code', value: pathText(importRecord, 'error_code') ?? 'None' },
          { label: 'Index status', value: pathText(importRecord, 'index_status') ? <StatusBadge kind="index" value={pathText(importRecord, 'index_status')} /> : 'Not reported' },
          { label: 'Created', value: formatDateTime(pathText(importRecord, 'created_at')) },
          { label: 'Updated', value: formatDateTime(pathText(importRecord, 'updated_at')) },
          { label: 'Review reasons', value: reasons ?? 'None' },
        ]}
      />
      <details className="audit-raw-details">
        <summary>Raw import record</summary>
        <PrettyJson value={importRecord} />
      </details>
    </section>
  );
}

/* ---------------------------------------------------------------- main */

export interface AuditScreenProps {
  correlationId: string | null;
  navigate: (to: string) => void;
}

export function AuditScreen({ correlationId, navigate }: AuditScreenProps) {
  useDocumentTitle('Audit Trail');
  const searchId = useId();
  const [query, setQuery] = useState(correlationId ?? '');
  const [searchError, setSearchError] = useState<string | null>(null);

  const verifyState = useAsync<AuditVerifyResponse>((signal) => api.auditVerify(signal), []);
  const listState = useAsync<AuditListResponse>((signal) => api.auditList({ limit: 100 }, signal), []);
  const traceState = useAsync<AuditTraceResponse>(
    (signal) => api.auditTrace(correlationId ?? '', signal),
    [correlationId],
    { enabled: Boolean(correlationId) },
  );

  useEffect(() => {
    setQuery(correlationId ?? '');
    setSearchError(null);
  }, [correlationId]);

  const verify = verifyState.data;
  const events = listState.data?.items ?? [];
  const count = typeof listState.data?.count === 'number' ? listState.data.count : events.length;
  const chainValid =
    verify?.valid !== undefined ? verify.valid : listState.data?.chain?.valid;
  const trace = traceState.data;
  const traceRunId =
    correlationId ?? pathText(trace?.run, 'id') ?? pathText(trace?.gateway_decision, 'run_id');

  const handleSearch = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) {
      setSearchError('Enter a correlation, run, import, document or consent id to search.');
      return;
    }
    const safe = safeRouteId(trimmed);
    if (!safe) {
      setSearchError('Use only letters, digits, dots, colons, underscores or hyphens (up to 160 characters).');
      return;
    }
    setSearchError(null);
    navigate(`audit/${encodeURIComponent(safe)}`);
  };

  const clearSearch = () => {
    setQuery('');
    setSearchError(null);
    navigate('audit');
  };

  const traceNotFound = isApiError(traceState.error) && traceState.error.status === 404;

  return (
    <div className="screen audit-screen">
      <PageIntro
        kicker="Audit Trail · tamper-evident history"
        title="Every action leaves a receipt"
        lede="Search by correlation, run, import, document or consent id. The local hash chain is independently re-verified by the API; the UI never computes or invents trust."
        actions={
          <>
            {chainValid === true ? (
              <Badge tone="emerald" dot>
                Chain valid
              </Badge>
            ) : chainValid === false ? (
              <Badge tone="red" dot>
                Chain broken
              </Badge>
            ) : verifyState.error ? (
              <Badge tone="amber" dot>
                Verification unavailable
              </Badge>
            ) : (
              <Badge tone="neutral" dot>
                Verifying…
              </Badge>
            )}
            <Button
              variant="secondary"
              icon="shield"
              onClick={verifyState.reload}
              loading={verifyState.loading}
            >
              Verify chain
            </Button>
          </>
        }
      />

      {/* -------------------------------------------------------- chain */}
      <section className="audit-chain" aria-label="Hash-chain verification">
        <span className={cx('audit-chain-icon', chainValid === false && 'broken')} aria-hidden="true">
          <Icon name={chainValid === false ? 'shieldAlert' : 'shield'} size={24} />
        </span>
        <div className="audit-chain-copy" aria-live="polite">
          {verifyState.loading && !verify ? (
            <p className="audit-chain-status">Verifying the hash chain…</p>
          ) : verify ? (
            <>
              <div className="row">
                <Badge tone={verify.valid ? 'emerald' : 'red'} dot>
                  {verify.valid ? 'Chain valid' : 'Chain broken'}
                </Badge>
                <strong className="audit-chain-status">
                  {verify.valid
                    ? `${verify.event_count ?? 0} events verified`
                    : `First broken at sequence ${verify.first_broken_seq ?? 'unknown'}`}
                </strong>
              </div>
              <p className="audit-chain-meta">
                Head sequence <span className="mono">{verify.head_seq ?? '—'}</span> · checked{' '}
                {formatDateTime(verify.checked_at)}
                {verify.reason ? ` · reason: ${verify.reason}` : ''}
              </p>
              {verify.head_hash ? (
                <p className="audit-chain-meta">
                  Head hash <Digest value={verify.head_hash} head={18} tail={10} />
                </p>
              ) : null}
            </>
          ) : verifyState.error ? (
            <>
              <strong className="audit-chain-status">Chain verification is unavailable</strong>
              <p className="audit-chain-meta">
                {verifyState.error.message} The event list below still shows the chain metadata returned by the audit
                endpoint.
              </p>
            </>
          ) : (
            <p className="audit-chain-status">Chain verification has not run yet.</p>
          )}
        </div>
        <div className="audit-chain-side">
          {listState.data?.chain?.head_seq !== undefined ? (
            <span className="audit-chain-meta">
              Log head <span className="mono">#{listState.data.chain.head_seq}</span>
            </span>
          ) : null}
          {verifyState.error ? (
            <Button size="sm" variant="ghost" icon="refresh" onClick={verifyState.reload}>
              Retry verification
            </Button>
          ) : null}
        </div>
      </section>

      {/* -------------------------------------------------- search + layout */}
      <Panel kicker="Trace lookup" title="Search the audit trail" className="audit-search-panel">
        <form className="audit-search" onSubmit={handleSearch} noValidate>
          <div className="field audit-search-field">
            <label className="field-label" htmlFor={searchId}>
              Correlation, run, import, document or consent id
            </label>
            <div className="audit-search-row">
              <span className="audit-search-icon" aria-hidden="true">
                <Icon name="search" size={16} />
              </span>
              <input
                id={searchId}
                className="input mono"
                type="search"
                value={query}
                onChange={(event) => {
                  setQuery(event.target.value);
                  if (searchError) setSearchError(null);
                }}
                placeholder="e.g. run id, import job id or correlation id"
                autoComplete="off"
                spellCheck={false}
                aria-invalid={searchError ? true : undefined}
                aria-describedby={searchError ? `${searchId}-error` : undefined}
              />
              <Button type="submit" variant="primary" icon="search">
                Search
              </Button>
              {correlationId ? (
                <Button type="button" variant="ghost" onClick={clearSearch}>
                  Clear
                </Button>
              ) : null}
            </div>
          </div>
        </form>
        {searchError ? (
          <p className="field-error" id={`${searchId}-error`} role="alert">
            {searchError}
          </p>
        ) : (
          <p className="inline-note">
            Lookup order is advice run, import job, document, then consent. Selecting an event in the log also opens
            its correlation trace.
          </p>
        )}
      </Panel>

      <div className="audit-layout">
        <div className="audit-side">
          <Panel
            kicker="Event log"
            title="Hash-chained events"
            subtitle="Newest first, limited to 100 events. Select an event to inspect its correlation trace."
            actions={
              <>
                <Badge tone="neutral">{count} event{count === 1 ? '' : 's'}</Badge>
                <Button
                  variant="quiet"
                  size="sm"
                  icon="refresh"
                  onClick={listState.reload}
                  aria-label="Refresh audit events"
                >
                  Refresh
                </Button>
              </>
            }
          >
            {listState.loading && !listState.data ? (
              <LoadingBlock label="Loading audit events…" lines={8} />
            ) : listState.error && !listState.data ? (
              <ErrorState
                error={listState.error}
                onRetry={listState.reload}
                compact
                title="Could not load audit events"
              />
            ) : events.length === 0 ? (
              <EmptyState icon="audit" title="No audit events yet" compact>
                <p>Imports, advice previews, gateway decisions and reviews will appear here as they happen.</p>
              </EmptyState>
            ) : (
              <div className="audit-event-list">
                {events.map((event, index) => (
                  <EventRow
                    key={event.id ?? event.seq ?? index}
                    event={event}
                    active={Boolean(correlationId) && event.correlation_id === correlationId}
                    onOpen={(id) => navigate(`audit/${encodeURIComponent(id)}`)}
                  />
                ))}
              </div>
            )}
          </Panel>
        </div>

        <div className="audit-main" aria-live="polite">
          {!correlationId ? (
            <Panel kicker="Drilldown" title="Trace a correlation">
              <EmptyState icon="audit" title="Choose an event or search an id">
                <p>
                  The trace shows the hash-chained events, the run snapshot and policy, the model and validator
                  result, any fallback, and the final local answer — all from the local API.
                </p>
              </EmptyState>
            </Panel>
          ) : traceState.error && !traceState.data ? (
            <Panel kicker="Drilldown" title="Trace unavailable">
              {traceNotFound ? (
                <EmptyState icon="search" title={`No trace found for ${shortHash(correlationId, 16, 6)}`}>
                  <p>
                    The audit endpoint resolves advice run ids, import job ids, document ids and consent ids. Check the
                    identifier or pick an event from the list.
                  </p>
                  <Button variant="secondary" size="sm" icon="chevronLeft" onClick={clearSearch}>
                    Back to all events
                  </Button>
                </EmptyState>
              ) : (
                <>
                  <ErrorState
                    error={traceState.error}
                    onRetry={traceState.reload}
                    title="Could not load this audit trace"
                  />
                  <div className="btn-row">
                    <Button variant="ghost" size="sm" icon="chevronLeft" onClick={clearSearch}>
                      Back to all events
                    </Button>
                  </div>
                </>
              )}
            </Panel>
          ) : !trace ? (
            <Panel kicker="Drilldown" title="Loading trace…">
              <LoadingBlock label="Loading trace, run and gateway details…" lines={8} />
            </Panel>
          ) : (
            <Panel
              kicker="Drilldown"
              title="Correlation trace"
              actions={
                <Button variant="ghost" size="sm" icon="chevronLeft" onClick={clearSearch}>
                  All events
                </Button>
              }
            >
              <div className="stack">
                <div className="audit-trace-head">
                  <div>
                    <p className="eyebrow">Correlation id</p>
                    <p className="audit-trace-id">{trace.correlation_id ?? correlationId}</p>
                  </div>
                  <div className="row">
                    {trace.chain?.valid !== undefined ? (
                      <Badge tone={trace.chain.valid ? 'emerald' : 'red'} dot>
                        {trace.chain.valid ? 'Trace chain valid' : 'Trace chain broken'}
                      </Badge>
                    ) : null}
                    {trace.gateway_decision ? (
                      <Badge tone="violet" dot>
                        Gateway decision included
                      </Badge>
                    ) : null}
                    {trace.gateway_decision && traceRunId ? (
                      <a className="btn secondary sm" href={`#/privacy/${encodeURIComponent(traceRunId)}`}>
                        <Icon name="privacy" size={14} />
                        <span>Privacy decision</span>
                      </a>
                    ) : null}
                  </div>
                </div>

                {traceState.loading ? (
                  <p className="inline-note" role="status">
                    Refreshing trace…
                  </p>
                ) : null}

                {trace.run ? <RunSection run={asRecord(trace.run) ?? {}} /> : null}
                {trace.gateway_decision ? (
                  <GatewaySection
                    decision={asRecord(trace.gateway_decision) ?? {}}
                    runId={traceRunId}
                  />
                ) : null}
                {trace.import ? <ImportSection importRecord={asRecord(trace.import) ?? {}} /> : null}

                {!trace.run && !trace.gateway_decision && !trace.import ? (
                  <Alert tone="info" title="No run, import or gateway record in this trace">
                    <p>
                      Events are shown below. The correlation id may belong to a document, consent or other audited
                      object without a run/import record.
                    </p>
                  </Alert>
                ) : null}

                <section className="trace-section" aria-labelledby="trace-events-heading">
                  <div className="row spread">
                    <h3 className="trace-section-title" id="trace-events-heading">
                      Events in this trace
                    </h3>
                    <Badge tone="neutral">
                      {(trace.events ?? []).length} event{(trace.events ?? []).length === 1 ? '' : 's'}
                    </Badge>
                  </div>
                  <TraceEvents events={trace.events ?? []} />
                </section>

                <details className="audit-raw-details">
                  <summary>Raw trace envelope</summary>
                  <PrettyJson value={trace} />
                </details>
              </div>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}
