import type { ReactNode } from 'react';
import { modeLabel, cx } from '../format';
import type { SessionInfo } from '../types';
import { BrandMark, Icon } from './icons';
import type { IconName } from './icons';
import { Badge, Button } from './ui';

export interface NavItem {
  id: string;
  href: string;
  label: string;
  icon: IconName;
  blurb: string;
}

// Release identifier is stamped into the built index.html at build time.
const APP_RELEASE = document.querySelector<HTMLMetaElement>('meta[name="app-version"]')?.content ?? '';

export const NAV_ITEMS: NavItem[] = [
  { id: 'overview', href: '#/overview', label: 'Overview', icon: 'overview', blurb: 'Your position at a glance' },
  {
    id: 'documents',
    href: '#/documents',
    label: 'Documents',
    icon: 'documents',
    blurb: 'Import, reconcile and approve',
  },
  { id: 'advisor', href: '#/advisor', label: 'Advisor', icon: 'advisor', blurb: 'Typed, consent-gated advice' },
  { id: 'scenario', href: '#/scenario', label: 'Scenario Lab', icon: 'scenario', blurb: 'Stress-test the plan' },
  {
    id: 'privacy',
    href: '#/privacy',
    label: 'Privacy Inspector',
    icon: 'privacy',
    blurb: 'See exactly what could leave',
  },
  {
    id: 'benchmarks',
    href: '#/benchmarks',
    label: 'Benchmark & Security',
    icon: 'benchmark',
    blurb: 'Evidence, not promises',
  },
  { id: 'audit', href: '#/audit', label: 'Audit Trail', icon: 'audit', blurb: 'Tamper-evident history' },
];

export function Shell({
  session,
  active,
  onLogout,
  loggingOut,
  children,
}: {
  session: SessionInfo;
  active: string;
  onLogout: () => void;
  loggingOut: boolean;
  children: ReactNode;
}) {
  const current = NAV_ITEMS.find((item) => item.id === active);
  const synthetic = session.workspace?.synthetic_data !== false;
  const isDemo = Boolean(session.demo_mode);
  const providerLabel = session.provider_label ?? (session.cloud_provider === 'mock' || !session.live_cloud_enabled ? 'mock/replay' : 'live');
  const isLive = Boolean(session.live_cloud_enabled) && providerLabel !== 'mock/replay';
  const effectiveMode = session.effective_mode ?? session.mode ?? 'local_only';
  const username = session.user?.username ?? 'local user';
  const workspaceName = session.workspace?.name ?? 'Personal';

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#/overview" aria-label="PrivateVault CFO — go to Overview">
          <BrandMark size={40} />
          <span className="brand-copy">
            <span className="brand-name">
              PrivateVault <em>CFO</em>
            </span>
            <span className="brand-tag">Local wealth cockpit</span>
          </span>
        </a>

        <nav className="side-nav" aria-label="Primary">
          <p className="nav-label">Workspace</p>
          <ul>
            {NAV_ITEMS.map((item) => (
              <li key={item.id}>
                <a
                  href={item.href}
                  className={cx('nav-link', active === item.id && 'active')}
                  aria-current={active === item.id ? 'page' : undefined}
                >
                  <span className="nav-icon">
                    <Icon name={item.icon} size={18} />
                  </span>
                  <span className="nav-copy">
                    <span className="nav-title">{item.label}</span>
                    <span className="nav-blurb">{item.blurb}</span>
                  </span>
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="sidebar-foot">
          <div className="posture-card">
            <p className="eyebrow">Privacy posture</p>
            <dl>
              <div>
                <dt>Mode</dt>
                <dd>{modeLabel(effectiveMode)}</dd>
              </div>
              <div>
                <dt>Provider</dt>
                <dd className={isLive ? 'posture-live' : 'posture-mock'}>{providerLabel}</dd>
              </div>
              <div>
                <dt>Workspace</dt>
                <dd>{workspaceName}</dd>
              </div>
            </dl>
            <p className="posture-note">
              {isLive
                ? 'Live cloud egress is enabled. Typed features only — never raw documents.'
                : 'No live cloud is configured. Hybrid runs are replayed by the local mock provider.'}
            </p>
          </div>
          <Button
            variant="ghost"
            icon="logout"
            onClick={onLogout}
            loading={loggingOut}
            className="logout-btn"
            block
          >
            Sign out
          </Button>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <div className="topbar-left">
            <a className="topbar-brand" href="#/overview" aria-label="PrivateVault CFO — Overview">
              <BrandMark size={28} />
              <span>PrivateVault CFO</span>
            </a>
            <span className="topbar-title">{current?.label ?? 'Workspace'}</span>
          </div>
          <div className="topbar-right">
            <span
              className="pill tone-gold pill-dot"
              title="This workspace is populated with synthetic data for safe demonstration."
            >
              {synthetic ? 'Synthetic data' : 'Private workspace'}
            </span>
            {isDemo ? (
              <span className="pill tone-amber pill-dot" title="Demo mode restricts writes and live egress.">
                Demo mode
              </span>
            ) : null}
            <span
              className={cx('pill', isLive ? 'tone-red' : 'tone-violet', 'pill-dot', 'provider-pill')}
              title={
                isLive
                  ? 'Live cloud provider enabled. The privacy gateway still sends typed features only.'
                  : 'Mock/replay provider. No network egress leaves this machine.'
              }
            >
              {providerLabel}
            </span>
            {APP_RELEASE ? (
              <span className="topbar-version" title={`Release ${APP_RELEASE}`}>
                v{APP_RELEASE}
              </span>
            ) : null}
            <span className="topbar-user" title={`Signed in as ${username} · ${workspaceName}`}>
              <Icon name="key" size={14} />
              <span className="topbar-user-name">{username}</span>
            </span>
            <button
              type="button"
              className="icon-btn mobile-only"
              onClick={onLogout}
              disabled={loggingOut}
              aria-label="Sign out"
              title="Sign out"
            >
              <Icon name="logout" size={18} />
            </button>
          </div>
        </header>

        <nav className="mobile-nav" aria-label="Primary (mobile)">
          <ul>
            {NAV_ITEMS.map((item) => (
              <li key={item.id}>
                <a
                  href={item.href}
                  className={cx('mobile-nav-link', active === item.id && 'active')}
                  aria-current={active === item.id ? 'page' : undefined}
                >
                  <Icon name={item.icon} size={16} />
                  <span>{item.label}</span>
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <main id="main-content" className="content" tabIndex={-1}>
          {children}
        </main>

        <footer className="app-footer">
          <span>Runs locally · No external fonts, analytics or telemetry</span>
          <span className="footer-dot" aria-hidden="true" />
          <span>
            {synthetic ? 'Synthetic data' : 'Private workspace'} · {modeLabel(effectiveMode)} · {providerLabel}
          </span>
          <span className="footer-dot" aria-hidden="true" />
          <Badge tone="neutral">PrivateVault CFO</Badge>
        </footer>
      </div>
    </div>
  );
}
