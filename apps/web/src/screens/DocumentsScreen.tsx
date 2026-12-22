import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import type { ChangeEvent, DragEvent } from 'react';
import { api, isAbortError } from '../api';
import { Icon } from '../components/icons';
import {
  Alert,
  Badge,
  Button,
  EmptyState,
  ErrorState,
  Field,
  KeyValueGrid,
  LoadingBlock,
  PageIntro,
  Panel,
  StatusBadge,
} from '../components/ui';
import {
  cx,
  describeDetails,
  errorText,
  formatBytes,
  formatDate,
  formatDateTime,
  formatMoney,
  formatRatioPct,
  parseAmountToMinor,
  shortHash,
} from '../format';
import { useAsync, useDocumentTitle, usePolling } from '../hooks';
import type {
  Account,
  ImportJobDetail,
  ImportListResponse,
  ImportRow,
  ReviewPayload,
  RowCorrection,
  SessionInfo,
  UploadOptions,
} from '../types';
import './DocumentsScreen.css';

const ACTIVE_JOB = new Set(['RECEIVED', 'QUEUED', 'PENDING', 'PROCESSING', 'EXTRACTING', 'MASKING', 'INDEXING']);
const MAX_BYTES = 20 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ['.pdf', '.png', '.jpg', '.jpeg', '.csv'];
const ALLOWED_MIME = new Set([
  'application/pdf',
  'image/png',
  'image/jpeg',
  'text/csv',
  'application/vnd.ms-excel',
]);
const KNOWN_CATEGORIES = [
  'groceries',
  'dining',
  'transport',
  'housing',
  'utilities',
  'insurance',
  'subscriptions',
  'health',
  'shopping',
  'travel',
  'entertainment',
  'education',
  'income',
  'transfer',
  'savings',
  'investment',
  'fees',
  'taxes',
  'uncategorized',
  'other',
];

type EditableField =
  | 'booking_date'
  | 'value_date'
  | 'amount'
  | 'currency'
  | 'counterparty'
  | 'reference'
  | 'external_tx_id'
  | 'category'
  | 'description';

type Draft = Record<EditableField, string>;

function rowDraft(row: ImportRow): Draft {
  return {
    booking_date: row.booking_date ?? '',
    value_date: row.value_date ?? '',
    amount: row.amount_minor !== undefined ? (row.amount_minor / 100).toFixed(2) : '',
    currency: row.currency ?? 'EUR',
    counterparty: row.counterparty ?? '',
    reference: row.reference ?? '',
    external_tx_id: row.external_tx_id ?? '',
    category: row.category ?? 'uncategorized',
    description: row.description ?? '',
  };
}

function validateFile(file: File): string | null {
  const lower = file.name.toLowerCase();
  const extOk = ALLOWED_EXTENSIONS.some((ext) => lower.endsWith(ext));
  const mimeOk = file.type === '' || ALLOWED_MIME.has(file.type);
  if (!extOk || !mimeOk) {
    return 'Unsupported file type. This intake accepts PDF, PNG, JPEG or CSV files only.';
  }
  if (file.size > MAX_BYTES) return 'That file is larger than the 20 MB upload limit.';
  if (file.size === 0) return 'That file is empty.';
  return null;
}

function extensionOf(name: string): string {
  const lower = name.toLowerCase();
  if (lower.endsWith('.csv')) return 'csv';
  if (lower.endsWith('.pdf')) return 'pdf';
  return 'image';
}

interface Notice {
  tone: 'success' | 'danger' | 'info' | 'warning';
  title: string;
  lines: string[];
}

export interface DocumentsScreenProps {
  session: SessionInfo;
  selectedJobId: string | null;
  navigate: (to: string) => void;
}

export function DocumentsScreen({ session, selectedJobId, navigate }: DocumentsScreenProps) {
  useDocumentTitle('Documents');
  const fileInputId = useId();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const jobsState = useAsync<ImportListResponse>((signal) => api.imports(signal), []);
  const accountsState = useAsync((signal) => api.accounts(signal), []);
  const detailState = useAsync<ImportJobDetail>(
    (signal) => api.importJob(selectedJobId ?? '', signal),
    [selectedJobId],
    { enabled: Boolean(selectedJobId) },
  );

  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState('');
  const [accountId, setAccountId] = useState('');
  const [mappingText, setMappingText] = useState('');
  const [dragActive, setDragActive] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadNotice, setUploadNotice] = useState<Notice | null>(null);

  const [selectedRowId, setSelectedRowId] = useState<string | null>(null);
  const [previewPage, setPreviewPage] = useState(1);
  const [imageFailed, setImageFailed] = useState(false);
  const [editingRowId, setEditingRowId] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [pending, setPending] = useState<Record<string, RowCorrection>>({});
  const [confirmAction, setConfirmAction] = useState<'approve' | 'reject' | null>(null);
  const [rejectReason, setRejectReason] = useState('');
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<Notice | null>(null);
  const [linkTransactionId, setLinkTransactionId] = useState('');
  const [rowError, setRowError] = useState<string | null>(null);

  const jobs = jobsState.data?.items ?? [];
  const job = detailState.data;
  const accounts: Account[] = accountsState.data?.accounts ?? [];
  const rows = job?.rows ?? [];
  const selectedRow = selectedRowId ? rows.find((row) => row.id === selectedRowId) ?? null : null;
  const documentId = job?.document?.id ?? job?.document_id ?? '';
  const pageCount = Math.max(1, job?.document?.page_count ?? 1);
  const isCsv = (job?.document?.kind ?? job?.kind ?? '').toLowerCase() === 'csv';
  const canPreview = Boolean(documentId) && !isCsv && pageCount > 0;
  const fileName = job?.document?.filename ?? job?.filename ?? 'document';
  const showMapping = kind === 'csv' || (file ? file.name.toLowerCase().endsWith('.csv') : false);

  const pendingCount = Object.keys(pending).length;
  const hasActiveJobs = jobs.some((item) => ACTIVE_JOB.has((item.status ?? '').toUpperCase()));
  const detailActive = Boolean(
    job && (ACTIVE_JOB.has((job.status ?? '').toUpperCase()) || job.index_status === 'INDEX_PENDING'),
  );
  const mismatch = (job?.statement?.reconciliation_status ?? '').toLowerCase() === 'mismatch';
  const reviewable = job ? ['REVIEW_REQUIRED', 'RECONCILED'].includes((job.status ?? '').toUpperCase()) : false;

  /* ------------------------------------------------------------ polling */

  const refreshJobs = useCallback(() => {
    api
      .imports()
      .then((response) => {
        if (mounted.current) jobsState.setData(response);
      })
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  usePolling(refreshJobs, 2600, hasActiveJobs);

  const refreshDetail = useCallback(() => {
    if (!selectedJobId) return;
    api
      .importJob(selectedJobId)
      .then((response) => {
        if (mounted.current) detailState.setData(response);
      })
      .catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedJobId]);
  usePolling(refreshDetail, 2600, detailActive);

  /* -------------------------------------------------- auto-select first */

  useEffect(() => {
    if (!selectedJobId && jobs.length > 0) {
      navigate(`documents/${encodeURIComponent(jobs[0]?.id ?? '')}`);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobs.length, selectedJobId]);

  /* -------------------------------------------- reset state per job id */

  useEffect(() => {
    setSelectedRowId(null);
    setPreviewPage(1);
    setImageFailed(false);
    setEditingRowId(null);
    setDraft(null);
    setPending({});
    setConfirmAction(null);
    setRejectReason('');
    setActionNotice(null);
    setRowError(null);
    setActionBusy(null);
    setLinkTransactionId('');
  }, [selectedJobId]);

  useEffect(() => {
    if (selectedRow?.evidence?.page && selectedRow.evidence.page !== previewPage) {
      setPreviewPage(Math.min(Math.max(1, selectedRow.evidence.page), pageCount));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRowId]);

  const categories = useMemo(() => {
    const current = rows.map((row) => row.category).filter((value): value is string => Boolean(value));
    return Array.from(new Set([...KNOWN_CATEGORIES, ...current]));
  }, [rows]);

  /* ------------------------------------------------------------ upload */

  const pickFile = (next: File | null) => {
    setUploadNotice(null);
    if (!next) {
      setFile(null);
      return;
    }
    const problem = validateFile(next);
    if (problem) {
      setFile(null);
      setUploadNotice({ tone: 'danger', title: 'File not accepted', lines: [problem] });
      return;
    }
    setFile(next);
    if (!kind) {
      const ext = next.name.toLowerCase();
      setKind(ext.endsWith('.csv') ? 'csv' : ext.endsWith('.pdf') ? 'statement' : 'receipt');
    }
  };

  const onInputChange = (event: ChangeEvent<HTMLInputElement>) => {
    pickFile(event.target.files?.[0] ?? null);
    event.target.value = '';
  };

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragActive(false);
    if (session.demo_mode) return;
    pickFile(event.dataTransfer.files?.[0] ?? null);
  };

  const handleUpload = async () => {
    if (!file) {
      setUploadNotice({
        tone: 'warning',
        title: 'Choose a file first',
        lines: ['Select or drop a PDF, PNG, JPEG or CSV file.'],
      });
      return;
    }
    const problem = validateFile(file);
    if (problem) {
      setUploadNotice({ tone: 'danger', title: 'File not accepted', lines: [problem] });
      return;
    }
    let mapping: string | undefined;
    if (showMapping && mappingText.trim()) {
      try {
        const parsed: unknown = JSON.parse(mappingText);
        if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
          throw new Error('not an object');
        }
        mapping = JSON.stringify(parsed);
      } catch {
        setUploadNotice({
          tone: 'danger',
          title: 'Mapping must be valid JSON',
          lines: ['Enter a JSON object mapping CSV columns, or leave the field empty for auto-detection.'],
        });
        return;
      }
    }
    const options: UploadOptions = {};
    if (kind) options.kind = kind;
    if (accountId) options.accountId = accountId;
    if (mapping) options.mapping = mapping;
    setUploading(true);
    setUploadNotice(null);
    try {
      const result = await api.uploadImport(file, options);
      if (!mounted.current) return;
      const jobId = result.job_id ?? '';
      setUploadNotice({
        tone: result.created === false ? 'info' : 'success',
        title: result.created === false ? 'This file was already imported' : 'Upload accepted',
        lines: [
          result.created === false
            ? 'The same file was seen before, so the existing import was opened.'
            : 'Extraction and masking run locally. Track progress in the import queue.',
        ],
      });
      setFile(null);
      setMappingText('');
      if (jobId) navigate(`documents/${encodeURIComponent(jobId)}`);
      refreshJobs();
    } catch (error) {
      if (isAbortError(error)) return;
      setUploadNotice({
        tone: 'danger',
        title: 'Upload was not accepted',
        lines: [
          errorText(error),
          ...describeDetails(error instanceof Error && 'details' in error ? (error as { details?: unknown }).details : undefined),
        ],
      });
    } finally {
      if (mounted.current) setUploading(false);
    }
  };

  /* ------------------------------------------------------- row editing */

  const startEdit = (row: ImportRow) => {
    setRowError(null);
    setEditingRowId(row.id);
    setDraft(rowDraft(row));
    setSelectedRowId(row.id);
  };

  const updateDraft = (field: EditableField, value: string) => {
    setDraft((current) => (current ? { ...current, [field]: value } : current));
  };

  const stageCorrection = (row: ImportRow) => {
    if (!draft) return;
    if (!/^\d{4}-\d{2}-\d{2}$/.test(draft.booking_date)) {
      setRowError('Booking date must be a valid date (YYYY-MM-DD).');
      return;
    }
    const minor = parseAmountToMinor(draft.amount);
    if (minor === null) {
      setRowError('Amount must be a decimal number such as -245.80.');
      return;
    }
    if (!/^[A-Z]{3}$/.test(draft.currency.trim().toUpperCase())) {
      setRowError('Currency must be a three-letter code, for example EUR.');
      return;
    }
    const correction: RowCorrection = {
      row_id: row.id,
      booking_date: draft.booking_date,
      amount: (minor / 100).toFixed(2),
      currency: draft.currency.trim().toUpperCase(),
      category: draft.category,
    };
    if (draft.value_date) correction.value_date = draft.value_date;
    if (draft.counterparty.trim()) correction.counterparty = draft.counterparty.trim();
    if (draft.reference.trim()) correction.reference = draft.reference.trim();
    if (draft.external_tx_id.trim()) correction.external_tx_id = draft.external_tx_id.trim();
    if (draft.description.trim()) correction.description = draft.description.trim();
    setPending((current) => ({ ...current, [row.id]: correction }));
    setEditingRowId(null);
    setDraft(null);
    setRowError(null);
  };

  const discardPending = (rowId: string) => {
    setPending((current) => {
      const next = { ...current };
      delete next[rowId];
      return next;
    });
  };

  /* -------------------------------------------------------- job actions */

  const reportActionError = (error: unknown, title: string) => {
    const details =
      error instanceof Error && 'details' in error ? (error as { details?: unknown }).details : undefined;
    setActionNotice({ tone: 'danger', title, lines: [errorText(error), ...describeDetails(details)] });
  };

  const applyAction = async (action: string, payload: ReviewPayload) => {
    if (!job) return;
    setActionBusy(action);
    setActionNotice(null);
    try {
      const updated = await api.reviewImport(job.id, payload);
      if (!mounted.current) return;
      detailState.setData(updated);
      setPending({});
      setEditingRowId(null);
      setDraft(null);
      setConfirmAction(null);
      setRejectReason('');
      const status = (updated.status ?? '').toUpperCase();
      setActionNotice({
        tone: status === 'COMMITTED' ? 'success' : 'info',
        title:
          action === 'correct'
            ? 'Corrections applied'
            : action === 'approve'
              ? 'Import approved and committed'
              : action === 'link'
                ? 'Receipt linked'
                : 'Import rejected',
        lines: [
          action === 'correct'
            ? `Reconciliation was re-evaluated. Current status: ${status || 'unknown'}. Review the reasons and approve when ready.`
            : action === 'approve'
              ? 'The extracted rows are now part of your ledger. Indexing may still be finishing.'
              : action === 'link'
                ? 'The receipt is linked to its ledger transaction.'
                : 'Nothing was posted to the ledger.',
        ],
      });
      refreshJobs();
    } catch (error) {
      if (!isAbortError(error)) reportActionError(error, 'Action could not be completed');
    } finally {
      if (mounted.current) setActionBusy(null);
    }
  };

  const handleRetry = async () => {
    if (!job) return;
    setActionBusy('retry');
    setActionNotice(null);
    try {
      const updated = await api.retryImport(job.id);
      if (!mounted.current) return;
      detailState.setData(updated);
      setActionNotice({
        tone: 'info',
        title: 'Import re-queued',
        lines: ['The job is queued again. This panel will update as the status changes.'],
      });
      refreshJobs();
    } catch (error) {
      if (!isAbortError(error)) reportActionError(error, 'Retry failed');
    } finally {
      if (mounted.current) setActionBusy(null);
    }
  };

  const handleLink = async () => {
    if (!job || !linkTransactionId) return;
    await applyAction('link', { action: 'link', link_transaction_id: linkTransactionId });
  };

  /* ------------------------------------------------------------- render */

  const selectedIndex = selectedRow ? rows.findIndex((row) => row.id === selectedRow.id) : -1;

  return (
    <div className="screen documents-screen">
      <PageIntro
        kicker="Documents · local intake"
        title="Import, reconcile, approve"
        lede="Statements and receipts are extracted, masked and checked on this machine. You see the source page and the evidence before anything reaches your ledger."
        actions={<Badge tone="emerald" dot>Local extraction</Badge>}
      />

      <div className="docs-layout">
        {/* ------------------------------------------------ left column */}
        <div className="docs-side">
          <Panel kicker="Local intake" title="Add a document">
            {session.demo_mode ? (
              <Alert tone="info" title="Uploads are disabled in demo mode">
                <p>This workspace is read-only for imports. Explore existing documents instead.</p>
              </Alert>
            ) : (
              <div id="upload-form" className="stack stack-sm">
                <div
                  className={cx('dropzone', dragActive && 'dragging', file && 'has-file')}
                  onDragEnter={(event) => {
                    event.preventDefault();
                    setDragActive(true);
                  }}
                  onDragOver={(event) => {
                    event.preventDefault();
                    setDragActive(true);
                  }}
                  onDragLeave={(event) => {
                    if (event.currentTarget === event.target) setDragActive(false);
                  }}
                  onDrop={onDrop}
                >
                  <span className="dropzone-icon" aria-hidden="true">
                    <Icon name="upload" size={22} />
                  </span>
                  <p className="dropzone-title">Drop a file here, or choose one</p>
                  <p className="dropzone-hint">
                    PDF, PNG, JPEG or CSV · up to 20 MB. Other formats are not accepted.
                  </p>
                  <Button
                    variant="secondary"
                    size="sm"
                    icon="file"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={uploading}
                  >
                    Browse files
                  </Button>
                  <input
                    id={fileInputId}
                    ref={fileInputRef}
                    className="sr-only"
                    type="file"
                    tabIndex={-1}
                    accept=".pdf,.png,.jpg,.jpeg,.csv,application/pdf,image/png,image/jpeg,text/csv"
                    onChange={onInputChange}
                    disabled={uploading}
                  />
                </div>

                {file ? (
                  <div className="file-chip">
                    <span className="file-chip-icon" aria-hidden="true">
                      <Icon name="file" size={15} />
                    </span>
                    <span className="file-chip-copy">
                      <span className="cell-title">{file.name}</span>
                      <span className="cell-sub">
                        {formatBytes(file.size)} · {extensionOf(file.name).toUpperCase()}
                      </span>
                    </span>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`Remove ${file.name}`}
                      onClick={() => setFile(null)}
                      disabled={uploading}
                    >
                      <Icon name="x" size={15} />
                    </button>
                  </div>
                ) : null}

                <div className="form-grid">
                  <Field label="Document kind" hint="Auto-detected when left on automatic.">
                    <select
                      className="select"
                      value={kind}
                      onChange={(event) => setKind(event.target.value)}
                      disabled={uploading}
                    >
                      <option value="">Auto-detect</option>
                      <option value="statement">Bank statement</option>
                      <option value="csv">CSV export</option>
                      <option value="receipt">Receipt</option>
                    </select>
                  </Field>
                  <Field label="Account" hint="Optional — used to match the statement account.">
                    <select
                      className="select"
                      value={accountId}
                      onChange={(event) => setAccountId(event.target.value)}
                      disabled={uploading || accountsState.loading}
                    >
                      <option value="">Auto-detect</option>
                      {accounts.map((account) => (
                        <option key={account.id} value={account.id}>
                          {account.name ?? account.id}
                          {account.currency ? ` · ${account.currency}` : ''}
                        </option>
                      ))}
                    </select>
                  </Field>
                  {showMapping ? (
                    <Field
                      label="CSV column mapping (optional JSON)"
                      className="span-2"
                      hint='Leave empty for auto-detection. Example: {"date":"Booking date","amount":"Amount"}'
                    >
                      <textarea
                        className="textarea mono"
                        rows={3}
                        spellCheck={false}
                        value={mappingText}
                        onChange={(event) => setMappingText(event.target.value)}
                        disabled={uploading}
                        placeholder='{"date": "Booking date", "amount": "Amount"}'
                      />
                    </Field>
                  ) : null}
                </div>

                {uploadNotice ? (
                  <Alert tone={uploadNotice.tone} title={uploadNotice.title}>
                    {uploadNotice.lines.filter(Boolean).map((line, index) => (
                      <p key={index}>{line}</p>
                    ))}
                  </Alert>
                ) : null}

                <Button
                  variant="primary"
                  icon="upload"
                  onClick={handleUpload}
                  loading={uploading}
                  disabled={!file || uploading}
                  block
                >
                  {uploading ? 'Uploading…' : 'Upload & extract'}
                </Button>
                <p className="inline-note">
                  Files stay on this machine. Preview images and masked snippets are served locally by the API.
                </p>
              </div>
            )}
          </Panel>

          <Panel
            kicker="Queue"
            title="Import jobs"
            subtitle="Newest first. Active jobs refresh automatically."
            actions={
              <Button
                variant="quiet"
                size="sm"
                icon="refresh"
                onClick={() => {
                  jobsState.reload();
                  if (selectedJobId) detailState.reload();
                }}
                aria-label="Refresh import list"
              >
                Refresh
              </Button>
            }
          >
            {jobsState.loading && !jobsState.data ? (
              <LoadingBlock label="Loading imports…" lines={4} />
            ) : jobsState.error ? (
              <ErrorState error={jobsState.error} onRetry={jobsState.reload} compact title="Could not load imports" />
            ) : jobs.length === 0 ? (
              <EmptyState icon="documents" title="No imports yet" compact>
                <p>Upload a bank statement, CSV export or receipt to start the local intake.</p>
              </EmptyState>
            ) : (
              <ul className="doc-list">
                {jobs.map((item) => {
                  const active = item.id === selectedJobId;
                  return (
                    <li key={item.id}>
                      <a
                        className={cx('doc-item', active && 'active')}
                        href={`#/documents/${encodeURIComponent(item.id)}`}
                        aria-current={active ? 'true' : undefined}
                      >
                        <span className="doc-item-icon" aria-hidden="true">
                          <Icon
                            name={item.kind === 'receipt' ? 'receipt' : item.kind === 'csv' ? 'file' : 'documents'}
                            size={17}
                          />
                        </span>
                        <span className="doc-item-copy">
                          <span className="doc-item-name">{item.filename ?? item.id}</span>
                          <span className="doc-item-meta">
                            {formatDateTime(item.updated_at ?? item.created_at)}
                            {item.kind ? ` · ${item.kind}` : ''}
                          </span>
                          {item.error_code ? <span className="doc-item-error">{item.error_code}</span> : null}
                        </span>
                        <span className="doc-item-status">
                          <StatusBadge kind="import" value={item.status} />
                        </span>
                      </a>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
        </div>

        {/* ----------------------------------------------- detail column */}
        <div className="docs-main">
          {!selectedJobId ? (
            <Panel>
              <EmptyState icon="documents" title="Select an import to inspect it">
                <p>Job details, reconciliation, source preview and editable rows appear here.</p>
              </EmptyState>
            </Panel>
          ) : detailState.error && !detailState.data ? (
            <Panel>
              <ErrorState error={detailState.error} onRetry={detailState.reload} title="Could not load this import" />
            </Panel>
          ) : !job ? (
            <Panel>
              <LoadingBlock label="Loading import details…" lines={8} />
            </Panel>
          ) : (
            <>
              <Panel
                kicker={`Import · ${job.id}`}
                title={fileName}
                subtitle={
                  <>
                    {job.document?.mime_type ?? job.kind ?? 'document'}
                    {job.document?.size_bytes !== undefined ? ` · ${formatBytes(job.document.size_bytes)}` : ''}
                    {job.created_at ? ` · uploaded ${formatDateTime(job.created_at)}` : ''}
                  </>
                }
                actions={
                  <>
                    <StatusBadge kind="import" value={job.status} />
                    <StatusBadge kind="index" value={job.index_status} />
                    {job.document?.id ? (
                      <a className="btn ghost sm" href={api.documentFileUrl(job.document.id)} download>
                        <Icon name="file" size={14} />
                        <span>Original file</span>
                      </a>
                    ) : null}
                    {['FAILED', 'REJECTED'].includes((job.status ?? '').toUpperCase()) ? (
                      <Button size="sm" icon="refresh" onClick={handleRetry} loading={actionBusy === 'retry'}>
                        Retry import
                      </Button>
                    ) : null}
                  </>
                }
              >
                <div className="stack">
                  {job.error_code || job.error_message ? (
                    <Alert tone="danger" title={`Import error · ${job.error_code ?? 'FAILED'}`}>
                      <p>{job.error_message ?? 'The local pipeline could not finish this import.'}</p>
                    </Alert>
                  ) : null}
                  {job.status === 'FAILED' ? (
                    <Alert tone="info" title="Retry is available">
                      <p>
                        A failed job can be re-queued. Original files are untouched; no rows were posted to your
                        ledger.
                      </p>
                    </Alert>
                  ) : null}
                  {actionNotice ? (
                    <Alert tone={actionNotice.tone} title={actionNotice.title}>
                      {actionNotice.lines.filter(Boolean).map((line, index) => (
                        <p key={index}>{line}</p>
                      ))}
                    </Alert>
                  ) : null}

                  <KeyValueGrid
                    columns={3}
                    items={[
                      { label: 'Document kind', value: job.document?.kind ?? job.kind ?? '—' },
                      { label: 'Template', value: job.document?.template ?? job.statement?.template ?? '—' },
                      { label: 'Pages', value: job.document?.page_count ?? '—' },
                      {
                        label: 'Extraction confidence',
                        value:
                          typeof job.document?.confidence === 'number'
                            ? formatRatioPct(job.document.confidence)
                            : '—',
                      },
                      {
                        label: 'SHA-256',
                        value: job.document?.sha256 ? (
                          <code className="hash" title={job.document.sha256}>
                            {shortHash(job.document.sha256, 12, 6)}
                          </code>
                        ) : (
                          '—'
                        ),
                      },
                      {
                        label: 'Index status',
                        value: job.index_status ? (
                          <StatusBadge kind="index" value={job.index_status} />
                        ) : (
                          'Not reported'
                        ),
                      },
                    ]}
                  />

                  {(job.review_reasons ?? []).length > 0 ? (
                    <Alert tone="warning" title="Review reasons">
                      <ul className="plain-list">
                        {(job.review_reasons ?? []).map((reason, index) => (
                          <li key={`${reason.code ?? 'reason'}-${index}`}>
                            <strong className="mono">{reason.code ?? 'REVIEW'}</strong>
                            {reason.field ? <span className="muted"> · {reason.field}</span> : null}
                            {reason.message ? <> — {reason.message}</> : null}
                          </li>
                        ))}
                      </ul>
                    </Alert>
                  ) : null}

                  {job.statement ? (
                    <div className="recon-panel">
                      <div className="recon-head">
                        <div>
                          <p className="eyebrow">Reconciliation</p>
                          <p className="recon-title">
                            {job.statement.template ?? 'Statement'}
                            {job.statement.account_ref_masked ? (
                              <span className="mono"> · {job.statement.account_ref_masked}</span>
                            ) : null}
                          </p>
                        </div>
                        <StatusBadge kind="reconciliation" value={job.statement.reconciliation_status} />
                      </div>
                      <KeyValueGrid
                        columns={4}
                        items={[
                          {
                            label: 'Period',
                            value:
                              job.statement.period_start || job.statement.period_end
                                ? `${formatDate(job.statement.period_start)} → ${formatDate(job.statement.period_end)}`
                                : '—',
                          },
                          {
                            label: 'Opening balance',
                            value: formatMoney(
                              job.statement.opening_balance_minor,
                              job.statement.currency ?? 'EUR',
                            ),
                            mono: true,
                          },
                          {
                            label: 'Closing (stated)',
                            value: formatMoney(
                              job.statement.closing_balance_minor,
                              job.statement.currency ?? 'EUR',
                            ),
                            mono: true,
                          },
                          {
                            label: 'Closing (computed)',
                            value: formatMoney(
                              job.statement.computed_closing_balance_minor,
                              job.statement.currency ?? 'EUR',
                            ),
                            mono: true,
                            hint:
                              typeof job.statement.closing_balance_minor === 'number' &&
                              typeof job.statement.computed_closing_balance_minor === 'number'
                                ? `Difference ${formatMoney(
                                    job.statement.closing_balance_minor -
                                      job.statement.computed_closing_balance_minor,
                                    job.statement.currency ?? 'EUR',
                                  )}`
                                : undefined,
                          },
                          { label: 'Rows extracted', value: job.statement.rows_count ?? rows.length },
                          {
                            label: 'Statement confidence',
                            value:
                              typeof job.statement.confidence === 'number'
                                ? formatRatioPct(job.statement.confidence)
                                : '—',
                          },
                          {
                            label: 'Auto-commit',
                            value:
                              job.auto_commit === undefined
                                ? 'Not reported'
                                : job.auto_commit
                                  ? 'Enabled'
                                  : 'Disabled',
                          },
                          {
                            label: 'Committed rows',
                            value:
                              typeof job.transactions_committed?.length === 'number'
                                ? `${job.transactions_committed.length} posted`
                                : 'None',
                          },
                        ]}
                      />
                      {mismatch ? (
                        <p className="recon-hint">
                          The computed closing balance does not match the statement. Correct the suspect row(s) below
                          and apply corrections; the import can be approved once reconciliation is clean.
                        </p>
                      ) : null}
                    </div>
                  ) : null}

                  {job.receipt ? (
                    <div className="recon-panel">
                      <div className="recon-head">
                        <div>
                          <p className="eyebrow">Receipt</p>
                          <p className="recon-title">{job.receipt.merchant ?? 'Receipt details'}</p>
                        </div>
                        <StatusBadge kind="import" value={job.status} />
                      </div>
                      <KeyValueGrid
                        columns={4}
                        items={[
                          { label: 'Date', value: formatDate(job.receipt.date) },
                          {
                            label: 'Total',
                            value: formatMoney(job.receipt.total_minor, job.receipt.currency ?? 'EUR'),
                            mono: true,
                          },
                          { label: 'Reference', value: job.receipt.reference ?? '—' },
                          { label: 'Currency', value: job.receipt.currency ?? '—' },
                        ]}
                      />
                      <p className="recon-hint">
                        {job.receipt.linked_transaction_id
                          ? `Linked to transaction ${job.receipt.linked_transaction_id}.`
                          : `${job.receipt.matched_transaction_ids?.length ?? 0} possible matching transaction(s) found locally.`}
                      </p>
                      {!job.receipt.linked_transaction_id && reviewable ? (
                        <div className="link-row">
                          <Field
                            label="Link to ledger transaction"
                            hint="Only locally stored transactions can be chosen."
                          >
                            {job.receipt.matched_transaction_ids &&
                            job.receipt.matched_transaction_ids.length > 0 ? (
                              <select
                                className="select"
                                value={linkTransactionId}
                                onChange={(event) => setLinkTransactionId(event.target.value)}
                              >
                                <option value="">Choose a matched transaction…</option>
                                {job.receipt.matched_transaction_ids.map((id) => (
                                  <option key={id} value={id}>
                                    {id}
                                  </option>
                                ))}
                              </select>
                            ) : (
                              <input
                                className="input mono"
                                value={linkTransactionId}
                                onChange={(event) => setLinkTransactionId(event.target.value.trim())}
                                placeholder="Transaction id"
                              />
                            )}
                          </Field>
                          <Button
                            variant="secondary"
                            icon="link"
                            onClick={handleLink}
                            loading={actionBusy === 'link'}
                            disabled={!linkTransactionId || actionBusy !== null}
                          >
                            Link receipt
                          </Button>
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              </Panel>

              {/* --------------------------------- source + evidence */}
              {(job.rows?.length ?? 0) > 0 || job.receipt ? (
                <Panel
                  kicker="Source & evidence"
                  title="See where each number comes from"
                  subtitle="Preview and snippets come from the local API. Identifiers are masked; raw source text is only revealed locally on request."
                  actions={
                    canPreview && pageCount > 1 ? (
                      <div className="pager">
                        <Button
                          variant="secondary"
                          size="sm"
                          icon="chevronLeft"
                          onClick={() => {
                            setImageFailed(false);
                            setPreviewPage((page) => Math.max(1, page - 1));
                          }}
                          disabled={previewPage <= 1}
                          aria-label="Previous page"
                        />
                        <span className="pager-label">
                          Page {previewPage} of {pageCount}
                        </span>
                        <Button
                          variant="secondary"
                          size="sm"
                          icon="chevronRight"
                          onClick={() => {
                            setImageFailed(false);
                            setPreviewPage((page) => Math.min(pageCount, page + 1));
                          }}
                          disabled={previewPage >= pageCount}
                          aria-label="Next page"
                        />
                      </div>
                    ) : undefined
                  }
                >
                  <div className="doc-source-grid">
                    <div className="source-pane">
                      <div className="source-pane-head">
                        <p className="subheading">Source preview</p>
                        {selectedRow?.evidence?.page ? (
                          <Badge tone="neutral">Row evidence · page {selectedRow.evidence.page}</Badge>
                        ) : null}
                      </div>
                      {canPreview ? (
                        imageFailed ? (
                          <div className="source-fallback" role="status">
                            <Icon name="file" size={22} />
                            <p>The page preview could not be rendered by the local API.</p>
                            <p className="muted small">Row evidence is still available beside this panel.</p>
                          </div>
                        ) : (
                          <figure className="source-figure">
                            <img
                              key={`${documentId}-${previewPage}`}
                              src={api.documentPageUrl(documentId, previewPage)}
                              alt={`Preview of ${fileName}, page ${previewPage} of ${pageCount}`}
                              className="source-image"
                              loading="lazy"
                              onError={() => setImageFailed(true)}
                            />
                            <figcaption>
                              {fileName} · page {previewPage}
                              {isCsv ? '' : ' · rendered locally'}
                            </figcaption>
                          </figure>
                        )
                      ) : (
                        <div className="source-fallback" role="status">
                          <Icon name="file" size={22} />
                          <p>
                            {isCsv
                              ? 'CSV imports have no page image.'
                              : 'No page preview is available for this document.'}
                          </p>
                          <p className="muted small">Row-level evidence remains the source of truth below.</p>
                        </div>
                      )}
                    </div>
                    <div className="evidence-pane" aria-live="polite">
                      <p className="subheading">Evidence</p>
                      {selectedRow ? (
                        <div className="stack stack-sm">
                          <div className="row spread">
                            <span className="cell-title">
                              Row {(selectedRow.row_index ?? selectedIndex) + 1} ·{' '}
                              {selectedRow.counterparty ?? selectedRow.description ?? 'Transaction'}
                            </span>
                            {selectedIndex >= 0 ? <Badge tone="neutral">#{selectedIndex + 1}</Badge> : null}
                          </div>
                          <p className="evidence-snippet">
                            {selectedRow.evidence?.masked_snippet ??
                              selectedRow.evidence?.snippet ??
                              'No evidence snippet was returned for this row.'}
                          </p>
                          <div className="evidence-meta">
                            <Badge tone="neutral">page {selectedRow.evidence?.page ?? '—'}</Badge>
                            {typeof selectedRow.confidence === 'number' ? (
                              <Badge tone="emerald">confidence {Math.round(selectedRow.confidence * 100)}%</Badge>
                            ) : null}
                            {selectedRow.evidence?.text_span_start !== undefined &&
                            selectedRow.evidence?.text_span_end !== undefined ? (
                              <span className="muted small">
                                span {selectedRow.evidence.text_span_start}–{selectedRow.evidence.text_span_end}
                              </span>
                            ) : null}
                          </div>
                          {selectedRow.evidence?.snippet &&
                          selectedRow.evidence?.snippet !== selectedRow.evidence?.masked_snippet ? (
                            <details className="evidence-raw">
                              <summary>Show extracted source text (local view only)</summary>
                              <p className="evidence-snippet raw">{selectedRow.evidence.snippet}</p>
                            </details>
                          ) : null}
                        </div>
                      ) : (
                        <p className="inline-note">
                          Select <strong>Evidence</strong> on any row below to see its masked snippet beside the
                          source page.
                        </p>
                      )}
                    </div>
                  </div>
                </Panel>
              ) : null}

              {/* ------------------------------------------------ rows */}
              {(job.rows?.length ?? 0) > 0 ? (
                <Panel
                  kicker="Extraction"
                  title="Extracted rows"
                  subtitle="Edit a row to stage a correction. Corrections are re-evaluated locally and never commit on their own."
                  actions={
                    <>
                      {pendingCount > 0 ? <Badge tone="gold">{pendingCount} staged</Badge> : null}
                      <Button
                        variant="secondary"
                        size="sm"
                        icon="check"
                        onClick={() =>
                          applyAction('correct', {
                            action: 'correct',
                            corrections: Object.values(pending),
                            reason: 'Corrected in review UI',
                          })
                        }
                        loading={actionBusy === 'correct'}
                        disabled={pendingCount === 0 || actionBusy !== null || !reviewable}
                      >
                        Apply corrections
                      </Button>
                    </>
                  }
                >
                  {job.status === 'COMMITTED' ? (
                    <Alert tone="success" title="Approved and committed">
                      <p>
                        These rows are now in the ledger
                        {(job.transactions_committed?.length ?? 0) > 0
                          ? ` (${job.transactions_committed?.length} transactions posted)`
                          : ''}
                        . The table is read-only.
                      </p>
                    </Alert>
                  ) : null}
                  <div className="table-wrap rows-wrap">
                    <table className="data-table doc-rows-table">
                      <caption className="sr-only">Extracted statement rows</caption>
                      <thead>
                        <tr>
                          <th scope="col">#</th>
                          <th scope="col">Date</th>
                          <th scope="col">Counterparty / description</th>
                          <th scope="col">Category</th>
                          <th scope="col" className="num">
                            Amount
                          </th>
                          <th scope="col">Confidence</th>
                          <th scope="col">Status</th>
                          <th scope="col">
                            <span className="sr-only">Actions</span>
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {rows.map((row, index) => {
                          const isSelected = row.id === selectedRowId;
                          const isEditing = row.id === editingRowId;
                          const staged = Boolean(pending[row.id]);
                          const amount = row.amount_minor ?? 0;
                          return (
                            <FragmentRow
                              key={row.id}
                              row={row}
                              index={index}
                              isSelected={isSelected}
                              isEditing={isEditing}
                              staged={staged}
                              amount={amount}
                              currency={row.currency ?? 'EUR'}
                              categories={categories}
                              draft={isEditing ? draft : null}
                              rowError={isEditing ? rowError : null}
                              noActions={!reviewable}
                              busy={actionBusy !== null}
                              onSelect={() => setSelectedRowId(isSelected ? null : row.id)}
                              onEdit={() => startEdit(row)}
                              onDraft={updateDraft}
                              onStage={() => stageCorrection(row)}
                              onCancel={() => {
                                setEditingRowId(null);
                                setDraft(null);
                                setRowError(null);
                              }}
                              onDiscard={() => discardPending(row.id)}
                            />
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                  <p className="inline-note">
                    {rows.length} row{rows.length === 1 ? '' : 's'}. Identifiers are masked by the local pipeline
                    before they reach this screen.
                  </p>
                </Panel>
              ) : null}

              {/* -------------------------------------------- decisions */}
              {reviewable || confirmAction ? (
                <Panel
                  kicker="Decision"
                  title="Approve, correct or reject"
                  subtitle="Approval posts the extracted rows to your local ledger."
                >
                  {confirmAction === 'approve' ? (
                    <div className="confirm-box">
                      <Alert tone="warning" title="Post these rows to your ledger?">
                        <p>
                          Approving commits {rows.length} row{rows.length === 1 ? '' : 's'} for {fileName}. This is a
                          ledger write; correct the rows first if anything looks wrong.
                        </p>
                      </Alert>
                      <div className="btn-row">
                        <Button
                          variant="primary"
                          icon="checkCircle"
                          onClick={() =>
                            applyAction('approve', { action: 'approve', reason: 'Approved in review UI' })
                          }
                          loading={actionBusy === 'approve'}
                          disabled={actionBusy !== null}
                        >
                          Confirm approval
                        </Button>
                        <Button
                          variant="ghost"
                          onClick={() => setConfirmAction(null)}
                          disabled={actionBusy !== null}
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : confirmAction === 'reject' ? (
                    <div className="confirm-box">
                      <Field label="Reason for rejecting (optional)" hint="Recorded in the audit trail.">
                        <input
                          className="input"
                          value={rejectReason}
                          onChange={(event) => setRejectReason(event.target.value)}
                          placeholder="For example: duplicate upload"
                          disabled={actionBusy !== null}
                        />
                      </Field>
                      <div className="btn-row">
                        <Button
                          variant="danger"
                          icon="x"
                          onClick={() =>
                            applyAction('reject', {
                              action: 'reject',
                              reason: rejectReason.trim() || 'Rejected in review UI',
                            })
                          }
                          loading={actionBusy === 'reject'}
                          disabled={actionBusy !== null}
                        >
                          Confirm rejection
                        </Button>
                        <Button
                          variant="ghost"
                          onClick={() => setConfirmAction(null)}
                          disabled={actionBusy !== null}
                        >
                          Cancel
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="stack stack-sm">
                      <div className="row">
                        <Button
                          variant="primary"
                          icon="checkCircle"
                          onClick={() => setConfirmAction('approve')}
                          disabled={
                            !['REVIEW_REQUIRED', 'RECONCILED'].includes((job.status ?? '').toUpperCase()) ||
                            actionBusy !== null ||
                            pendingCount > 0
                          }
                          title={
                            pendingCount > 0
                              ? 'Apply or discard staged corrections first.'
                              : mismatch
                                ? 'Reconciliation is mismatched; approval will be refused until it is resolved.'
                                : undefined
                          }
                        >
                          Approve &amp; commit
                        </Button>
                        <Button
                          variant="danger"
                          icon="x"
                          onClick={() => setConfirmAction('reject')}
                          disabled={
                            ['REJECTED', 'COMMITTED'].includes((job.status ?? '').toUpperCase()) ||
                            actionBusy !== null
                          }
                        >
                          Reject import
                        </Button>
                        {mismatch ? (
                          <span className="inline-note">
                            Reconciliation is mismatched — correct the rows and apply corrections first.
                          </span>
                        ) : pendingCount > 0 ? (
                          <span className="inline-note">Apply staged corrections before approving.</span>
                        ) : null}
                      </div>
                      <p className="inline-note">
                        Correct = re-evaluate only. Approve = post to the ledger. Reject = post nothing.
                      </p>
                    </div>
                  )}
                </Panel>
              ) : null}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------- editable row */

interface FragmentRowProps {
  row: ImportRow;
  index: number;
  isSelected: boolean;
  isEditing: boolean;
  staged: boolean;
  amount: number;
  currency: string;
  categories: string[];
  draft: Draft | null;
  rowError: string | null;
  noActions: boolean;
  busy: boolean;
  onSelect: () => void;
  onEdit: () => void;
  onDraft: (field: EditableField, value: string) => void;
  onStage: () => void;
  onCancel: () => void;
  onDiscard: () => void;
}

function FragmentRow(props: FragmentRowProps) {
  const { row, index, isSelected, isEditing, staged, categories, draft, rowError, noActions, busy } = props;
  const label = row.counterparty ?? row.description ?? `row ${index + 1}`;
  return (
    <>
      <tr className={cx(isSelected && 'selected', staged && 'staged')}>
        <td className="mono">{row.row_index !== undefined ? row.row_index + 1 : index + 1}</td>
        <td className="nowrap">{row.booking_date ? formatDate(row.booking_date) : '—'}</td>
        <td>
          <span className="cell-title">{row.counterparty ?? row.description ?? '—'}</span>
          <span className="cell-sub">
            {[row.description, row.reference].filter(Boolean).slice(0, 2).join(' · ') || 'No reference'}
          </span>
        </td>
        <td>
          <Badge tone="neutral">{row.category_label ?? row.category ?? 'uncategorised'}</Badge>
          {staged ? (
            <span className="cell-sub">
              <span className="text-gold">correction staged</span>
            </span>
          ) : null}
        </td>
        <td className={cx('num', 'mono', props.amount < 0 ? 'amount-out' : 'amount-in')}>
          {formatMoney(props.amount, props.currency)}
        </td>
        <td className="nowrap">
          {typeof row.confidence === 'number' ? `${Math.round(row.confidence * 100)}%` : '—'}
        </td>
        <td>
          <StatusBadge kind="generic" value={row.status ?? 'candidate'} dot={false} />
        </td>
        <td>
          <div className="row-actions">
            <Button
              variant="quiet"
              size="sm"
              onClick={props.onSelect}
              aria-pressed={isSelected}
              aria-label={`View evidence for ${label}`}
              icon="eye"
            >
              Evidence
            </Button>
            {!noActions ? (
              <>
                <Button
                  variant="quiet"
                  size="sm"
                  onClick={props.onEdit}
                  aria-label={`Edit ${label}`}
                  icon="edit"
                  disabled={busy || isEditing}
                >
                  Edit
                </Button>
                {staged ? (
                  <Button
                    variant="quiet"
                    size="sm"
                    onClick={props.onDiscard}
                    aria-label={`Discard staged correction for ${label}`}
                    icon="x"
                    disabled={busy}
                  />
                ) : null}
              </>
            ) : null}
          </div>
        </td>
      </tr>
      {isEditing && draft ? (
        <tr className="row-editor">
          <td colSpan={8}>
            <div className="row-editor-inner">
              <p className="subheading">Correcting row {index + 1}</p>
              <div className="form-grid">
                <Field label="Booking date">
                  <input
                    className="input"
                    type="date"
                    value={draft.booking_date}
                    onChange={(event) => props.onDraft('booking_date', event.target.value)}
                    aria-label={`Booking date for row ${index + 1}`}
                  />
                </Field>
                <Field label="Value date">
                  <input
                    className="input"
                    type="date"
                    value={draft.value_date}
                    onChange={(event) => props.onDraft('value_date', event.target.value)}
                    aria-label={`Value date for row ${index + 1}`}
                  />
                </Field>
                <Field label="Amount" hint="Decimal, e.g. -245.80">
                  <input
                    className="input mono"
                    inputMode="decimal"
                    value={draft.amount}
                    onChange={(event) => props.onDraft('amount', event.target.value)}
                    aria-label={`Amount for row ${index + 1}`}
                    aria-invalid={rowError ? true : undefined}
                  />
                </Field>
                <Field label="Currency">
                  <input
                    className="input"
                    maxLength={3}
                    value={draft.currency}
                    onChange={(event) => props.onDraft('currency', event.target.value.toUpperCase())}
                    aria-label={`Currency for row ${index + 1}`}
                  />
                </Field>
                <Field label="Counterparty">
                  <input
                    className="input"
                    value={draft.counterparty}
                    onChange={(event) => props.onDraft('counterparty', event.target.value)}
                    aria-label={`Counterparty for row ${index + 1}`}
                  />
                </Field>
                <Field label="Category">
                  <select
                    className="select"
                    value={draft.category}
                    onChange={(event) => props.onDraft('category', event.target.value)}
                    aria-label={`Category for row ${index + 1}`}
                  >
                    {categories.map((category) => (
                      <option key={category} value={category}>
                        {category}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Reference">
                  <input
                    className="input"
                    value={draft.reference}
                    onChange={(event) => props.onDraft('reference', event.target.value)}
                    aria-label={`Reference for row ${index + 1}`}
                  />
                </Field>
                <Field label="External transaction id">
                  <input
                    className="input mono"
                    value={draft.external_tx_id}
                    onChange={(event) => props.onDraft('external_tx_id', event.target.value)}
                    aria-label={`External transaction id for row ${index + 1}`}
                  />
                </Field>
                <Field label="Description" className="span-2">
                  <input
                    className="input"
                    value={draft.description}
                    onChange={(event) => props.onDraft('description', event.target.value)}
                    aria-label={`Description for row ${index + 1}`}
                  />
                </Field>
              </div>
              {rowError ? (
                <Alert tone="danger" title="Check this correction">
                  <p>{rowError}</p>
                </Alert>
              ) : null}
              <div className="btn-row">
                <Button variant="primary" size="sm" icon="check" onClick={props.onStage} disabled={busy}>
                  Stage correction
                </Button>
                <Button variant="ghost" size="sm" onClick={props.onCancel} disabled={busy}>
                  Cancel
                </Button>
                <span className="inline-note">
                  Staged corrections are sent only when you choose “Apply corrections”.
                </span>
              </div>
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}
