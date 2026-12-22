import { useCallback, useEffect, useRef, useState } from 'react';
import type { RefObject } from 'react';

/* --------------------------------------------------------------- useAsync */

export interface AsyncResult<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
  reload: () => void;
  setData: (updater: T | ((current: T | null) => T | null)) => void;
}

/**
 * Runs an abortable async loader whenever `deps` change. `reload()` clears the
 * view and fetches again; `setData()` patches data in place (used for polling
 * and optimistic UI without flashing skeletons).
 */
export function useAsync<T>(
  loader: (signal: AbortSignal) => Promise<T>,
  deps: unknown[],
  options: { enabled?: boolean } = {},
): AsyncResult<T> {
  const enabled = options.enabled !== false;
  const [state, setState] = useState<{ data: T | null; error: Error | null; loading: boolean }>({
    data: null,
    error: null,
    loading: enabled,
  });
  const [nonce, setNonce] = useState(0);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  useEffect(() => {
    if (!enabled) {
      setState({ data: null, error: null, loading: false });
      return;
    }
    const controller = new AbortController();
    setState({ data: null, error: null, loading: true });
    loaderRef.current(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ data, error: null, loading: false });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setState({
          data: null,
          error: error instanceof Error ? error : new Error(String(error)),
          loading: false,
        });
      },
    );
    return () => controller.abort();
    // Callers pass a deterministic dependency list; the loader identity is
    // deliberately not part of it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled, nonce]);

  const reload = useCallback(() => setNonce((value) => value + 1), []);

  const setData = useCallback((updater: T | ((current: T | null) => T | null)) => {
    setState((previous) => ({
      data:
        typeof updater === 'function'
          ? (updater as (current: T | null) => T | null)(previous.data)
          : updater,
      error: null,
      loading: false,
    }));
  }, []);

  return { ...state, reload, setData };
}

/* ------------------------------------------------------------- usePolling */

/** Calls `callback` on an interval while `enabled`; callback identity is live. */
export function usePolling(callback: () => void, intervalMs: number, enabled: boolean): void {
  const callbackRef = useRef(callback);
  callbackRef.current = callback;
  useEffect(() => {
    if (!enabled) return;
    const timer = window.setInterval(() => callbackRef.current(), intervalMs);
    return () => window.clearInterval(timer);
  }, [enabled, intervalMs]);
}

/* ------------------------------------------------------------ useHashRoute */

export interface HashRoute {
  /** Decoded path segments (e.g. ["audit", "<correlation-id>"]). */
  segments: string[];
  raw: string;
  navigate: (to: string) => void;
}

function readHash(): string[] {
  if (typeof window === 'undefined') return [];
  const hash = window.location.hash.replace(/^#\/?/, '').split('?')[0] ?? '';
  return hash
    .split('/')
    .filter(Boolean)
    .map((segment) => {
      try {
        return decodeURIComponent(segment);
      } catch {
        return segment;
      }
    });
}

/** Minimal hash router: no dependency, back/forward friendly. */
export function useHashRoute(): HashRoute {
  const [segments, setSegments] = useState<string[]>(() => readHash());

  useEffect(() => {
    const onChange = () => setSegments(readHash());
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);

  const navigate = useCallback((to: string) => {
    const clean = to.replace(/^#/, '').replace(/^\/+/, '');
    const next = `#/${clean}`;
    if (window.location.hash === next) return;
    window.location.hash = next;
  }, []);

  return { segments, raw: segments.join('/'), navigate };
}

/* --------------------------------------------------------- useDocumentTitle */

export function useDocumentTitle(title: string | null | undefined): void {
  useEffect(() => {
    const previous = document.title;
    document.title = title ? `${title} · PrivateVault CFO` : 'PrivateVault CFO';
    return () => {
      document.title = previous;
    };
  }, [title]);
}

/* ------------------------------------------------------------- useMounted */

export function useMountedRef(): RefObject<boolean> {
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  return mounted;
}

/* ----------------------------------------------------------- useCountdown */

/** Whole seconds remaining until an ISO timestamp (or 0). Ticks every second. */
export function useSecondsRemaining(iso: string | null | undefined): number | null {
  const compute = useCallback(() => {
    if (!iso) return null;
    const target = new Date(iso).getTime();
    if (Number.isNaN(target)) return null;
    return Math.max(0, Math.round((target - Date.now()) / 1000));
  }, [iso]);
  const [remaining, setRemaining] = useState<number | null>(compute);
  useEffect(() => {
    setRemaining(compute());
    if (!iso) return;
    const timer = window.setInterval(() => setRemaining(compute()), 1000);
    return () => window.clearInterval(timer);
  }, [compute, iso]);
  return remaining;
}

/** "9:42" style countdown text. */
export function formatCountdown(seconds: number | null): string {
  if (seconds === null) return '—';
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${String(secs).padStart(2, '0')}`;
}
