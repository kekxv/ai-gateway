export type Protocol = 'openai' | 'claude' | 'gemini' | 'systemone'
export type UserRole = 'admin' | 'user'
export type RequestStatus = 'started' | 'completed' | 'failed' | 'client_disconnected'
export type RouteRuntimeState = 'closed' | 'open' | 'half_open'
export type RouteSource = 'manual' | 'discovered'
export type ApiKeyScope = 'all' | 'providers' | 'models' | 'providers_and_models'
export type RoutingStrategy = 'weighted_random'
export type LedgerKind = 'reservation' | 'reservation_release' | 'usage' | 'adjustment'
export type UsageSource = 'provider' | 'estimated'

export type JsonValue = string | number | boolean | null | JsonValue[] | JsonObject
export type JsonObject = { [key: string]: JsonValue }

export interface LoginRequest {
  email: string
  password: string
  totp_code?: string | null
}

export interface RegisterRequest {
  email: string
  password: string
}

export interface RegistrationSetting {
  enabled: boolean
}

export interface PasswordChangeRequest {
  current_password: string
  new_password: string
}

export interface TotpDisableRequest {
  current_password: string
  code: string
}

export interface RefreshRequest {
  refresh_token: string
}

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: 'bearer'
}

export interface AccessToken {
  access_token: string
  token_type: 'bearer'
}

export interface CurrentUser {
  id: number
  email: string
  role: UserRole
  is_active: boolean
  totp_enabled: boolean
  created_at: string
  updated_at: string
}

export interface TotpSetupRequest {
  current_totp_code?: string | null
  custom_secret?: string | null
}

export interface TotpSetupResponse {
  otpauth_uri: string
}

export interface TotpConfirmRequest {
  code: string
}

export interface TotpConfirmResponse {
  totp_enabled: boolean
}

export interface ApiErrorDetail {
  code: string
  message: string
  request_id?: string
}

export interface ApiValidationError {
  loc: Array<string | number>
  msg: string
  type: string
}

export interface ApiErrorBody {
  detail: ApiErrorDetail | ApiValidationError[]
}

export interface ResourceCount {
  total: number
  enabled: number
}

export interface RouteCount extends ResourceCount {
  unavailable: number
}

export interface DailyUsagePoint {
  date: string
  requests: number
  failures: number
  cost: string
  cost_amount?: string
  gross_profit?: string
}

export interface ModelUsageStat {
  model_id: number
  model_name: string
  display_name: string
  requests: number
  prompt_tokens: number
  completion_tokens: number
  cost: string
  cost_amount: string
}

export interface ProviderUsageStat {
  provider_id: number
  provider_name: string
  requests: number
  prompt_tokens: number
  completion_tokens: number
  cost: string
  cost_amount: string
}

export type DashboardDays = 3 | 7 | 30

export interface DashboardSummary {
  users_total: number
  active_api_keys: number
  providers: ResourceCount
  models: ResourceCount
  routes: RouteCount
  requests_24h: number
  failed_requests_24h: number
  prompt_tokens_24h: number
  completion_tokens_24h: number
  cache_read_tokens_24h: number
  cache_write_tokens_30m_24h?: number
  cache_write_tokens_12h_24h?: number
  cache_write_tokens_24h: number
  total_tokens_24h: number
  cost_24h: string
  cost_amount_24h: string
  gross_profit_24h: string
  average_latency_ms_24h: number | null
  total_requests: number
  total_cost: string
  total_cost_amount: string
  total_gross_profit: string
  total_prompt_tokens: number
  total_completion_tokens: number
  daily_usage: DailyUsagePoint[]
  top_models: ModelUsageStat[]
  provider_stats: ProviderUsageStat[]
}

export interface UserDashboardSummary {
  balance: string
  total_spent: string
  active_api_keys: number
  requests_24h: number
  failed_requests_24h: number
  prompt_tokens_24h: number
  completion_tokens_24h: number
  cache_read_tokens_24h: number
  cache_write_tokens_30m_24h?: number
  cache_write_tokens_12h_24h?: number
  cache_write_tokens_24h: number
  total_tokens_24h: number
  cost_24h: string
  average_latency_ms_24h: number | null
  total_requests: number
  total_cost: string
  total_prompt_tokens: number
  total_completion_tokens: number
  daily_usage: DailyUsagePoint[]
}

export interface BillingStatisticsTotals {
  requests: number
  failed_requests: number
  prompt_tokens: number
  completion_tokens: number
  cache_read_tokens: number
  cache_write_tokens_30m?: number
  cache_write_tokens_12h?: number
  cache_write_tokens: number
  user_cost: string
  average_latency_ms: number | null
}

export interface AdminBillingStatisticsTotals extends BillingStatisticsTotals {
  cost_amount: string
  gross_profit: string
}

export interface BillingStatisticsDailyPoint extends BillingStatisticsTotals {
  date: string
}

export interface AdminBillingStatisticsDailyPoint extends BillingStatisticsDailyPoint {
  cost_amount: string
  gross_profit: string
}

export interface BillingStatisticsDimensionStat extends BillingStatisticsTotals {
  id: number | null
  name: string
}

export interface AdminBillingStatisticsDimensionStat extends BillingStatisticsDimensionStat {
  cost_amount: string
  gross_profit: string
}

export interface UserBillingStatisticsResponse {
  totals: BillingStatisticsTotals
  daily_usage: BillingStatisticsDailyPoint[]
  model_stats: BillingStatisticsDimensionStat[]
  api_key_stats: BillingStatisticsDimensionStat[]
}

export interface AdminBillingStatisticsResponse {
  totals: AdminBillingStatisticsTotals
  daily_usage: AdminBillingStatisticsDailyPoint[]
  provider_stats: AdminBillingStatisticsDimensionStat[]
  model_stats: AdminBillingStatisticsDimensionStat[]
  api_key_stats: AdminBillingStatisticsDimensionStat[]
}

export interface UserCreate {
  email: string
  password: string
  role?: UserRole
  initial_balance?: string
}

export interface UserUpdate {
  email?: string | null
  password?: string | null
  admin_totp_code?: string | null
  role?: UserRole | null
  is_active?: boolean | null
}

export interface UserResponse {
  id: number
  email: string
  role: UserRole
  is_active: boolean
  balance: string
  total_spent: string
  created_at: string
  updated_at: string
}

export interface ProviderProtocolInput {
  id?: number | null
  protocol: Protocol
  base_url: string
  responses_websocket_url?: string | null
  websocket_url?: string | null
  extra_headers?: JsonObject | null
  supports_responses?: boolean
  enabled?: boolean
}

export type ProviderProxyAuth =
  | { type: 'basic'; username: string; password: string }
  | { type: 'headers'; headers: Record<string, string> }

export type ProviderProxyInput =
  | { mode: 'inherit' }
  | { mode: 'direct' }
  | { mode: 'custom'; url: string; auth?: ProviderProxyAuth | null }

export interface ProviderProxySummary {
  mode: 'inherit' | 'direct' | 'custom'
  url: string | null
  auth_type: 'basic' | 'headers' | null
  has_auth: boolean
}

export type BalanceQueryType = 'new_api' | 'sub2api' | 'deepseek' | 'openrouter' | 'custom'

export interface ProviderBalanceConfigInput {
  base_url?: string | null
  api_key?: string | null
  user_id?: string | null
  headers?: Record<string, string> | null
  path?: string | null
  method?: 'GET' | 'POST'
  amount_path?: string | null
  used_path?: string | null
  available_path?: string | null
  currency?: string | null
  divisor?: number | null
}

export interface ProviderBalanceConfigResponse {
  base_url: string | null
  has_api_key: boolean
  user_id: string | null
  has_headers: boolean
  path: string | null
  method: string
  amount_path: string | null
  used_path: string | null
  available_path: string | null
  currency: string | null
  divisor: string | null
}

export interface ProviderBalanceSnapshot {
  query_type: BalanceQueryType | null
  auto_sync: boolean
  sync_interval_seconds: number
  config: ProviderBalanceConfigResponse
  amount: string | null
  currency: string | null
  used: string | null
  is_available: boolean | null
  updated_at: string | null
  last_sync_at: string | null
  error: string | null
}

export interface ProviderBalanceSyncResult {
  provider_id: number
  query_type: BalanceQueryType
  amount: string
  currency: string
  used: string | null
  is_available: boolean | null
  synced_at: string
}

export interface ProviderBalanceBatchEntry {
  provider_id: number
  name: string
  enabled: boolean
  query_type: BalanceQueryType
  status: 'synced' | 'failed'
  amount: string | null
  currency: string | null
  used: string | null
  is_available: boolean | null
  synced_at: string | null
  error: string | null
}

export interface ProviderBalanceBatchResult {
  results: ProviderBalanceBatchEntry[]
  synced: number
  failed: number
  skipped: number
}

export interface ProviderBalanceCandidate {
  query_type: BalanceQueryType
  amount: string
  currency: string
  used: string | null
  is_available: boolean | null
}

export interface ProviderBalanceDetectionResult {
  provider_id: number
  candidates: ProviderBalanceCandidate[]
  applied: BalanceQueryType | null
}

export interface ProviderCreate {
  name: string
  homepage_url?: string | null
  credential?: JsonObject
  proxy?: ProviderProxyInput | null
  enabled?: boolean
  auto_load_models?: boolean
  model_sync_interval_seconds?: number | null
  protocols?: ProviderProtocolInput[]
  cost_multiplier?: number
  public_multiplier?: number
  balance_query_type?: BalanceQueryType | null
  balance_config?: ProviderBalanceConfigInput | null
  balance_auto_sync?: boolean
  balance_sync_interval_seconds?: number | null
}

export interface ProviderUpdate {
  name?: string | null
  homepage_url?: string | null
  credential?: JsonObject | null
  proxy?: ProviderProxyInput | null
  enabled?: boolean | null
  auto_load_models?: boolean | null
  model_sync_interval_seconds?: number | null
  protocols?: ProviderProtocolInput[] | null
  cost_multiplier?: number | null
  public_multiplier?: number | null
  balance_query_type?: BalanceQueryType | null
  balance_config?: ProviderBalanceConfigInput | null
  balance_auto_sync?: boolean | null
  balance_sync_interval_seconds?: number | null
}

export interface ProviderProtocolResponse {
  id: number
  protocol: Protocol
  base_url: string
  responses_websocket_url?: string | null
  websocket_url: string | null
  has_extra_headers: boolean
  supports_responses: boolean
  enabled: boolean
}

export interface ProviderResponse {
  id: number
  name: string
  archived_at?: string | null
  homepage_url?: string | null
  has_credential: boolean
  proxy: ProviderProxySummary
  enabled: boolean
  auto_load_models: boolean
  model_sync_interval_seconds: number
  last_model_sync_at: string | null
  protocols: ProviderProtocolResponse[]
  cost_multiplier: number | string
  public_multiplier: number | string
  balance?: ProviderBalanceSnapshot
}

export interface ModelSyncResult {
  provider_id: number
  discovered_models: number
  created_models: number
  created_routes: number
  updated_routes: number
  disabled_routes: number
  prices_filled: number
  created_provider_models: number
}

export interface AdditionalModelRate {
  label: string
  unit: 'million_tokens' | 'minute' | 'million_characters' | 'call' | 'image'
  modality: 'text' | 'audio' | 'image' | 'general'
  mode: 'standard' | 'fast' | 'ultrafast' | 'batch' | 'flex' | 'standby'
  price: string
}

export interface ProviderModel {
  id: number
  provider_id: number
  upstream_name: string
  display_name: string | null
  pricing_unit: 'money' | 'points'
  model_types: ModelType[] | null
  pi_context_window: number | null
  pi_max_tokens: number | null
  pi_reasoning: boolean | null
  short_context_max_tokens?: number | null
  peak_start_hour?: number | null
  peak_end_hour?: number | null
  pricing_timezone?: string
  additional_rates?: AdditionalModelRate[] | null
  long_context_peak_input_price_per_million?: string | null
  long_context_peak_output_price_per_million?: string | null
  long_context_peak_cache_read_price_per_million?: string | null
  long_context_peak_cache_write_price_per_million?: string | null
  long_context_peak_cache_write_30m_price_per_million?: string | null
  long_context_peak_cache_write_12h_price_per_million?: string | null
  long_context_off_peak_input_price_per_million?: string | null
  long_context_off_peak_output_price_per_million?: string | null
  long_context_off_peak_cache_read_price_per_million?: string | null
  long_context_off_peak_cache_write_price_per_million?: string | null
  long_context_off_peak_cache_write_30m_price_per_million?: string | null
  long_context_off_peak_cache_write_12h_price_per_million?: string | null
  pricing_multiplier: string | number
  long_context_input_price_per_million: string | null
  long_context_output_price_per_million: string | null
  long_context_cache_read_price_per_million: string | null
  long_context_cache_write_price_per_million: string | null
  long_context_cache_write_30m_price_per_million: string | null
  long_context_cache_write_12h_price_per_million: string | null
  input_price_per_million: string | null
  output_price_per_million: string | null
  cache_read_price_per_million: string | null
  cache_write_price_per_million: string | null
  cache_write_30m_price_per_million: string | null
  cache_write_12h_price_per_million: string | null
  peak_input_price_per_million: string | null
  peak_output_price_per_million: string | null
  peak_cache_read_price_per_million: string | null
  peak_cache_write_price_per_million: string | null
  peak_cache_write_30m_price_per_million: string | null
  peak_cache_write_12h_price_per_million: string | null
  off_peak_input_price_per_million: string | null
  off_peak_output_price_per_million: string | null
  off_peak_cache_read_price_per_million: string | null
  off_peak_cache_write_price_per_million: string | null
  off_peak_cache_write_30m_price_per_million: string | null
  off_peak_cache_write_12h_price_per_million: string | null
}

export type ProviderModelCreate = Omit<ProviderModel, 'id' | 'provider_id'>
export type ProviderModelUpdate = Partial<ProviderModelCreate>
export interface ProviderModelPublicCreate {
  canonical_name: string
  display_name: string
  input_price_per_million: string
  output_price_per_million: string
  model_type?: ModelType
  category?: string
}

export type ModelPriceSyncStatus = 'updated' | 'priced' | 'fixed_price' | 'unlisted'

export interface ProviderModelPriceRow {
  provider_model_id: number
  model_name: string
  upstream_model: string
  status: ModelPriceSyncStatus
  model_ratio: string | null
  completion_ratio: string | null
  upstream_input_price_per_million: string | null
  upstream_output_price_per_million: string | null
  upstream_fixed_price: string | null
  current_input_price_per_million: string
  current_output_price_per_million: string
}

export interface ProviderUpstreamPricingPreview {
  provider_id: number
  /** Account group reported by /api/user/self, shown as a hint only. */
  detected_group: string | null
  detected_group_ratio: string | null
  group_ratios: Record<string, string>
  upstream_models: number
  fillable: number
  priced: number
  fixed_price: number
  unlisted: number
}

export interface ProviderModelPriceSyncResult {
  provider_id: number
  /** Group whose ratio was applied to the cost multiplier; null when none was selected. */
  group: string | null
  group_ratio: string | null
  cost_multiplier: string | null
  cost_multiplier_updated: boolean
  upstream_models: number
  updated: number
  priced: number
  fixed_price: number
  unlisted: number
  rows: ProviderModelPriceRow[]
}

export interface CatalogImportResult {
  providers_created: number
  providers_updated: number
  models_created: number
  models_updated: number
  routes_created: number
  routes_updated: number
}

export type ModelType = 'text' | 'image' | 'text_to_image' | 'audio' | 'video' | 'embedding'

export interface ModelPriceTierInput {
  max_input_tokens: number | null
  input_price_per_million: string
  output_price_per_million: string
  cache_read_price_per_million: string
  cache_write_30m_price_per_million?: string | null
  cache_write_12h_price_per_million?: string | null
  cache_write_price_per_million: string
}

export interface ModelPriceTierResponse extends ModelPriceTierInput {
  id: number
}

export interface ModelTimePriceRuleInput {
  weekdays: number[]
  start_time: string
  end_time: string
  effective_at?: string | null
  max_input_tokens?: number | null
  input_price_per_million: string
  output_price_per_million: string
  cache_read_price_per_million: string
  cache_write_30m_price_per_million?: string | null
  cache_write_12h_price_per_million?: string | null
  cache_write_price_per_million: string
}

export interface ModelTimePriceRuleResponse extends ModelTimePriceRuleInput {
  id: number
}

export interface PublicModelPriceTierResponse {
  max_input_tokens: number | null
  input_price_per_million_min: string
  input_price_per_million_max: string
  output_price_per_million_min: string
  output_price_per_million_max: string
  cache_read_price_per_million_min: string
  cache_read_price_per_million_max: string
  cache_write_price_per_million_min: string
  cache_write_30m_price_per_million_min?: string
  cache_write_30m_price_per_million_max?: string
  cache_write_12h_price_per_million_min?: string
  cache_write_12h_price_per_million_max?: string
  cache_write_price_per_million_max: string
}

export interface ModelCreate {
  canonical_name: string
  display_name: string
  category?: string
  model_types?: ModelType[]
  pi_context_window?: number | null
  pi_max_tokens?: number | null
  pi_reasoning?: boolean | null
  model_type?: ModelType
  input_price_per_million?: string
  output_price_per_million?: string
  cache_read_price_per_million?: string
  cache_write_30m_price_per_million?: string | null
  cache_write_12h_price_per_million?: string | null
  cache_write_price_per_million?: string
  price_multiplier?: number
  enabled?: boolean
  routing_strategy?: RoutingStrategy
  price_tiers?: ModelPriceTierInput[]
  time_price_rules?: ModelTimePriceRuleInput[]
}

export interface ModelUpdate {
  canonical_name?: string | null
  display_name?: string | null
  category?: string | null
  model_types?: ModelType[] | null
  pi_context_window?: number | null
  pi_max_tokens?: number | null
  pi_reasoning?: boolean | null
  model_type?: ModelType | null
  input_price_per_million?: string | null
  output_price_per_million?: string | null
  cache_read_price_per_million?: string | null
  cache_write_30m_price_per_million?: string | null
  cache_write_12h_price_per_million?: string | null
  cache_write_price_per_million?: string | null
  price_multiplier?: number | null
  enabled?: boolean | null
  routing_strategy?: RoutingStrategy | null
  price_tiers?: ModelPriceTierInput[] | null
  time_price_rules?: ModelTimePriceRuleInput[] | null
}

export interface ModelResponse {
  id: number
  archived_at?: string | null
  canonical_name: string
  display_name: string
  category?: string
  model_types?: ModelType[]
  pi_context_window?: number | null
  pi_max_tokens?: number | null
  pi_reasoning?: boolean | null
  model_type?: ModelType
  input_price_per_million: string
  output_price_per_million: string
  cache_read_price_per_million: string
  cache_write_30m_price_per_million?: string | null
  cache_write_12h_price_per_million?: string | null
  cache_write_price_per_million: string
  price_multiplier: number | string
  enabled: boolean
  routing_strategy: RoutingStrategy
  created_at: string
  updated_at: string
  price_tiers?: ModelPriceTierResponse[]
  time_price_rules?: ModelTimePriceRuleResponse[]
  public_price_tiers?: PublicModelPriceTierResponse[]
}

export interface ModelRouteCreate {
  provider_model_id?: number
  model_id: number
  provider_id?: number
  upstream_model?: string
  weight?: number
  enabled?: boolean
}

export interface ModelRouteUpdate {
  provider_model_id?: number
  model_id?: number | null
  provider_id?: number | null
  upstream_model?: string | null
  weight?: number | null
  enabled?: boolean | null
}

export interface ModelRouteResponse {
  provider_model_id?: number | null
  id: number
  model_id: number
  provider_id: number
  upstream_model: string
  weight: number
  enabled: boolean
  source: RouteSource
  runtime_state: RouteRuntimeState
  consecutive_failures: number
  disabled_until: string | null
  last_error_code: string | null
  last_error_at: string | null
}

export interface ApiKeyCreate {
  user_id: number
  name: string
  scope?: ApiKeyScope
  is_active?: boolean
  expires_at?: string | null
  provider_ids?: number[]
  model_ids?: number[]
}

export interface ApiKeyUpdate {
  name?: string | null
  scope?: ApiKeyScope | null
  is_active?: boolean | null
  expires_at?: string | null
  provider_ids?: number[] | null
  model_ids?: number[] | null
}

export type SelfApiKeyScope = Extract<ApiKeyScope, 'all' | 'models'>

export interface SelfApiKeyCreate {
  name: string
  scope?: SelfApiKeyScope
  is_active?: boolean
  expires_at?: string | null
  model_ids?: number[]
}

export interface SelfApiKeyUpdate {
  name?: string | null
  scope?: SelfApiKeyScope | null
  is_active?: boolean | null
  expires_at?: string | null
  model_ids?: number[] | null
}

export interface ApiKeyResponse {
  id: number
  archived_at?: string | null
  user_id: number
  name: string
  key_prefix: string
  scope: ApiKeyScope
  is_active: boolean
  expires_at: string | null
  last_used_at: string | null
  created_at: string
  provider_ids: number[]
  model_ids: number[]
}

export interface ApiKeyCreatedResponse extends ApiKeyResponse {
  key: string
}

export interface BalanceAdjustmentCreate {
  amount: string
  reason: string
  idempotency_key: string
}

export interface BalanceResponse {
  balance: string
  total_spent: string
}

export interface BalanceAdjustmentResponse extends BalanceResponse {
  ledger_entry_id: number
  amount: string
}

export interface LedgerEntryResponse {
  id: number
  request_id: string | null
  idempotency_key: string
  kind: LedgerKind
  amount: string
  balance_after: string
  metadata: Record<string, unknown>
  created_at: string
}

export interface ToolRiskSummary {
  version: number
  level: 'none' | 'high' | 'critical'
  incomplete: boolean
  findings: { rule: string; level: 'high' | 'critical'; reason: string }[]
  calls?: { tool: string; kind: 'shell' | 'file' | 'patch' | 'tool'; arguments: Record<string, unknown> }[]
}

export interface RequestLogSummary {
  tool_risk_level?: 'none' | 'high' | 'critical' | null
  tool_risk?: ToolRiskSummary | null
  id: string
  user_id: number
  user_email: string
  api_key_id: number | null
  api_key_name: string | null
  api_key_prefix: string | null
  model_id: number | null
  model_name: string | null
  requested_model: string | null
  resolved_model: string | null
  provider_id: number | null
  provider_name: string | null
  model_route_id: number | null
  route_upstream_model: string | null
  inbound_protocol: Protocol
  outbound_protocol: Protocol | null
  transport: string
  stream: boolean
  session_affinity_status: string | null
  status: RequestStatus
  http_status: number | null
  prompt_tokens: number
  completion_tokens: number
  cache_read_tokens: number
  cache_write_tokens_30m?: number
  cache_write_tokens_12h?: number
  cache_write_tokens: number
  usage_source: UsageSource | null
  cost: string
  cost_amount?: string
  latency_ms: number | null
  first_token_ms: number | null
  error_code: string | null
  created_at: string
  completed_at: string | null
}

export interface RequestLogListResponse {
  items: RequestLogSummary[]
  next_cursor: string | null
}

export interface RequestLogDetail extends RequestLogSummary {
  request_detail: Record<string, unknown> | null
  response_detail: Record<string, unknown> | null
}

type UserHiddenRequestLogFields =
  | 'user_id'
  | 'user_email'
  | 'provider_id'
  | 'provider_name'
  | 'model_route_id'
  | 'route_upstream_model'
  | 'cost_amount'

export type UserRequestLogSummary = Omit<RequestLogSummary, UserHiddenRequestLogFields>
export type UserRequestLogDetail = Omit<
  RequestLogDetail,
  UserHiddenRequestLogFields | 'request_detail' | 'response_detail'
>

export interface UserRequestLogListResponse {
  items: UserRequestLogSummary[]
  next_cursor: string | null
}
