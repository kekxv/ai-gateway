import { createPinia } from 'pinia'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { listRequestLogs, listUserRequestLogs } from '@/api/requestLogs'
import type {
  ApiKeyResponse,
  CurrentUser,
  ModelResponse,
  ModelRouteResponse,
  ProviderResponse,
  RequestLogDetail,
  RequestLogSummary,
  ToolRiskSummary,
  UserRequestLogSummary,
  UserResponse,
} from '@/api/types'
import JsonViewer from '@/components/common/JsonViewer.vue'
import { routes } from '@/router'
import { useAuthStore } from '@/stores/auth'
import RequestLogsView from '@/views/RequestLogsView.vue'

interface Deferred<T> {
  promise: Promise<T>
  resolve: (value: T) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((resolver) => {
    resolve = resolver
  })
  return { promise, resolve }
}

const firstLog: RequestLogSummary = {
  id: '11111111-1111-4111-8111-111111111111',
  user_id: 2,
  user_email: 'audit-member@example.com',
  api_key_id: 31,
  api_key_name: 'Audit Key',
  api_key_prefix: 'sk-gw-audit-',
  model_id: 21,
  model_name: 'audit-model',
  requested_model: 'fast-chat',
  resolved_model: 'gpt-4.1-mini',
  provider_id: 11,
  provider_name: 'audit-provider',
  model_route_id: 201,
  route_upstream_model: 'provider-audit-model',
  inbound_protocol: 'claude',
  outbound_protocol: 'openai',
  transport: 'http',
  stream: true,
  session_affinity_status: 'matched',
  status: 'failed',
  http_status: 502,
  prompt_tokens: 1234,
  completion_tokens: 56,
  cache_read_tokens: 789,
  cache_write_tokens: 123,
  usage_source: 'provider',
  cost: '0.000000019876543210',
  latency_ms: 2430,
  first_token_ms: 315,
  error_code: 'upstream_timeout',
  created_at: '2026-07-22T08:00:00Z',
  completed_at: '2026-07-22T08:00:02Z',
}

const secondLog: RequestLogSummary = {
  ...firstLog,
  id: '22222222-2222-4222-8222-222222222222',
  status: 'completed',
  http_status: 200,
  error_code: null,
  stream: false,
  requested_model: null,
  resolved_model: null,
  created_at: '2026-07-22T07:00:00Z',
}

const detail: RequestLogDetail = {
  ...firstLog,
  request_detail: {
    headers: { authorization: '[REDACTED]' },
    body: { prompt: '<script>window.__unsafe = true</script>' },
  },
  response_detail: {
    headers: { 'set-cookie': '[REDACTED]' },
    body: { error: '上游超时' },
  },
}

const adminUser: CurrentUser = {
  id: 1,
  email: 'admin@example.com',
  role: 'admin',
  is_active: true,
  totp_enabled: false,
  created_at: '2026-07-22T00:00:00',
  updated_at: '2026-07-22T00:00:00',
}

const memberUser: CurrentUser = {
  ...adminUser,
  id: 2,
  email: 'audit-member@example.com',
  role: 'user',
}

const users: UserResponse[] = [
  {
    id: 2,
    email: 'audit-member@example.com',
    role: 'user',
    is_active: true,
    balance: '10.00000000',
    total_spent: '1.00000000',
    created_at: '2026-07-22T00:00:00Z',
    updated_at: '2026-07-22T00:00:00Z',
  },
]

const apiKeys: ApiKeyResponse[] = [
  {
    id: 31,
    user_id: 2,
    name: 'Audit Key',
    key_prefix: 'sk-gw-audit-',
    scope: 'all',
    is_active: true,
    expires_at: null,
    last_used_at: null,
    created_at: '2026-07-22T00:00:00Z',
    provider_ids: [],
    model_ids: [],
  },
]

const models: ModelResponse[] = [
  {
    id: 21,
    canonical_name: 'audit-model',
    display_name: 'Audit Model',
    input_price_per_million: '1.00000000',
    output_price_per_million: '2.00000000',
    cache_read_price_per_million: '0.00000000',
    cache_write_price_per_million: '0.00000000',
    price_multiplier: 1,
    enabled: true,
    routing_strategy: 'weighted_random',
    created_at: '2026-07-22T00:00:00Z',
    updated_at: '2026-07-22T00:00:00Z',
  },
  {
    id: 22,
    canonical_name: 'other-model',
    display_name: 'Other Model',
    input_price_per_million: '1.00000000',
    output_price_per_million: '2.00000000',
    cache_read_price_per_million: '0.00000000',
    cache_write_price_per_million: '0.00000000',
    price_multiplier: 1,
    enabled: true,
    routing_strategy: 'weighted_random',
    created_at: '2026-07-22T00:00:00Z',
    updated_at: '2026-07-22T00:00:00Z',
  },
]

const modelRoutes: ModelRouteResponse[] = [
  { id: 201, model_id: 21, provider_id: 11, upstream_model: 'audit-upstream', weight: 100,
    enabled: true, source: 'manual', runtime_state: 'closed', consecutive_failures: 0,
    disabled_until: null, last_error_code: null, last_error_at: null },
  { id: 203, model_id: 21, provider_id: 11, provider_model_id: 71, upstream_model: 'audit-upstream-secondary', weight: 100,
    enabled: true, source: 'manual', runtime_state: 'closed', consecutive_failures: 0,
    disabled_until: null, last_error_code: null, last_error_at: null },
  { id: 202, model_id: 22, provider_id: 12, upstream_model: 'other-upstream', weight: 100,
    enabled: true, source: 'manual', runtime_state: 'closed', consecutive_failures: 0,
    disabled_until: null, last_error_code: null, last_error_at: null },
]

const providers: ProviderResponse[] = [
  {
    id: 11,
    name: 'audit-provider',
    has_credential: true,
    proxy: { mode: 'inherit', url: null, auth_type: null, has_auth: false },
    enabled: true,
    auto_load_models: false,
    model_sync_interval_seconds: 3600,
    last_model_sync_at: null,
    protocols: [],
    cost_multiplier: 1,
    public_multiplier: 1,
  },
  {
    id: 12,
    name: 'other-provider',
    has_credential: true,
    proxy: { mode: 'inherit', url: null, auth_type: null, has_auth: false },
    enabled: true,
    auto_load_models: false,
    model_sync_interval_seconds: 3600,
    last_model_sync_at: null,
    protocols: [],
    cost_multiplier: 1,
    public_multiplier: 1,
  },
]

const userLog: UserRequestLogSummary = {
  id: firstLog.id,
  api_key_id: firstLog.api_key_id,
  api_key_name: firstLog.api_key_name,
  api_key_prefix: firstLog.api_key_prefix,
  model_id: firstLog.model_id,
  model_name: firstLog.model_name,
  requested_model: firstLog.requested_model,
  resolved_model: firstLog.resolved_model,
  inbound_protocol: firstLog.inbound_protocol,
  outbound_protocol: firstLog.outbound_protocol,
  transport: firstLog.transport,
  stream: firstLog.stream,
  session_affinity_status: firstLog.session_affinity_status,
  status: firstLog.status,
  http_status: firstLog.http_status,
  prompt_tokens: firstLog.prompt_tokens,
  completion_tokens: firstLog.completion_tokens,
  cache_read_tokens: firstLog.cache_read_tokens,
  cache_write_tokens: firstLog.cache_write_tokens,
  usage_source: firstLog.usage_source,
  cost: firstLog.cost,
  latency_ms: firstLog.latency_ms,
  first_token_ms: firstLog.first_token_ms,
  error_code: firstLog.error_code,
  created_at: firstLog.created_at,
  completed_at: firstLog.completed_at,
}

const server = setupServer()

beforeAll(() => {
  server.listen({ onUnhandledRequest: 'error' })
})

afterEach(() => {
  vi.restoreAllMocks()
  server.resetHandlers()
  document.body.innerHTML = ''
})

afterAll(() => {
  server.close()
})

function useLogs(items: RequestLogSummary[] = [firstLog], nextCursor: string | null = null): void {
  server.use(
    http.get('/admin/request-logs', () =>
      HttpResponse.json({ items, next_cursor: nextCursor }),
    ),
    http.get('/admin/request-logs/:requestId', () => HttpResponse.json(detail)),
  )
}

function useAdminCatalogs(): void {
  server.use(
    http.get('/admin/users', () => HttpResponse.json(users)),
    http.get('/admin/api-keys', () => HttpResponse.json(apiKeys)),
    http.get('/admin/models', () => HttpResponse.json(models)),
    http.get('/admin/providers', () => HttpResponse.json(providers)),
    http.get('/admin/model-routes', () => HttpResponse.json(modelRoutes)),
  )
}

function useUserCatalogs(): void {
  server.use(
    http.get('/user/api-keys', () => HttpResponse.json(apiKeys)),
    http.get('/user/models', () => HttpResponse.json(models)),
  )
}

function mountRequestLogs(user: CurrentUser = adminUser) {
  if (user.role === 'admin') useAdminCatalogs()
  else useUserCatalogs()
  const pinia = createPinia()
  const auth = useAuthStore(pinia)
  auth.user = user
  auth.ready = true
  return mount(RequestLogsView, {
    attachTo: document.body,
    global: { plugins: [pinia] },
  })
}

async function mountLogs(
  items: RequestLogSummary[] = [firstLog],
  nextCursor: string | null = null,
): Promise<VueWrapper> {
  useLogs(items, nextCursor)
  const wrapper = mountRequestLogs()
  await flushPromises()
  return wrapper
}

describe('请求日志搜索与详情检查', () => {
  it('通过本地懒加载路由提供请求日志页面', async () => {
    const shellRoute = routes.find((route) => route.path === '/')
    const logRoute = shellRoute?.children?.find((route) => route.name === 'request-logs')
    if (typeof logRoute?.component !== 'function') throw new Error('请求日志路由不是懒加载组件')

    const loadRequestLogs = logRoute.component as () => Promise<{ default: unknown }>
    const loadedModule = await loadRequestLogs()
    expect(loadedModule.default).toBe(RequestLogsView)
  })

  it('序列化全部受支持过滤项、ISO 本地时间、cursor 和 page size，并省略空值', async () => {
    const requests: URL[] = []
    server.use(
      http.get('/admin/request-logs', ({ request }) => {
        requests.push(new URL(request.url))
        return HttpResponse.json({ items: [], next_cursor: null })
      }),
    )

    await listRequestLogs({
      requestId: ' 11111111-1111-4111-8111-111111111111 ',
      userId: 2,
      apiKeyId: 31,
      modelId: 21,
      requestedModel: ' fast-chat ',
      resolvedModel: ' gpt-4.1-mini ',
      providerId: 11,
      status: 'failed',
      protocol: 'claude',
      createdFrom: '2026-07-21T08:30',
      createdTo: '2026-07-22T09:45',
      cursor: 'next-page-token',
      pageSize: 25,
    })
    await listRequestLogs({ requestId: '  ' })

    const params = requests[0]?.searchParams
    expect(Object.fromEntries(params?.entries() ?? [])).toEqual({
      request_id: '11111111-1111-4111-8111-111111111111',
      user_id: '2',
      api_key_id: '31',
      model_id: '21',
      requested_model: 'fast-chat',
      resolved_model: 'gpt-4.1-mini',
      provider_id: '11',
      status: 'failed',
      protocol: 'claude',
      created_from: new Date('2026-07-21T08:30').toISOString(),
      created_to: new Date('2026-07-22T09:45').toISOString(),
      cursor: 'next-page-token',
      page_size: '25',
    })
    expect(requests[1]?.search).toBe('')
  })

  it('普通用户查询不会序列化供应商过滤条件', async () => {
    const requests: URL[] = []
    server.use(
      http.get('/user/request-logs', ({ request }) => {
        requests.push(new URL(request.url))
        return HttpResponse.json({ items: [], next_cursor: null })
      }),
    )

    await listUserRequestLogs({
      apiKeyId: 31,
      modelId: 21,
      requestedModel: 'member-fast-chat',
      resolvedModel: 'gpt-4.1-mini',
      providerId: 11,
    })

    expect(Object.fromEntries(requests[0]?.searchParams.entries() ?? [])).toEqual({
      api_key_id: '31',
      model_id: '21',
      requested_model: 'member-fast-chat',
      resolved_model: 'gpt-4.1-mini',
    })
  })

  it('使用后端 cursor 前后翻页，不推断总页数', async () => {
    const requests: URL[] = []
    server.use(
      http.get('/admin/request-logs', ({ request }) => {
        const url = new URL(request.url)
        requests.push(url)
        return url.searchParams.get('cursor') === 'page-two'
          ? HttpResponse.json({ items: [secondLog], next_cursor: null })
          : HttpResponse.json({ items: [firstLog], next_cursor: 'page-two' })
      }),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()

    expect(wrapper.find(`[data-test="request-log-${firstLog.id}"]`).exists()).toBe(true)
    expect(wrapper.get('[data-test="logs-next"]').attributes('disabled')).toBeUndefined()
    await wrapper.get('[data-test="logs-next"]').trigger('click')
    await flushPromises()
    expect(requests.at(-1)?.searchParams.get('cursor')).toBe('page-two')
    expect(wrapper.find(`[data-test="request-log-${secondLog.id}"]`).exists()).toBe(true)
    expect(wrapper.get('[data-test="logs-next"]').attributes('disabled')).toBeDefined()

    await wrapper.get('[data-test="logs-previous"]').trigger('click')
    await flushPromises()
    expect(requests.at(-1)?.searchParams.has('cursor')).toBe(false)
    expect(wrapper.find(`[data-test="request-log-${firstLog.id}"]`).exists()).toBe(true)
    wrapper.unmount()
  })

  it('使用友好实体下拉框发送内部 ID，并重置 cursor 栈和当前页起点', async () => {
    const requests: URL[] = []
    server.use(
      http.get('/admin/request-logs', ({ request }) => {
        requests.push(new URL(request.url))
        return HttpResponse.json({ items: [firstLog], next_cursor: 'page-two' })
      }),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()
    expect(wrapper.get('[data-test="log-user-id"]').text()).toContain('audit-member@example.com')
    expect(wrapper.get('[data-test="log-api-key-id"]').text()).toContain('Audit Key')
    expect(wrapper.get('[data-test="log-model-id"]').text()).toContain('Audit Model')
    expect(wrapper.get('[data-test="log-provider-id"]').text()).toContain('audit-provider')
    await wrapper.get('[data-test="logs-next"]').trigger('click')
    await flushPromises()

    await wrapper.get('[data-test="log-status"]').setValue('failed')
    await wrapper.get('[data-test="log-protocol"]').setValue('claude')
    await wrapper.get('[data-test="log-user-id"]').setValue('2')
    await wrapper.get('[data-test="log-api-key-id"]').setValue('31')
    await wrapper.get('[data-test="log-model-id"]').setValue('21')
    await wrapper.get('[data-test="log-requested-model"]').setValue('fast-chat')
    await wrapper.get('[data-test="log-resolved-model"]').setValue('gpt-4.1-mini')
    await wrapper.get('[data-test="log-provider-id"]').setValue('11')
    await flushPromises()

    const lastRequest = requests.at(-1)
    expect(lastRequest?.searchParams.get('status')).toBe('failed')
    expect(lastRequest?.searchParams.get('protocol')).toBe('claude')
    expect(lastRequest?.searchParams.get('user_id')).toBe('2')
    expect(lastRequest?.searchParams.get('api_key_id')).toBe('31')
    expect(lastRequest?.searchParams.get('model_id')).toBe('21')
    expect(lastRequest?.searchParams.get('requested_model')).toBe('fast-chat')
    expect(lastRequest?.searchParams.get('resolved_model')).toBe('gpt-4.1-mini')
    expect(lastRequest?.searchParams.get('provider_id')).toBe('11')
    expect(lastRequest?.searchParams.has('cursor')).toBe(false)
    const exposed = wrapper.vm as unknown as { cursorStack: Array<string | null> }
    expect(exposed.cursorStack).toEqual([])

    await wrapper.get('[data-test="logs-clear"]').trigger('click')
    await flushPromises()
    expect((wrapper.get('[data-test="log-requested-model"]').element as HTMLInputElement).value).toBe('')
    expect((wrapper.get('[data-test="log-resolved-model"]').element as HTMLInputElement).value).toBe('')
    expect(requests.at(-1)?.searchParams.has('model_id')).toBe(false)
    expect(requests.at(-1)?.searchParams.has('requested_model')).toBe(false)
    expect(requests.at(-1)?.searchParams.has('resolved_model')).toBe(false)
    wrapper.unmount()
  })

  it('供应商筛选后只显示该供应商关联的模型，并清除不匹配的模型筛选', async () => {
    const requests: URL[] = []
    server.use(
      http.get('/admin/request-logs', ({ request }) => {
        requests.push(new URL(request.url))
        return HttpResponse.json({ items: [firstLog], next_cursor: null })
      }),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()

    const modelFilter = wrapper.get('[data-test="log-model-id"]')
    expect(modelFilter.text()).toContain('Audit Model')
    expect(modelFilter.text()).toContain('Other Model')
    await wrapper.get('[data-test="log-provider-id"]').setValue('11')
    await flushPromises()
    expect(modelFilter.text()).toContain('Audit Model')
    expect(modelFilter.text()).not.toContain('Other Model')
    expect(modelFilter.findAll('option[value="21"]')).toHaveLength(1)
    await modelFilter.setValue('21')
    await wrapper.get('[data-test="log-provider-id"]').setValue('12')
    await flushPromises()

    expect((modelFilter.element as HTMLSelectElement).value).toBe('')
    expect(modelFilter.text()).toContain('该供应商全部模型')
    expect(modelFilter.text()).toContain('Other Model')
    expect(modelFilter.text()).not.toContain('Audit Model')
    expect(requests.at(-1)?.searchParams.get('provider_id')).toBe('12')
    expect(requests.at(-1)?.searchParams.has('model_id')).toBe(false)

    await wrapper.get('[data-test="log-provider-id"]').setValue('')
    await flushPromises()
    expect(modelFilter.text()).toContain('Audit Model')
    expect(modelFilter.text()).toContain('Other Model')
    wrapper.unmount()
  })

  it('隐藏请求 UUID 并展示可读实体、用量和精确费用', async () => {
    const wrapper = await mountLogs()

    for (const heading of [
      '用户 / 密钥', '模型 / 供应商 / 上游模型', '请求信息',
      '令牌 / 费用', '延迟 / 首个令牌',
      '错误代码', '创建时间',
    ]) {
      expect(wrapper.text()).toContain(heading)
    }
    expect(wrapper.get('.log-table thead').text()).not.toContain('请求 ID')
    const row = wrapper.get(`[data-test="request-log-${firstLog.id}"]`)
    expect(row.text()).not.toContain(firstLog.id)
    expect(row.text()).not.toContain('用户 #2')
    expect(row.text()).not.toContain('模型 #21')
    expect(row.text()).toContain('audit-member@example.com')
    expect(row.text()).toContain('Audit Key')
    expect(row.text()).not.toContain('sk-gw-audit-…')
    expect(row.text()).toContain('audit-model')
    expect(row.text()).toContain('别名解析：fast-chat → gpt-4.1-mini')
    expect(row.text()).toContain('audit-provider')
    expect(row.text()).toContain('provider-audit-model')
    expect(row.text()).toContain('Claude → OpenAI')
    expect(row.text()).toContain('HTTP')
    expect(row.text()).toContain('流式')
    expect(row.text()).toContain('失败')
    expect(row.text()).toContain('HTTP 502')
    expect(row.text()).toContain('会话路由：命中原供应商')
    expect(row.get('[data-test="log-usage-cost"]').text()).toContain(`¥${firstLog.cost}`)
    expect(row.get('[data-test="log-token-totals"]').text()).toContain('输入1234输出56')
    expect(row.get('.cache-usage').text()).toContain('缓存读 789缓存写 123')
    wrapper.unmount()
  })

  it('管理员汇总当前页的用户费用和内部成本，保留精确小数', async () => {
    const wrapper = await mountLogs([
      { ...firstLog, cost: '9007199254740993.12345678', cost_amount: '0.10000000' },
      { ...secondLog, cost: '0.87654322', cost_amount: '0.20000000' },
    ])

    expect(wrapper.get('[data-test="log-summary-user-cost"]').text()).toContain(
      '¥9007199254740994.00000000',
    )
    expect(wrapper.get('[data-test="log-summary-internal-cost"]').text()).toContain(
      '¥0.30000000',
    )
    wrapper.unmount()
  })

  it('普通用户仅看到当前页用户费用汇总，不渲染内部成本', async () => {
    server.use(
      http.get('/user/request-logs', () =>
        HttpResponse.json({
          items: [
            { ...userLog, cost: '9007199254740993.12345678' },
            { ...userLog, id: secondLog.id, cost: '0.87654322' },
          ],
          next_cursor: null,
        }),
      ),
      http.get('/user/request-logs/:requestId', () => HttpResponse.json(userLog)),
    )

    const wrapper = mountRequestLogs(memberUser)
    await flushPromises()

    expect(wrapper.get('[data-test="log-summary-user-cost"]').text()).toContain(
      '¥9007199254740994.00000000',
    )
    expect(wrapper.find('[data-test="log-summary-internal-cost"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('只在存在别名时展示模型解析，并将上游路由信息合并为紧凑元数据行', async () => {
    const wrapper = await mountLogs()
    const row = wrapper.get(`[data-test="request-log-${firstLog.id}"]`)

    expect(row.get('[data-test="log-model-selectors"]').text()).toContain(
      '别名解析：fast-chat → gpt-4.1-mini',
    )
    expect(row.get('[data-test="log-provider-route"]').text()).toContain(
      'audit-provider上游：provider-audit-model',
    )
    wrapper.unmount()
  })

  it('普通用户只加载有权限的筛选项，列表和详情均不显示供应商信息', async () => {
    let providerRequests = 0
    server.use(
      http.get('/admin/providers', () => {
        providerRequests += 1
        return HttpResponse.json(providers)
      }),
      http.get('/user/request-logs', () =>
        HttpResponse.json({ items: [userLog], next_cursor: null }),
      ),
      http.get('/user/request-logs/:requestId', () => HttpResponse.json(userLog)),
    )

    const wrapper = mountRequestLogs(memberUser)
    await flushPromises()

    expect(providerRequests).toBe(0)
    expect(wrapper.find('[data-test="log-user-id"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="log-provider-id"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="log-api-key-id"]').text()).toContain('Audit Key')
    expect(wrapper.get('[data-test="log-model-id"]').text()).toContain('Audit Model')
    const row = wrapper.get(`[data-test="request-log-${userLog.id}"]`)
    expect(row.text()).toContain('audit-model')
    expect(row.text()).toContain('别名解析：fast-chat → gpt-4.1-mini')
    expect(row.text()).not.toContain('audit-provider')
    expect(row.text()).not.toContain('provider-audit-model')

    await wrapper.get(`[data-test="inspect-log-${userLog.id}"]`).trigger('click')
    await flushPromises()
    expect(document.body.textContent).not.toContain('供应商 / 上游模型')
    expect(document.body.textContent).not.toContain('audit-provider')
    expect(document.body.textContent).not.toContain('provider-audit-model')
    wrapper.unmount()
  })

  it('模型身份相同或缺失时收起冗余的调用与实际模型行', async () => {
    const historicalDetail: RequestLogDetail = {
      ...detail,
      id: secondLog.id,
      requested_model: null,
      resolved_model: null,
    }
    server.use(
      http.get('/admin/request-logs', () =>
        HttpResponse.json({ items: [secondLog], next_cursor: null }),
      ),
      http.get('/admin/request-logs/:requestId', () => HttpResponse.json(historicalDetail)),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()

    const row = wrapper.get(`[data-test="request-log-${secondLog.id}"]`)
    expect(row.find('[data-test="log-model-selectors"]').exists()).toBe(false)
    await wrapper.get(`[data-test="inspect-log-${secondLog.id}"]`).trigger('click')
    await flushPromises()
    const drawerText = document.body.querySelector('.request-detail-drawer')?.textContent ?? ''
    expect(drawerText).not.toContain('别名解析：')
    wrapper.unmount()
  })

  it('模型不存在时按客户端请求名记录并显示日志，不创建或误报已删除模型', async () => {
    const missingModel: RequestLogSummary = {
      ...firstLog,
      id: '44444444-4444-4444-8444-444444444444',
      model_id: null,
      model_name: null,
      requested_model: 'future-model-9',
      resolved_model: null,
      provider_id: null,
      provider_name: null,
      model_route_id: null,
      route_upstream_model: null,
      status: 'failed',
      error_code: 'model_not_found',
      http_status: 404,
    }
    server.use(
      http.get('/admin/request-logs', () => HttpResponse.json({ items: [missingModel], next_cursor: null })),
      http.get('/admin/request-logs/:requestId', () => HttpResponse.json({
        ...missingModel,
        request_detail: { body: { model: 'future-model-9' } },
        response_detail: null,
      })),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()

    const row = wrapper.get(`[data-test="request-log-${missingModel.id}"]`)
    expect(row.text()).toContain('未登记模型：future-model-9')
    expect(row.text()).toContain('model_not_found')
    expect(row.text()).not.toContain('已删除模型')
    await wrapper.get(`[data-test="inspect-log-${missingModel.id}"]`).trigger('click')
    await flushPromises()
    const drawer = document.body.querySelector('.request-detail-drawer')
    expect(drawer?.textContent).toContain('未登记模型：future-model-9')
    expect(drawer?.textContent).not.toContain('已删除模型')
    wrapper.unmount()
  })

  it('处理中且尚无供应商或路由时显示等待状态，不误报为已删除', async () => {
    const pending: RequestLogSummary = {
      ...firstLog,
      id: '33333333-3333-4333-8333-333333333333',
      status: 'started',
      provider_id: null,
      provider_name: null,
      model_route_id: null,
      route_upstream_model: null,
      requested_model: 'gpt-6.1-sol',
      resolved_model: 'gpt-6.1-sol',
      completed_at: null,
    }
    server.use(
      http.get('/admin/request-logs', () => HttpResponse.json({ items: [pending], next_cursor: null })),
      http.get('/admin/request-logs/:requestId', () => HttpResponse.json({ ...pending, request_detail: null, response_detail: null })),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()

    const row = wrapper.get(`[data-test="request-log-${pending.id}"]`)
    expect(row.text()).toContain('等待供应商')
    expect(row.text()).toContain('等待上游路由')
    expect(row.text()).not.toContain('已删除供应商')
    expect(row.text()).not.toContain('已删除路由')
    expect(row.find('[data-test="log-model-selectors"]').exists()).toBe(false)

    await wrapper.get(`[data-test="inspect-log-${pending.id}"]`).trigger('click')
    await flushPromises()
    const drawer = document.body.querySelector('.request-detail-drawer')
    expect(drawer?.textContent).toContain('等待供应商')
    expect(drawer?.textContent).toContain('等待上游路由')
    expect(drawer?.textContent).not.toContain('已删除供应商')
    expect(drawer?.textContent).not.toContain('已删除路由')
    wrapper.unmount()
  })

  it('仅在打开抽屉后加载详情，并用 escaped pre 展示服务端脱敏 JSON', async () => {
    let detailCalls = 0
    server.use(
      http.get('/admin/request-logs', () =>
        HttpResponse.json({ items: [firstLog], next_cursor: null }),
      ),
      http.get('/admin/request-logs/:requestId', () => {
        detailCalls += 1
        return HttpResponse.json(detail)
      }),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()
    expect(detailCalls).toBe(0)

    await wrapper.get(`[data-test="inspect-log-${firstLog.id}"]`).trigger('click')
    await flushPromises()

    expect(detailCalls).toBe(1)
    expect(document.body.textContent).toContain('敏感字段已由服务端脱敏')
    expect(document.body.textContent).toContain('[REDACTED]')
    expect(document.body.textContent).toContain('缓存读取')
    expect(document.body.textContent).toContain('缓存写入')
    expect(document.body.textContent).toContain('789')
    expect(document.body.textContent).toContain('123')
    const drawerText = document.body.querySelector('.request-detail-drawer')?.textContent ?? ''
    expect(drawerText).toContain('别名解析：fast-chat → gpt-4.1-mini')
    expect(document.body.textContent).toContain('<script>window.__unsafe = true</script>')
    expect(document.body.querySelector('script')).toBeNull()
    const requestDetails = document.body.querySelector('[data-test="request-json-section"]')
    expect(requestDetails?.hasAttribute('open')).toBe(false)
    expect(requestDetails?.querySelector('pre')).not.toBeNull()
    wrapper.unmount()
  })

  it('缓存写入拆分说明收在缓存用量卡片内，不游离在卡片网格中', async () => {
    server.use(
      http.get('/admin/request-logs', () =>
        HttpResponse.json({ items: [firstLog], next_cursor: null }),
      ),
      http.get('/admin/request-logs/:requestId', () => HttpResponse.json({
        ...detail,
        cache_write_tokens_30m: 12,
        cache_write_tokens_12h: 34,
      })),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()
    await wrapper.get(`[data-test="inspect-log-${firstLog.id}"]`).trigger('click')
    await flushPromises()

    const tokenGrid = document.body.querySelector('.token-grid')
    const breakdown = tokenGrid?.querySelector('[data-test="cache-write-undifferentiated"]')
    expect(breakdown?.parentElement?.classList.contains('token-card')).toBe(true)
    expect(tokenGrid?.querySelectorAll(':scope > .token-card')).toHaveLength(3)
    expect(breakdown?.textContent).toContain('缓存写入（未区分时长）')
    expect(breakdown?.textContent).toContain('77')
    wrapper.unmount()
  })

  it('JsonViewer 提供换行 JSON 和复制按钮而不把内容写入通知', async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue()
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })
    const wrapper = mount(JsonViewer, {
      props: { title: '请求 JSON', value: { authorization: '[REDACTED]', nested: { ok: true } } },
    })

    expect(wrapper.get('pre').text()).toContain('\n  "authorization": "[REDACTED]"')
    await wrapper.get('[data-test="copy-json"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith(
      '{\n  "authorization": "[REDACTED]",\n  "nested": {\n    "ok": true\n  }\n}',
    )
    expect(wrapper.text()).toContain('已复制')
    wrapper.unmount()
  })

  it('过滤变化中止旧列表并防止陈旧响应覆盖最新会话', async () => {
    const stale = deferred<Response>()
    const abortSpy = vi
      .spyOn(AbortController.prototype, 'abort')
      .mockImplementation(() => undefined)
    let calls = 0
    server.use(
      http.get('/admin/request-logs', ({ request }) => {
        calls += 1
        if (calls === 1) return HttpResponse.json({ items: [firstLog], next_cursor: null })
        if (new URL(request.url).searchParams.get('user_id') === '2') return stale.promise
        return HttpResponse.json({ items: [secondLog], next_cursor: null })
      }),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()

    await wrapper.get('[data-test="log-user-id"]').setValue('2')
    await wrapper.get('[data-test="log-user-id"]').setValue('')
    await flushPromises()
    expect(wrapper.find(`[data-test="request-log-${secondLog.id}"]`).exists()).toBe(true)
    expect(abortSpy).toHaveBeenCalled()

    stale.resolve(HttpResponse.json({ items: [firstLog], next_cursor: null }))
    await flushPromises()
    expect(wrapper.find(`[data-test="request-log-${secondLog.id}"]`).exists()).toBe(true)
    expect(wrapper.find(`[data-test="request-log-${firstLog.id}"]`).exists()).toBe(false)
    wrapper.unmount()
  })

  it('卸载时中止列表和详情请求，迟到的详情不会进入 DOM', async () => {
    const detailGate = deferred<Response>()
    const abortSpy = vi.spyOn(AbortController.prototype, 'abort')
    server.use(
      http.get('/admin/request-logs', () =>
        HttpResponse.json({ items: [firstLog], next_cursor: null }),
      ),
      http.get('/admin/request-logs/:requestId', () => detailGate.promise),
    )
    const wrapper = mountRequestLogs()
    await flushPromises()
    await wrapper.get(`[data-test="inspect-log-${firstLog.id}"]`).trigger('click')
    await flushPromises()

    wrapper.unmount()
    detailGate.resolve(HttpResponse.json(detail))
    await flushPromises()
    expect(abortSpy).toHaveBeenCalled()
    expect(document.body.textContent).not.toContain('<script>window.__unsafe = true</script>')
  })
})

it('列表标记工具风险、显示命中原因并传递风险筛选', async () => {
  const risk = { version: 1, level: 'critical' as const, incomplete: false, findings: [{ rule: 'recursive_delete', level: 'critical' as const, reason: '删除根目录、系统目录或用户目录' }] }
  const wrapper = await mountLogs([{ ...firstLog, tool_risk_level: 'critical', tool_risk: risk }])
  expect(wrapper.get('[data-test="tool-risk-badge"]').text()).toBe('工具严重风险')
  expect(wrapper.get('.risk-detail-trigger').attributes('title')).toContain('删除根目录、系统目录或用户目录')
  let riskFilter: string | null = null
  server.use(http.get('/admin/request-logs', ({ request }) => {
    riskFilter = new URL(request.url).searchParams.get('tool_risk_level')
    return HttpResponse.json({ items: [], next_cursor: null })
  }))
  await wrapper.get('[data-test="log-tool-risk"]').setValue('risky')
  await flushPromises()
  expect(riskFilter).toBe('risky')
  wrapper.unmount()
})

it('风险详情以浅色高亮代码块展示脱敏后的工具调用方式', async () => {
  const risk: ToolRiskSummary = {
    version: 1,
    level: 'high',
    incomplete: false,
    findings: [{ rule: 'system_read', level: 'high', reason: '访问系统账号或安全配置文件' }],
    calls: [{ tool: 'exec_command', kind: 'shell', arguments: { cmd: 'cat /etc/passwd' } }],
  }
  const riskyDetail: RequestLogDetail = {
    ...detail,
    tool_risk_level: 'high',
    tool_risk: risk,
  }
  const wrapper = await mountLogs([{ ...firstLog, tool_risk_level: 'high', tool_risk: risk }])
  server.use(http.get('/admin/request-logs/:requestId', () => HttpResponse.json(riskyDetail)))
  await wrapper.get(`[data-test="inspect-log-${firstLog.id}"]`).trigger('click')
  await flushPromises()
  const call = wrapper.get('[data-test="tool-risk-call-0"]')
  expect(call.text()).toContain('exec_command')
  expect(call.get('pre').text()).toContain('cat /etc/passwd')
  expect(call.get('.syntax-command').text()).toBe('cat')
  expect(call.get('pre').element.className).toContain('risk-code')
  wrapper.unmount()
})
