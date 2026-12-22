/**
 * Typed local API client for PrivateVault CFO.
 *
 * - Always same-origin, relative `/v1/...` URLs, `credentials: 'include'`.
 * - CSRF token is read from the readable `pvcfo_csrf` cookie (falling back to
 *   the token supplied by the session endpoint) and sent as `X-CSRF-Token` on
 *   every mutating request.
 * - Errors are normalised to `ApiError` with `{status, code, message, details}`.
 * - A 401 on any endpoint other than login/session emits an "unauthorized"
 *   event so the app returns to the login screen.
 */
import type {
  AccountsResponse,
  AdviceIntentsResponse,
  AdviceRun,
  AdviceRunListResponse,
  AdviceRunSummary,
  ApiErrorBody,
  AuditListResponse,
  AuditTraceResponse,
  AuditVerifyResponse,
  BenchmarkReport,
  ConsentListResponse,
  ForecastResponse,
  GoalsResponse,
  ImportJobDetail,
  ImportListResponse,
  ImportUploadResponse,
  MarketStatusResponse,
  OverviewResponse,
  PreviewRequest,
  PreviewResponse,
  PrivacyDecisionDetailResponse,
  PrivacyDecisionsResponse,
  PrivacyPoliciesResponse,
  PrivacyStatusResponse,
  ReviewPayload,
  RunRequest,
  ScenarioRequest,
  ScenarioResponse,
  SecurityControlsResponse,
  SessionInfo,
  TransactionsResponse,
  UploadOptions,
} from './types';

const CSRF_COOKIE = 'pvcfo_csrf';
const DEFAULT_TIMEOUT_MS = 45_000;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

export function isAbortError(error: unknown): boolean {
  return (
    typeof error === 'object' &&
    error !== null &&
    'name' in error &&
    (error as { name?: string }).name === 'AbortError'
  );
}

/* ------------------------------------------------------------------ csrf */

let csrfFallback: string | null = null;

export function setCsrfFallback(token: string | undefined | null): void {
  csrfFallback = token ?? null;
}

function readCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  const prefix = `${name}=`;
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      try {
        return decodeURIComponent(trimmed.slice(prefix.length));
      } catch {
        return trimmed.slice(prefix.length);
      }
    }
  }
  return null;
}

export function getCsrfToken(): string | null {
  return readCookie(CSRF_COOKIE) ?? csrfFallback;
}

/* ---------------------------------------------------------- auth listeners */

type UnauthorizedListener = () => void;
const unauthorizedListeners = new Set<UnauthorizedListener>();

export function onUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

function notifyUnauthorized(): void {
  for (const listener of unauthorizedListeners) {
    try {
      listener();
    } catch {
      /* listeners must never break API handling */
    }
  }
}

/* --------------------------------------------------------------- transport */

type QueryValue = string | number | boolean | null | undefined;

function buildQuery(query?: Record<string, QueryValue>): string {
  if (!query) return '';
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null) continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : '';
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  /** JSON-serialisable body, or FormData/string. */
  body?: unknown;
  signal?: AbortSignal;
  headers?: Record<string, string>;
  /** Do not trigger the global login redirect for a 401 (login/session). */
  skipAuthEvent?: boolean;
  timeoutMs?: number;
}

function defaultErrorMessage(status: number): string {
  if (status === 400) return 'The request was not accepted by the local API.';
  if (status === 401) return 'Your session has ended. Sign in again to continue.';
  if (status === 403) return 'This action is not allowed by the current policy.';
  if (status === 404) return 'The requested record was not found.';
  if (status === 409) return 'The record changed or is not in a state that allows this action.';
  if (status === 413) return 'The upload is larger than the allowed limit.';
  if (status === 422) return 'Some fields need attention before this can be saved.';
  if (status === 429) return 'Too many requests. Wait a moment and try again.';
  if (status === 501) return 'This capability is not implemented on the running API.';
  if (status === 503) return 'The service is temporarily unavailable.';
  if (status >= 500) return 'The local API reported an internal error.';
  return `Request failed (HTTP ${status}).`;
}

function parseErrorBody(body: unknown): { code?: string; message?: string; details?: unknown } {
  if (typeof body !== 'object' || body === null) return {};
  const error = (body as ApiErrorBody).error;
  if (typeof error !== 'object' || error === null) return {};
  return {
    code: typeof error.code === 'string' ? error.code : undefined,
    message: typeof error.message === 'string' ? error.message : undefined,
    details: error.details,
  };
}

async function parseBody(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return undefined;
  const type = response.headers.get('content-type') ?? '';
  if (!type.includes('json')) return text;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return text;
  }
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? 'GET';
  const headers: Record<string, string> = { Accept: 'application/json', ...options.headers };
  const mutating = method !== 'GET';

  if (mutating) {
    const csrf = getCsrfToken();
    if (csrf) headers['X-CSRF-Token'] = csrf;
  }

  let body: BodyInit | undefined;
  if (options.body instanceof FormData) {
    body = options.body;
  } else if (typeof options.body === 'string') {
    if (!headers['Content-Type']) headers['Content-Type'] = 'application/json';
    body = options.body;
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }

  const controller = new AbortController();
  let timedOut = false;
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onAbort = () => controller.abort();
  if (options.signal) {
    if (options.signal.aborted) controller.abort();
    else options.signal.addEventListener('abort', onAbort, { once: true });
  }

  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body,
      credentials: 'include',
      signal: controller.signal,
      cache: 'no-store',
      redirect: 'error',
    });
  } catch {
    if (options.signal?.aborted) {
      throw new DOMException('The request was aborted.', 'AbortError');
    }
    if (timedOut) {
      throw new ApiError(
        0,
        'TIMEOUT',
        'The local API did not answer in time. Check that it is running and try again.',
      );
    }
    throw new ApiError(
      0,
      'NETWORK',
      'Cannot reach the local API. Check that the service is running and reachable from this page.',
    );
  } finally {
    window.clearTimeout(timer);
    options.signal?.removeEventListener('abort', onAbort);
  }

  const parsed = await parseBody(response);

  if (!response.ok) {
    const { code, message, details } = parseErrorBody(parsed);
    if (response.status === 401 && !options.skipAuthEvent) notifyUnauthorized();
    throw new ApiError(
      response.status,
      code ?? `HTTP_${response.status}`,
      message ?? defaultErrorMessage(response.status),
      details,
    );
  }

  if (response.status === 204) return undefined as T;
  if (typeof parsed === 'string') {
    throw new ApiError(
      response.status,
      'INVALID_RESPONSE',
      'The local API returned a non-JSON response where JSON was expected.',
    );
  }
  return parsed as T;
}

/* ----------------------------------------------------------- endpoint map */

function uploadImport(file: File, options: UploadOptions = {}, signal?: AbortSignal): Promise<ImportUploadResponse> {
  const form = new FormData();
  form.append('file', file, file.name);
  if (options.kind) form.append('kind', options.kind);
  if (options.accountId) form.append('account_id', options.accountId);
  if (options.mapping && options.mapping.trim()) form.append('mapping', options.mapping.trim());
  if (options.autoCommit !== undefined) form.append('auto_commit', String(options.autoCommit));
  const headers: Record<string, string> = {};
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey;
  return request<ImportUploadResponse>('/v1/imports', {
    method: 'POST',
    body: form,
    headers,
    signal,
    timeoutMs: 150_000,
  });
}

export const api = {
  /* auth */
  session: (signal?: AbortSignal) =>
    request<SessionInfo>('/v1/auth/session', { signal, skipAuthEvent: true }),
  login: (username: string, password: string, signal?: AbortSignal) =>
    request<SessionInfo>('/v1/auth/login', {
      method: 'POST',
      body: { username, password },
      signal,
      skipAuthEvent: true,
    }),
  logout: (signal?: AbortSignal) =>
    request<{ authenticated?: boolean }>('/v1/auth/logout', {
      method: 'POST',
      signal,
      skipAuthEvent: true,
    }),

  /* ledger */
  accounts: (signal?: AbortSignal) => request<AccountsResponse>('/v1/accounts', { signal }),
  overview: (signal?: AbortSignal) => request<OverviewResponse>('/v1/overview', { signal }),
  goals: (signal?: AbortSignal) => request<GoalsResponse>('/v1/goals', { signal }),
  transactions: (
    query: {
      account_id?: string;
      category?: string;
      date_from?: string;
      date_to?: string;
      q?: string;
      limit?: number;
      offset?: number;
    } = {},
    signal?: AbortSignal,
  ) => request<TransactionsResponse>(`/v1/transactions${buildQuery(query)}`, { signal }),

  /* documents & imports */
  imports: (signal?: AbortSignal) => request<ImportListResponse>('/v1/imports', { signal }),
  importJob: (id: string, signal?: AbortSignal) =>
    request<ImportJobDetail>(`/v1/imports/${encodeURIComponent(id)}`, { signal }),
  uploadImport,
  reviewImport: (id: string, payload: ReviewPayload, signal?: AbortSignal) =>
    request<ImportJobDetail>(`/v1/imports/${encodeURIComponent(id)}/review`, {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 90_000,
    }),
  retryImport: (id: string, signal?: AbortSignal) =>
    request<ImportJobDetail>(`/v1/imports/${encodeURIComponent(id)}/retry`, {
      method: 'POST',
      signal,
      timeoutMs: 90_000,
    }),
  documentPageUrl: (documentId: string, page: number) =>
    `/v1/documents/${encodeURIComponent(documentId)}/pages/${encodeURIComponent(String(page))}`,
  documentFileUrl: (documentId: string) =>
    `/v1/documents/${encodeURIComponent(documentId)}/file`,

  /* advice */
  adviceIntents: (signal?: AbortSignal) =>
    request<AdviceIntentsResponse>('/v1/advice/intents', { signal }),
  advicePreview: (payload: PreviewRequest, signal?: AbortSignal) =>
    request<PreviewResponse>('/v1/advice/preview', {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 120_000,
    }),
  adviceRun: (payload: RunRequest, idempotencyKey: string, signal?: AbortSignal) =>
    request<AdviceRun>('/v1/advice/runs', {
      method: 'POST',
      body: payload,
      headers: { 'Idempotency-Key': idempotencyKey },
      signal,
      timeoutMs: 180_000,
    }),
  adviceRunDetail: (id: string, signal?: AbortSignal) =>
    request<AdviceRun>(`/v1/advice/runs/${encodeURIComponent(id)}`, { signal }),
  adviceRuns: (limit = 20, signal?: AbortSignal) =>
    request<AdviceRunListResponse>(`/v1/advice/runs${buildQuery({ limit })}`, { signal }),

  /* audit */
  auditList: (
    query: { correlation_id?: string; event_type?: string; limit?: number; offset?: number } = {},
    signal?: AbortSignal,
  ) => request<AuditListResponse>(`/v1/audit${buildQuery(query)}`, { signal }),
  auditVerify: (signal?: AbortSignal) =>
    request<AuditVerifyResponse>('/v1/audit/verify', { signal, timeoutMs: 60_000 }),
  auditTrace: (correlationId: string, signal?: AbortSignal) =>
    request<AuditTraceResponse>(`/v1/audit/${encodeURIComponent(correlationId)}`, { signal }),

  /* privacy */
  privacyStatus: (signal?: AbortSignal) =>
    request<PrivacyStatusResponse>('/v1/privacy/status', { signal }),
  privacyPolicies: (signal?: AbortSignal) =>
    request<PrivacyPoliciesResponse>('/v1/privacy/policies', { signal }),
  privacyDecisions: (limit = 50, signal?: AbortSignal) =>
    request<PrivacyDecisionsResponse>(`/v1/privacy/decisions${buildQuery({ limit })}`, { signal }),
  privacyDecision: (runId: string, signal?: AbortSignal) =>
    request<PrivacyDecisionDetailResponse>(
      `/v1/privacy/decisions/${encodeURIComponent(runId)}`,
      { signal },
    ),
  privacyConsents: (signal?: AbortSignal) =>
    request<ConsentListResponse>('/v1/privacy/consents', { signal }),
  revokeConsent: (id: string, signal?: AbortSignal) =>
    request<{ id?: string; status?: string }>(
      `/v1/privacy/consents/${encodeURIComponent(id)}/revoke`,
      { method: 'POST', signal },
    ),

  /* scenarios */
  scenarios: (payload: ScenarioRequest, signal?: AbortSignal) =>
    request<ScenarioResponse>('/v1/scenarios', {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: 120_000,
    }),
  forecast: (months = 12, signal?: AbortSignal) =>
    request<ForecastResponse>(`/v1/forecast${buildQuery({ months })}`, { signal }),

  /* benchmarks & security lab */
  benchmarks: (signal?: AbortSignal) =>
    request<BenchmarkReport>('/v1/benchmarks', { signal, timeoutMs: 60_000 }),
  runBenchmarks: (quick = true, signal?: AbortSignal) =>
    request<BenchmarkReport>('/v1/benchmarks/run', {
      method: 'POST',
      body: { quick },
      signal,
      timeoutMs: 600_000,
    }),
  securityControls: (signal?: AbortSignal) =>
    request<SecurityControlsResponse>('/v1/security/controls', { signal }),
  runSecurityControls: (signal?: AbortSignal) =>
    request<SecurityControlsResponse>('/v1/security/controls/run', {
      method: 'POST',
      signal,
      timeoutMs: 300_000,
    }),

  /* market / demo */
  marketStatus: (signal?: AbortSignal) =>
    request<MarketStatusResponse>('/v1/market/status', { signal }),
  demoStatus: (signal?: AbortSignal) =>
    request<{ demo_mode?: boolean; synthetic_data?: boolean; restrictions?: string[] }>(
      '/v1/demo/status',
      { signal },
    ),
};

export type { AdviceRunSummary };
