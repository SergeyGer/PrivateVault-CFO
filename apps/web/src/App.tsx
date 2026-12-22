import { Component, useCallback, useEffect, useState } from 'react';
import type { ErrorInfo, ReactNode } from 'react';
import { api, isAbortError, onUnauthorized, setCsrfFallback } from './api';
import { NAV_ITEMS, Shell } from './components/Shell';
import { BrandMark } from './components/icons';
import { Button, EmptyState, ErrorState, PageIntro, Panel } from './components/ui';
import { useHashRoute } from './hooks';
import { safeRouteId } from './format';
import type { SessionInfo } from './types';
import { LoginScreen } from './screens/LoginScreen';
import { OverviewScreen } from './screens/OverviewScreen';
import { DocumentsScreen } from './screens/DocumentsScreen';
import { AdvisorScreen } from './screens/AdvisorScreen';
import { ScenarioScreen } from './screens/ScenarioScreen';
import { PrivacyScreen } from './screens/PrivacyScreen';
import { BenchmarkScreen } from './screens/BenchmarkScreen';
import { AuditScreen } from './screens/AuditScreen';

/* ------------------------------------------------------------ error boundary */

class ViewErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };

  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }

  override componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Intentionally no console logging: API/user data must never be dumped to logs.
  }

  override render() {
    if (this.state.failed) {
      return (
        <div className="screen">
          <PageIntro
            kicker="Recovery"
            title="This view hit an unexpected error"
            lede="Your ledger is safe. Reload this view to continue; if the problem persists, restart the local web app."
          />
          <Panel>
            <EmptyState
              icon="shieldAlert"
              title="The view could not finish rendering"
              action={
                <Button variant="primary" icon="refresh" onClick={() => window.location.reload()}>
                  Reload view
                </Button>
              }
            >
              <p>No data was sent anywhere. This screen is rendered entirely on your machine.</p>
            </EmptyState>
          </Panel>
        </div>
      );
    }
    return this.props.children;
  }
}

/* --------------------------------------------------------------- boot screen */

function BootScreen({ error, onRetry }: { error: Error | null; onRetry: () => void }) {
  return (
    <div className="boot-screen">
      <div className="boot-card">
        <BrandMark size={56} />
        <p className="eyebrow">PrivateVault CFO</p>
        <h1>Opening your local vault</h1>
        {error ? (
          <ErrorState
            error={error}
            title="Could not reach the local API"
            onRetry={onRetry}
            compact
          />
        ) : (
          <div className="boot-status" role="status" aria-live="polite">
            <span className="spinner" aria-hidden="true" />
            <span>Checking the local session…</span>
          </div>
        )}
        <p className="boot-note">Runs on this machine · no external fonts, analytics or telemetry</p>
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------- app */

export function App() {
  const { segments, navigate } = useHashRoute();
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [bootError, setBootError] = useState<Error | null>(null);
  const [booting, setBooting] = useState(true);
  const [bootNonce, setBootNonce] = useState(0);
  const [loggingOut, setLoggingOut] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setBooting(true);
    setBootError(null);
    api
      .session(controller.signal)
      .then((info) => {
        if (controller.signal.aborted) return;
        setCsrfFallback(info.csrf_token);
        setSession(info);
        setBooting(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || isAbortError(error)) return;
        setBootError(error instanceof Error ? error : new Error(String(error)));
        setBooting(false);
      });
    return () => controller.abort();
  }, [bootNonce]);

  useEffect(
    () =>
      onUnauthorized(() => {
        setCsrfFallback(null);
        setSession((previous) =>
          previous ? { ...previous, authenticated: false, user: undefined } : { authenticated: false },
        );
      }),
    [],
  );

  const root = segments[0] ?? '';
  const authenticated = Boolean(session?.authenticated);

  useEffect(() => {
    if (authenticated && (!root || root === 'login')) navigate('overview');
  }, [authenticated, root, navigate]);

  const handleLogin = useCallback((info: SessionInfo) => {
    setCsrfFallback(info.csrf_token);
    setSession(info);
    if (!info.csrf_token) {
      // Session responses normally include the CSRF token; if a backend omits
      // it the readable cookie fallback still works. Nothing else to do.
    }
  }, []);

  const handleLogout = useCallback(async () => {
    setLoggingOut(true);
    try {
      await api.logout();
    } catch {
      // Local sign-out is still honoured even if the API cannot be reached;
      // the HttpOnly cookie will be cleared server-side on the next login.
    } finally {
      setLoggingOut(false);
      setCsrfFallback(null);
      setSession((previous) =>
        previous
          ? { ...previous, authenticated: false, user: undefined, csrf_token: undefined }
          : { authenticated: false },
      );
    }
  }, []);

  if (booting && !session) {
    return <BootScreen error={null} onRetry={() => setBootNonce((value) => value + 1)} />;
  }
  if (!session) {
    return (
      <div className="app-boot">
        <BootScreen error={bootError} onRetry={() => setBootNonce((value) => value + 1)} />
      </div>
    );
  }
  if (!authenticated) {
    return <LoginScreen session={session} onLogin={handleLogin} />;
  }

  const isKnown = NAV_ITEMS.some((item) => item.id === root);
  const active = isKnown ? root : '';

  const screen = (() => {
    switch (root) {
      case 'overview':
        return <OverviewScreen />;
      case 'documents':
        return (
          <DocumentsScreen
            session={session}
            selectedJobId={safeRouteId(segments[1])}
            navigate={navigate}
          />
        );
      case 'advisor':
        return (
          <AdvisorScreen
            session={session}
            selectedRunId={safeRouteId(segments[1])}
            navigate={navigate}
          />
        );
      case 'scenario':
        return <ScenarioScreen />;
      case 'privacy':
        return (
          <PrivacyScreen
            session={session}
            selectedRunId={safeRouteId(segments[1])}
            navigate={navigate}
          />
        );
      case 'benchmarks':
        return <BenchmarkScreen session={session} />;
      case 'audit':
        return <AuditScreen correlationId={safeRouteId(segments[1])} navigate={navigate} />;
      default:
        return (
          <div className="screen">
            <PageIntro kicker="Not found" title="This vault drawer is empty" />
            <Panel>
              <EmptyState
                icon="vault"
                title="No screen lives at that address"
                action={
                  <Button variant="primary" icon="overview" onClick={() => navigate('overview')}>
                    Back to Overview
                  </Button>
                }
              >
                <p>The hash route in your address bar does not match one of the seven workspaces.</p>
              </EmptyState>
            </Panel>
          </div>
        );
    }
  })();

  return (
    <>
      <button
        type="button"
        className="skip-link"
        onClick={() => {
          const main = document.getElementById('main-content');
          main?.focus();
          main?.scrollIntoView({ block: 'start' });
        }}
      >
        Skip to content
      </button>
      <Shell session={session} active={active} onLogout={handleLogout} loggingOut={loggingOut}>
        <ViewErrorBoundary key={root}>{screen}</ViewErrorBoundary>
      </Shell>
    </>
  );
}
