/**
 * Pure display helpers. Everything here is deterministic and side-effect free.
 */
import { ApiError } from './api';

export const DEFAULT_CURRENCY = 'EUR';

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ');
}

/* ------------------------------------------------------------------ money */

const moneyFormatters = new Map<string, Intl.NumberFormat>();

function moneyFormatter(currency: string): Intl.NumberFormat | null {
  const cached = moneyFormatters.get(currency);
  if (cached) return cached;
  try {
    const formatter = new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      currencyDisplay: 'narrowSymbol',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
    moneyFormatters.set(currency, formatter);
    return formatter;
  } catch {
    return null;
  }
}

/** Format integer minor units as a localised currency amount. */
export function formatMoney(
  minor: number | null | undefined,
  currency: string = DEFAULT_CURRENCY,
): string {
  if (minor === null || minor === undefined || !Number.isFinite(minor)) return '—';
  const formatter = moneyFormatter(currency || DEFAULT_CURRENCY);
  if (formatter) return formatter.format(minor / 100);
  return `${(minor / 100).toFixed(2)} ${currency}`;
}

/** Always show a leading + for non-negative amounts (useful for deltas). */
export function formatSignedMoney(
  minor: number | null | undefined,
  currency: string = DEFAULT_CURRENCY,
): string {
  if (minor === null || minor === undefined || !Number.isFinite(minor)) return '—';
  const base = formatMoney(Math.abs(minor), currency);
  return `${minor < 0 ? '−' : '+'}${base}`;
}

const compactFormatters = new Map<string, Intl.NumberFormat>();

export function formatMoneyCompact(
  minor: number | null | undefined,
  currency: string = DEFAULT_CURRENCY,
): string {
  if (minor === null || minor === undefined || !Number.isFinite(minor)) return '—';
  let formatter = compactFormatters.get(currency);
  if (!formatter) {
    try {
      formatter = new Intl.NumberFormat('en-US', {
        style: 'currency',
        currency,
        currencyDisplay: 'narrowSymbol',
        notation: 'compact',
        maximumFractionDigits: 1,
      });
    } catch {
      return formatMoney(minor, currency);
    }
    compactFormatters.set(currency, formatter);
  }
  return formatter.format(minor / 100);
}

export function formatMinorPlain(minor: number | null | undefined): string {
  if (minor === null || minor === undefined || !Number.isFinite(minor)) return '—';
  return (minor / 100).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

/** Convert user-entered major units (e.g. "30000.50") to integer minor units. */
export function parseAmountToMinor(input: string): number | null {
  const cleaned = input.trim().replace(/[,\s]/g, '');
  const match = /^(-)?(\d+)(?:\.(\d{1,2}))?$/.exec(cleaned);
  if (!match) return null;
  const sign = match[1] ? -1 : 1;
  const whole = Number(match[2]);
  const fraction = Number((match[3] ?? '').padEnd(2, '0'));
  if (!Number.isSafeInteger(whole) || !Number.isFinite(fraction)) return null;
  return sign * (whole * 100 + fraction);
}

/** Render integer minor units as an editable decimal string ("-245.80"). */
export function minorToAmountInput(minor: number | null | undefined): string {
  if (minor === null || minor === undefined || !Number.isFinite(minor)) return '';
  const sign = minor < 0 ? '-' : '';
  const abs = Math.abs(Math.trunc(minor));
  const whole = Math.floor(abs / 100);
  const cents = abs % 100;
  return `${sign}${whole}.${String(cents).padStart(2, '0')}`;
}

export function formatAmountInput(minor: number | null | undefined): string {
  return formatMinorPlain(minor);
}

/* ------------------------------------------------------------- percentages */

export function formatRatioPct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

/** For values already expressed as a percentage (e.g. 42.5). */
export function formatPct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—';
  return `${value.toFixed(digits)}%`;
}

export function formatNumber(value: unknown, digits = 1): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  return value.toLocaleString('en-US', { maximumFractionDigits: digits });
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/* ------------------------------------------------------------------- dates */

function toDate(value: string): Date | null {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

/** Date-only values are formatted in UTC to avoid off-by-one shifts. */
export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = toDate(value);
  if (!date) return value;
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value);
  try {
    return new Intl.DateTimeFormat('en-GB', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      timeZone: dateOnly ? 'UTC' : undefined,
    }).format(date);
  } catch {
    return value;
  }
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—';
  const date = toDate(value);
  if (!date) return value;
  try {
    return new Intl.DateTimeFormat('en-GB', {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    }).format(date);
  } catch {
    return value;
  }
}

export function formatMonth(value: string | null | undefined, withYear = true): string {
  if (!value) return '—';
  const date = toDate(`${value.slice(0, 7)}-01T00:00:00Z`);
  if (!date) return value;
  try {
    return new Intl.DateTimeFormat('en-GB', {
      month: 'short',
      year: withYear ? '2-digit' : undefined,
      timeZone: 'UTC',
    }).format(date);
  } catch {
    return value;
  }
}

export function monthOffsetLabel(offset: number): string {
  if (!Number.isFinite(offset)) return 'Month';
  if (offset <= 0) return 'Today';
  return offset === 1 ? 'Month 1' : `Month ${offset}`;
}

/* ------------------------------------------------------------ identifiers */

export function shortHash(value: string | null | undefined, head = 10, tail = 6): string {
  if (!value) return '—';
  if (value.length <= head + tail + 1) return value;
  return `${value.slice(0, head)}…${value.slice(-tail)}`;
}

export function shortId(value: string | null | undefined, head = 8, tail = 4): string {
  return shortHash(value, head, tail);
}

/**
 * Audit API URLs look like `/v1/audit/<correlation_id>`. Only that exact shape
 * is accepted so a server-supplied string can never become an arbitrary link.
 */
export function auditIdFromUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  const match = /^\/v1\/audit\/([A-Za-z0-9][A-Za-z0-9._:-]{0,127})$/.exec(url.trim());
  return match ? match[1] : null;
}

/** Validate an id before placing it in a hash route. */
export function safeRouteId(value: string | null | undefined): string | null {
  if (!value) return null;
  const trimmed = value.trim();
  return /^[A-Za-z0-9][A-Za-z0-9._:-]{0,159}$/.test(trimmed) ? trimmed : null;
}

/* ------------------------------------------------------------------ labels */

const UNKNOWN = 'Unknown';

const KEY_ACRONYMS = new Set([
  'id', 'ids', 'fx', 'dto', 'pii', 'api', 'json', 'csv', 'pdf', 'url', 'uri', 'sha', 'ttl',
  'mae', 'wape', 'mrr', 'rag', 'llm', 'usd', 'eur', 'gbp', 'chf', 'http', 'https', 'ui', 'etf',
]);

export function humanizeKey(key: string): string {
  const words = key
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/[_-]+/g, ' ')
    .trim()
    .split(/\s+/);
  if (words.length === 0) return key;
  return words
    .map((word, index) => {
      const lower = word.toLowerCase();
      if (KEY_ACRONYMS.has(lower)) return lower.toUpperCase();
      if (word === word.toUpperCase() && word.length <= 4) return word;
      return index === 0 ? word.charAt(0).toUpperCase() + word.slice(1) : lower;
    })
    .join(' ');
}

export function humanizeEnum(value: string): string {
  return humanizeKey(value);
}

export function modeLabel(mode: string | null | undefined): string {
  switch (mode) {
    case 'local_only':
      return 'Local Only';
    case 'strict_hybrid':
      return 'Strict Hybrid';
    case 'controlled_hybrid':
      return 'Controlled Hybrid';
    case 'benchmark_full_context':
      return 'Benchmark (synthetic only)';
    case 'live':
      return 'Live';
    case 'mock':
      return 'Mock';
    default:
      return mode ? humanizeEnum(mode) : UNKNOWN;
  }
}

export function liquidityBandLabel(band: string | null | undefined): string {
  switch (band) {
    case 'lt_1_month':
      return 'Under 1 month';
    case '1_to_3_months':
      return '1–3 months';
    case '3_to_6_months':
      return '3–6 months';
    case '6_to_12_months':
      return '6–12 months';
    case 'gt_12_months':
      return 'More than 12 months';
    case 'non_positive':
      return 'Non-positive liquidity';
    case 'unknown':
      return 'Unknown — not enough history';
    default:
      return band ? humanizeEnum(band) : UNKNOWN;
  }
}

export function providerDisplayLabel(
  label: string | null | undefined,
  provider: string | null | undefined,
  live: boolean | null | undefined,
): string {
  if (label) return label;
  if (live) return 'live';
  if (provider) return provider === 'mock' ? 'mock/replay' : provider;
  return 'mock/replay';
}

export function importStatusLabel(status: string | null | undefined): string {
  if (!status) return UNKNOWN;
  return humanizeEnum(status.replace(/_/g, ' ')).toUpperCase();
}

export function cadenceLabel(cadence: string | null | undefined): string {
  if (!cadence) return UNKNOWN;
  const map: Record<string, string> = {
    weekly: 'Weekly',
    monthly: 'Monthly',
    quarterly: 'Quarterly',
    annual: 'Annual',
    yearly: 'Annual',
  };
  return map[cadence] ?? humanizeEnum(cadence);
}

export function assetClassLabel(value: string | null | undefined): string {
  if (!value) return UNKNOWN;
  const map: Record<string, string> = {
    cash: 'Cash',
    equity: 'Equities',
    equities: 'Equities',
    bonds: 'Bonds',
    real_estate: 'Real estate',
    crypto: 'Crypto',
    fund: 'Funds',
    funds: 'Funds',
    other: 'Other',
  };
  return map[value] ?? humanizeEnum(value);
}

/* ----------------------------------------------------------- error helpers */

export function describeDetails(details: unknown): string[] {
  if (details === null || details === undefined) return [];
  if (typeof details === 'string') return details.trim() ? [details] : [];
  if (Array.isArray(details)) {
    const lines: string[] = [];
    for (const item of details) {
      if (typeof item === 'string') {
        if (item.trim()) lines.push(item);
      } else if (typeof item === 'object' && item !== null) {
        const record = item as Record<string, unknown>;
        const message =
          typeof record.message === 'string'
            ? record.message
            : typeof record.msg === 'string'
              ? record.msg
              : null;
        const loc = record.loc ?? record.field;
        const where = Array.isArray(loc)
          ? loc.filter((part) => typeof part === 'string' || typeof part === 'number').join('.')
          : typeof loc === 'string'
            ? loc
            : null;
        if (message) lines.push(where ? `${where}: ${message}` : message);
        else lines.push(JSON.stringify(item));
      }
    }
    return lines.slice(0, 6);
  }
  if (typeof details === 'object') {
    const lines: string[] = [];
    for (const [key, value] of Object.entries(details as Record<string, unknown>)) {
      if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
        lines.push(`${humanizeKey(key)}: ${String(value)}`);
      } else if (Array.isArray(value)) {
        const joined = value
          .filter((entry) => typeof entry === 'string' || typeof entry === 'number')
          .join(', ');
        lines.push(`${humanizeKey(key)}: ${joined || JSON.stringify(value)}`);
      } else if (value !== null && value !== undefined) {
        lines.push(`${humanizeKey(key)}: ${JSON.stringify(value)}`);
      }
    }
    return lines.slice(0, 6);
  }
  return [String(details)];
}

/** Human-readable, safe text for any thrown value. */
export function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'Something went wrong.';
}

export function apiErrorCode(error: unknown): string | null {
  return error instanceof ApiError ? error.code : null;
}

/** Quick textual conversion for an unknown scalar. */
export function displayScalar(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number') return Number.isFinite(value) ? String(value) : '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  return JSON.stringify(value);
}
