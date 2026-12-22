/**
 * Types mirroring docs/api-contract.md. Fields are intentionally forgiving:
 * the API is allowed to add keys, and the UI must render usefully even when a
 * newer/older backend omits optional pieces. No type here performs I/O.
 */

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type JsonObject = { [key: string]: Json };
export type UnknownRecord = Record<string, unknown>;

/* ------------------------------------------------------------------ errors */

export interface ApiErrorBody {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
}

/* --------------------------------------------------------------- auth / env */

export interface WorkspaceInfo {
  id?: string;
  name?: string;
  base_currency?: string;
  risk_profile?: string;
  synthetic_data?: boolean;
  is_demo?: boolean;
}

export interface SessionInfo {
  authenticated: boolean;
  user?: { username?: string; actor?: string };
  workspace?: WorkspaceInfo;
  profile?: string;
  mode?: string;
  effective_mode?: string;
  hybrid_enabled?: boolean;
  live_cloud_enabled?: boolean;
  cloud_provider?: string;
  provider_label?: string;
  demo_mode?: boolean;
  csrf_token?: string;
  warnings?: string[];
  restrictions?: string[];
}

/* -------------------------------------------------------------- money / core */

export interface MoneyValue {
  amount_minor?: number;
  formatted?: string;
  currency?: string;
  stale?: boolean;
}

export interface Reason {
  code?: string;
  message?: string;
  field?: string | null;
  [key: string]: unknown;
}

export interface DataFreshness {
  fx_latest_date?: string | null;
  fx_stale?: boolean;
  market_snapshot_date?: string | null;
  market_stale?: boolean;
  last_import_at?: string | null;
  recurring_last_seen?: string | null;
  [key: string]: unknown;
}

/* ----------------------------------------------------------- accounts / ledger */

export interface Account {
  id: string;
  name?: string;
  kind?: string;
  subtype?: string;
  currency?: string;
  institution?: string;
  asset_class?: string;
  is_liability?: boolean;
  identifier_masked?: string;
  balance_minor?: number;
  balance_base_minor?: number;
  balance_display_minor?: number;
  fx_rate?: string;
  fx_date?: string;
  fx_stale?: boolean;
  [key: string]: unknown;
}

export interface AccountTotals {
  assets_minor?: number;
  liabilities_minor?: number;
  net_worth_minor?: number;
  base_currency?: string;
  as_of?: string;
  stale?: boolean;
  warnings?: string[];
}

export interface AccountsResponse {
  accounts?: Account[];
  totals?: AccountTotals;
}

export interface TransactionItem {
  id: string;
  account_id?: string;
  account_name?: string;
  booking_date?: string;
  value_date?: string;
  amount_minor?: number;
  currency?: string;
  amount_formatted?: string;
  category?: string;
  category_label?: string;
  counterparty_name?: string;
  reference?: string;
  description?: string;
  external_tx_id?: string;
  source_kind?: string;
  document_id?: string;
  evidence_count?: number;
  category_source?: string;
  category_confidence?: number;
  revision?: number;
  transfer_group_id?: string | null;
  [key: string]: unknown;
}

export interface TransactionsResponse {
  items?: TransactionItem[];
  total?: number;
  limit?: number;
  offset?: number;
}

/* ------------------------------------------------------------------- overview */

export interface CashflowMonth {
  month: string;
  income_minor?: number;
  expenses_minor?: number;
  net_minor?: number;
}

export interface AllocationSlice {
  asset_class?: string;
  value_minor?: number;
  share_pct?: number;
  [key: string]: unknown;
}

export interface RecurringItem {
  merchant_key?: string;
  display_name?: string;
  category?: string;
  cadence?: string;
  average_amount_minor?: number;
  currency?: string;
  occurrence_count?: number;
  confidence?: number;
  status?: string;
  next_expected_date?: string | null;
  [key: string]: unknown;
}

export interface Goal {
  goal_id: string;
  name?: string;
  target_amount_minor?: number;
  currency?: string;
  target_date?: string;
  current_saved_minor?: number;
  monthly_contribution_minor?: number;
  share?: number;
  required_monthly_minor?: number;
  [key: string]: unknown;
}

export interface GoalsResponse {
  goals?: Goal[];
  items?: Goal[];
  [key: string]: unknown;
}

export interface OverviewResponse {
  as_of?: string;
  base_currency?: string;
  synthetic_data?: boolean;
  net_worth?: MoneyValue;
  assets?: MoneyValue;
  liabilities?: MoneyValue;
  liquid_funds?: MoneyValue;
  monthly_income?: MoneyValue;
  monthly_expenses?: MoneyValue;
  monthly_net_savings?: MoneyValue;
  savings_rate_pct?: number | null;
  liquidity_runway_months?: number | null;
  liquidity_runway_band?: string;
  cashflow?: CashflowMonth[];
  asset_allocation?: AllocationSlice[];
  accounts?: Account[];
  recurring?: RecurringItem[];
  goals?: Goal[];
  data_freshness?: DataFreshness;
  warnings?: string[];
}

/* -------------------------------------------------------------- imports / docs */

export interface DocumentMeta {
  id?: string;
  filename?: string;
  mime_type?: string;
  size_bytes?: number;
  sha256?: string;
  kind?: string;
  template?: string | null;
  page_count?: number;
  confidence?: number | null;
  status?: string;
  source_url?: string;
  [key: string]: unknown;
}

export interface StatementInfo {
  template?: string;
  account_ref_masked?: string;
  account_id?: string;
  currency?: string;
  period_start?: string;
  period_end?: string;
  opening_balance_minor?: number;
  closing_balance_minor?: number;
  balance_sign?: number;
  rows_count?: number;
  reconciliation_status?: string;
  confidence?: number;
  computed_closing_balance_minor?: number;
  [key: string]: unknown;
}

export interface RowEvidence {
  page?: number;
  snippet?: string;
  masked_snippet?: string;
  text_span_start?: number;
  text_span_end?: number;
  [key: string]: unknown;
}

export interface ImportRow {
  id: string;
  row_index?: number;
  booking_date?: string;
  value_date?: string;
  amount_minor?: number;
  amount_formatted?: string;
  currency?: string;
  counterparty?: string;
  reference?: string;
  external_tx_id?: string;
  description?: string;
  category?: string;
  category_label?: string;
  category_confidence?: number;
  confidence?: number;
  status?: string;
  revision?: number;
  fingerprint?: string;
  evidence?: RowEvidence | null;
  [key: string]: unknown;
}

export interface ReceiptInfo {
  merchant?: string;
  date?: string;
  total_minor?: number;
  currency?: string;
  reference?: string;
  matched_transaction_ids?: string[];
  linked_transaction_id?: string | null;
  [key: string]: unknown;
}

export interface ImportJobSummary {
  id: string;
  document_id?: string;
  filename?: string;
  kind?: string;
  status?: string;
  created_at?: string;
  updated_at?: string;
  error_code?: string | null;
  review_reasons?: Reason[];
  [key: string]: unknown;
}

export interface ImportListResponse {
  items?: ImportJobSummary[];
  count?: number;
}

export interface ImportJobDetail extends ImportJobSummary {
  error_message?: string | null;
  auto_commit?: boolean;
  review_reasons?: Reason[];
  document?: DocumentMeta | null;
  statement?: StatementInfo | null;
  rows?: ImportRow[];
  receipt?: ReceiptInfo | null;
  transactions_committed?: string[];
  index_status?: string;
  result?: UnknownRecord;
  [key: string]: unknown;
}

export interface ImportUploadResponse {
  job_id?: string;
  document_id?: string;
  status?: string;
  created?: boolean;
  status_url?: string;
}

export interface RowCorrection {
  row_id: string;
  booking_date?: string;
  value_date?: string;
  amount?: string;
  amount_minor?: number;
  currency?: string;
  counterparty?: string;
  reference?: string;
  description?: string;
  category?: string;
  external_tx_id?: string;
}

export interface ReviewPayload {
  action: 'approve' | 'correct' | 'reject' | 'link';
  reason?: string;
  corrections?: RowCorrection[];
  account_id?: string;
  opening_balance?: string;
  closing_balance?: string;
  link_transaction_id?: string;
}

export interface UploadOptions {
  kind?: string;
  accountId?: string;
  mapping?: string;
  autoCommit?: boolean;
  idempotencyKey?: string;
}

/* --------------------------------------------------------------------- advice */

export interface IntentParam {
  name: string;
  type?: string;
  required?: boolean;
  default?: Json;
  enum?: Json[];
  label?: string;
  description?: string;
  minimum?: number;
  maximum?: number;
  [key: string]: unknown;
}

export interface AdviceIntent {
  id: string;
  label?: string;
  description?: string;
  params?: IntentParam[];
  modes?: string[];
  [key: string]: unknown;
}

export interface AdviceMode {
  id: string;
  label?: string;
  enabled?: boolean;
  requires_consent?: boolean;
  provider?: string;
  reason?: string;
  disabled_reason?: string;
  description?: string;
  [key: string]: unknown;
}

export interface PolicyRef {
  policy_id?: string;
  policy_version?: string;
  policy_digest?: string;
  [key: string]: unknown;
}

export interface AdviceIntentsResponse {
  intents?: AdviceIntent[];
  modes?: AdviceMode[];
  policy?: Record<string, PolicyRef>;
  provider?: { name?: string; label?: string; live?: boolean };
  horizons?: number[];
  scenario_ids?: string[];
  [key: string]: unknown;
}

export interface Destination {
  id?: string;
  provider?: string;
  label?: string;
  host?: string;
  path?: string;
  models?: string[];
  [key: string]: unknown;
}

export interface ConsentInfo {
  id?: string;
  token?: string;
  expires_at?: string;
  status?: string;
  [key: string]: unknown;
}

export interface DisclosureBudget {
  distinct_used?: number | null;
  limit?: number | null;
  window_hours?: number;
  would_be_new?: boolean | null;
  reused?: boolean | null;
  max_distinct_per_window?: number;
  max_requests_per_window?: number;
  note?: string;
  [key: string]: unknown;
}

export interface PreviewRequest {
  intent: string;
  question?: string;
  params?: Record<string, Json>;
  mode: string;
  grant_consent?: boolean;
}

export interface PreviewResponse {
  mode?: string;
  intent?: string;
  local_only?: boolean;
  local_only_required?: boolean;
  reasons?: Reason[];
  snapshot_digest?: string;
  policy?: PolicyRef | null;
  destination?: Destination | null;
  purpose?: string;
  features?: JsonObject | null;
  feature_digest?: string | null;
  feature_bytes?: number | null;
  preview_id?: string;
  consent?: ConsentInfo | null;
  disclosure?: DisclosureBudget | null;
  local_answer?: LocalAnswer | null;
  warnings?: string[];
  [key: string]: unknown;
}

export interface AnswerMetric {
  key?: string;
  label?: string;
  amount_minor?: number;
  currency?: string;
  formatted?: string;
  value?: Json;
  unit?: string;
  [key: string]: unknown;
}

export interface AnswerTable {
  title?: string;
  columns?: string[];
  rows?: unknown[][];
  [key: string]: unknown;
}

export interface AnswerChartSeriesPoint {
  month?: string;
  value_minor?: number;
  label?: string;
  income_minor?: number;
  expenses_minor?: number;
  net_minor?: number;
  ending_cash_minor?: number;
  amount_minor?: number;
  [key: string]: unknown;
}

export interface AnswerChart {
  type?: string;
  title?: string;
  series?: AnswerChartSeriesPoint[];
  /** The local engine emits `points` (e.g. cashflow_history with income/expenses/net). */
  points?: AnswerChartSeriesPoint[];
  [key: string]: unknown;
}

export interface AnswerScenario {
  id?: string;
  metrics?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface EvidenceRef {
  kind?: string;
  id?: string;
  external_tx_id?: string;
  label?: string;
  date?: string;
  snippet?: string;
  [key: string]: unknown;
}

export interface LocalAnswer {
  headline?: string;
  summary?: string;
  narrative?: string;
  metrics?: AnswerMetric[];
  metric_cards?: AnswerMetric[];
  tables?: AnswerTable[];
  scenarios?: AnswerScenario[];
  recommendations?: string[];
  assumptions?: string[];
  limitations?: string[];
  evidence?: EvidenceRef[];
  charts?: AnswerChart[];
  [key: string]: unknown;
}

export interface GatewayResult {
  decision_id?: string;
  state?: string;
  reasons?: Array<string | Reason>;
  provider?: string;
  model_id?: string;
  capture_digest?: string;
  capture_expires_at?: string;
  decision_at?: string;
  policy_id?: string;
  policy_version?: string;
  policy_digest?: string;
  disclosure?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface ProposalResult {
  received?: boolean;
  valid?: boolean;
  proposal?: UnknownRecord;
  rejection_reasons?: string[];
  recalculated?: UnknownRecord;
  [key: string]: unknown;
}

export interface ValidationResult {
  valid?: boolean;
  rejection_reasons?: string[];
  constraints_checked?: string[];
  recalculated?: UnknownRecord;
  [key: string]: unknown;
}

export interface AdviceRun {
  id: string;
  status?: string;
  mode?: string;
  intent?: string;
  question?: string;
  local_only?: boolean;
  degraded?: boolean;
  fallback_reason?: string | null;
  policy?: PolicyRef | null;
  snapshot_digest?: string;
  feature_digest?: string;
  feature_dto?: UnknownRecord;
  consent_id?: string;
  gateway?: GatewayResult | null;
  proposal?: ProposalResult | null;
  validation?: ValidationResult | null;
  answer?: LocalAnswer;
  narrative?: string | null;
  evidence_refs?: unknown[];
  assumptions?: string[];
  audit_url?: string;
  created_at?: string;
  completed_at?: string;
  warnings?: string[];
  [key: string]: unknown;
}

export interface RunRequest {
  intent: string;
  question?: string;
  params?: Record<string, Json>;
  mode: string;
  consent_token?: string;
  preview_id?: string;
}

export interface AdviceRunSummary {
  id: string;
  status?: string;
  mode?: string;
  intent?: string;
  degraded?: boolean;
  created_at?: string;
  completed_at?: string;
  [key: string]: unknown;
}

export interface AdviceRunListResponse {
  items?: AdviceRunSummary[];
  runs?: AdviceRunSummary[];
  count?: number;
  [key: string]: unknown;
}

/* ------------------------------------------------------------------ audit */

export interface AuditEvent {
  id?: string;
  seq?: number;
  event_type?: string;
  correlation_id?: string;
  actor?: string;
  created_at?: string;
  event_hash?: string;
  prev_hash?: string;
  payload_summary?: unknown;
  payload?: unknown;
  [key: string]: unknown;
}

export interface AuditChain {
  valid?: boolean;
  head_seq?: number;
  head_hash?: string;
  [key: string]: unknown;
}

export interface AuditListResponse {
  items?: AuditEvent[];
  chain?: AuditChain;
  count?: number;
  [key: string]: unknown;
}

export interface AuditVerifyResponse {
  valid?: boolean;
  event_count?: number;
  head_seq?: number;
  head_hash?: string;
  checked_at?: string;
  first_broken_seq?: number | null;
  reason?: string | null;
  [key: string]: unknown;
}

export interface AuditTraceResponse {
  correlation_id?: string;
  events?: AuditEvent[];
  chain?: AuditChain;
  run?: UnknownRecord | null;
  import?: UnknownRecord | null;
  gateway_decision?: UnknownRecord | null;
  [key: string]: unknown;
}

/* ------------------------------------------------------------------ privacy */

export interface PrivacyStatusResponse {
  mode_effective?: string;
  mode?: string;
  effective_mode?: string;
  demo_mode?: boolean;
  hybrid_enabled?: boolean;
  policies?: Record<string, unknown>;
  provider?: { name?: string; label?: string; live?: boolean; configured?: string; [key: string]: unknown };
  destination?: { id?: string; label?: string; [key: string]: unknown };
  capture_ttl_hours?: number;
  disclosure?: {
    max_distinct?: number;
    window_hours?: number;
    max_requests?: number;
    max_distinct_per_window?: number;
    max_requests_per_window?: number;
    [key: string]: unknown;
  };
  consent_ttl_seconds?: number;
  gateway_available?: boolean;
  capture_count?: number;
  [key: string]: unknown;
}

export interface PolicyDestination {
  id?: string;
  provider?: string;
  label?: string;
  host?: string;
  path?: string;
  models?: string[];
  [key: string]: unknown;
}

export interface PolicyInfo {
  policy_id?: string;
  policy_version?: string;
  policy_digest?: string;
  mode?: string;
  purpose?: string;
  schema_version?: string;
  intents?: Record<string, unknown>;
  destinations?: PolicyDestination[];
  limits?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface PrivacyPoliciesResponse {
  policies?: PolicyInfo[];
  [key: string]: unknown;
}

export interface PrivacyDecisionSummary {
  decision_id?: string;
  run_id?: string;
  state?: string;
  reasons?: Array<string | Reason>;
  intent?: string;
  provider?: string;
  model_id?: string;
  dto_digest?: string;
  decision_at?: string;
  capture_expires_at?: string;
  disclosure?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface PrivacyDecisionsResponse {
  items?: PrivacyDecisionSummary[];
  gateway_available?: boolean;
  [key: string]: unknown;
}

export interface CaptureInfo {
  available?: boolean;
  reason?: string;
  requested_at?: string;
  expires_at?: string;
  method?: string;
  url?: string;
  headers?: Record<string, unknown>;
  body?: unknown;
  body_raw?: string;
  body_sha256?: string;
  capture_digest?: string;
  [key: string]: unknown;
}

export interface PrivacyDecisionDetailResponse {
  decision?: Record<string, unknown>;
  capture?: CaptureInfo | null;
  gateway_available?: boolean;
  [key: string]: unknown;
}

export interface ConsentSummary {
  id: string;
  intent?: string;
  mode?: string;
  status?: string;
  destination_id?: string;
  policy_id?: string;
  policy_version?: string;
  created_at?: string;
  expires_at?: string;
  revoked_at?: string | null;
  feature_digest?: string;
  preview?: Record<string, unknown> | null;
  [key: string]: unknown;
}

export interface ConsentListResponse {
  items?: ConsentSummary[];
  count?: number;
  [key: string]: unknown;
}

/* ---------------------------------------------------------------- scenarios */

export interface ScenarioBaseline {
  initial_cash_minor: number;
  monthly_income_minor: number;
  monthly_expenses_minor: number;
  currency?: string;
  investments_minor?: number;
  foreign_assets_minor?: number;
  interest_bearing_cash_minor?: number;
  variable_rate_debt_minor?: number;
}

export interface ScenarioAdjustment {
  type: string;
  params: Record<string, Json>;
}

export interface ScenarioDefinition {
  id: string;
  type: string;
  adjustments?: ScenarioAdjustment[];
}

export interface ScenarioRequest {
  horizon_months: number;
  baseline?: ScenarioBaseline;
  scenarios: ScenarioDefinition[];
  monte_carlo?: boolean;
  seed?: number;
  paths?: number;
}

export interface ScenarioMetrics {
  initial_cash_minor?: number;
  end_cash_minor?: number;
  min_cash_minor?: number;
  min_cash_month?: number | null;
  first_shortfall_month?: number | null;
  runway_months?: number | null;
  total_income_minor?: number;
  total_expenses_minor?: number;
  one_off_outflow_minor?: number;
  net_change_minor?: number;
  net_worth_impact_minor?: number;
  [key: string]: unknown;
}

export interface ScenarioMonthlyRow {
  month_index?: number;
  month?: string;
  income_minor?: number;
  expenses_minor?: number;
  one_off_outflow_minor?: number;
  interest_delta_minor?: number;
  net_cash_flow_minor?: number;
  ending_cash_minor?: number;
  [key: string]: unknown;
}

export interface MonteCarloResult {
  paths?: number;
  seed?: number;
  probability_shortfall?: number;
  p10_end_cash_minor?: number;
  p50_end_cash_minor?: number;
  p90_end_cash_minor?: number;
  distribution?: Record<string, unknown>;
  [key: string]: unknown;
}

export interface ScenarioEntry {
  id?: string;
  type?: string;
  params?: Record<string, unknown>;
  metrics?: ScenarioMetrics;
  monthly?: ScenarioMonthlyRow[];
  monte_carlo?: MonteCarloResult | null;
  [key: string]: unknown;
}

export interface ScenarioBaselineView extends ScenarioBaseline {
  derived?: boolean;
  warnings?: string[];
  [key: string]: unknown;
}

export interface ScenarioResponse {
  as_of?: string;
  base_currency?: string;
  horizon_months?: number;
  baseline?: ScenarioBaselineView;
  scenarios?: ScenarioEntry[];
  assumptions?: string[];
  calculated_locally?: boolean;
  inputs_digest?: string;
  warnings?: string[];
  [key: string]: unknown;
}

export interface ForecastMonth {
  month?: string;
  income_minor?: number;
  expenses_minor?: number;
  net_minor?: number;
  ending_cash_minor?: number;
  interval_low_minor?: number | null;
  interval_high_minor?: number | null;
  [key: string]: unknown;
}

export interface ForecastResponse {
  as_of?: string;
  months?: number;
  model?: string;
  monthly?: ForecastMonth[];
  backtest?: { mae_minor?: number; wape?: number; coverage?: number; n_origins?: number; [key: string]: unknown };
  warnings?: string[];
  assumptions?: string[];
  initial_cash_minor?: number;
  [key: string]: unknown;
}

/* ------------------------------------------------------- benchmarks / security */

export interface BenchmarkArm {
  arm?: string;
  name?: string;
  runs?: number;
  utility?: number;
  numeric_accuracy?: number;
  proposal_validity?: number;
  evidence_consistency?: number;
  leakage_events?: number;
  failures?: number;
  mean_latency_ms?: number;
  [key: string]: unknown;
}

export interface BenchmarkReport {
  available?: boolean;
  message?: string;
  generated_at?: string;
  corpus_version?: string;
  corpus_manifest_sha256?: string;
  label?: string;
  provider_live?: boolean;
  live_status?: string;
  arms?: BenchmarkArm[];
  metrics?: Record<string, unknown>;
  files?: Record<string, unknown>;
  negative_controls?: unknown;
  [key: string]: unknown;
}

export interface SecurityControl {
  id?: string;
  name?: string;
  status?: string;
  evidence?: string;
  /** The API returns structured detail objects for several controls. */
  details?: unknown;
  [key: string]: unknown;
}

export interface SecurityControlsResponse {
  available?: boolean;
  message?: string;
  generated_at?: string;
  controls?: SecurityControl[];
  summary?: { pass?: number; fail?: number; not_run?: number; blocked?: number; [key: string]: unknown };
  [key: string]: unknown;
}

export interface MarketStatusResponse {
  provider?: string;
  snapshot?: Record<string, unknown> | null;
  fx?: Record<string, unknown>;
  warnings?: string[];
  [key: string]: unknown;
}

/* --------------------------------------------------------------------- misc */

export interface DemoStatusResponse {
  demo_mode?: boolean;
  synthetic_data?: boolean;
  restrictions?: string[];
  [key: string]: unknown;
}

export interface Page<T> {
  items?: T[];
  count?: number;
}
