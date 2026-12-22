import { useId, useState } from 'react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { ApiError } from '../api';
import {
  cx,
  describeDetails,
  displayScalar,
  errorText,
  formatMoney,
  humanizeEnum,
  humanizeKey,
  shortHash,
} from '../format';
import { Icon } from './icons';
import type { IconName } from './icons';

/* ------------------------------------------------------------------ tones */

export type Tone = 'neutral' | 'emerald' | 'gold' | 'amber' | 'red' | 'blue' | 'violet';

export function Badge({
  tone = 'neutral',
  children,
  dot = false,
  className,
  title,
}: {
  tone?: Tone;
  children: ReactNode;
  dot?: boolean;
  className?: string;
  title?: string;
}) {
  return (
    <span className={cx('pill', `tone-${tone}`, dot && 'pill-dot', className)} title={title}>
      {children}
    </span>
  );
}

/* ---------------------------------------------------------------- buttons */

type Variant = 'primary' | 'gold' | 'secondary' | 'ghost' | 'danger' | 'quiet';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: 'sm' | 'md' | 'lg';
  loading?: boolean;
  icon?: IconName;
  iconRight?: IconName;
  block?: boolean;
}

export function Button({
  variant = 'secondary',
  size = 'md',
  loading = false,
  icon,
  iconRight,
  block = false,
  className,
  children,
  disabled,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cx(
        'btn',
        variant,
        size === 'sm' && 'sm',
        size === 'lg' && 'lg',
        block && 'block',
        loading && 'is-loading',
        className,
      )}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? (
        <span className="spinner" aria-hidden="true" />
      ) : icon ? (
        <Icon name={icon} size={size === 'sm' ? 14 : 16} />
      ) : null}
      <span>{children}</span>
      {iconRight && !loading ? <Icon name={iconRight} size={size === 'sm' ? 14 : 16} /> : null}
    </button>
  );
}

/* --------------------------------------------------------------- headings */

export function PageIntro({
  kicker,
  title,
  lede,
  actions,
}: {
  kicker: string;
  title: string;
  lede?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="page-intro">
      <div className="page-intro-text">
        <p className="eyebrow">{kicker}</p>
        <h1>{title}</h1>
        {lede ? <p className="lede">{lede}</p> : null}
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </header>
  );
}

export function Panel({
  title,
  kicker,
  subtitle,
  actions,
  children,
  className,
  id,
  footer,
}: {
  title?: ReactNode;
  kicker?: ReactNode;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  id?: string;
  footer?: ReactNode;
}) {
  const headingId = useId();
  const hasHead = title || kicker || actions || subtitle;
  return (
    <section className={cx('panel', className)} id={id} aria-labelledby={title ? headingId : undefined}>
      {hasHead ? (
        <header className="panel-head">
          <div className="panel-heading">
            {kicker ? <p className="eyebrow">{kicker}</p> : null}
            {title ? (
              <h2 className="panel-title" id={headingId}>
                {title}
              </h2>
            ) : null}
            {subtitle ? <p className="panel-sub">{subtitle}</p> : null}
          </div>
          {actions ? <div className="panel-actions">{actions}</div> : null}
        </header>
      ) : null}
      <div className="panel-body">{children}</div>
      {footer ? <footer className="panel-foot">{footer}</footer> : null}
    </section>
  );
}

/* ------------------------------------------------------------- form field */

export function Field({
  label,
  hint,
  error,
  required = false,
  children,
  className,
  htmlFor,
}: {
  label: ReactNode;
  hint?: ReactNode;
  error?: ReactNode;
  required?: boolean;
  children: ReactNode;
  className?: string;
  htmlFor?: string;
}) {
  if (htmlFor) {
    return (
      <div className={cx('field', className)}>
        <label className="field-label" htmlFor={htmlFor}>
          {label}
          {required ? (
            <span className="req" aria-hidden="true">
              {' '}
              *
            </span>
          ) : null}
        </label>
        {children}
        {hint ? <span className="field-hint">{hint}</span> : null}
        {error ? (
          <span className="field-error" role="alert">
            {error}
          </span>
        ) : null}
      </div>
    );
  }
  return (
    <label className={cx('field', className)}>
      <span className="field-label">
        {label}
        {required ? (
          <span className="req" aria-hidden="true">
            {' '}
            *
          </span>
        ) : null}
      </span>
      {children}
      {hint ? <span className="field-hint">{hint}</span> : null}
      {error ? (
        <span className="field-error" role="alert">
          {error}
        </span>
      ) : null}
    </label>
  );
}

/* --------------------------------------------------------------- feedback */

const ALERT_ICONS: Record<string, IconName> = {
  info: 'info',
  success: 'checkCircle',
  warning: 'alert',
  danger: 'shieldAlert',
};

export function Alert({
  tone = 'info',
  title,
  children,
  className,
  actions,
}: {
  tone?: 'info' | 'success' | 'warning' | 'danger';
  title?: ReactNode;
  children?: ReactNode;
  className?: string;
  actions?: ReactNode;
}) {
  return (
    <div
      className={cx('alert', `alert-${tone}`, className)}
      role={tone === 'danger' ? 'alert' : 'status'}
      aria-live={tone === 'danger' ? 'assertive' : 'polite'}
    >
      <span className="alert-icon" aria-hidden="true">
        <Icon name={ALERT_ICONS[tone] ?? 'info'} size={18} />
      </span>
      <div className="alert-content">
        {title ? <p className="alert-title">{title}</p> : null}
        {children ? <div className="alert-text">{children}</div> : null}
        {actions ? <div className="alert-actions">{actions}</div> : null}
      </div>
    </div>
  );
}

export function Skeleton({
  lines = 3,
  className,
  height,
}: {
  lines?: number;
  className?: string;
  height?: number;
}) {
  const widths = ['92%', '74%', '84%', '62%', '88%', '70%'];
  return (
    <div className={cx('skeleton', className)} aria-hidden="true" style={height ? { height } : undefined}>
      {Array.from({ length: Math.max(lines, height ? 1 : 0) }, (_, index) => (
        <span
          key={index}
          className="skeleton-line"
          style={{ width: height ? '100%' : widths[index % widths.length], height: height ?? undefined }}
        />
      ))}
    </div>
  );
}

export function LoadingBlock({ label = 'Loading…', lines = 4 }: { label?: string; lines?: number }) {
  return (
    <div className="loading-block" role="status" aria-live="polite">
      <span className="sr-only">{label}</span>
      <Skeleton lines={lines} />
    </div>
  );
}

export function EmptyState({
  icon = 'info',
  title,
  children,
  action,
  compact = false,
}: {
  icon?: IconName;
  title: ReactNode;
  children?: ReactNode;
  action?: ReactNode;
  compact?: boolean;
}) {
  return (
    <div className={cx('empty', compact && 'compact')}>
      <span className="empty-icon" aria-hidden="true">
        <Icon name={icon} size={compact ? 18 : 24} />
      </span>
      <p className="empty-title">{title}</p>
      {children ? <div className="empty-text">{children}</div> : null}
      {action ? <div className="empty-action">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  error,
  onRetry,
  title,
  compact = false,
}: {
  error: unknown;
  onRetry?: () => void;
  title?: string;
  compact?: boolean;
}) {
  const apiErr = error instanceof ApiError ? error : null;
  const status = apiErr?.status ?? 0;
  const code = apiErr?.code ?? null;
  let heading = title ?? 'Could not load this view';
  if (!title) {
    if (status === 501) heading = 'Not available on this API yet';
    else if (status === 503) heading = 'Local service is unavailable';
    else if (status === 404) heading = 'Not found';
    else if (code === 'NETWORK' || code === 'TIMEOUT') heading = 'The local API is not answering';
  }
  const details = apiErr ? describeDetails(apiErr.details) : [];
  let hint: string | null = null;
  if (code === 'NETWORK') hint = 'Start the local API and make sure it is reachable from this page.';
  if (status === 501) hint = 'This endpoint exists in the contract but is not implemented on the running backend yet.';
  if (status === 503) {
    hint =
      code === 'GATEWAY_UNAVAILABLE'
        ? 'The privacy gateway is offline. The system fails closed; switch to Local Only to keep working.'
        : 'The backend or one of its local dependencies is not ready. Try again once it is running.';
  }
  return (
    <div className={cx('error-state', compact && 'compact')}>
      <Alert tone="danger" title={heading}>
        <p>{apiErr?.message ?? errorText(error)}</p>
        {hint ? <p className="alert-hint">{hint}</p> : null}
        {apiErr ? (
          <p className="error-meta">
            <code>{code ?? 'ERROR'}</code>
            {status > 0 ? <span> · HTTP {status}</span> : null}
          </p>
        ) : null}
        {details.length > 0 ? (
          <ul className="error-details">
            {details.map((line, index) => (
              <li key={index}>{line}</li>
            ))}
          </ul>
        ) : null}
      </Alert>
      {onRetry ? (
        <Button icon="refresh" size="sm" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------- key/value */

export interface KeyValueItem {
  label: ReactNode;
  value: ReactNode;
  mono?: boolean;
  hint?: ReactNode;
}

export function KeyValueGrid({
  items,
  columns = 2,
  className,
}: {
  items: KeyValueItem[];
  columns?: 1 | 2 | 3 | 4;
  className?: string;
}) {
  return (
    <dl className={cx('kv-grid', `kv-cols-${columns}`, className)}>
      {items.map((item, index) => (
        <div className="kv" key={index}>
          <dt>{item.label}</dt>
          <dd className={cx(item.mono && 'mono')}>{item.value}</dd>
          {item.hint ? <dd className="kv-hint">{item.hint}</dd> : null}
        </div>
      ))}
    </dl>
  );
}

/* -------------------------------------------------------------- statuses */

export type StatusKind =
  | 'import'
  | 'index'
  | 'control'
  | 'gateway'
  | 'decision'
  | 'run'
  | 'consent'
  | 'reconciliation'
  | 'generic';

export function statusMeta(kind: StatusKind, value: string | null | undefined): { label: string; tone: Tone } {
  const raw = (value ?? '').trim();
  if (!raw) return { label: 'Unknown', tone: 'neutral' };
  const upper = raw.toUpperCase();

  if (kind === 'import') {
    switch (upper) {
      case 'RECEIVED':
        return { label: 'Received', tone: 'blue' };
      case 'QUEUED':
      case 'PENDING':
        return { label: 'Queued', tone: 'blue' };
      case 'PROCESSING':
      case 'EXTRACTING':
      case 'MASKING':
        return { label: humanizeEnum(raw), tone: 'blue' };
      case 'INDEXING':
        return { label: 'Indexing', tone: 'blue' };
      case 'REVIEW_REQUIRED':
        return { label: 'Review required', tone: 'gold' };
      case 'RECONCILED':
        return { label: 'Reconciled · awaiting approval', tone: 'emerald' };
      case 'COMMITTED':
        return { label: 'Committed', tone: 'emerald' };
      case 'INDEXED':
        return { label: 'Indexed', tone: 'emerald' };
      case 'REJECTED':
        return { label: 'Rejected', tone: 'amber' };
      case 'FAILED':
        return { label: 'Failed', tone: 'red' };
      default:
        return { label: humanizeEnum(raw), tone: 'neutral' };
    }
  }

  if (kind === 'index') {
    if (upper.startsWith('INDEX_FAILED') || upper === 'FAILED') return { label: 'Index failed', tone: 'red' };
    if (upper.startsWith('INDEX_PENDING') || upper === 'PENDING') return { label: 'Index pending', tone: 'amber' };
    if (upper.startsWith('INDEXED') || upper === 'INDEXED') {
      return { label: upper === 'INDEXED' ? 'Indexed' : humanizeEnum(raw), tone: 'emerald' };
    }
    return { label: humanizeEnum(raw), tone: 'neutral' };
  }

  if (kind === 'control') {
    switch (upper) {
      case 'PASS':
        return { label: 'PASS', tone: 'emerald' };
      case 'FAIL':
        return { label: 'FAIL', tone: 'red' };
      case 'NOT_RUN':
        return { label: 'NOT RUN', tone: 'neutral' };
      case 'BLOCKED':
        return { label: 'BLOCKED', tone: 'gold' };
      default:
        return { label: humanizeEnum(raw).toUpperCase(), tone: 'neutral' };
    }
  }

  if (kind === 'consent') {
    switch (upper) {
      case 'ACTIVE':
        return { label: 'Active', tone: 'emerald' };
      case 'REVOKED':
        return { label: 'Revoked', tone: 'amber' };
      case 'EXPIRED':
        return { label: 'Expired', tone: 'neutral' };
      default:
        return { label: humanizeEnum(raw), tone: 'neutral' };
    }
  }

  if (kind === 'reconciliation') {
    switch (upper) {
      case 'MATCH':
      case 'MATCHED':
      case 'RECONCILED':
      case 'OK':
        return { label: 'Reconciled', tone: 'emerald' };
      case 'MISMATCH':
      case 'MISMATCHED':
      case 'FAILED':
        return { label: 'Mismatch', tone: 'red' };
      case 'WARNING':
      case 'WARNINGS':
        return { label: 'Warnings', tone: 'amber' };
      case 'PENDING':
      case 'NOT_APPLICABLE':
      case 'N/A':
        return { label: humanizeEnum(raw), tone: 'neutral' };
      default:
        return { label: humanizeEnum(raw), tone: 'neutral' };
    }
  }

  if (kind === 'run') {
    switch (upper) {
      case 'COMPLETED':
        return { label: 'Completed', tone: 'emerald' };
      case 'COMPLETED_DEGRADED':
        return { label: 'Degraded · local fallback', tone: 'amber' };
      case 'DENIED':
        return { label: 'Denied · local answer', tone: 'amber' };
      case 'REJECTED_PROPOSAL':
        return { label: 'Proposal rejected · local answer', tone: 'red' };
      case 'COMPLETED_LOCAL':
        return { label: 'Completed locally', tone: 'blue' };
      case 'FAILED':
        return { label: 'Failed', tone: 'red' };
      case 'RUNNING':
      case 'PENDING':
      case 'QUEUED':
        return { label: humanizeEnum(raw), tone: 'blue' };
      default:
        return { label: humanizeEnum(raw), tone: 'neutral' };
    }
  }

  if (kind === 'gateway' || kind === 'decision') {
    switch (upper) {
      case 'RESPONSE_VALIDATED':
      case 'ALLOWED':
        return { label: 'Allowed', tone: 'emerald' };
      case 'SENT':
        return { label: 'Sent', tone: 'blue' };
      case 'RECEIVED':
      case 'VALIDATED':
        return { label: humanizeEnum(raw), tone: 'blue' };
      case 'DENIED':
      case 'BLOCKED':
        return { label: 'Blocked', tone: 'amber' };
      case 'DEGRADED_LOCAL':
      case 'DEGRADED':
        return { label: 'Degraded · local fallback', tone: 'amber' };
      case 'REJECTED_RESPONSE':
      case 'REJECTED':
        return { label: 'Rejected', tone: 'red' };
      case 'LOCAL_ONLY':
      case 'LOCAL':
      case 'COMPLETED_LOCAL':
        return { label: 'Local only', tone: 'blue' };
      case 'PENDING':
      case 'RUNNING':
        return { label: 'In progress', tone: 'blue' };
      case 'CAPTURE_EXPIRED':
        return { label: 'Capture expired', tone: 'neutral' };
      default:
        return { label: humanizeEnum(raw), tone: 'neutral' };
    }
  }

  return { label: humanizeEnum(raw), tone: 'neutral' };
}

export function StatusBadge({
  kind,
  value,
  dot = true,
}: {
  kind: StatusKind;
  value: string | null | undefined;
  dot?: boolean;
}) {
  const meta = statusMeta(kind, value);
  return (
    <Badge tone={meta.tone} dot={dot}>
      {meta.label}
    </Badge>
  );
}

/* ------------------------------------------------------------- progress */

export function ProgressBar({
  value,
  label,
  tone = 'emerald',
  showValue = false,
}: {
  /** Ratio between 0 and 1. */
  value: number | null | undefined;
  label: string;
  tone?: 'emerald' | 'gold' | 'amber' | 'red';
  showValue?: boolean;
}) {
  const ratio = typeof value === 'number' && Number.isFinite(value) ? Math.min(1, Math.max(0, value)) : 0;
  return (
    <div className="progress-wrap">
      <div
        className="progress"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(ratio * 100)}
      >
        <span className={cx('progress-fill', `progress-${tone}`)} style={{ width: `${ratio * 100}%` }} />
      </div>
      {showValue ? <span className="progress-value">{Math.round(ratio * 100)}%</span> : null}
    </div>
  );
}

/* -------------------------------------------------------------- raw data */

export function PrettyJson({
  value,
  className,
  ariaLabel,
}: {
  value: unknown;
  className?: string;
  ariaLabel?: string;
}) {
  let text: string;
  if (typeof value === 'string') text = value;
  else {
    try {
      text = JSON.stringify(value, null, 2) ?? 'null';
    } catch {
      text = String(value);
    }
  }
  return (
    <pre className={cx('code-block', className)} tabIndex={0} aria-label={ariaLabel}>
      {text}
    </pre>
  );
}

function looksLikeDigest(value: string): boolean {
  return /^[a-f0-9]{32,}$/i.test(value);
}

function ScalarValue({ fieldKey, value }: { fieldKey: string; value: unknown }) {
  if (value === null || value === undefined) return <span className="muted">—</span>;
  if (typeof value === 'boolean') {
    return <span className={value ? 'bool-true' : 'bool-false'}>{value ? 'Yes' : 'No'}</span>;
  }
  if (typeof value === 'number') {
    if (/_minor$/.test(fieldKey)) {
      return (
        <span className="mono" title={`${value} minor units`}>
          {formatMoney(value)}
        </span>
      );
    }
    return <span className="mono">{displayScalar(value)}</span>;
  }
  if (typeof value === 'string') {
    if (!value) return <span className="muted">—</span>;
    if (looksLikeDigest(value)) {
      return (
        <code className="hash" title={value}>
          {value}
        </code>
      );
    }
    return <span className="text-value">{value}</span>;
  }
  return <span className="mono">{displayScalar(value)}</span>;
}

/**
 * Recursively renders JSON-shaped data as readable definition lists, with
 * plain text only (never HTML). Falls back to <pre> at depth 6.
 */
export function StructuredValue({ value, depth = 0 }: { value: unknown; depth?: number }) {
  if (depth > 6) return <PrettyJson value={value} />;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="muted">Empty</span>;
    const allPrimitives = value.every(
      (entry) => entry === null || ['string', 'number', 'boolean'].includes(typeof entry),
    );
    if (allPrimitives) {
      return (
        <span className="inline-list">
          {value.map((entry, index) => (
            <span key={index} className="inline-list-item">
              <ScalarValue fieldKey="" value={entry} />
            </span>
          ))}
        </span>
      );
    }
    return (
      <ol className="tree-list">
        {value.map((entry, index) => (
          <li key={index}>
            <StructuredValue value={entry} depth={depth + 1} />
          </li>
        ))}
      </ol>
    );
  }
  if (value !== null && typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0) return <span className="muted">Empty</span>;
    return (
      <dl className="kv-tree">
        {entries.map(([key, entry]) => (
          <div key={key} className="kv-tree-row">
            <dt>{humanizeKey(key)}</dt>
            <dd>
              {entry !== null && typeof entry === 'object' ? (
                <details className="tree-details" open={depth < 2}>
                  <summary>
                    {Array.isArray(entry)
                      ? `List · ${entry.length}`
                      : `Object · ${Object.keys(entry as Record<string, unknown>).length}`}
                  </summary>
                  <StructuredValue value={entry} depth={depth + 1} />
                </details>
              ) : (
                <ScalarValue fieldKey={key} value={entry} />
              )}
            </dd>
          </div>
        ))}
      </dl>
    );
  }
  return <ScalarValue fieldKey="" value={value} />;
}

/* ---------------------------------------------------------------- digest */

export function Digest({
  value,
  head = 12,
  tail = 6,
  label,
}: {
  value: string | null | undefined;
  head?: number;
  tail?: number;
  label?: string;
}) {
  if (!value) return <span className="muted">Not available</span>;
  return (
    <code className="hash" title={value} aria-label={label ? `${label}: ${value}` : undefined}>
      {shortHash(value, head, tail)}
    </code>
  );
}

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle');
  const handleCopy = () => {
    if (!navigator.clipboard?.writeText) {
      setState('failed');
      return;
    }
    navigator.clipboard.writeText(text).then(
      () => {
        setState('copied');
        window.setTimeout(() => setState('idle'), 1800);
      },
      () => setState('failed'),
    );
  };
  return (
    <button type="button" className="copy-btn" onClick={handleCopy} aria-label={`${label}: ${text.slice(0, 16)}…`}>
      <Icon name={state === 'copied' ? 'check' : 'copy'} size={13} />
      <span>{state === 'copied' ? 'Copied' : state === 'failed' ? 'Copy failed' : label}</span>
    </button>
  );
}

/* --------------------------------------------------------------- helpers */

export function ScreenSkeleton({ cards = 3 }: { cards?: number }) {
  return (
    <div className="screen-skeleton" role="status" aria-live="polite">
      <span className="sr-only">Loading your local data…</span>
      <Skeleton lines={2} className="skeleton-intro" />
      <div className="grid cols-3">
        {Array.from({ length: cards }, (_, index) => (
          <div className="panel" key={index}>
            <Skeleton lines={3} />
          </div>
        ))}
      </div>
      <div className="panel">
        <Skeleton lines={6} />
      </div>
    </div>
  );
}
