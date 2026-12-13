import { defineComponent } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ProviderModel, ProviderResponse } from '@/api/types'
import { routes } from '@/router'
import ModelPriceComparisonView from '@/views/ModelPriceComparisonView.vue'

vi.mock('vue-echarts', () => ({ default: defineComponent({ name: 'VChartStub', props: ['option'], template: '<div class="v-chart-stub" />' }) }))

const provider: ProviderResponse = {
  id: 11, name: '主供应商', enabled: true, has_credential: true,
  proxy: { mode: 'inherit', url: null, auth_type: null, has_auth: false },
  auto_load_models: false, model_sync_interval_seconds: 3600, last_model_sync_at: null,
  cost_multiplier: '9', public_multiplier: '3',
  protocols: [{ id: 111, protocol: 'openai', base_url: 'https://example.test', websocket_url: null, has_extra_headers: false, supports_responses: true, enabled: true }],
}
const secondary = { ...provider, id: 12, name: '备用供应商', enabled: false }
const internal: ProviderModel = {
  id: 71, provider_id: 11, upstream_name: 'native-chat', display_name: '内部聊天', pricing_unit: 'money',
  model_types: ['text'], pi_context_window: null, pi_max_tokens: null, pi_reasoning: null,
  long_context_input_price_per_million: null,
  long_context_output_price_per_million: null,
  long_context_cache_read_price_per_million: null,
  long_context_cache_write_price_per_million: null,
  long_context_cache_write_30m_price_per_million: null,
  long_context_cache_write_12h_price_per_million: null,
  pricing_multiplier: '1.5',
  input_price_per_million: '0.10000001', output_price_per_million: '0.2', cache_read_price_per_million: '0E-8',
  cache_write_price_per_million: null, cache_write_30m_price_per_million: null, cache_write_12h_price_per_million: null,
  peak_input_price_per_million: '0.2', peak_output_price_per_million: '0.4',
  peak_cache_read_price_per_million: null, peak_cache_write_price_per_million: null,
  peak_cache_write_30m_price_per_million: null, peak_cache_write_12h_price_per_million: null,
  off_peak_input_price_per_million: '0.05', off_peak_output_price_per_million: '0.1',
  off_peak_cache_read_price_per_million: null, off_peak_cache_write_price_per_million: null,
  off_peak_cache_write_30m_price_per_million: null, off_peak_cache_write_12h_price_per_million: null,
}
const other = { ...internal, id: 72, provider_id: 12, pricing_unit: 'points' as const, input_price_per_million: '5', output_price_per_million: '6' }
const unpriced = { ...internal, id: 73, upstream_name: 'native-image', display_name: '图像专用', input_price_per_million: null, output_price_per_million: null }
const server = setupServer()
let publicRequests = 0
beforeAll(() => { server.listen({ onUnhandledRequest: 'error' }) })
afterEach(() => { server.resetHandlers() })
afterAll(() => { server.close() })
beforeEach(() => {
  publicRequests = 0
  server.use(
    http.get('/admin/models', () => { publicRequests++; return HttpResponse.json([]) }),
    http.get('/admin/model-routes', () => { publicRequests++; return HttpResponse.json([]) }),
    http.get('/admin/providers', () => HttpResponse.json([provider, secondary])),
    http.get('/admin/providers/11/models', () => HttpResponse.json([internal, unpriced])),
    http.get('/admin/providers/12/models', () => HttpResponse.json([other])),
  )
})
async function open() {
  const wrapper = mount(ModelPriceComparisonView)
  await flushPromises()
  return wrapper
}

describe('供应商模型成本对比', () => {
  it('保留管理员独立路由', async () => {
    const page = routes.find(item => item.path === '/')?.children?.find(item => item.name === 'model-price-comparison')
    expect(page?.path).toBe('model-price-comparison')
    expect(page?.meta?.requiresAdmin).toBe(true)
    const loader = page?.component as () => Promise<{ default: unknown }>
    expect((await loader()).default).toBe(ModelPriceComparisonView)
  })

  it('直接选择供应商模型：不依赖公共模型或路由，同名上游按供应商区分', async () => {
    const wrapper = await open()
    expect(wrapper.find('[data-test="select-provider-model-71"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="select-provider-model-72"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="select-provider-model-73"]').exists()).toBe(true)
    await wrapper.get('[data-test="select-provider-model-72"]').setValue(true)
    const row = wrapper.get('[data-test="comparison-provider-model-72"]')
    expect(row.text()).toContain('备用供应商')
    expect(row.text()).toContain('已停用')
    expect(row.get('[data-price="input"]').text()).toBe('67.5')
    expect(wrapper.findAll('[data-test="comparison-provider-model-71"]')).toHaveLength(1)
    expect(publicRequests).toBe(0)
    wrapper.unmount()
  })

  it('保留八位精度并按供应商与模型的综合倍率展示标准、高峰与低峰价', async () => {
    const wrapper = await open()
    const row = wrapper.get('[data-test="comparison-provider-model-71"]')
    expect(row.get('[data-price="input"]').text()).toBe('1.35000014')
    expect(row.get('[data-price="output"]').text()).toBe('2.7')
    expect(row.get('[data-price="peak-input"]').text()).toBe('2.7')
    expect(row.get('[data-price="off-peak-output"]').text()).toBe('1.35')
    expect(row.get('[data-price="cacheRead"]').text()).toBe('0')
    expect(row.get('[data-price="cacheWrite"]').text()).toBe('未配置')
    expect(row.get('[data-price="cacheWrite30m"]').text()).toBe('未配置')
    wrapper.unmount()
  })

  it('按两个倍率分别计算长上下文价，并为选中模型生成可切换的图表配置', async () => {
    const longModel = {
      ...internal,
      long_context_input_price_per_million: '0.4', long_context_output_price_per_million: '0.8',
    }
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([longModel, unpriced])))
    const wrapper = await open()
    const row = wrapper.get('[data-test="comparison-provider-model-71"]')
    expect(row.get('[data-price="long-input"]').text()).toBe('5.4')
    expect(wrapper.get('[data-test="comparison-summary"]').text()).toContain('长上下文 5.4 / 10.8')
    const chart = wrapper.getComponent({ name: 'VChartStub' })
    const option = () => chart.props('option') as { series: { type: string; data: (number | null)[] }[] }
    expect(option().series[0]?.data).toEqual([1.35000014, null])
    await wrapper.get('[data-test="price-chart-context"]').get('input[value="long"]').setValue(true)
    await wrapper.get('[data-test="price-chart-type"]').get('input[value="line"]').setValue(true)
    expect(option().series[0]?.type).toBe('line')
    expect(option().series[0]?.data).toEqual([5.4, null])
    wrapper.unmount()
  })

  it('附加报价按单位独立分组，并应用综合倍率', async () => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([{ ...internal, additional_rates: [
      { label: '音频', unit: 'minute', modality: 'audio', mode: 'standard', price: '0.01' },
      { label: '文本', unit: 'million_characters', modality: 'text', mode: 'standard', price: '15' },
    ] }])))
    const wrapper = await open()
    const groups = wrapper.findAll('[data-test="additional-rate-comparison"]')
    expect(groups).toHaveLength(2)
    expect(groups[0]?.text()).toContain('分钟')
    expect(groups[0]?.text()).toContain('0.135')
    expect(groups[1]?.text()).toContain('百万字符')
    wrapper.unmount()
  })

  it('搜索同时匹配供应商、上游名称和内部名称，并与供应商/单位/价格筛选组合', async () => {
    const wrapper = await open()
    await wrapper.get('[data-test="comparison-search"]').setValue('  内部聊天  ')
    expect(wrapper.findAll('.model-option')).toHaveLength(2)
    await wrapper.get('[data-test="comparison-provider-filter"]').setValue('12')
    expect(wrapper.findAll('.model-option')).toHaveLength(1)
    await wrapper.get('[data-test="comparison-unit-filter"]').setValue('money')
    expect(wrapper.findAll('.model-option')).toHaveLength(0)
    expect(wrapper.text()).toContain('没有匹配的供应商模型')
    await wrapper.get('[data-test="comparison-reset-filters"]').trigger('click')
    expect(wrapper.findAll('.model-option')).toHaveLength(3)
    await wrapper.get('[data-test="comparison-search"]').setValue('主供应商')
    expect(wrapper.findAll('.model-option')).toHaveLength(2)
    await wrapper.get('[data-test="comparison-search"]').setValue('native-image')
    expect(wrapper.findAll('.model-option')).toHaveLength(1)
    await wrapper.get('[data-test="comparison-pricing-filter"]').setValue('configured')
    expect(wrapper.findAll('.model-option')).toHaveLength(0)
    wrapper.unmount()
  })

  it('筛选不清空已选项，只批量选择筛选结果，支持移除与清空选择', async () => {
    const wrapper = await open()
    await wrapper.get('[data-test="comparison-clear"]').trigger('click')
    await wrapper.get('[data-test="comparison-provider-filter"]').setValue('12')
    await wrapper.get('[data-test="comparison-select-filtered"]').trigger('click')
    expect(wrapper.findAll('[data-test^="comparison-provider-model-"]')).toHaveLength(1)
    expect(wrapper.find('[data-test="comparison-provider-model-72"]').exists()).toBe(true)
    await wrapper.get('[data-test="comparison-provider-filter"]').setValue('11')
    expect(wrapper.find('[data-test="comparison-provider-model-72"]').exists()).toBe(true)
    await wrapper.get('[data-test="comparison-select-filtered"]').trigger('click')
    expect(wrapper.findAll('[data-test^="comparison-provider-model-"]')).toHaveLength(3)
    expect(wrapper.get('[data-test="comparison-summary"]').text()).toContain('货币')
    expect(wrapper.get('[data-test="comparison-summary"]').text()).toContain('积分')
    await wrapper.get('[data-test="remove-provider-model-72"]').trigger('click')
    expect(wrapper.find('[data-test="comparison-provider-model-72"]').exists()).toBe(false)
    await wrapper.get('[data-test="comparison-clear"]').trigger('click')
    expect(wrapper.text()).toContain('选择供应商模型开始对比')
    wrapper.unmount()
  })

  it('全为零的基础价格也属于已配置', async () => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([{ ...internal, input_price_per_million: '0', output_price_per_million: '0' }])))
    const wrapper = await open()
    await wrapper.get('[data-test="comparison-pricing-filter"]').setValue('configured')
    expect(wrapper.find('[data-test="select-provider-model-71"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('刷新保留有效选择并移除已删除模型，不自动重新选择', async () => {
    const wrapper = await open()
    await wrapper.get('[data-test="comparison-clear"]').trigger('click')
    await wrapper.get('[data-test="select-provider-model-72"]').setValue(true)
    server.use(http.get('/admin/providers/12/models', () => HttpResponse.json([])))
    await wrapper.get('[data-test="comparison-refresh"]').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('[data-test^="comparison-provider-model-"]')).toHaveLength(0)
    expect(wrapper.find('[data-test="select-provider-model-72"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('空目录或供应商请求失败时正确提示，支持重试', async () => {
    server.use(http.get('/admin/providers/12/models', () => new HttpResponse(null, { status: 503 })))
    const wrapper = await open()
    expect(wrapper.get('[role="alert"]').text()).toContain('503')
    server.use(
      http.get('/admin/providers/11/models', () => HttpResponse.json([])),
      http.get('/admin/providers/12/models', () => HttpResponse.json([])),
    )
    await wrapper.get('[data-test="comparison-refresh"]').trigger('click')
    await flushPromises()
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    expect(wrapper.text()).toContain('暂无供应商模型')
    wrapper.unmount()
  })
})
