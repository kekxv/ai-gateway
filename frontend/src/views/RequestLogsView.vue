<script setup lang="ts">
import { unknownCacheWriteTokens } from '@/utils/cache'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { Refresh, Search, View } from '@element-plus/icons-vue'
import {
  ElAlert,
  ElButton,
  ElEmpty,
  ElIcon,
  ElResult,
  ElSkeleton,
  ElSkeletonItem,
  ElTag,
} from 'element-plus'
import 'element-plus/theme-chalk/el-alert.css'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-empty.css'
import 'element-plus/theme-chalk/el-result.css'
import 'element-plus/theme-chalk/el-skeleton.css'
import 'element-plus/theme-chalk/el-skeleton-item.css'
import 'element-plus/theme-chalk/el-tag.css'

import {
  listRequestLogs,
  listUserRequestLogs,
  type RequestLogQuery,
} from '@/api/requestLogs'
import { listApiKeys, listOwnApiKeys } from '@/api/apiKeys'
import { listAvailableModels, listModelRoutes, listModels } from '@/api/models'
import { listProviders } from '@/api/providers'
import type {
  ApiKeyResponse,
  ModelResponse,
  ModelRouteResponse,
  Protocol,
  ProviderResponse,
  RequestLogSummary,
  RequestStatus,
  UserRequestLogSummary,
  UserResponse,
} from '@/api/types'
import { listUsers } from '@/api/users'
import PageHeader from '@/components/common/PageHeader.vue'
import RequestLogDetailDrawer from '@/components/request-logs/RequestLogDetailDrawer.vue'
import { useAuthStore } from '@/stores/auth'
import { sumDecimals } from '@/utils/decimal'
import { formatDateTime, formatDateTimeShort, formatDuration, formatMoney } from '@/utils/format'

interface FilterDraft {
  toolRiskLevel: '' | 'risky' | 'high' | 'critical' | 'none' | 'unscanned'
  requestId: string
  userId: string | number
  apiKeyId: string | number
  modelId: string | number
  requestedModel: string
  resolvedModel: string
  providerId: string | number
  status: '' | RequestStatus
  protocol: '' | Protocol
  createdFrom: string
  createdTo: string
}

const auth = useAuthStore()

const filters = reactive<FilterDraft>({
  toolRiskLevel: '',
  requestId: '',
  userId: '',
  apiKeyId: '',
  modelId: '',
  requestedModel: '',
  resolvedModel: '',
  providerId: '',
  status: '',
  protocol: '',
  createdFrom: '',
  createdTo: '',
})
const logs = ref<Array<RequestLogSummary | UserRequestLogSummary>>([])
const loading = ref(true)
const loadError = ref('')
const pageSize = ref(50)
const currentCursor = ref<string | null>(null)
const nextCursor = ref<string | null>(null)
const cursorStack = ref<Array<string | null>>([])
const detailOpen = ref(false)
const selectedRequestId = ref<string | null>(null)
const users = ref<UserResponse[]>([])
const apiKeys = ref<ApiKeyResponse[]>([])
const models = ref<ModelResponse[]>([])
const modelRoutes = ref<ModelRouteResponse[]>([])
const providers = ref<ProviderResponse[]>([])
const filterOptionsLoading = ref(true)
const filteredModels = computed(() => {
  const providerId = optionalInteger(filters.providerId)
  if (!auth.isAdmin || providerId === undefined) return models.value
  const providerModelIds = new Set(
    modelRoutes.value
      .filter((route) => route.provider_id === providerId)
      .map((route) => route.model_id),
  )
  return models.value.filter((model) => providerModelIds.has(model.id))
})

const userCostTotal = computed(() => sumDecimals(...logs.value.map((log) => log.cost)))
const internalCostTotal = computed(() => {
  if (!auth.isAdmin) return null
  return sumDecimals(...logs.value.map((log) => (log as RequestLogSummary).cost_amount ?? '0'))
})

let loadController: AbortController | undefined
let filterOptionsController: AbortController | undefined
let loadGeneration = 0
let mounted = true

const statusLabels: Readonly<Record<RequestStatus, string>> = {
  started: '处理中',
  completed: '已完成',
  failed: '失败',
  client_disconnected: '客户端已断开',
}

const sessionAffinityLabels: Readonly<Record<string, string>> = {
  matched: '命中原供应商',
  no_affinity_key: '未识别会话 ID',
  no_binding_or_expired: '无有效绑定',
  lookup_failed: '查询失败',
  bound_provider_unavailable: '原供应商不可用',
}

const sessionAffinityDescriptions: Readonly<Record<string, string>> = {
  matched: '已识别当前会话，继续使用绑定的供应商。',
  no_affinity_key: '请求未携带可识别的会话 ID，也没有可用于识别会话的消息。',
  no_binding_or_expired: '当前 API 密钥与会话 ID 没有有效绑定：可能是首次请求、会话 ID 或密钥已变更，或原绑定已过期。',
  lookup_failed: '会话绑定查询失败，本次按常规路由选择供应商。',
  bound_provider_unavailable: '原供应商当前没有可用路由，本次已选择其他供应商。',
}

function cacheWriteDetails(log: RequestLogSummary | UserRequestLogSummary): Array<{ label: string; value: number }> {
  return [
    { label: '30 分钟', value: log.cache_write_tokens_30m ?? 0 },
    { label: '12 小时', value: log.cache_write_tokens_12h ?? 0 },
    { label: '未区分', value: unknownCacheWriteTokens(log.cache_write_tokens, log.cache_write_tokens_30m, log.cache_write_tokens_12h) },
  ].filter((item) => item.value > 0)
}

function toolRiskDescription(log: RequestLogSummary | UserRequestLogSummary): string {
  return [...new Set(log.tool_risk?.findings.map((item) => item.reason) ?? [])].join('；')
}

const protocolLabels: Readonly<Record<Protocol, string>> = {
  openai: 'OpenAI',
  claude: 'Claude',
  gemini: 'Gemini',
  systemone: 'System One / Jev',
}

function statusTagType(status: RequestStatus): 'success' | 'danger' | 'info' {
  if (status === 'completed') return 'success'
  if (status === 'failed') return 'danger'
  return 'info'
}

function hasModelAlias(log: RequestLogSummary | UserRequestLogSummary): boolean {
  return log.requested_model !== null && log.resolved_model !== null && log.requested_model !== log.resolved_model
}

function providerLabel(log: RequestLogSummary): string {
  if (log.provider_name !== null) return log.provider_name
  return log.status === 'started' ? '等待供应商' : '已删除供应商'
}

function routeLabel(log: RequestLogSummary): string {
  if (log.route_upstream_model !== null) return log.route_upstream_model
  return log.status === 'started' ? '等待上游路由' : '已删除路由'
}

function modelLabel(log: RequestLogSummary | UserRequestLogSummary): string {
  if (log.error_code === 'model_not_found' && log.requested_model !== null) {
    return `未登记模型：${log.requested_model}`
  }
  return log.model_name ?? log.resolved_model ?? '已删除模型'
}

function optionalInteger(value: string | number): number | undefined {
  const normalized = String(value).trim()
  return normalized === '' ? undefined : Number(normalized)
}

function currentQuery(cursor: string | null): RequestLogQuery {
  const query: RequestLogQuery = {
    requestId: filters.requestId,
    requestedModel: filters.requestedModel,
    resolvedModel: filters.resolvedModel,
    createdFrom: filters.createdFrom,
    createdTo: filters.createdTo,
    pageSize: pageSize.value,
  }
  if (auth.isAdmin) {
    const userId = optionalInteger(filters.userId)
    if (userId !== undefined) query.userId = userId
  }
  const apiKeyId = optionalInteger(filters.apiKeyId)
  const modelId = optionalInteger(filters.modelId)
  if (apiKeyId !== undefined) query.apiKeyId = apiKeyId
  if (modelId !== undefined) query.modelId = modelId
  if (auth.isAdmin) {
    const providerId = optionalInteger(filters.providerId)
    if (providerId !== undefined) query.providerId = providerId
  }
  if (filters.toolRiskLevel !== '') query.toolRiskLevel = filters.toolRiskLevel
  if (filters.status !== '') query.status = filters.status
  if (filters.protocol !== '') query.protocol = filters.protocol
  if (cursor !== null) query.cursor = cursor
  return query
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : '请求日志加载失败'
}

function isCurrentLoad(controller: AbortController, generation: number): boolean {
  return (
    mounted &&
    !controller.signal.aborted &&
    loadController === controller &&
    generation === loadGeneration
  )
}

async function load(): Promise<void> {
  loadController?.abort()
  const controller = new AbortController()
  loadController = controller
  const generation = ++loadGeneration
  loading.value = true
  loadError.value = ''
  try {
    const response = auth.isAdmin
      ? await listRequestLogs(currentQuery(currentCursor.value), controller.signal)
      : await listUserRequestLogs(currentQuery(currentCursor.value), controller.signal)
    if (!isCurrentLoad(controller, generation)) return
    logs.value = response.items
    nextCursor.value = response.next_cursor
  } catch (error: unknown) {
    if (isCurrentLoad(controller, generation)) {
      loadError.value = errorText(error)
      logs.value = []
      nextCursor.value = null
    }
  } finally {
    if (isCurrentLoad(controller, generation)) loading.value = false
    if (loadController === controller) loadController = undefined
  }
}

async function loadFilterOptions(): Promise<void> {
  filterOptionsController?.abort()
  const controller = new AbortController()
  filterOptionsController = controller
  filterOptionsLoading.value = true
  try {
    if (auth.isAdmin) {
      const [loadedUsers, loadedApiKeys, loadedModels, loadedProviders, loadedModelRoutes] = await Promise.all([
        listUsers(controller.signal),
        listApiKeys(undefined, controller.signal),
        listModels(controller.signal),
        listProviders(controller.signal),
        listModelRoutes({}, controller.signal),
      ])
      if (!mounted || controller.signal.aborted || filterOptionsController !== controller) return
      users.value = loadedUsers
      apiKeys.value = loadedApiKeys
      models.value = loadedModels
      providers.value = loadedProviders
      modelRoutes.value = loadedModelRoutes
    } else {
      const [loadedApiKeys, loadedModels] = await Promise.all([
        listOwnApiKeys(controller.signal),
        listAvailableModels(controller.signal),
      ])
      if (!mounted || controller.signal.aborted || filterOptionsController !== controller) return
      apiKeys.value = loadedApiKeys
      models.value = loadedModels
    }
  } catch {
    // The log query remains usable even when optional filter catalogs fail to load.
  } finally {
    if (mounted && filterOptionsController === controller) filterOptionsLoading.value = false
    if (filterOptionsController === controller) filterOptionsController = undefined
  }
}

function applyFilters(): void {
  cursorStack.value = []
  currentCursor.value = null
  nextCursor.value = null
  void load()
}

function changeProvider(): void {
  const selectedModelId = optionalInteger(filters.modelId)
  if (
    selectedModelId !== undefined &&
    !filteredModels.value.some((model) => model.id === selectedModelId)
  ) {
    filters.modelId = ''
  }
  applyFilters()
}

function clearFilters(): void {
  filters.requestId = ''
  filters.userId = ''
  filters.apiKeyId = ''
  filters.modelId = ''
  filters.requestedModel = ''
  filters.resolvedModel = ''
  filters.providerId = ''
  filters.status = ''
  filters.toolRiskLevel = ''
  filters.protocol = ''
  filters.createdFrom = ''
  filters.createdTo = ''
  applyFilters()
}

function nextPage(): void {
  if (loading.value || nextCursor.value === null) return
  cursorStack.value.push(currentCursor.value)
  currentCursor.value = nextCursor.value
  nextCursor.value = null
  void load()
}

function previousPage(): void {
  if (loading.value || cursorStack.value.length === 0) return
  currentCursor.value = cursorStack.value.pop() ?? null
  nextCursor.value = null
  void load()
}

function inspect(requestId: string): void {
  selectedRequestId.value = requestId
  detailOpen.value = true
}

function setDetailOpen(open: boolean): void {
  detailOpen.value = open
  if (!open) selectedRequestId.value = null
}

function apiKeyLabel(name: string | null): string {
  return name ?? '无密钥'
}

function apiKeyOptionLabel(apiKey: ApiKeyResponse): string {
  if (!auth.isAdmin) return apiKey.name
  const owner = users.value.find((user) => user.id === apiKey.user_id)
  return owner === undefined ? apiKey.name : `${apiKey.name} · ${owner.email}`
}

onMounted(() => {
  void load()
  void loadFilterOptions()
})

onBeforeUnmount(() => {
  mounted = false
  loadGeneration += 1
  loadController?.abort()
  loadController = undefined
  filterOptionsController?.abort()
  filterOptionsController = undefined
})
</script>

<template>
  <div class="route-page">
    <PageHeader
      title="请求日志"
      :description="auth.isAdmin ? '按审计字段搜索网关请求，并检查服务端已脱敏的请求与响应详情。' : '查看你的网关请求记录与元数据。'"
    >
      <template #actions>
        <ElButton :loading="loading" aria-label="刷新请求日志" @click="load">
          <ElIcon><Refresh /></ElIcon>
          刷新
        </ElButton>
      </template>
    </PageHeader>

    <section class="filter-panel" aria-labelledby="request-log-filter-title">
      <div class="filter-heading">
        <h2 id="request-log-filter-title">筛选</h2>
        <div class="filter-actions">
          <ElButton data-test="logs-clear" size="small" @click="clearFilters">清空</ElButton>
          <ElButton size="small" type="primary" @click="applyFilters">
            <ElIcon><Search /></ElIcon>
            查询
          </ElButton>
        </div>
      </div>

      <div class="filter-grid filter-grid--primary">
        <label v-if="auth.isAdmin">
          <span>供应商</span>
          <select v-model="filters.providerId" data-test="log-provider-id" :disabled="filterOptionsLoading" @change="changeProvider">
            <option value="">全部供应商</option>
            <option v-for="provider in providers" :key="provider.id" :value="provider.id">{{ provider.name }}</option>
          </select>
        </label>
        <label>
          <span>模型</span>
          <select v-model="filters.modelId" data-test="log-model-id" :disabled="filterOptionsLoading" @change="applyFilters">
            <option value="">{{ filters.providerId !== '' && filteredModels.length === 0 ? '该供应商暂无关联模型' : filters.providerId !== '' ? '该供应商全部模型' : '全部模型' }}</option>
            <option v-for="model in filteredModels" :key="model.id" :value="model.id">{{ model.display_name }}</option>
          </select>
        </label>
        <label v-if="auth.isAdmin">
          <span>用户</span>
          <select v-model="filters.userId" data-test="log-user-id" :disabled="filterOptionsLoading" @change="applyFilters">
            <option value="">全部用户</option>
            <option v-for="user in users" :key="user.id" :value="user.id">{{ user.email }}</option>
          </select>
        </label>
        <label>
          <span>密钥</span>
          <select v-model="filters.apiKeyId" data-test="log-api-key-id" :disabled="filterOptionsLoading" @change="applyFilters">
            <option value="">全部密钥</option>
            <option v-for="apiKey in apiKeys" :key="apiKey.id" :value="apiKey.id">{{ apiKeyOptionLabel(apiKey) }}</option>
          </select>
        </label>
        <label>
          <span>状态</span>
          <select v-model="filters.status" data-test="log-status" @change="applyFilters">
            <option value="">全部状态</option>
            <option value="started">处理中</option>
            <option value="completed">已完成</option>
            <option value="failed">失败</option>
            <option value="client_disconnected">客户端已断开</option>
          </select>
        </label>
        <label>
          <span>工具调用风险</span>
          <select v-model="filters.toolRiskLevel" data-test="log-tool-risk" @change="applyFilters"><option value="">全部</option><option value="risky">有风险（全部）</option><option value="critical">严重风险</option><option value="high">高风险</option><option value="none">未命中规则</option><option value="unscanned">未检测</option></select>
        </label>
      </div>
      <div class="filter-grid filter-grid--secondary">
        <label class="filter-field--wide">
          <span>请求 ID</span>
          <input v-model="filters.requestId" data-test="log-request-id" type="search" placeholder="输入完整请求 ID" @change="applyFilters">
        </label>
        <label>
          <span>调用模型</span>
          <input v-model="filters.requestedModel" data-test="log-requested-model" type="search" placeholder="输入调用时的模型名" @change="applyFilters">
        </label>
        <label>
          <span>实际模型</span>
          <input v-model="filters.resolvedModel" data-test="log-resolved-model" type="search" placeholder="输入解析后的模型名" @change="applyFilters">
        </label>
        <label>
          <span>协议</span>
          <select v-model="filters.protocol" data-test="log-protocol" @change="applyFilters">
            <option value="">全部协议</option>
            <option value="openai">OpenAI</option>
            <option value="claude">Claude</option>
            <option value="gemini">Gemini</option>
          </select>
        </label>
        <label>
          <span>每页条数</span>
          <select v-model.number="pageSize" data-test="log-page-size" @change="applyFilters">
            <option :value="25">25 条</option>
            <option :value="50">50 条</option>
            <option :value="100">100 条</option>
            <option :value="200">200 条</option>
          </select>
        </label>
        <label class="filter-field--date">
          <span>开始时间</span>
          <input v-model="filters.createdFrom" data-test="log-created-from" type="datetime-local" @change="applyFilters">
        </label>
        <label class="filter-field--date">
          <span>结束时间</span>
          <input v-model="filters.createdTo" data-test="log-created-to" type="datetime-local" @change="applyFilters">
        </label>
      </div>
    </section>

    <ElAlert
      v-if="loadError !== ''"
      class="load-alert"
      :title="loadError"
      type="error"
      :closable="false"
      show-icon
    />

    <section class="log-panel" aria-labelledby="request-log-list-title">
      <div class="list-heading">
        <div>
          <h2 id="request-log-list-title">日志列表</h2>
          <p>当前页 {{ logs.length }} 条；列表接口不提供总数。</p>
          <div class="log-summary" aria-label="当前页费用汇总">
            <span data-test="log-summary-user-cost">当前页用户费用 {{ formatMoney(userCostTotal) }}</span>
            <span v-if="auth.isAdmin" data-test="log-summary-internal-cost">当前页内部成本 {{ formatMoney(internalCostTotal ?? '0') }}</span>
          </div>
        </div>
        <div class="pagination" aria-label="请求日志分页">
          <ElButton data-test="logs-previous" :disabled="loading || cursorStack.length === 0" @click="previousPage">上一页</ElButton>
          <span>第 {{ cursorStack.length + 1 }} 页</span>
          <ElButton data-test="logs-next" :disabled="loading || nextCursor === null" @click="nextPage">下一页</ElButton>
        </div>
      </div>

      <ElResult v-if="loadError !== ''" icon="error" title="请求日志加载失败" :sub-title="loadError">
        <template #extra><ElButton type="primary" @click="load">重新加载</ElButton></template>
      </ElResult>
      <ElSkeleton v-else-if="loading" animated>
        <template #template><ElSkeletonItem variant="rect" class="table-skeleton" /></template>
      </ElSkeleton>
      <ElEmpty v-else-if="logs.length === 0" description="暂无匹配的请求日志" />
      <div v-else class="table-scroll">
        <table class="log-table">
          <colgroup>
            <col class="column-identity">
            <col class="column-model">
            <col class="column-request">
            <col class="column-usage-cost">
            <col class="column-latency">
            <col class="column-error">
            <col class="column-created">
            <col class="column-actions">
          </colgroup>
          <thead>
            <tr>
              <th v-if="auth.isAdmin">用户 / 密钥</th>
              <th v-else>密钥</th>
              <th v-if="auth.isAdmin">模型 / 供应商 / 上游模型</th>
              <th v-else>模型</th>
              <th>请求信息</th>
              <th>令牌 / 费用</th>
              <th>延迟 / 首个令牌</th>
              <th>错误代码</th>
              <th>创建时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="log in logs" :key="log.id" :data-test="`request-log-${log.id}`">
              <td v-if="auth.isAdmin">
                <div class="entity-cell">
                  <strong>{{ (log as RequestLogSummary).user_email }}</strong>
                  <small>{{ apiKeyLabel(log.api_key_name) }}</small>
                </div>
              </td>
              <td v-else>{{ apiKeyLabel(log.api_key_name) }}</td>
              <td>
                <div class="entity-cell entity-cell--model">
                  <strong>{{ modelLabel(log) }}</strong>
                  <div v-if="hasModelAlias(log)" class="model-selectors" data-test="log-model-selectors">
                    <small>别名解析：{{ log.requested_model }} → {{ log.resolved_model }}</small>
                  </div>
                  <template v-if="auth.isAdmin">
                    <div class="provider-route" data-test="log-provider-route">
                      <span>{{ providerLabel(log as RequestLogSummary) }}</span>
                      <small>上游：{{ routeLabel(log as RequestLogSummary) }}</small>
                    </div>
                  </template>
                </div>
              </td>
              <td class="request-info-cell">
                <div class="request-info-tags" data-test="log-request-info">
                  <ElTag size="small" effect="plain">
                    {{ protocolLabels[log.inbound_protocol] }} → {{ log.outbound_protocol === null ? '无出站协议' : protocolLabels[log.outbound_protocol] }}
                  </ElTag>
                  <ElTag size="small" effect="plain">{{ log.transport.toUpperCase() }}</ElTag>
                  <ElTag size="small" effect="plain" :type="log.stream ? 'primary' : 'info'">
                    {{ log.stream ? '流式' : '非流式' }}
                  </ElTag>
                  <ElTag
                    v-if="log.session_affinity_status !== null"
                    size="small"
                    effect="plain"
                    :type="log.session_affinity_status === 'matched' ? 'success' : 'warning'"
                    :data-test="`session-affinity-${log.session_affinity_status}`"
                    :title="sessionAffinityDescriptions[log.session_affinity_status]"
                  >
                    会话路由：{{ sessionAffinityLabels[log.session_affinity_status] ?? log.session_affinity_status }}
                  </ElTag>
                  <ElTag size="small" effect="light" :type="statusTagType(log.status)">
                    {{ statusLabels[log.status] }}
                  </ElTag>
                  <ElTag v-if="log.http_status !== null" size="small" effect="plain" :type="log.http_status >= 400 ? 'danger' : 'success'">
                    HTTP {{ log.http_status }}
                  </ElTag>
                  <button
                    v-if="log.tool_risk_level === 'critical' || log.tool_risk_level === 'high'"
                    class="risk-detail-trigger"
                    type="button"
                    :title="toolRiskDescription(log)"
                    aria-label="查看工具调用风险详情"
                    @click="inspect(log.id)"
                  >
                    <ElTag size="small" effect="light" :type="log.tool_risk_level === 'critical' ? 'danger' : 'warning'" data-test="tool-risk-badge">
                      工具{{ log.tool_risk_level === 'critical' ? '严重风险' : '高风险' }}
                    </ElTag>
                  </button>
                  <ElTag v-else-if="!log.tool_risk_level || log.tool_risk?.incomplete" size="small" effect="plain" :type="log.tool_risk?.incomplete ? 'warning' : 'info'" data-test="tool-risk-status">
                    {{ log.tool_risk?.incomplete ? '工具检测不完整' : '工具风险未检测' }}
                  </ElTag>
                  <ElTag v-if="log.tool_risk?.incomplete && (log.tool_risk_level === 'high' || log.tool_risk_level === 'critical')" size="small" type="warning" effect="plain">检测不完整</ElTag>
                </div>
              </td>
              <td class="usage-cost-cell" data-test="log-usage-cost">
                <div class="usage-cost-grid">
                  <div class="money-metric money-metric--user" data-test="log-user-cost">
                    <small>{{ auth.isAdmin ? '用户费用' : '费用' }}</small>
                    <span class="exact-value" :title="formatMoney(log.cost)">{{ formatMoney(log.cost) }}</span>
                  </div>
                  <div class="usage-cost-details">
                    <div class="usage-cell">
                      <div class="token-pair" data-test="log-token-totals">
                        <span class="token-metric token-metric--input"><small>输入</small><strong>{{ log.prompt_tokens }}</strong></span>
                        <span class="token-metric token-metric--output"><small>输出</small><strong>{{ log.completion_tokens }}</strong></span>
                      </div>
                      <div v-if="log.cache_read_tokens > 0 || log.cache_write_tokens > 0" class="cache-usage">
                        <span class="token-metric"><small>缓存读</small> <b>{{ log.cache_read_tokens }}</b></span>
                        <span class="token-metric"><small>缓存写</small> <b>{{ log.cache_write_tokens }}</b></span>
                      </div>
                      <small v-else class="usage-empty">无缓存用量</small>
                      <div v-if="cacheWriteDetails(log).length" class="cache-write-details" data-test="log-cache-write-details">
                        <span v-for="item in cacheWriteDetails(log)" :key="item.label">{{ item.label }} <b>{{ item.value }}</b></span>
                      </div>
                    </div>
                    <div v-if="auth.isAdmin" class="money-metric money-metric--internal" data-test="log-internal-cost">
                      <small>成本</small>
                      <span class="exact-value" :title="formatMoney((log as RequestLogSummary).cost_amount ?? '0')">{{ formatMoney((log as RequestLogSummary).cost_amount ?? '0') }}</span>
                    </div>
                  </div>
                </div>
              </td>
              <td class="latency-cell">
                <span><small>总耗时</small>{{ formatDuration(log.latency_ms) }}</span>
                <span><small>首令牌</small>{{ formatDuration(log.first_token_ms) }}</span>
              </td>
              <td class="error-cell">{{ log.error_code ?? '—' }}</td>
              <td class="created-cell" :title="formatDateTime(log.created_at)">{{ formatDateTimeShort(log.created_at) }}</td>
              <td class="actions-cell">
                <ElButton :data-test="`inspect-log-${log.id}`" size="small" @click="inspect(log.id)">
                  <ElIcon><View /></ElIcon>
                  检查详情
                </ElButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="pagination pagination--footer" aria-label="请求日志底部分页">
        <ElButton :disabled="loading || cursorStack.length === 0" @click="previousPage">上一页</ElButton>
        <span>第 {{ cursorStack.length + 1 }} 页</span>
        <ElButton :disabled="loading || nextCursor === null" @click="nextPage">下一页</ElButton>
      </div>
    </section>

    <RequestLogDetailDrawer
      :model-value="detailOpen"
      :request-id="selectedRequestId"
      :hide-sensitive="!auth.isAdmin"
      @update:model-value="setDetailOpen"
    />
  </div>
</template>

<style scoped>
.filter-panel,
.log-panel {
  overflow: hidden;
  background: var(--gateway-panel);
  border: 1px solid var(--gateway-border);
  border-radius: 0.9rem;
  box-shadow: var(--gateway-shadow);
}

.filter-panel {
  margin-bottom: 1rem;
  padding: 0.7rem 0.85rem 0.8rem;
}

.filter-heading,
.list-heading {
  display: flex;
  gap: 1rem;
  align-items: center;
  justify-content: space-between;
}

.filter-heading h2,
.list-heading h2,
.list-heading p {
  margin: 0;
}

.filter-heading h2,
.list-heading h2 {
  font-size: 1.05rem;
}

.list-heading p {
  margin-top: 0.2rem;
  color: var(--gateway-muted);
  font-size: 0.8rem;
}

.log-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem 0.75rem;
  margin-top: 0.35rem;
  color: var(--gateway-muted);
  font-size: 0.8rem;
}

.filter-actions,
.pagination {
  display: flex;
  gap: 0.5rem;
  align-items: center;
}

.filter-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 0.5rem 0.65rem;
  margin-top: 0.6rem;
}

.filter-grid--secondary {
  padding-top: 0.7rem;
  margin-top: 0.75rem;
  border-top: 1px solid var(--gateway-border);
  grid-template-columns: repeat(6, minmax(0, 1fr));
}

.filter-field--wide {
  grid-column: span 2;
}

.filter-field--date {
  grid-column: span 3;
}

.filter-grid label {
  display: grid;
  min-width: 0;
  gap: 0.2rem;
  color: var(--gateway-muted);
  font-size: 0.72rem;
}

.filter-grid input,
.filter-grid select {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  min-height: 2rem;
  padding: 0.3rem 0.5rem;
  color: var(--gateway-text);
  background: #fff;
  border: 1px solid #dcdfe6;
  border-radius: 0.35rem;
}

.load-alert {
  margin-bottom: 1rem;
}

.list-heading {
  padding: 1rem 1.15rem;
  border-bottom: 1px solid var(--gateway-border);
}

.pagination {
  color: var(--gateway-muted);
  font-size: 0.82rem;
  white-space: nowrap;
}

.pagination--footer {
  justify-content: flex-end;
  padding: 0.85rem 1rem;
  border-top: 1px solid var(--gateway-border);
}

.table-scroll {
  overflow-x: auto;
}

.log-table {
  width: 100%;
  min-width: 86rem;
  table-layout: fixed;
  border-collapse: collapse;
}

.column-identity { width: 11rem; }
.column-model { width: 13rem; }
.column-usage-cost { width: 17rem; }
.column-latency { width: 9rem; }
.column-error { width: 8rem; }
.column-created { width: 9rem; }
.column-actions { width: 6.5rem; }

.log-table th,
.log-table td {
  padding: 0.55rem 0.75rem;
  text-align: left;
  vertical-align: top;
  border-bottom: 1px solid var(--gateway-border);
  white-space: normal;
  overflow-wrap: anywhere;
}

.log-table th {
  color: var(--gateway-muted);
  font-size: 0.76rem;
  font-weight: 600;
  background: rgb(248 250 252 / 72%);
}

.log-table tbody tr:last-child td {
  border-bottom: 0;
}

.exact-value {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}

.entity-cell {
  display: grid;
  font-size: 0.8rem;
  gap: 0.1rem;
  line-height: 1.35;
}

.entity-cell small {
  color: var(--gateway-muted);
}

.model-selectors,
.provider-route {
  display: flex;
  flex-wrap: wrap;
  gap: 0.15rem 0.4rem;
  align-items: baseline;
}

.model-selectors small + small::before,
.provider-route small::before {
  margin-right: 0.4rem;
  color: var(--gateway-border);
  content: '·';
}

.provider-route {
  color: var(--gateway-text);
}

.request-info-tags {
  display: flex;
  width: 100%;
  min-width: 0;
  flex-wrap: wrap;
  gap: 0.3rem;
}

.request-info-tags :deep(.el-tag) {
  height: auto;
  min-height: 1.4rem;
  max-width: 100%;
  padding: 0.15rem 0.4rem;
  white-space: normal;
  line-height: 1.25;
}

.risk-detail-trigger {
  display: inline-flex;
  padding: 0;
  font: inherit;
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: 4px;
}

.risk-detail-trigger:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}

.usage-cost-grid {
  display: grid;
  gap: 0.45rem;
}

.usage-cost-details {
  display: grid;
  gap: 0.4rem;
}

.money-metric.money-metric--user {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0.3rem 0.55rem;
  padding-bottom: 0.1rem;
}

.money-metric--user .exact-value {
  color: var(--gateway-text);
  font-size: 0.92rem;
  font-weight: 600;
}

.money-metric.money-metric--internal {
  min-width: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0.25rem 0.5rem;
}

.usage-cell {
  min-width: 0;
  font-size: 0.76rem;
  line-height: 1.55;
  font-variant-numeric: tabular-nums;
}

.token-pair,
.cache-usage {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.35rem;
}

.token-metric {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  min-width: 0;
  gap: 0.1rem 0.3rem;
  padding: 0.2rem 0.4rem;
  background: #f6f8fb;
  border: 1px solid #e8edf4;
  border-radius: 0.35rem;
}

.token-metric--input {
  background: #f0f6ff;
  border-color: #deebff;
}

.token-metric--output {
  background: #f0f9f6;
  border-color: #dcefe7;
}

.token-metric strong,
.token-metric b {
  min-width: 0;
  overflow-wrap: anywhere;
}

.token-pair small,
.usage-empty,
.cache-usage,
.money-metric small,
.latency-cell small {
  color: var(--gateway-muted);
  font-size: 0.72rem;
}

.token-pair strong {
  font-size: 0.83rem;
  font-weight: 600;
}

.cache-usage,
.cache-write-details {
  margin-top: 0.3rem;
}

.cache-usage b,
.cache-write-details b {
  font-weight: 500;
}

.cache-write-details {
  display: flex;
  flex-wrap: wrap;
  gap: 0.2rem 0.35rem;
  font-size: 0.68rem;
}

.cache-write-details span {
  padding: 0.1rem 0.3rem;
  color: var(--gateway-muted);
  background: var(--gateway-bg);
  border: 1px solid var(--gateway-border);
  border-radius: 4px;
}

.money-metric {
  display: grid;
  gap: 0.2rem;
  font-size: 0.82rem;
  line-height: 1.4;
}

.money-metric.money-metric--internal {
  margin-top: 0;
  color: var(--gateway-muted);
  font-size: 0.76rem;
}

.money-metric .exact-value {
  min-width: 0;
  overflow-wrap: anywhere;
}

.latency-cell span {
  display: flex;
  flex-wrap: wrap;
  gap: 0.2rem 0.4rem;
  margin-bottom: 0.35rem;
  font-size: 0.76rem;
}

.error-cell,
.created-cell {
  font-size: 0.76rem;
  line-height: 1.5;
}

.actions-cell {
  position: sticky;
  right: 0;
  padding-right: 0.5rem;
  padding-left: 0.5rem;
  background: var(--gateway-panel);
}

.table-skeleton {
  height: 20rem;
  margin: 1rem;
}

@media (max-width: 1400px) {
  .filter-grid {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }

  .filter-field--date {
    grid-column: span 2;
  }
}

@media (max-width: 1000px) {
  .filter-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .filter-heading,
  .list-heading {
    align-items: stretch;
    flex-direction: column;
  }

  .filter-actions {
    justify-content: flex-end;
  }

  .filter-grid {
    grid-template-columns: 1fr;
  }

  .filter-field--wide,
  .filter-field--date {
    grid-column: auto;
  }

  .pagination {
    justify-content: space-between;
  }
}
</style>
