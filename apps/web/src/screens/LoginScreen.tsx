import { useEffect, useId, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { api, isAbortError } from '../api';
import { BrandMark, Icon } from '../components/icons';
import { Alert, Badge, Button } from '../components/ui';
import { useDocumentTitle } from '../hooks';
import type { SessionInfo } from '../types';

export function LoginScreen({
  session,
  onLogin,
}: {
  session: SessionInfo;
  onLogin: (session: SessionInfo) => void;
}) {
  useDocumentTitle('Sign in');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const usernameRef = useRef<HTMLInputElement>(null);
  const usernameId = useId();
  const passwordId = useId();

  useEffect(() => {
    usernameRef.current?.focus();
  }, []);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitting) return;
    setError(null);
    if (!username.trim() || !password) {
      setFieldError('Enter both your username and password to unlock the vault.');
      return;
    }
    setFieldError(null);
    setSubmitting(true);
    try {
      const info = await api.login(username.trim(), password);
      if (!info.authenticated) {
        setError(new Error('The local API did not confirm the session. Try again.'));
        return;
      }
      setPassword('');
      onLogin(info);
    } catch (caught) {
      if (!isAbortError(caught)) setError(caught);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="login-screen">
      <section className="login-visual" aria-labelledby="login-headline">
        <div className="login-brand">
          <BrandMark size={44} />
          <span className="brand-copy">
            <span className="brand-name">
              PrivateVault <em>CFO</em>
            </span>
            <span className="brand-tag">Local wealth cockpit</span>
          </span>
        </div>

        <div className="login-hero">
          <p className="eyebrow">Private by construction</p>
          <h1 id="login-headline">
            Your money.
            <br />
            Your machine.
            <br />
            <em>Your rules.</em>
          </h1>
          <p>
            A personal banking CFO that runs on this computer: a deterministic ledger, a privacy gateway that
            only releases typed features, and an audit trail you can verify yourself.
          </p>

          <div className="login-features">
            <div className="login-feature">
              <span className="login-feature-icon" aria-hidden="true">
                <Icon name="wallet" size={17} />
              </span>
              <strong>Local ledger</strong>
              <span>Statements are extracted, masked and reconciled on this machine.</span>
            </div>
            <div className="login-feature">
              <span className="login-feature-icon" aria-hidden="true">
                <Icon name="shield" size={17} />
              </span>
              <strong>Consent-gated cloud</strong>
              <span>Typed features only, previewed before anything could leave. Mock/replay by default.</span>
            </div>
            <div className="login-feature">
              <span className="login-feature-icon" aria-hidden="true">
                <Icon name="audit" size={17} />
              </span>
              <strong>Verifiable audit</strong>
              <span>Every run, import and gateway decision lands in a hash-chained trail.</span>
            </div>
          </div>
        </div>

        <div className="login-bottom">
          <div className="login-notice" role="note">
            <span className="login-notice-icon" aria-hidden="true">
              <Icon name="sparkles" size={18} />
            </span>
            <span>
              <strong>Synthetic demo workspace.</strong> This cockpit is built for synthetic data and local
              evaluation. Use only demo credentials provided by your operator — never enter real bank credentials.
            </span>
          </div>
          {session.demo_mode || session.workspace?.is_demo ? (
            <div className="login-flags">
              <Badge tone="amber" dot>
                Demo mode active
              </Badge>
              <Badge tone="gold" dot>
                Synthetic data
              </Badge>
              {session.provider_label ? <Badge tone="violet">{session.provider_label}</Badge> : null}
            </div>
          ) : session.provider_label ? (
            <div className="login-flags">
              <Badge tone="violet">{session.provider_label}</Badge>
              {session.hybrid_enabled === false ? <Badge tone="neutral">Hybrid disabled</Badge> : null}
            </div>
          ) : null}
        </div>
      </section>

      <section className="login-panel" aria-labelledby="login-form-title">
        <div className="login-card">
          <p className="eyebrow">Welcome back</p>
          <h2 id="login-form-title">Unlock your vault</h2>
          <p className="login-card-lede">
            Sign in with your local operator credentials. This session stays on this origin.
          </p>

          <form className="login-form" onSubmit={handleSubmit} noValidate>
            <div className="field">
              <label className="field-label" htmlFor={usernameId}>
                Username
              </label>
              <input
                id={usernameId}
                ref={usernameRef}
                className="input"
                type="text"
                name="username"
                autoComplete="username"
                autoCapitalize="none"
                spellCheck={false}
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                disabled={submitting}
                aria-invalid={fieldError ? true : undefined}
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor={passwordId}>
                Password
              </label>
              <div className="password-wrap">
                <input
                  id={passwordId}
                  className="input"
                  type={showPassword ? 'text' : 'password'}
                  name="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  disabled={submitting}
                  aria-invalid={fieldError ? true : undefined}
                />
                <button
                  type="button"
                  className="password-toggle"
                  onClick={() => setShowPassword((value) => !value)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                  disabled={submitting}
                  title={showPassword ? 'Hide password' : 'Show password'}
                >
                  <Icon name={showPassword ? 'eyeOff' : 'eye'} size={17} />
                </button>
              </div>
            </div>

            {fieldError ? (
              <Alert tone="warning" title="Check your details">
                <p>{fieldError}</p>
              </Alert>
            ) : null}
            {error ? (
              <Alert tone="danger" title="Sign-in failed">
                <p>{error instanceof Error ? error.message : 'The local API rejected the sign-in.'}</p>
                <p className="alert-hint">Check your local operator credentials, then try again.</p>
              </Alert>
            ) : null}

            <Button type="submit" variant="primary" size="lg" block loading={submitting} icon="lock">
              {submitting ? 'Unlocking…' : 'Unlock vault'}
            </Button>
          </form>

          <div className="login-footnote">
            <span className="login-footnote-row">
              <Icon name="local" size={14} />
              Runs at this address only · no external fonts, CDNs or telemetry
            </span>
            <span className="login-footnote-row">
              <Icon name="shield" size={14} />
              Session cookies are HttpOnly and scoped to this origin. Credentials go only to the local API.
            </span>
          </div>
        </div>
      </section>

      <footer className="login-footer">
        <span>PrivateVault CFO</span>
        <span className="footer-dot" aria-hidden="true" />
        <span>Local-first personal finance cockpit</span>
        <span className="footer-dot" aria-hidden="true" />
        <span>No analytics · no telemetry · no external assets</span>
      </footer>
    </div>
  );
}
