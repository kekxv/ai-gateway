import { flushPromises, mount } from '@vue/test-utils'
import { ElMessageBox, type MessageBoxData } from 'element-plus'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { createPinia, setActivePinia } from 'pinia'
import { defineComponent } from 'vue'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'

import type {
  CurrentUser,
  ModelResponse,
  ModelRouteResponse,
  ProviderResponse,
} from '@/api/types'
import ModelCard from '@/components/models/ModelCard.vue'
import ModelFormDrawer from '@/components/models/ModelFormDrawer.vue'
import RouteFormDrawer from '@/components/models/RouteFormDrawer.vue'
import { routes } from '@/router'
import { useAuthStore } from '@/stores/auth'
import ModelsView from '@/views/ModelsView.vue'

vi.mock('vue-echarts', () => ({
  default: defineComponent({
    name: 'VChartStub',
    props: { option: { type: Object, required: true } },
    template: '<div class="v-chart-stub" />',
  }),
}))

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

async function waitForFormErrors(): Promise<void> {
  await new Promise((resolve) => window.setTimeout(resolve, 120))
  await flushPromises()
}

const modelFixture: ModelResponse = {
  id: 1,
  canonical_name: 'gpt-4.1',
  display_name: 'GPT 4.1',
  input_price_per_million: '2.00000000',
  output_price_per_million: '8.00000000',
  cache_read_price_per_million: '0.50000000',
  cache_write_price_per_million: '2.50000000',
  price_multiplier: 1.0,
  enabled: true,
  routing_strategy: 'weighted_random',
  created_at: '2026-07-22T08:00:00Z',
  updated_at: '2026-07-22T08:00:00Z',
}

const scientificZeroFixture: ModelResponse = {
  ...modelFixture,
  id: 2,
  canonical_name: 'zero-price-model',
  display_name: '零价格模型',
  input_price_per_million: '0E-8',
  output_price_per_million: '0E-8',
  cache_read_price_per_million: '0E-8',
  cache_write_price_per_million: '0E-8',
}

const providerFixture: ProviderResponse = {
  id: 11,
  name: 'OpenAI 主线路',
  has_credential: true,
  proxy: { mode: 'inherit', url: null, auth_type: null, has_auth: false },
  enabled: true,
  auto_load_models: false,
  model_sync_interval_seconds: 3600,
  last_model_sync_at: null,
  cost_multiplier: 1.0,
  public_multiplier: 1.0,
  protocols: [
    {
      id: 111,
      protocol: 'openai',
      base_url: 'https://api.example.com/v1',
      websocket_url: null,
      has_extra_headers: false,
      supports_responses: true,
      enabled: true,
    },
  ],
}

const routeFixture: ModelRouteResponse = {
  id: 201,
  model_id: 1,
  provider_id: 11,
  upstream_model: 'gpt-4.1-2026-04-14',
  weight: 100,
  enabled: true,
  source: 'manual',
  runtime_state: 'closed',
  consecutive_failures: 0,
  disabled_until: null,
  last_error_code: null,
  last_error_at: null,
}

const adminUser: CurrentUser = {
  id: 1,
  email: 'admin@example.com',
  role: 'admin',
  is_active: true,
  totp_enabled: false,
  created_at: '2026-07-22T00:00:00Z',
  updated_at: '2026-07-22T00:00:00Z',
}

const regularUser: CurrentUser = {
  ...adminUser,
  id: 2,
  email: 'member@example.com',
  role: 'user',
}

const server = setupServer()

beforeAll(() => {
  server.listen({ onUnhandledRequest: 'error' })
})

beforeEach(() => {
  setActivePinia(createPinia())
  useAuthStore().user = adminUser
})

afterEach(() => {
  ElMessageBox.close()
  vi.unstubAllEnvs()
  vi.restoreAllMocks()
  server.resetHandlers()
  document.body.innerHTML = ''
})

afterAll(() => {
  server.close()
})

function useCatalog(
  models: ModelResponse[] = [modelFixture],
  modelRoutes: ModelRouteResponse[] = [routeFixture],
  providers: ProviderResponse[] = [providerFixture],
): void {
  server.use(
    http.get('/admin/models', () => HttpResponse.json(models)),
    http.get('/admin/providers', () => HttpResponse.json(providers)),
    http.get('/admin/providers/:providerId/models', ({ params }) => HttpResponse.json([{
      id: 700 + Number(params.providerId),
      provider_id: Number(params.providerId),
      upstream_name: 'gpt-4.1-upstream',
      display_name: '上游 GPT 4.1',
      pricing_unit: 'money',
      model_types: ['text'],
      pi_context_window: null,
      pi_max_tokens: null,
      pi_reasoning: null,
      input_price_per_million: '1.00000000',
      output_price_per_million: '2.00000000',
      cache_read_price_per_million: null,
      cache_write_price_per_million: null,
      cache_write_30m_price_per_million: null,
      cache_write_12h_price_per_million: null,
    }])),
    http.get('/admin/model-routes', ({ request }) => {
      const modelId = new URL(request.url).searchParams.get('model_id')
      return HttpResponse.json(
        modelId === null
          ? modelRoutes
          : modelRoutes.filter((route) => route.model_id === Number(modelId)),
      )
    }),
  )
}

describe('模型管理', () => {
  it('隐藏过时模型与现有模型列表筛选组合使用且不修改模型', async () => {
    localStorage.removeItem('gateway.models.hide-deprecated')
    useCatalog([
      { ...modelFixture, canonical_name: 'claude-opus-4-7', display_name: 'Claude Opus 4.7' },
      { ...modelFixture, id: 2, canonical_name: 'claude-opus-5-5', display_name: 'Claude Opus 5.5' },
      { ...modelFixture, id: 3, canonical_name: 'custom', display_name: '本地模型' },
    ])
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()
    expect(wrapper.get('[data-test="model-card-1"]').text()).toContain('过时模型')
    await wrapper.get('[data-test="hide-deprecated-models"]').setValue(true)
    expect(wrapper.find('[data-test="model-card-1"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="model-card-2"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="model-card-3"]').exists()).toBe(true)
    expect(localStorage.getItem('gateway.models.hide-deprecated')).toBe('true')
    await wrapper.get('[data-test="hide-deprecated-models"]').setValue(false)
    expect(wrapper.find('[data-test="model-card-1"]').exists()).toBe(true)
    wrapper.unmount()
    localStorage.removeItem('gateway.models.hide-deprecated')
  })
  it('默认显示列表，支持切换卡片并保存样式偏好', async () => {
    localStorage.removeItem('gateway.models.view')
    useCatalog()
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()
    expect(wrapper.get('[aria-label="模型显示方式"] button:first-child').attributes('aria-pressed')).toBe('true')
    expect(wrapper.get('.models-grid').classes()).toContain('is-list')
    await wrapper.get('[aria-label="模型显示方式"] button:last-child').trigger('click')
    expect(wrapper.get('.models-grid').classes()).toContain('is-card')
    expect(localStorage.getItem('gateway.models.view')).toBe('card')
    wrapper.unmount()
  })

  it('模型卡片和表单不再提供别名管理', async () => {
    useCatalog()
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()
    const card = wrapper.get('[data-test="model-card-1"]')
    expect(card.find('.aliases-section').exists()).toBe(false)
    await wrapper.get('[data-test="edit-model-1"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[data-test="add-model-alias"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('模型别名')
    wrapper.unmount()
  })

  it('模型删除存在历史时用弹窗询问是否停用', async () => {
    useCatalog()
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValueOnce({ value: '', action: 'confirm' } as MessageBoxData)
    server.use(http.delete('/admin/models/1', () => HttpResponse.json({ detail: { code: 'model_has_history', message: 'history' } }, { status: 409 })))
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('[data-test="delete-model-1"]').trigger('click')
    await flushPromises()
    expect(document.body.querySelector('.el-message-box__title')?.textContent).toContain('模型已有请求历史')
    expect(document.body.querySelector('.el-message-box__content')?.textContent).toContain('改为停用')
    document.querySelector<HTMLElement>('.el-message-box__btns .el-button:not(.el-button--primary)')?.click()
    await new Promise((resolve) => window.setTimeout(resolve, 120))
    await flushPromises()
    expect(wrapper.get('[data-test="model-status-1"]').text()).toContain('已启用')
    wrapper.unmount()
  })
  it('按模型分类筛选并显示自定义分类，提供独立价格对比入口', async () => {
    vi.stubEnv('BASE_URL', '/console/')
    useCatalog([{ ...modelFixture, category: 'openai' }, { ...modelFixture, id: 2, canonical_name: 'local', display_name: 'Local', category: '本地模型' }])
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()
    expect(wrapper.get('[data-test="model-category-1"]').text()).toBe('openai')
    expect(wrapper.get('a.comparison-link').attributes('href')).toBe('/console/model-price-comparison')
    await wrapper.get('[data-test="model-category-filter"]').setValue('本地模型')
    expect(wrapper.find('[data-test="model-card-1"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="model-card-2"]').text()).toContain('本地模型')
    wrapper.unmount()
  })

  it('公共模型表单提交自定义分类且不显示内部价格', async () => {
    const wrapper = mount(ModelFormDrawer, { props: { modelValue: true, model: { ...modelFixture, category: 'openai' }, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="model-category"]').setValue('本地分类')
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    expect(wrapper.emitted('submit')?.[0]).toEqual([{ category: '本地分类' }])
    expect(wrapper.text()).not.toContain('内部价格')
    wrapper.unmount()
  })
  it('模型价格匹配按模式自动填入短长上下文阶梯报价', async () => {
    const wrapper = mount(ModelFormDrawer, { props: { modelValue: true, model: null, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="model-canonical-name"]').setValue('gpt-6.3-astra')
    await wrapper.get('[data-test="model-display-name"]').setValue('GPT-6.3 Astra')
    await wrapper.get('[data-test="auto-match-model-price"]').trigger('click')
    expect((wrapper.get('[data-validation="model-input-price"] input').element as HTMLInputElement).value).toBe('8')
    expect((wrapper.get('[data-validation="model-output-price"] input').element as HTMLInputElement).value).toBe('40')
    expect(wrapper.findAll('[data-test^="model-tier-input-"]')).toHaveLength(2)
    expect((wrapper.get('[data-test="model-tier-limit-0"] input').element as HTMLInputElement).value).toBe('272')
    expect((wrapper.get('[data-test="model-tier-input-1"]').element as HTMLInputElement).value).toBe('16')
    await wrapper.get('[data-test="model-price-variant"]').setValue('fast')
    await wrapper.get('[data-test="apply-model-price-preset"]').trigger('click')
    expect((wrapper.get('[data-validation="model-input-price"] input').element as HTMLInputElement).value).toBe('16')
    expect((wrapper.get('[data-test="model-tier-input-1"]').element as HTMLInputElement).value).toBe('32')
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    const payload = wrapper.emitted('submit')?.[0]?.[0] as { price_tiers?: Array<{ max_input_tokens: number | null; input_price_per_million: string }> }
    expect(payload.price_tiers).toEqual([
      expect.objectContaining({ max_input_tokens: 272000, input_price_per_million: '16' }),
      expect.objectContaining({ max_input_tokens: null, input_price_per_million: '32' }),
    ])
    wrapper.unmount()
  })
  it('隐藏过时预设后仍能按旧模型名称自动匹配价格', async () => {
    localStorage.removeItem('gateway.price-presets.hide-deprecated')
    const wrapper = mount(ModelFormDrawer, { props: { modelValue: true, model: null, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="model-canonical-name"]').setValue('gpt-4.1')
    await wrapper.get('[data-test="model-display-name"]').setValue('GPT-4.1')
    await wrapper.get('.price-preset-select input[type="checkbox"]').setValue(true)
    await wrapper.get('[data-test="auto-match-model-price"]').trigger('click')
    expect((wrapper.get('[data-validation="model-input-price"] input').element as HTMLInputElement).value).toBe('2')
    expect((wrapper.get('.price-preset-select select').element as HTMLSelectElement).value).toBe('openai-gpt-4-1')
    wrapper.unmount()
    localStorage.removeItem('gateway.price-presets.hide-deprecated')
  })
  it('模型价格匹配会把峰谷报价映射为可编辑并参与计费的时段规则', async () => {
    const wrapper = mount(ModelFormDrawer, { props: { modelValue: true, model: null, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="model-canonical-name"]').setValue('deepseek-v4-flash')
    await wrapper.get('[data-test="model-display-name"]').setValue('DeepSeek V4 Flash')
    await wrapper.get('[data-test="auto-match-model-price"]').trigger('click')
    expect(wrapper.findAll('[data-test^="model-time-rule-context-limit-"]')).toHaveLength(3)
    expect((wrapper.get('[data-test="model-time-rule-input-1"]').element as HTMLInputElement).value).toBe('0.3')
    expect((wrapper.get('[data-test="model-time-rule-input-0"]').element as HTMLInputElement).value).toBe('0.15')
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    const payload = wrapper.emitted('submit')?.[0]?.[0] as { time_price_rules?: Array<{ start_time: string; max_input_tokens?: number | null; input_price_per_million: string }> }
    expect(payload.time_price_rules).toEqual([
      expect.objectContaining({ start_time: '00:00:00', max_input_tokens: null, input_price_per_million: '0.15' }),
      expect.objectContaining({ start_time: '09:00:00', max_input_tokens: null, input_price_per_million: '0.3' }),
      expect.objectContaining({ start_time: '21:00:00', max_input_tokens: null, input_price_per_million: '0.15' }),
    ])
    wrapper.unmount()
  })
  it('通过独立懒加载路由提供模型页面', async () => {
    const shellRoute = routes.find((route) => route.path === '/')
    const modelRoute = shellRoute?.children?.find((route) => route.name === 'models')
    if (typeof modelRoute?.component !== 'function') {
      throw new Error('模型路由不是懒加载组件')
    }

    const loadModels = modelRoute.component as () => Promise<{ default: unknown }>
    const loadedModule = await loadModels()
    expect(loadedModule.default).toBe(ModelsView)
  })

  it('普通用户只从自助目录浏览可用模型且看不到管理和路由信息', async () => {
    useAuthStore().user = regularUser
    let adminModelsRequests = 0
    let providerRequests = 0
    let routeRequests = 0
    server.use(
      http.get('/user/models', () =>
        HttpResponse.json([
          {
            ...modelFixture,
          },
        ]),
      ),
      http.get('/admin/models', () => {
        adminModelsRequests += 1
        return HttpResponse.json([])
      }),
      http.get('/admin/providers', () => {
        providerRequests += 1
        return HttpResponse.json([])
      }),
      http.get('/admin/model-routes', () => {
        routeRequests += 1
        return HttpResponse.json([])
      }),
    )

    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    expect(wrapper.get('.page-header h1').text()).toBe('可用模型')
    expect(wrapper.get('[data-test="model-card-1"]').text()).toContain('GPT 4.1')
    expect(wrapper.text()).not.toContain('别名')
    expect(wrapper.find('[data-test="create-model"]').exists()).toBe(false)
    expect(wrapper.find('[data-test^="edit-model-"]').exists()).toBe(false)
    expect(wrapper.find('[data-test^="delete-model-"]').exists()).toBe(false)
    expect(wrapper.find('[data-test^="create-route-"]').exists()).toBe(false)
    expect(wrapper.find('[data-test^="price-comparison-toggle-"]').exists()).toBe(false)
    expect(wrapper.find('[data-test^="compare-model-"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="price-comparison-open"]').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('模型路由')
    expect(wrapper.text()).not.toContain('成本倍率')
    expect(wrapper.findComponent(ModelFormDrawer).exists()).toBe(false)
    expect(wrapper.findComponent(RouteFormDrawer).exists()).toBe(false)
    expect(adminModelsRequests).toBe(0)
    expect(providerRequests).toBe(0)
    expect(routeRequests).toBe(0)
    wrapper.unmount()
  })

  it('将启用模型按可用、无可用路由和无健康路由分区', async () => {
    const noUsableRoute = { ...scientificZeroFixture, id: 3, canonical_name: 'no-usable-route' }
    const unhealthyRoute = { ...scientificZeroFixture, id: 4, canonical_name: 'unhealthy-route' }
    useCatalog(
      [modelFixture, noUsableRoute, unhealthyRoute],
      [
        routeFixture,
        { ...routeFixture, id: 203, model_id: unhealthyRoute.id, runtime_state: 'open' },
      ],
    )
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    const availableGroup = wrapper.get('[data-test="available-model-group"]')
    const noUsableRouteGroup = wrapper.get('[data-test="no-usable-route-model-group"]')
    const unhealthyRouteGroup = wrapper.get('[data-test="unhealthy-route-model-group"]')
    expect(availableGroup.text()).toContain('可用')
    expect(availableGroup.find('[data-test="model-card-1"]').exists()).toBe(true)
    expect(noUsableRouteGroup.text()).toContain('无可用路由')
    expect(noUsableRouteGroup.find('[data-test="model-card-3"]').exists()).toBe(true)
    expect(unhealthyRouteGroup.text()).toContain('无健康路由')
    expect(unhealthyRouteGroup.find('[data-test="model-card-4"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('将停用模型独立分区并显示数量', async () => {
    const disabledModel = { ...scientificZeroFixture, enabled: false }
    useCatalog([modelFixture, disabledModel], [])
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    const noUsableRouteGroup = wrapper.get('[data-test="no-usable-route-model-group"]')
    const disabledGroup = wrapper.get('[data-test="disabled-model-group"]')
    expect(noUsableRouteGroup.text()).toContain('无可用路由')
    expect(noUsableRouteGroup.text()).toContain('1 个')
    expect(noUsableRouteGroup.find('[data-test="model-card-1"]').exists()).toBe(true)
    expect(noUsableRouteGroup.find('[data-test="model-card-2"]').exists()).toBe(false)
    expect(disabledGroup.text()).toContain('已停用')
    expect(disabledGroup.text()).toContain('1 个')
    expect(disabledGroup.find('[data-test="model-card-2"]').exists()).toBe(true)
    expect(disabledGroup.find('[data-test="model-card-1"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('用状态页签、分类筛选和紧凑卡片组织模型目录', async () => {
    const disabledModel = { ...scientificZeroFixture, enabled: false }
    useCatalog([modelFixture, disabledModel])
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    const statusTabs = wrapper.get('[data-test="model-status-tabs"]')
    expect(statusTabs.text()).toContain('全部模型 2')
    expect(statusTabs.text()).toContain('已启用 1')
    expect(statusTabs.text()).toContain('已停用 1')
    expect(statusTabs.attributes('role')).toBe('group')
    const statusFilters = statusTabs.findAll('button')
    expect(statusFilters.map((button) => button.attributes('aria-pressed'))).toEqual([
      'true',
      'false',
      'false',
    ])
    expect(wrapper.find('[data-test="provider-filter"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="model-card-1"] [data-test="model-fee-panel"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="compact-price-details-1"]').attributes('aria-expanded')).toBe('false')
    expect(wrapper.get('[data-test="model-card-1"] [data-test="model-route-footer"]')).toBeTruthy()

    await statusFilters[2]?.trigger('click')
    expect(wrapper.find('[data-test="available-model-group"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="disabled-model-group"] [data-test="model-card-2"]')).toBeTruthy()
    expect(statusFilters.map((button) => button.attributes('aria-pressed'))).toEqual([
      'false',
      'false',
      'true',
    ])

    wrapper.unmount()
  })

  it('按名称升序显示模型', async () => {
    const alpha = {
      ...scientificZeroFixture,
      id: 3,
      canonical_name: 'alpha',
      display_name: 'Alpha',
      enabled: false,
    }
    const bravo = {
      ...scientificZeroFixture,
      id: 4,
      canonical_name: 'bravo',
      display_name: 'Bravo',
      enabled: false,
    }
    const zulu = {
      ...scientificZeroFixture,
      id: 2,
      canonical_name: 'zulu',
      display_name: 'Zulu',
      enabled: false,
    }
    useCatalog([zulu, alpha, bravo], [])
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    const cards = wrapper
      .get('[data-test="disabled-model-group"]')
      .findAll('[data-test^="model-card-"]')
    expect(cards.map((card) => card.attributes('data-test'))).toEqual([
      'model-card-3',
      'model-card-4',
      'model-card-2',
    ])
    wrapper.unmount()
  })

  it('通过快捷操作停用模型并将它移入已停用分区', async () => {
    const patchBodies: unknown[] = []
    useCatalog()
    server.use(
      http.patch('/admin/models/1', async ({ request }) => {
        patchBodies.push(await request.json())
        return HttpResponse.json({ ...modelFixture, enabled: false })
      }),
    )
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    await wrapper.get('[data-test="toggle-model-1"]').trigger('click')
    await flushPromises()

    expect(patchBodies).toEqual([{ enabled: false }])
    expect(wrapper.get('[data-test="disabled-model-group"]').find('[data-test="model-card-1"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('将模型操作按钮置于标题下方的独立一行', async () => {
    useCatalog()
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    const card = wrapper.get('[data-test="model-card-1"]')
    expect(card.find('.card-header .card-actions').exists()).toBe(false)
    expect(card.find('.card-header + .card-actions').exists()).toBe(true)
    wrapper.unmount()
  })

  it('提交模型并原样保留精确价格字符串', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: { modelValue: true, model: null, submitting: false, onSubmit },
      attachTo: document.body,
    })
    await flushPromises()

    await wrapper.get('[data-test="model-canonical-name"]').setValue('gpt-4.1')
    await wrapper.get('[data-test="model-display-name"]').setValue('GPT 4.1')
    await wrapper.get('[data-test="model-input-price"]').setValue('2.00000000')
    await wrapper.get('[data-test="model-output-price"]').setValue('8.00000000')
    await wrapper.get('[data-test="model-cache-read-price"]').setValue('0.50000000')
    await wrapper.get('[data-test="model-cache-write-price"]').setValue('2.50000000')
    await wrapper.get('[data-test="model-submit"]').trigger('click')

    expect(onSubmit).toHaveBeenCalledWith({
      canonical_name: 'gpt-4.1',
      display_name: 'GPT 4.1',
      model_types: ['text'],
      input_price_per_million: '2.00000000',
      output_price_per_million: '8.00000000',
      cache_read_price_per_million: '0.50000000',
      cache_write_price_per_million: '2.50000000',
      cache_write_30m_price_per_million: null,
      cache_write_12h_price_per_million: null,
      price_multiplier: 1.0,
      price_tiers: [],
      time_price_rules: [],
      enabled: true,
      routing_strategy: 'weighted_random',
    })
    wrapper.unmount()
  })

  it('提交多个模型类型与按星期选择的时段价格规则', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: { modelValue: true, model: null, submitting: false, onSubmit },
      attachTo: document.body,
    })
    await flushPromises()

    await wrapper.get('[data-test="model-canonical-name"]').setValue('image-generator')
    await wrapper.get('[data-test="model-display-name"]').setValue('Image Generator')
    await wrapper.get('[data-test="model-type-image"] input').setValue(true)
    await wrapper.get('[data-test="add-model-time-price-rule"]').trigger('click')
    await wrapper.get('[data-test="model-time-rule-day-0-5"]').trigger('click')
    await wrapper.get('[data-test="model-time-rule-start-0"]').setValue('14:00:00')
    await wrapper.get('[data-test="model-time-rule-end-0"]').setValue('18:00:00')
    await wrapper.get('form').trigger('submit')

    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        model_types: ['text', 'image'],
        time_price_rules: [
          {
            weekdays: [0, 1, 2, 3, 4, 5],
            start_time: '14:00:00',
            end_time: '18:00:00',
            effective_at: null,
            max_input_tokens: null,
            input_price_per_million: '0',
            output_price_per_million: '0',
            cache_read_price_per_million: '0',
            cache_write_price_per_million: '0',
            cache_write_30m_price_per_million: null,
            cache_write_12h_price_per_million: null,
          },
        ],
      }),
    )
    wrapper.unmount()
  })

  it('使用紧凑复选按钮组展示模型类型并保留类型选择器', async () => {
    const wrapper = mount(ModelFormDrawer, {
      props: { modelValue: true, model: null, submitting: false },
      attachTo: document.body,
    })
    await flushPromises()

    const modelTypeGroup = wrapper.get('[data-test="model-type-group"]')
    expect(modelTypeGroup.classes()).toContain('model-type-checkboxes')
    const modelTypeButtons = modelTypeGroup.findAll('.el-checkbox-button')
    expect(modelTypeButtons).toHaveLength(6)
    expect(modelTypeButtons.every((button) => button.classes().includes('el-checkbox-button--small'))).toBe(true)
    expect(wrapper.get('[data-test="model-type-text"] input').element).toBeInstanceOf(HTMLInputElement)
    expect(wrapper.get('[data-test="model-type-image"] input').element).toBeInstanceOf(HTMLInputElement)

    wrapper.unmount()
  })

  it('要求至少选择一种模型类型', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: { modelValue: true, model: null, submitting: false, onSubmit },
      attachTo: document.body,
    })
    await flushPromises()

    await wrapper.get('[data-test="model-canonical-name"]').setValue('image-only')
    await wrapper.get('[data-test="model-display-name"]').setValue('Image Only')
    await wrapper.get('[data-test="model-type-text"] input').setValue(false)
    await wrapper.get('form').trigger('submit')
    await waitForFormErrors()

    expect(onSubmit).not.toHaveBeenCalled()
    expect(wrapper.get('[data-validation="model-types"]').text()).toContain('请至少选择一种模型类型')
    wrapper.unmount()
  })

  it('紧凑列表默认收起完整费率，展开后展示缓存价格并可再次收起', async () => {
    useCatalog()
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    expect(wrapper.text()).not.toContain('缓存读取价格：')
    await wrapper.get('[data-test="compact-price-details-1"]').trigger('click')
    expect(wrapper.text()).toContain('缓存读取价格：')
    expect(wrapper.text()).toContain('缓存写入价格：')
    expect(wrapper.text()).toContain('¥0.50000000')
    expect(wrapper.text()).toContain('¥2.50000000')
    await wrapper.get('[data-test="compact-price-details-1"]').trigger('click')
    expect(wrapper.find('[data-test="model-fee-panel"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('默认收起分段价格，并在展开后展示每个分段的长度范围与四类价格', async () => {
    const wrapper = mount(ModelCard, {
      props: {
        model: {
          ...modelFixture,
          price_tiers: [
            {
              id: 301,
              max_input_tokens: 272000,
              input_price_per_million: '3.00000000',
              output_price_per_million: '15.00000000',
              cache_read_price_per_million: '0.30000000',
              cache_write_price_per_million: '3.75000000',
            },
            {
              id: 302,
              max_input_tokens: null,
              input_price_per_million: '6.00000000',
              output_price_per_million: '22.50000000',
              cache_read_price_per_million: '0.60000000',
              cache_write_price_per_million: '7.50000000',
            },
          ],
        },
        routes: [],
        providers: [],
      },
    })

    expect(wrapper.find('[data-test="model-price-tier-301"]').exists()).toBe(false)
    await wrapper.get('[data-test="model-price-details-1"]').trigger('click')

    const tiers = wrapper.findAll('[data-test^="model-price-tier-"]')
    expect(tiers).toHaveLength(2)
    expect(tiers[0]?.get('.price-tier__header').text()).toContain('Length ≤ 272K')
    expect(tiers[1]?.get('.price-tier__header').text()).toContain('不限长度')
    expect(
      tiers[0]?.findAll('.price-metric').map((metric) => [
        metric.get('.price-metric__label').text(),
        metric.get('.price-metric__value').text(),
      ]),
    ).toEqual([
      ['输入', '¥3.00000000'],
      ['输出', '¥15.00000000'],
      ['缓存读取', '¥0.30000000'],
      ['缓存写入', '¥3.75000000'],
      ['缓存写入（30 分钟）', '自动（¥3.00000000 × 1.25）'],
      ['缓存写入（12 小时）', '自动（¥3.00000000 × 2.5）'],
    ])
    wrapper.unmount()
  })

  it('在基础价格和分段价格模型卡片展示全部类型并复制规范名称', async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue()
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    })
    const baseCard = mount(ModelCard, {
      props: {
        model: { ...modelFixture, model_types: ['text', 'image'] },
        routes: [],
        providers: [],
      },
    })
    const tieredCard = mount(ModelCard, {
      props: {
        model: {
          ...modelFixture,
          model_types: ['text', 'image'],
          price_tiers: [
            {
              id: 301,
              max_input_tokens: null,
              input_price_per_million: '3.00000000',
              output_price_per_million: '15.00000000',
              cache_read_price_per_million: '0.30000000',
              cache_write_price_per_million: '3.75000000',
            },
          ],
        },
        routes: [],
        providers: [],
      },
    })

    for (const card of [baseCard, tieredCard]) {
      expect(card.text()).toContain('文本')
      expect(card.text()).toContain('图像理解')
      expect(card.get('[data-test="copy-model-canonical-1"]').attributes('aria-label')).toBe(
        '复制规范名称 gpt-4.1',
      )
    }
    await tieredCard.get('[data-test="copy-model-canonical-1"]').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('gpt-4.1')

    baseCard.unmount()
    tieredCard.unmount()
  })

  it('对外模型页面只配置售价，不提供成本比较入口', async () => {
    const firstModel = {
      ...modelFixture,
      price_multiplier: '1.25',
    } satisfies ModelResponse
    const firstProvider = {
      ...providerFixture,
      cost_multiplier: '0.50',
      public_multiplier: '2.00',
    } satisfies ProviderResponse
    const secondProvider = {
      ...providerFixture,
      id: 12,
      name: '第二供应商不应展示',
      cost_multiplier: '1.50',
      public_multiplier: '3.00',
      protocols: providerFixture.protocols.map((protocol) => ({ ...protocol, id: 121 })),
    } satisfies ProviderResponse
    const disabledProvider = {
      ...providerFixture,
      id: 13,
      name: '停用供应商不应计价',
      enabled: false,
      cost_multiplier: '9.00',
      public_multiplier: '9.00',
      protocols: providerFixture.protocols.map((protocol) => ({ ...protocol, id: 131 })),
    } satisfies ProviderResponse
    const noProtocolProvider = {
      ...providerFixture,
      id: 14,
      name: '无协议供应商不应计价',
      cost_multiplier: '8.00',
      public_multiplier: '8.00',
      protocols: providerFixture.protocols.map((protocol) => ({
        ...protocol,
        id: 141,
        enabled: false,
      })),
    } satisfies ProviderResponse
    const disabledRouteProvider = {
      ...providerFixture,
      id: 15,
      name: '停用路由供应商不应计价',
      cost_multiplier: '7.00',
      public_multiplier: '7.00',
      protocols: providerFixture.protocols.map((protocol) => ({ ...protocol, id: 151 })),
    } satisfies ProviderResponse
    const secondModel = {
      ...scientificZeroFixture,
      display_name: 'Claude Sonnet',
      canonical_name: 'claude-sonnet',
      input_price_per_million: '4.00000000',
      output_price_per_million: '12.00000000',
      cache_read_price_per_million: '1.00000000',
      cache_write_price_per_million: '3.00000000',
      price_tiers: [
        {
          id: 401,
          max_input_tokens: 272000,
          input_price_per_million: '4.00000000',
          output_price_per_million: '12.00000000',
          cache_read_price_per_million: '1.00000000',
          cache_write_price_per_million: '3.00000000',
        },
        {
          id: 402,
          max_input_tokens: null,
          input_price_per_million: '5.00000000',
          output_price_per_million: '15.00000000',
          cache_read_price_per_million: '1.50000000',
          cache_write_price_per_million: '4.00000000',
        },
      ],
    } satisfies ModelResponse
    useCatalog(
      [firstModel, secondModel],
      [
        routeFixture,
        { ...routeFixture, id: 202, model_id: secondModel.id, provider_id: secondProvider.id },
        { ...routeFixture, id: 203, provider_id: secondProvider.id },
        { ...routeFixture, id: 204, provider_id: disabledProvider.id },
        { ...routeFixture, id: 205, provider_id: noProtocolProvider.id },
        { ...routeFixture, id: 206, provider_id: disabledRouteProvider.id, enabled: false },
      ],
      [
        firstProvider,
        secondProvider,
        disabledProvider,
        noProtocolProvider,
        disabledRouteProvider,
      ],
    )
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    expect(wrapper.find('[data-test="price-comparison-open"]').exists()).toBe(false)
    expect(wrapper.find('[data-test^="compare-model-"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('输入 / 百万 Token')
    expect(wrapper.text()).not.toContain('成本比对')
    wrapper.unmount()
  })

  it('在紧凑分段编辑卡片中用 K 回填长度并按整数 Token 提交', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: {
        modelValue: true,
        model: {
          ...modelFixture,
          price_tiers: [
            {
              id: 301,
              max_input_tokens: 272000,
              input_price_per_million: '3.00000000',
              output_price_per_million: '15.00000000',
              cache_read_price_per_million: '0.30000000',
              cache_write_price_per_million: '3.75000000',
            },
            {
              id: 302,
              max_input_tokens: null,
              input_price_per_million: '6.00000000',
              output_price_per_million: '22.50000000',
              cache_read_price_per_million: '0.60000000',
              cache_write_price_per_million: '7.50000000',
            },
          ],
        },
        submitting: false,
        onSubmit,
      },
      attachTo: document.body,
    })
    await flushPromises()

    const rows = wrapper.findAll('.tier-row')
    expect(rows).toHaveLength(2)
    expect(rows[0]?.get('.tier-limit-field').text()).toContain('长度上限')
    expect(
      (wrapper.get('[data-test="model-tier-limit-0"] input').element as HTMLInputElement).value,
    ).toBe('272')
    const unit = wrapper.get('[data-test="model-tier-limit-unit-0"]')
    expect(unit.element).toHaveProperty('value', 'k')
    await unit.setValue('token')
    expect(wrapper.get('[data-test="model-tier-limit-0"] input').element).toHaveProperty(
      'value',
      '272000',
    )
    await unit.setValue('k')
    await wrapper.get('[data-test="model-tier-limit-0"] input').setValue('1.001')
    expect(rows[1]?.get('.tier-limit-field').text()).toContain('不限长度（最终分段）')
    expect(rows[1]?.find('[data-test="model-tier-limit-1"]').exists()).toBe(false)
    expect(rows.every((row) => row.findAll('.tier-price-grid .el-form-item').length === 6)).toBe(
      true,
    )
    expect(wrapper.get('[data-test="model-tier-input-0"]').element).toHaveProperty(
      'value',
      '3.00000000',
    )
    expect(wrapper.get('[data-test="model-tier-output-0"]').element).toHaveProperty(
      'value',
      '15.00000000',
    )
    expect(wrapper.get('[data-test="model-tier-cache-read-1"]').element).toHaveProperty(
      'value',
      '0.60000000',
    )
    expect(wrapper.get('[data-test="model-tier-cache-write-1"]').element).toHaveProperty(
      'value',
      '7.50000000',
    )
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    const payload = onSubmit.mock.calls[0]?.[0] as {
      price_tiers?: Array<{ max_input_tokens: number | null }>
    }
    expect(payload.price_tiers?.[0]?.max_input_tokens).toBe(1001)
    wrapper.unmount()
  })

  it('拒绝超过安全整数范围的分段长度', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: {
        modelValue: true,
        model: {
          ...modelFixture,
          price_tiers: [
            {
              id: 301,
              max_input_tokens: 272000,
              input_price_per_million: '3',
              output_price_per_million: '15',
              cache_read_price_per_million: '0.3',
              cache_write_price_per_million: '3.75',
            },
            {
              id: 302,
              max_input_tokens: null,
              input_price_per_million: '6',
              output_price_per_million: '22.5',
              cache_read_price_per_million: '0.6',
              cache_write_price_per_million: '7.5',
            },
          ],
        },
        submitting: false,
        onSubmit,
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.get('[data-test="model-tier-limit-unit-0"]').element).toHaveProperty(
      'value',
      'k',
    )
    await wrapper
      .get('[data-test="model-tier-limit-0"] input')
      .setValue(String(Number.MAX_SAFE_INTEGER))
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    await waitForFormErrors()

    expect(
      wrapper.get('[data-validation="model-price-tier-0"] .el-form-item__error').text(),
    ).toContain('安全整数')
    expect(onSubmit).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('增删分段后始终将最后一档标记为不限长度', async () => {
    const wrapper = mount(ModelFormDrawer, {
      props: { modelValue: true, model: null, submitting: false },
      attachTo: document.body,
    })
    await flushPromises()

    await wrapper.get('[data-test="add-model-price-tier"]').trigger('click')
    expect(wrapper.get('.tier-limit-field').text()).toContain('不限长度（最终分段）')

    await wrapper.get('[data-test="add-model-price-tier"]').trigger('click')
    const rows = wrapper.findAll('.tier-row')
    expect(rows).toHaveLength(2)
    expect(rows[0]?.find('[data-test="model-tier-limit-0"]').exists()).toBe(true)
    expect(rows[1]?.get('.tier-limit-field').text()).toContain('不限长度（最终分段）')

    await wrapper.get('[data-test="remove-model-price-tier-1"]').trigger('click')
    expect(wrapper.findAll('.tier-row')).toHaveLength(1)
    expect(wrapper.get('.tier-limit-field').text()).toContain('不限长度（最终分段）')
    wrapper.unmount()
  })

  it('拒绝非法缓存价格并聚焦对应输入框', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: { modelValue: true, model: null, submitting: false, onSubmit },
      attachTo: document.body,
    })
    await flushPromises()

    await wrapper.get('[data-test="model-canonical-name"]').setValue('cache-priced')
    await wrapper.get('[data-test="model-display-name"]').setValue('缓存价格')
    const cacheReadPrice = wrapper.get('[data-test="model-cache-read-price"]')
    await cacheReadPrice.setValue('-1')
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    await waitForFormErrors()

    expect(
      wrapper.get('[data-validation="model-cache-read-price"] .el-form-item__error').text(),
    ).toContain('最多 12 位整数和 8 位小数')
    expect(document.activeElement).toBe(cacheReadPrice.element)
    expect(onSubmit).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('编辑时只提交变化的缓存价格，并规范等价科学计数值', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: {
        modelValue: true,
        model: {
          ...modelFixture,
          cache_read_price_per_million: '5E-1',
          cache_write_price_per_million: '2.5E+0',
        },
        submitting: false,
        onSubmit,
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.get('[data-test="model-cache-read-price"]').element).toHaveProperty(
      'value',
      '0.5',
    )
    expect(wrapper.get('[data-test="model-cache-write-price"]').element).toHaveProperty(
      'value',
      '2.5',
    )
    await wrapper.get('[data-test="model-cache-read-price"]').setValue('0.75000000')
    await wrapper.get('[data-test="model-submit"]').trigger('click')

    expect(onSubmit).toHaveBeenCalledWith({ cache_read_price_per_million: '0.75000000' })
    wrapper.unmount()
  })

  it('仅用字符串规则把后端科学计数零规范为可编辑零值', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: {
        modelValue: true,
        model: scientificZeroFixture,
        submitting: false,
        onSubmit,
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.get('[data-test="model-input-price"]').element).toHaveProperty('value', '0')
    expect(wrapper.get('[data-test="model-output-price"]').element).toHaveProperty('value', '0')
    expect(wrapper.get('[data-test="model-cache-read-price"]').element).toHaveProperty('value', '0')
    expect(wrapper.get('[data-test="model-cache-write-price"]').element).toHaveProperty('value', '0')
    await wrapper.get('[data-test="model-display-name"]').setValue('免费模型')
    await wrapper.get('[data-test="model-submit"]').trigger('click')

    expect(onSubmit).toHaveBeenCalledWith({ display_name: '免费模型' })
    wrapper.unmount()
  })

  it('将后端负号科学计数零规范为零，但仍拒绝负数价格', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: {
        modelValue: true,
        model: {
          ...scientificZeroFixture,
          input_price_per_million: '-0E-8',
          output_price_per_million: '-0.000E+12',
        },
        submitting: false,
        onSubmit,
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.get('[data-test="model-input-price"]').element).toHaveProperty('value', '0')
    expect(wrapper.get('[data-test="model-output-price"]').element).toHaveProperty('value', '0')
    await wrapper.get('[data-test="model-display-name"]').setValue('负号零价格模型')
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    expect(onSubmit).toHaveBeenCalledWith({ display_name: '负号零价格模型' })

    onSubmit.mockClear()
    await wrapper.get('[data-test="model-input-price"]').setValue('-1E-8')
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    await waitForFormErrors()
    expect(wrapper.get('[data-validation="model-input-price"] .el-form-item__error').text()).toContain(
      '最多 12 位整数和 8 位小数',
    )
    expect(onSubmit).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('用纯字符串展开非负 Decimal 科学计数价格', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: {
        modelValue: true,
        model: {
          ...modelFixture,
          input_price_per_million: '+1E-8',
          output_price_per_million: '1.23E+2',
        },
        submitting: false,
        onSubmit,
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.get('[data-test="model-input-price"]').element).toHaveProperty(
      'value',
      '0.00000001',
    )
    expect(wrapper.get('[data-test="model-output-price"]').element).toHaveProperty('value', '123')
    await wrapper.get('[data-test="model-display-name"]').setValue('科学计数价格')
    await wrapper.get('[data-test="model-submit"]').trigger('click')

    expect(onSubmit).toHaveBeenCalledWith({ display_name: '科学计数价格' })
    wrapper.unmount()
  })

  it('价格只接受最多十二位整数和八位小数且不经过浮点转换', async () => {
    const onSubmit = vi.fn()
    const wrapper = mount(ModelFormDrawer, {
      props: { modelValue: true, model: null, submitting: false, onSubmit },
      attachTo: document.body,
    })
    await flushPromises()

    await wrapper.get('[data-test="model-canonical-name"]').setValue('precise')
    await wrapper.get('[data-test="model-display-name"]').setValue('精确价格')
    const inputPrice = wrapper.get('[data-test="model-input-price"]')
    await inputPrice.setValue('1234567890123.000000001')
    await wrapper.get('[data-test="model-output-price"]').setValue('0E-8')
    await wrapper.get('[data-test="model-submit"]').trigger('click')
    await waitForFormErrors()

    expect(wrapper.get('[data-validation="model-input-price"] .el-form-item__error').text()).toContain(
      '最多 12 位整数和 8 位小数',
    )
    expect(document.activeElement).toBe(inputPrice.element)
    expect(onSubmit).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('模型有历史记录时保留模型并提供真实的停用 PATCH 操作', async () => {
    const patchBodies: unknown[] = []
    useCatalog()
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValueOnce({ value: '', action: 'confirm' } as MessageBoxData)
    server.use(
      http.delete('/admin/models/1', () =>
        HttpResponse.json(
          {
            detail: {
              code: 'model_has_history',
              message: 'Models with request history must be disabled instead of deleted',
            },
          },
          { status: 409 },
        ),
      ),
      http.patch('/admin/models/1', async ({ request }) => {
        patchBodies.push(await request.json())
        return HttpResponse.json({ ...modelFixture, enabled: false })
      }),
    )
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    await wrapper.get('[data-test="delete-model-1"]').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('GPT 4.1')
    expect(document.body.querySelector('.el-message-box__title')?.textContent).toContain('模型已有请求历史')
    document.querySelector<HTMLElement>('.el-message-box__btns .el-button--primary')?.click()
    await new Promise((resolve) => window.setTimeout(resolve, 120))
    await flushPromises()
    expect(patchBodies).toEqual([{ enabled: false }])
    expect(wrapper.get('[data-test="model-status-1"]').text()).toContain('已停用')
    wrapper.unmount()
  })

  it('保存期间阻止关闭和替换草稿，卸载后响应不能污染新会话', async () => {
    const response = deferred<ModelResponse>()
    useCatalog([modelFixture, scientificZeroFixture])
    server.use(
      http.patch('/admin/models/1', async () => HttpResponse.json(await response.promise)),
    )
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    await wrapper.get('[data-test="edit-model-1"]').trigger('click')
    const drawer = wrapper.getComponent(ModelFormDrawer)
    await drawer.get('[data-test="model-display-name"]').setValue('延迟保存模型')
    await drawer.get('[data-test="model-submit"]').trigger('click')
    await flushPromises()

    expect(drawer.get('[data-test="model-cancel"]').attributes('disabled')).toBeDefined()
    expect(drawer.find('.el-drawer__close-btn').exists()).toBe(false)
    await drawer.get('[data-test="model-cancel"]').trigger('click')
    await wrapper.get('[data-test="create-model"]').trigger('click')
    expect(drawer.text()).toContain('编辑模型')
    expect(drawer.get('[data-test="model-display-name"]').element).toHaveProperty(
      'value',
      '延迟保存模型',
    )

    wrapper.unmount()
    response.resolve({ ...modelFixture, display_name: '延迟保存模型' })
    await flushPromises()
    expect(document.body.textContent).not.toContain('模型设置已保存')
  })

  it('初始目录加载期间禁止创建和模型操作', async () => {
    const response = deferred<ModelResponse[]>()
    server.use(
      http.get('/admin/models', async () => HttpResponse.json(await response.promise)),
      http.get('/admin/providers', () => HttpResponse.json([providerFixture])),
      http.get('/admin/providers/:providerId/models', () => HttpResponse.json([])),
      http.get('/admin/model-routes', () => HttpResponse.json([routeFixture])),
    )
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    expect(wrapper.get('[data-test="create-model"]').attributes('disabled')).toBeDefined()
    await wrapper.get('[data-test="create-model"]').trigger('click')
    expect(wrapper.findComponent(ModelFormDrawer).props('modelValue')).toBe(false)

    response.resolve([modelFixture])
    await flushPromises()
    expect(wrapper.get('[data-test="create-model"]').attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('在没有模型的目录中显示空状态', async () => {
    useCatalog([], [])
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    expect(wrapper.text()).toContain('暂无模型')
    expect(wrapper.find('[data-test^="model-card-"]').exists()).toBe(false)
    expect(wrapper.find('[data-test^="create-route-"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('成功删除模型后保留其他独立模型卡片', async () => {
    useCatalog([modelFixture, scientificZeroFixture])
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue({
      value: '',
      action: 'confirm',
    } as MessageBoxData)
    server.use(http.delete('/admin/models/1', () => new HttpResponse(null, { status: 204 })))
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    await wrapper.get('[data-test="delete-model-1"]').trigger('click')
    await flushPromises()

    expect(wrapper.find('[data-test="model-card-1"]').exists()).toBe(false)
    expect(wrapper.get('[data-test="model-card-2"]').text()).toContain('零价格模型')
    expect(wrapper.find('[data-test="price-comparison-open"]').exists()).toBe(false)
    expect(document.body.querySelector('.el-message')?.textContent).toContain('已删除')
    wrapper.unmount()
  })

  it('忽略本地修订后才返回的过期目录失败', async () => {
    useCatalog()
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    const reloadGate = deferred<undefined>()
    server.use(
      http.get('/admin/models', async () => {
        await reloadGate.promise
        return HttpResponse.json({ detail: 'stale catalog failure' }, { status: 500 })
      }),
      http.post('/admin/models', async ({ request }) => {
        const payload = (await request.json()) as Record<string, unknown>
        return HttpResponse.json({
          ...modelFixture,
          ...payload,
          id: 3,
        })
      }),
    )
    const view = wrapper.vm as unknown as { load: () => Promise<void> }
    const reload = view.load()
    await flushPromises()
    await wrapper.get('[data-test="create-model"]').trigger('click')
    const drawer = wrapper.getComponent(ModelFormDrawer)
    await drawer.get('[data-test="model-canonical-name"]').setValue('local-model')
    await drawer.get('[data-test="model-display-name"]').setValue('本地模型')
    await drawer.get('[data-test="model-submit"]').trigger('click')
    await flushPromises()
    reloadGate.resolve(undefined)
    await reload
    await flushPromises()

    expect(wrapper.text()).toContain('本地模型')
    expect(wrapper.text()).not.toContain('stale catalog failure')
    wrapper.unmount()
  })

  it('合并过期目录成功中的提供商且不覆盖本地模型和路由数', async () => {
    useCatalog()
    const wrapper = mount(ModelsView, { attachTo: document.body })
    await flushPromises()

    const reloadGate = deferred<undefined>()
    const originalProtocol = providerFixture.protocols[0]
    if (originalProtocol === undefined) throw new Error('缺少测试协议')
    const replacementProvider: ProviderResponse = {
      ...providerFixture,
      id: 12,
      name: '刷新后的提供商',
      protocols: [{ ...originalProtocol, id: 121 }],
    }
    server.use(
      http.get('/admin/models', async () => {
        await reloadGate.promise
        return HttpResponse.json([modelFixture])
      }),
      http.get('/admin/providers', () => HttpResponse.json([replacementProvider])),
      http.get('/admin/model-routes', ({ request }) =>
        HttpResponse.json(new URL(request.url).searchParams.has('model_id') ? [routeFixture] : []),
      ),
      http.post('/admin/models', async ({ request }) => {
        const payload = (await request.json()) as Record<string, unknown>
        return HttpResponse.json({
          ...modelFixture,
          ...payload,
          id: 3,
        })
      }),
    )
    const view = wrapper.vm as unknown as { load: () => Promise<void> }
    const reload = view.load()
    await flushPromises()
    await wrapper.get('[data-test="create-model"]').trigger('click')
    const modelDrawer = wrapper.getComponent(ModelFormDrawer)
    await modelDrawer.get('[data-test="model-canonical-name"]').setValue('local-during-success')
    await modelDrawer.get('[data-test="model-display-name"]').setValue('保留的本地模型')
    await modelDrawer.get('[data-test="model-submit"]').trigger('click')
    await flushPromises()

    reloadGate.resolve(undefined)
    await reload
    await flushPromises()
    expect(wrapper.text()).toContain('保留的本地模型')
    expect(wrapper.get('[data-test="route-count-1"]').text()).toBe('1')
    await wrapper.get('[data-test="create-route-1"]').trigger('click')
    await flushPromises()
    expect(wrapper.getComponent(RouteFormDrawer).text()).toContain('刷新后的提供商')
    expect(wrapper.getComponent(RouteFormDrawer).get('[data-test="route-provider-model"]').text()).toContain('上游 GPT 4.1')
    wrapper.unmount()
  })
})
