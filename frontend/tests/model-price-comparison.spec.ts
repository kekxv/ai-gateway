import { flushPromises, mount } from '@vue/test-utils'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest'
import type { ModelResponse, ModelRouteResponse, ProviderModel, ProviderResponse } from '@/api/types'
import { routes } from '@/router'
import ModelPriceComparisonView from '@/views/ModelPriceComparisonView.vue'

const model: ModelResponse = {
  id: 1, canonical_name: 'gpt', display_name: 'GPT', category: 'openai',
  input_price_per_million: '2', output_price_per_million: '8',
  cache_read_price_per_million: '0.5', cache_write_price_per_million: '1',
  enabled: true, aliases: [], routing_strategy: 'weighted_random', price_multiplier: 2,
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z',
  price_tiers: [{ id: 4, max_input_tokens: null, input_price_per_million: '3', output_price_per_million: '10', cache_read_price_per_million: '1', cache_write_price_per_million: '2' }],
  time_price_rules: [{ id: 5, weekdays: [0], start_time: '08:00:00', end_time: '09:00:00', input_price_per_million: '1', output_price_per_million: '4', cache_read_price_per_million: '0', cache_write_price_per_million: '0' }],
}
const secondModel: ModelResponse = { ...model, id: 2, display_name: 'Claude', canonical_name: 'claude', category: 'claude', price_tiers: [], time_price_rules: [] }
const provider: ProviderResponse = {
  id: 11, name: '主供应商', enabled: true, has_credential: true,
  proxy: { mode: 'inherit', url: null, auth_type: null, has_auth: false }, auto_load_models: false, model_sync_interval_seconds: 3600,
  last_model_sync_at: null, cost_multiplier: '9', public_multiplier: '1',
  protocols: [{ id: 111, protocol: 'openai', base_url: 'https://example.test', websocket_url: null, responses_websocket_url: null, has_extra_headers: false, supports_responses: true, enabled: true }],
}
const secondary: ProviderResponse = { ...provider, id: 12, name: '备用供应商', public_multiplier: '3' }
const route: ModelRouteResponse = { id: 101, model_id: 1, provider_id: 11, provider_model_id: 71, upstream_model: 'native', weight: 100, enabled: true, source: 'manual', runtime_state: 'closed', consecutive_failures: 0, disabled_until: null, last_error_code: null, last_error_at: null }
const internal: ProviderModel = {
  id: 71, provider_id: 11, upstream_name: 'native', display_name: '内部 GPT', pricing_unit: 'money',
  model_types: ['text'], pi_context_window: null, pi_max_tokens: null, pi_reasoning: null,
  input_price_per_million: '0.1', output_price_per_million: '0.2', cache_read_price_per_million: '0',
  cache_write_price_per_million: null, cache_write_30m_price_per_million: null, cache_write_12h_price_per_million: null,
}
const server = setupServer()
beforeAll(() => { server.listen({ onUnhandledRequest: 'error' }) })
afterEach(() => { server.resetHandlers() })
afterAll(() => { server.close() })
beforeEach(() => {
  server.use(
    http.get('/admin/models', () => HttpResponse.json([model, secondModel])),
    http.get('/admin/model-routes', () => HttpResponse.json([route, { ...route, id: 102, provider_id: 12, provider_model_id: 72 }, { ...route, id: 103, model_id: 2 }])),
    http.get('/admin/providers', () => HttpResponse.json([provider, secondary])),
    http.get('/admin/providers/11/models', () => HttpResponse.json([internal])),
    http.get('/admin/providers/12/models', () => HttpResponse.json([{ ...internal, id: 72, provider_id: 12, pricing_unit: 'points', input_price_per_million: '5', output_price_per_million: '6' }])),
  )
})

async function open() {
  const wrapper = mount(ModelPriceComparisonView)
  await flushPromises()
  return wrapper
}

describe('独立模型价格对比页', () => {
  it('提供管理员独立路由且加载真实页面', async () => {
    const page = routes.find(item => item.path === '/')?.children?.find(item => item.name === 'model-price-comparison')
    expect(page?.path).toBe('model-price-comparison')
    expect(page?.meta?.requiresAdmin).toBe(true)
    const loader = page?.component as () => Promise<{ default: unknown }>
    expect((await loader()).default).toBe(ModelPriceComparisonView)
  })

  it('分别计算公共 Model、tier、时段的售价范围，内部值只从关联 ID 读取', async () => {
    const wrapper = await open()
    const base = wrapper.get('[data-test="comparison-row-1-base"]')
    expect(base.get('[data-price="input"]').text()).toBe('4 – 12')
    expect(base.get('[data-price="output"]').text()).toBe('16 – 48')
    const tier = wrapper.get('[data-test="comparison-row-1-tier-4"]')
    expect(tier.get('[data-price="input"]').text()).toBe('6 – 18')
    const time = wrapper.get('[data-test="comparison-row-1-time-5"]')
    expect(time.get('[data-price="input"]').text()).toBe('2 – 6')
    expect(time.text()).toContain('周一')
    const cost = wrapper.get('[data-test="comparison-row-1-internal-101"]')
    expect(cost.get('[data-price="input"]').text()).toBe('0.1')
    expect(cost.get('[data-price="output"]').text()).toBe('0.2')
    expect(cost.get('[data-price="cacheRead"]').text()).toBe('0')
    expect(cost.get('[data-price="cacheWrite"]').text()).toBe('未配置')
    expect(wrapper.findAll('[data-test="comparison-row-1-tier-4"]')).toHaveLength(1)
    expect(wrapper.get('[data-test="comparison-summary"]').text()).toContain('可用供应商 2')
    wrapper.unmount()
  })

  it('区分货币和积分内部区间并支持移除和重新选择多个模型', async () => {
    const wrapper = await open()
    expect(wrapper.get('[data-test="comparison-row-1-internal-102"]').text()).toContain('积分')
    const summary = wrapper.get('[data-test="comparison-summary"]').text()
    expect(summary).toContain('货币')
    expect(summary).toContain('积分')
    await wrapper.get('input[aria-label="选择模型 Claude"]').setValue(false)
    expect(wrapper.find('[data-test="comparison-row-2-base"]').exists()).toBe(false)
    await wrapper.get('input[aria-label="选择模型 Claude"]').setValue(true)
    expect(wrapper.find('[data-test="comparison-row-2-base"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('缺失内部价格不从公共价推算，未选模型显示空状态', async () => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([])))
    const wrapper = await open()
    expect(wrapper.get('[data-test="comparison-row-1-internal-101"]').get('[data-price="input"]').text()).toBe('未配置')
    await wrapper.get('input[aria-label="选择模型 GPT"]').setValue(false)
    await wrapper.get('input[aria-label="选择模型 Claude"]').setValue(false)
    expect(wrapper.text()).toContain('请选择一个或多个公共模型')
    wrapper.unmount()
  })

  it('显示空目录与接口错误并可重试', async () => {
    server.use(http.get('/admin/models', () => new HttpResponse(null, { status: 503 })))
    const wrapper = await open()
    expect(wrapper.get('[role="alert"]').text()).toContain('503')
    server.use(http.get('/admin/models', () => HttpResponse.json([])))
    await wrapper.get('[data-test="comparison-refresh"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('暂无可比较的公共模型')
    wrapper.unmount()
  })
})
