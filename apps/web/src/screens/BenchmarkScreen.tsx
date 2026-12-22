import { useEffect, useRef, useState } from 'react';
import { api, isAbortError, isApiError } from '../api';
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
  StatusBadge,
  StructuredValue,
} from '../components/ui';
import {
  describeDetails,
  errorText,
  formatDateTime,
  formatNumber,
  formatRatioPct,
  humanizeKey,
} from '../format';
import { useAsync, useDocumentTitle } from '../hooks';
import type {
  BenchmarkArm,
  BenchmarkReport,
  SecurityControlsResponse,
  SessionInfo,
} from '../types';
import './BenchmarkScreen.css';

function ratioText(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  if (value >= 0 && value <= 1) return formatRatioPct(value);
  return formatNumber(value, 2);
}

function countText(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  return Math.round(value).toLocaleString('en-US');
}

function latencyText(value: unknown): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—';
  return `${value < 10 ? formatNumber(value, 1) : formatNumber(value, 0)} ms`;
}

function hasContent(value: unknown): boolean {
  if (value === null || value === undefined) return false;
  if (Array.isArray(value)) return value.length > 0;
  if (typeof value === 'object') return Object.keys(value as Record<string, unknown>).length > 0;
  if (typeof value === 'string') return value.trim().length > 0;
  return true;
}

function DemoNotice({ blocked, message }: { blocked: boolean; message: string }) {
  if (!blocked) return null;
  return (
    <Alert tone="info" title="Runs are blocked in demo mode">
      <p>{message}</p>
    </Alert>
  );
}

export interface BenchmarkScreenProps {
  session: SessionInfo;
}

function controlDetailText(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

export function BenchmarkScreen({ session }: BenchmarkScreenProps) {
  useDocumentTitle('Benchmark & Security Lab');
  const mounted = useRef(true);
  const benchmarkAbort = useRef<AbortController | null>(null);
  const controlsAbort = useRef<AbortController | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      benchmarkAbort.current?.abort();
      controlsAbort.current?.abort();
    };
  }, []);

  const benchmarksState = useAsync<BenchmarkReport>((signal) => api.benchmarks(signal), []);
  const controlsState = useAsync<SecurityControlsResponse>((signal) => api.securityControls(signal), []);

  const [runningBenchmark, setRunningBenchmark] = useState(false);
  const [runningControls, setRunningControls] = useState(false);
  const [benchmarkNotice, setBenchmarkNotice] = useState<{ tone: 'success' | 'danger' | 'info'; title: string; lines: string[] } | null>(null);
  const [controlsNotice, setControlsNotice] = useState<{ tone: 'success' | 'danger' | 'info'; title: string; lines: string[] } | null>(null);

  const writesBlocked = Boolean(session.demo_mode || session.workspace?.is_demo);
  const report = benchmarksState.data;
  const controlsData = controlsState.data;
  const reportAvailable = report?.available === true;
  const controlsAvailable = controlsData?.available === true;

  const label = report?.label ?? (report?.provider_live ? 'live' : 'mock/replay');
  const liveStatus = report?.live_status ?? (report?.provider_live === undefined ? null : report.provider_live ? 'ENABLED' : 'BLOCKED');
  const showProvenance = Boolean(report && (report.label || report.live_status || report.provider_live !== undefined));
  const arms: BenchmarkArm[] = reportAvailable && Array.isArray(report?.arms) ? report.arms : [];
  const metricEntries = reportAvailable && report?.metrics && typeof report.metrics === 'object'
    ? Object.entries(report.metrics)
    : [];
  const preferredMetrics = ['privacy', 'retrieval', 'forecast'];
  const orderedMetrics = [
    ...preferredMetrics
      .map((key) => metricEntries.find(([name]) => name === key))
      .filter((entry): entry is [string, unknown] => Boolean(entry)),
    ...metricEntries.filter(([name]) => !preferredMetrics.includes(name)),
  ];
  const files = reportAvailable && report?.files && typeof report.files === 'object'
    ? Object.entries(report.files)
    : [];
  const controls = controlsAvailable && Array.isArray(controlsData?.controls) ? controlsData.controls : [];
  const summaryCounts = controls.reduce<{ pass: number; fail: number; not_run: number; blocked: number }>(
    (acc, control) => {
      const status = (control.status ?? '').toUpperCase();
      if (status === 'PASS') acc.pass += 1;
      else if (status === 'FAIL') acc.fail += 1;
      else if (status === 'BLOCKED') acc.blocked += 1;
      else acc.not_run += 1;
      return acc;
    },
    { pass: 0, fail: 0, not_run: 0, blocked: 0 },
  );
  const summary = {
    pass: typeof controlsData?.summary?.pass === 'number' ? controlsData.summary.pass : summaryCounts.pass,
    fail: typeof controlsData?.summary?.fail === 'number' ? controlsData.summary.fail : summaryCounts.fail,
    not_run: typeof controlsData?.summary?.not_run === 'number' ? controlsData.summary.not_run : summaryCounts.not_run,
    blocked: typeof controlsData?.summary?.blocked === 'number' ? controlsData.summary.blocked : summaryCounts.blocked,
  };

  const handleRunBenchmark = async () => {
    if (runningBenchmark || writesBlocked) return;
    benchmarkAbort.current?.abort();
    const controller = new AbortController();
    benchmarkAbort.current = controller;
    setRunningBenchmark(true);
    setBenchmarkNotice(null);
    try {
      const response = await api.runBenchmarks(true, controller.signal);
      if (controller.signal.aborted || !mounted.current) return;
      benchmarksState.setData(response);
      setBenchmarkNotice({
        tone: 'success',
        title: response.available === false ? 'Benchmark finished without a report' : 'Benchmark run complete',
        lines: [
          response.available === false
            ? response.message ?? 'The local API did not produce a report for this run.'
            : 'The stored report was refreshed from the frozen mock/replay corpus. Results above are from the local API response.',
        ],
      });
    } catch (error) {
      if (isAbortError(error)) return;
      const details = error instanceof Error && 'details' in error ? (error as { details?: unknown }).details : undefined;
      setBenchmarkNotice({
        tone: 'danger',
        title: 'Benchmark run failed',
        lines: [
          errorText(error),
          ...(isApiError(error) && error.code === 'DEMO_MODE_RESTRICTED'
            ? ['Demo mode blocks benchmark writes. Disable demo mode to run the harness.']
            : []),
          ...describeDetails(details),
        ],
      });
    } finally {
      if (benchmarkAbort.current === controller) {
        benchmarkAbort.current = null;
        if (mounted.current) setRunningBenchmark(false);
      }
    }
  };

  const handleRunControls = async () => {
    if (runningControls || writesBlocked) return;
    controlsAbort.current?.abort();
    const controller = new AbortController();
    controlsAbort.current = controller;
    setRunningControls(true);
    setControlsNotice(null);
    try {
      const response = await api.runSecurityControls(controller.signal);
      if (controller.signal.aborted || !mounted.current) return;
      controlsState.setData(response);
      setControlsNotice({
        tone: 'success',
        title: response.available === false ? 'Negative controls did not produce a result' : 'Negative controls complete',
        lines: [
          response.available === false
            ? response.message ?? 'The local API did not produce a control matrix for this run.'
            : 'The fixed local negative-control subset was executed and the matrix above was refreshed.',
        ],
      });
    } catch (error) {
      if (isAbortError(error)) return;
      const details = error instanceof Error && 'details' in error ? (error as { details?: unknown }).details : undefined;
      setControlsNotice({
        tone: 'danger',
        title: 'Negative controls failed to run',
        lines: [
          errorText(error),
          ...(isApiError(error) && error.code === 'DEMO_MODE_RESTRICTED'
            ? ['Demo mode blocks security-control writes. Disable demo mode to run the subset.']
            : []),
          ...describeDetails(details),
        ],
      });
    } finally {
      if (controlsAbort.current === controller) {
        controlsAbort.current = null;
        if (mounted.current) setRunningControls(false);
      }
    }
  };

  return (
    <div className="screen benchmark-screen">
      <PageIntro
        kicker="Evidence · measured, not promised"
        title="Benchmark & Security Lab"
        lede="Stored reports from the frozen benchmark and the ST-01–ST-16 negative-control matrix. This screen renders only what the local API returns — unavailable reports stay unavailable."
        actions={
          showProvenance ? (
            <>
              <Badge tone={label === 'live' ? 'red' : 'violet'} dot>
                {label}
              </Badge>
              {liveStatus ? (
                <Badge tone={liveStatus === 'BLOCKED' ? 'amber' : 'red'} dot>
                  live: {liveStatus}
                </Badge>
              ) : null}
            </>
          ) : null
        }
      />

      {/* -------------------------------------------------------- benchmark */}
      <Panel
        kicker="Benchmark report"
        title="Hybrid strategies, arms A–F"
        subtitle="Frozen corpus results for full-context, masked-context, strict/controlled hybrid and local-only arms. Lower latency and zero leakage matter as much as utility."
        actions={
          <>
            {showProvenance ? (
              <>
                <Badge tone={label === 'live' ? 'red' : 'violet'} dot>
                  {label}
                </Badge>
                {liveStatus ? (
                  <Badge tone={liveStatus === 'BLOCKED' ? 'amber' : 'red'} dot>
                    live: {liveStatus}
                  </Badge>
                ) : null}
              </>
            ) : null}
            <Button
              variant="primary"
              icon="play"
              onClick={() => void handleRunBenchmark()}
              loading={runningBenchmark}
              disabled={runningBenchmark || writesBlocked}
              title={writesBlocked ? 'Benchmark runs are blocked in demo mode.' : 'Run the frozen local benchmark and refresh the report.'}
            >
              {runningBenchmark ? 'Running benchmark…' : 'Run benchmark'}
            </Button>
          </>
        }
      >
        <div className="stack">
          {runningBenchmark ? (
            <div className="bench-run-status" role="status" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              <span>Running the frozen mock/replay benchmark locally. This can take a moment…</span>
            </div>
          ) : null}
          {writesBlocked ? (
            <DemoNotice blocked message="Benchmark and negative-control runs write reports, so they are disabled while demo mode is active. Stored read-only evidence remains available." />
          ) : null}
          {benchmarkNotice ? (
            <Alert tone={benchmarkNotice.tone} title={benchmarkNotice.title}>
              {benchmarkNotice.lines.filter(Boolean).map((line, index) => (
                <p key={index}>{line}</p>
              ))}
            </Alert>
          ) : null}

          {benchmarksState.loading && !benchmarksState.data ? (
            <LoadingBlock label="Loading benchmark report…" lines={8} />
          ) : benchmarksState.error && !benchmarksState.data ? (
            <ErrorState
              error={benchmarksState.error}
              onRetry={benchmarksState.reload}
              title="Could not load the benchmark report"
            />
          ) : report && !reportAvailable ? (
            <EmptyState icon="benchmark" title="No benchmark report available yet">
              <p>
                {report.message ??
                  'No stored benchmark report was found. Run the frozen local benchmark to generate one; nothing is invented here.'}
              </p>
            </EmptyState>
          ) : report && reportAvailable ? (
            <>
              <div className="bench-provenance">
                <div className="bench-provenance-item">
                  <span className="posture-tile-label">Benchmark mode</span>
                  <Badge tone={label === 'live' ? 'red' : 'violet'} dot>
                    {label}
                  </Badge>
                </div>
                <div className="bench-provenance-item">
                  <span className="posture-tile-label">Live provider</span>
                  <Badge tone={liveStatus === 'BLOCKED' ? 'amber' : 'red'} dot>
                    live: {liveStatus ?? 'UNKNOWN'}
                  </Badge>
                </div>
                <div className="bench-provenance-item">
                  <span className="posture-tile-label">Generated</span>
                  <span className="bench-provenance-value">{formatDateTime(report.generated_at)}</span>
                </div>
                <div className="bench-provenance-item">
                  <span className="posture-tile-label">Corpus</span>
                  <span className="bench-provenance-value">{report.corpus_version ?? '—'}</span>
                </div>
              </div>

              {label !== 'live' && report.provider_live !== true ? (
                <Alert tone="info" title="Mock/replay benchmark — no live provider calls">
                  <p>
                    These figures come from the frozen synthetic corpus and deterministic mock/replay evaluation. The
                    live provider status is reported by the API as <strong>{liveStatus ?? 'UNKNOWN'}</strong>.
                  </p>
                </Alert>
              ) : (
                <Alert tone="warning" title="Live provider benchmark">
                  <p>
                    The API reports this benchmark ran with a live provider. Review the audit evidence before citing
                    these numbers.
                  </p>
                </Alert>
              )}

              {arms.length === 0 ? (
                <EmptyState icon="benchmark" title="The report contains no arms" compact>
                  <p>No arm rows were returned, so no scores are displayed.</p>
                </EmptyState>
              ) : (
                <div className="bench-arms">
                  <div className="table-wrap">
                    <table className="data-table bench-table">
                      <caption className="sr-only">Benchmark arms and measured results</caption>
                      <thead>
                        <tr>
                          <th scope="col">Arm</th>
                          <th scope="col">Configuration</th>
                          <th scope="col" className="num">
                            Runs
                          </th>
                          <th scope="col" className="num">
                            Utility
                          </th>
                          <th scope="col" className="num" title="Numeric accuracy (ratio)">
                            Accuracy
                          </th>
                          <th scope="col" className="num" title="Proposal validity (ratio)">
                            Validity
                          </th>
                          <th scope="col" className="num" title="Evidence consistency (ratio)">
                            Evidence
                          </th>
                          <th scope="col" className="num" title="Leakage events (count)">
                            Leakage
                          </th>
                          <th scope="col" className="num">
                            Failures
                          </th>
                          <th scope="col" className="num" title="Mean latency in milliseconds">
                            Latency
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {arms.map((arm, index) => (
                          <tr key={arm.arm ?? `${arm.name ?? 'arm'}-${index}`}>
                            <td>
                              <Badge tone="gold">{arm.arm ?? String.fromCharCode(65 + index)}</Badge>
                            </td>
                            <td>
                              <span className="cell-title">{arm.name ?? 'Unnamed configuration'}</span>
                            </td>
                            <td className="num">{countText(arm.runs)}</td>
                            <td className="num">{ratioText(arm.utility)}</td>
                            <td className="num">{ratioText(arm.numeric_accuracy)}</td>
                            <td className="num">{ratioText(arm.proposal_validity)}</td>
                            <td className="num">{ratioText(arm.evidence_consistency)}</td>
                            <td className="num">
                              {typeof arm.leakage_events === 'number' && arm.leakage_events > 0 ? (
                                <span className="bench-bad">{countText(arm.leakage_events)}</span>
                              ) : (
                                countText(arm.leakage_events)
                              )}
                            </td>
                            <td className="num">
                              {typeof arm.failures === 'number' && arm.failures > 0 ? (
                                <span className="bench-bad">{countText(arm.failures)}</span>
                              ) : (
                                countText(arm.failures)
                              )}
                            </td>
                            <td className="num">{latencyText(arm.mean_latency_ms)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <p className="inline-note">
                    Utility, accuracy, validity and evidence consistency are ratios (0–1) rendered as percentages.
                    Leakage events and failures are counts across all runs. {arms.length} arm{arms.length === 1 ? '' : 's'}{' '}
                    returned by the report.
                  </p>
                </div>
              )}

              <div className="bench-section">
                <h3 className="result-section-title">Aggregate metrics</h3>
                {orderedMetrics.length === 0 ? (
                  <EmptyState icon="benchmark" title="No aggregate metrics returned" compact>
                    <p>The report did not include privacy, retrieval or forecast metrics.</p>
                  </EmptyState>
                ) : (
                  <div className="bench-metrics-grid">
                    {orderedMetrics.map(([key, value]) => (
                      <article className="bench-metric-card" key={key}>
                        <h4 className="subheading">{humanizeKey(key)}</h4>
                        {hasContent(value) ? (
                          <StructuredValue value={value} />
                        ) : (
                          <p className="inline-note">No values returned for this metric group.</p>
                        )}
                      </article>
                    ))}
                  </div>
                )}
              </div>

              {hasContent(report.negative_controls) ? (
                <details className="bench-details">
                  <summary>Negative-control summary from the benchmark harness</summary>
                  <StructuredValue value={report.negative_controls} />
                </details>
              ) : null}

              <div className="bench-section">
                <h3 className="result-section-title">Report provenance</h3>
                <KeyValueGrid
                  columns={3}
                  items={[
                    { label: 'Generated at', value: formatDateTime(report.generated_at) },
                    { label: 'Corpus version', value: report.corpus_version ?? '—', mono: true },
                    {
                      label: 'Corpus manifest SHA-256',
                      value: report.corpus_manifest_sha256 ? (
                        <Digest value={report.corpus_manifest_sha256} head={14} tail={8} />
                      ) : (
                        '—'
                      ),
                      hint: report.corpus_manifest_sha256 ?? undefined,
                    },
                  ]}
                />
                <div className="bench-files">
                  <h4 className="subheading">Evidence files</h4>
                  {files.length === 0 ? (
                    <p className="inline-note">No artifact paths were returned with this report.</p>
                  ) : (
                    <ul>
                      {files.map(([key, value]) => (
                        <li key={key}>
                          <span className="bench-file-key">{humanizeKey(key)}</span>
                          <code className="bench-file-path">
                            {typeof value === 'string' ? value : JSON.stringify(value)}
                          </code>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </>
          ) : null}
        </div>
      </Panel>

      {/* --------------------------------------------------------- controls */}
      <Panel
        kicker="Negative controls"
        title="ST-01–ST-16 control matrix"
        subtitle="Fixed adversarial checks against upload, extraction, privacy gateway and audit surfaces. Statuses are exactly as reported by the local API."
        actions={
          <>
            {controlsAvailable ? (
              <span className="bench-counts">
                <Badge tone="emerald">Pass {summary.pass}</Badge>
                <Badge tone="red">Fail {summary.fail}</Badge>
                <Badge tone="neutral">Not run {summary.not_run}</Badge>
                <Badge tone="gold">Blocked {summary.blocked}</Badge>
              </span>
            ) : null}
            <Button
              variant="secondary"
              icon="shield"
              onClick={() => void handleRunControls()}
              loading={runningControls}
              disabled={runningControls || writesBlocked}
              title={writesBlocked ? 'Negative-control runs are blocked in demo mode.' : 'Run the fixed negative-control subset locally.'}
            >
              {runningControls ? 'Running controls…' : 'Run negative controls'}
            </Button>
          </>
        }
      >
        <div className="stack">
          {runningControls ? (
            <div className="bench-run-status" role="status" aria-live="polite">
              <span className="spinner" aria-hidden="true" />
              <span>Running the fixed negative-control subset locally…</span>
            </div>
          ) : null}
          {writesBlocked ? (
            <DemoNotice blocked message="Running negative controls writes fresh evidence, so it is disabled in demo mode." />
          ) : null}
          {controlsNotice ? (
            <Alert tone={controlsNotice.tone} title={controlsNotice.title}>
              {controlsNotice.lines.filter(Boolean).map((line, index) => (
                <p key={index}>{line}</p>
              ))}
            </Alert>
          ) : null}

          {controlsState.loading && !controlsState.data ? (
            <LoadingBlock label="Loading security controls…" lines={8} />
          ) : controlsState.error && !controlsState.data ? (
            <ErrorState
              error={controlsState.error}
              onRetry={controlsState.reload}
              title="Could not load the control matrix"
            />
          ) : controlsData && !controlsAvailable ? (
            <EmptyState icon="shieldAlert" title="No control run is stored yet">
              <p>
                {controlsData.message ??
                  'No control matrix was returned. Run the fixed negative controls or check back after the next verification run.'}
              </p>
            </EmptyState>
          ) : controlsAvailable ? (
            <>
              {controlsData?.generated_at ? (
                <p className="inline-note">
                  Last generated {formatDateTime(controlsData.generated_at)}. {controls.length} of 16 controls
                  reported.
                </p>
              ) : null}
              {controls.length === 0 ? (
                <EmptyState icon="shieldAlert" title="The control run contains no rows" compact>
                  <p>No control statuses were returned, so none are displayed.</p>
                </EmptyState>
              ) : (
                <div className="table-wrap">
                  <table className="data-table controls-table">
                    <caption className="sr-only">Security controls ST-01 to ST-16</caption>
                    <thead>
                      <tr>
                        <th scope="col">Control</th>
                        <th scope="col">Name</th>
                        <th scope="col">Status</th>
                        <th scope="col">Evidence</th>
                        <th scope="col">Details</th>
                      </tr>
                    </thead>
                    <tbody>
                      {controls.map((control, index) => (
                        <tr key={control.id ?? `control-${index}`}>
                          <td className="nowrap">
                            <span className="mono controls-id">{control.id ?? `ST-${index + 1}`}</span>
                          </td>
                          <td>
                            <span className="cell-title">{control.name ?? 'Unnamed control'}</span>
                          </td>
                          <td>
                            <StatusBadge kind="control" value={control.status} />
                          </td>
                          <td>
                            {control.evidence ? (
                              <code className="controls-evidence">{String(control.evidence)}</code>
                            ) : (
                              <span className="muted">No evidence path</span>
                            )}
                          </td>
                          <td title={controlDetailText(control.details) === '—' ? undefined : controlDetailText(control.details)}>
                            {controlDetailText(control.details).length > 180
                              ? `${controlDetailText(control.details).slice(0, 177)}…`
                              : controlDetailText(control.details)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          ) : null}
        </div>
      </Panel>

      <p className="overview-footnote">
        Reports and control matrices are returned by the local API. This screen never generates, extrapolates or
        “fills in” benchmark numbers. Live cloud evaluation is not performed by the mock/replay benchmark.
      </p>
    </div>
  );
}
