import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { ElDialog } from 'element-plus'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import type { ProviderModel } from '@/api/types'
import ProviderModelsView from '@/views/ProviderModelsView.vue'

const internalModel: ProviderModel = {
  id: 71, provider_id: 11, upstream_name: 'native-chat', display_name: '内部聊天模型',
  pricing_unit: 'points', model_types: ['text', 'image', 'audio'], pi_context_window: 128000,
  pi_max_tokens: 16000, pi_reasoning: true,
  long_context_input_price_per_million: null,
  long_context_output_price_per_million: null,
  long_context_cache_read_price_per_million: null,
  long_context_cache_write_price_per_million: null,
  long_context_cache_write_30m_price_per_million: null,
  long_context_cache_write_12h_price_per_million: null,
  pricing_multiplier: '1',
  input_price_per_million: '1.12345678', output_price_per_million: '2',
  cache_read_price_per_million: null, cache_write_price_per_million: null,
  cache_write_30m_price_per_million: null, cache_write_12h_price_per_million: null,
  peak_input_price_per_million: null, peak_output_price_per_million: null,
  peak_cache_read_price_per_million: null, peak_cache_write_price_per_million: null,
  peak_cache_write_30m_price_per_million: null, peak_cache_write_12h_price_per_million: null,
  off_peak_input_price_per_million: null, off_peak_output_price_per_million: null,
  off_peak_cache_read_price_per_million: null, off_peak_cache_write_price_per_million: null,
  off_peak_cache_write_30m_price_per_million: null, off_peak_cache_write_12h_price_per_million: null,
}
const server = setupServer()
beforeAll(() => { server.listen({ onUnhandledRequest: 'error' }) })
beforeEach(() => {
  server.use(
    http.get('/admin/providers/:id', ({ params }) => HttpResponse.json({ id: Number(params.id), name: `供应商 ${String(params.id)}`, cost_multiplier: 1 })),
    http.get('/admin/providers/11/models', () => HttpResponse.json([internalModel])),
    http.get('/admin/models', () => HttpResponse.json([{ id: 4, display_name: '对外聊天', canonical_name: 'public-chat', input_price_per_million: '20' }])),
    http.get('/admin/model-routes', () => HttpResponse.json([])),
  )
})
afterEach(() => { server.resetHandlers(); document.body.innerHTML = '' })
afterAll(() => { server.close() })

async function open(): Promise<VueWrapper> {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/providers/:providerId/models', component: ProviderModelsView },
    { path: '/providers', component: { template: '<div>供应商管理</div>' } },
  ] })
  await router.push('/providers/11/models')
  await router.isReady()
  const wrapper = mount(ProviderModelsView, { global: { plugins: [router, createPinia()] }, attachTo: document.body })
  await flushPromises()
  return wrapper
}
function setDialogInput(selector: string, value: string): void {
  const input = document.querySelector<HTMLInputElement>(selector)
  if (!input) throw new Error(`找不到输入框 ${selector}`)
  input.value = value
  input.dispatchEvent(new Event('input', { bubbles: true }))
  input.dispatchEvent(new Event('change', { bubbles: true }))
}

describe('供应商模型内部配置', () => {
  it('可隐藏过时供应商模型，同时保留当前型号和未识别型号', async () => {
    localStorage.removeItem('gateway.provider-models.hide-deprecated')
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
      { ...internalModel, upstream_name: 'claude-opus-4-7' },
      { ...internalModel, id: 72, upstream_name: 'claude-opus-5-5' },
      { ...internalModel, id: 73, upstream_name: 'custom-model' },
    ])))
    const wrapper = await open()
    expect(wrapper.get('[data-test="provider-model-row-71"]').text()).toContain('过时模型')
    await wrapper.get('[data-test="hide-deprecated-provider-models"]').setValue(true)
    expect(wrapper.find('[data-test="provider-model-row-71"]').exists()).toBe(false)
    expect(wrapper.find('[data-test="provider-model-row-72"]').exists()).toBe(true)
    expect(wrapper.find('[data-test="provider-model-row-73"]').exists()).toBe(true)
    expect(localStorage.getItem('gateway.provider-models.hide-deprecated')).toBe('true')
    await wrapper.get('[data-test="hide-deprecated-provider-models"]').setValue(false)
    expect(wrapper.find('[data-test="provider-model-row-71"]').exists()).toBe(true)
    wrapper.unmount()
    localStorage.removeItem('gateway.provider-models.hide-deprecated')
  })
  it('在供应商内页显示内部积分和模型，不混合对外售价', async () => {
    const wrapper = await open()
    expect(wrapper.text()).toContain('native-chat')
    expect(wrapper.text()).toContain('积分')
    expect(wrapper.text()).not.toContain('20')
    expect(wrapper.text()).not.toContain('售价')
    expect(wrapper.find('[aria-label="供应商模型显示方式"]').exists()).toBe(true)
    expect(wrapper.find('table.models-table').exists()).toBe(true)
    expect(wrapper.get('[data-test="provider-model-row-71"]').text()).toContain('图像理解')
    expect(wrapper.get('[data-test="provider-model-row-71"]').text()).toContain('缓存读取')
    expect(wrapper.get('[data-test="provider-model-row-71"]').text()).toContain('16,000')
    wrapper.unmount()
  })

  it('切换供应商模型卡片并记住偏好，筛选上游和内部名称', async () => {
    const wrapper = await open()
    await wrapper.get('[aria-label="供应商模型显示方式"] button:last-child').trigger('click')
    expect(wrapper.find('.upstream-card').exists()).toBe(true)
    expect(localStorage.getItem('gateway.provider-models.view')).toBe('card')
    await wrapper.get('input[aria-label="搜索上游模型"]').setValue('内部聊天')
    expect(wrapper.text()).toContain('native-chat')
    expect(wrapper.get('[data-test="provider-model-card-71"]').text()).toContain('音频')
    expect(wrapper.get('[data-test="provider-model-card-71"]').text()).toContain('最大输出')
    expect(wrapper.get('[data-test="provider-model-card-71"]').text()).toContain('12 小时缓存写入')
    await wrapper.get('input[aria-label="搜索上游模型"]').setValue('missing')
    expect(wrapper.text()).toContain('暂无匹配的供应商模型')
    wrapper.unmount()
  })

  it('按上游名称自动匹配 DeepSeek 峰谷预设并允许手动改倍率', async () => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
      { ...internalModel, upstream_name: 'deepseek-v4-flash' },
    ])))
    const wrapper = await open()
    await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
    await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-input_price_per_million"]')?.value).toBe('0.15')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-peak-input_price_per_million"]')?.value).toBe('0.3')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-off-peak-output_price_per_million"]')?.value).toBe('0.6')
    setDialogInput('[data-test="provider-model-pricing-multiplier"]', '1.25')
    expect(document.querySelector<HTMLInputElement>('[data-test="provider-model-pricing-multiplier"]')?.value).toBe('1.25')
    wrapper.unmount()
  })

  it.each([
    ['gpt-6-astra', '10', '50', '1', '12.5', '25'],
    ['gpt-6-sol', '2', '10', '0.2', '2.5', '5'],
    ['gpt-6-luna', '0.1', '0.5', '0.01', '0.125', '0.25'],
    ['gpt-6.1-sol', '2', '10', '0.1', '2.5', '5'],
    ['gpt-6.1-terra', '1', '5', '0.05', '1.25', '2.5'],
    ['gpt-6.2-astra', '8', '40', '0.4', '10', '20'],
    ['gpt-6.2-sol', '2', '10', '0.1', '2.5', '5'],
    ['gpt-6.3-astra', '8', '40', '0.4', '10', '20'],
    ['gpt-5.6-sol', '5', '30', '0.5', '6.25', '12.5'],
    ['gpt-5.6-terra', '2', '12', '0.2', '2.5', '5'],
    ['gpt-5.6-luna', '0.2', '1.2', '0.02', '0.25', '0.5'],
    ['gpt-5.4-mini', '0.75', '4.5', '0.075', '', ''],
    ['gpt-5.5-pro', '30', '180', '', '', ''],
  ])('自动匹配 OpenAI 预设：%s', async (modelName, input, output, cacheRead, cacheWrite30m, cacheWrite12h) => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
      { ...internalModel, upstream_name: modelName },
    ])))
    const wrapper = await open()
    await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
    await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-input_price_per_million"]')?.value).toBe(input)
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-output_price_per_million"]')?.value).toBe(output)
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-cache_read_price_per_million"]')?.value ?? '').toBe(cacheRead)
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-cache_write_30m_price_per_million"]')?.value ?? '').toBe(cacheWrite30m)
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-cache_write_12h_price_per_million"]')?.value ?? '').toBe(cacheWrite12h)
    wrapper.unmount()
  })

  it('选择 GPT-6.3 快速模式时同时应用短长上下文和缓存时长价格', async () => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
      { ...internalModel, upstream_name: 'gpt-6.3-astra' },
    ])))
    const wrapper = await open()
    await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
    await wrapper.get('[data-test="provider-price-variant"]').setValue('fast')
    await wrapper.get('[data-test="apply-provider-price-preset"]').trigger('click')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-input_price_per_million"]')?.value).toBe('16')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-output_price_per_million"]')?.value).toBe('80')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-cache_read_price_per_million"]')?.value).toBe('0.8')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-cache_write_30m_price_per_million"]')?.value).toBe('20')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-cache_write_12h_price_per_million"]')?.value).toBe('40')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-long_context_input_price_per_million"]')?.value).toBe('32')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-long_context_output_price_per_million"]')?.value).toBe('120')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-long_context_cache_read_price_per_million"]')?.value).toBe('1.6')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-long_context_cache_write_30m_price_per_million"]')?.value).toBe('40')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-long_context_cache_write_12h_price_per_million"]')?.value).toBe('80')
    wrapper.unmount()
  })

  it.each([
    ['gpt-5.5-cyber-preview', '12.5', ''],
    ['gpt-6-astra-law', '10', ''],
    ['gpt-5.3-codex', '1.75', ''],
    ['text-embedding-3-small', '0.02', ''],
    ['gpt-6.3-astra-2026-12-01', '8', '10'],
  ])('专用型号和日期版本 %s 使用各自报价', async (modelName, input, cache30m) => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([{ ...internalModel, upstream_name: modelName }])))
    const wrapper = await open()
    await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
    await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-input_price_per_million"]')?.value).toBe(input)
    expect(document.querySelector<HTMLInputElement>('[data-test="internal-cache_write_30m_price_per_million"]')?.value ?? '').toBe(cache30m)
    wrapper.unmount()
  })

  it('未知型号后缀不沿用基础型号报价', async () => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([{ ...internalModel, upstream_name: 'gpt-5.5-unknown-product' }])))
    const wrapper = await open()
    expect(wrapper.find('[data-test="quick-match-provider-price-71"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('按分钟的报价不会伪装成 Token 价，并能保存和显示', async () => {
    let body: Record<string, unknown> | undefined
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([{ ...internalModel, upstream_name: 'gpt-transcribe' }])), http.patch('/admin/provider-models/71', async ({ request }) => {
      body = await request.json() as Record<string, unknown>
      return HttpResponse.json({ ...internalModel, ...body })
    }))
    const wrapper = await open()
    await wrapper.get('[data-test="quick-match-provider-price-71"]').trigger('click')
    await flushPromises()
    expect(body).toMatchObject({ input_price_per_million: null, output_price_per_million: null, additional_rates: [{ label: '音频', price: '0.0045', unit: 'minute', modality: 'audio', mode: 'standard' }] })
    expect(wrapper.text()).toContain('分钟')
    wrapper.unmount()
  })

  it('在弹窗中多选模型类型并只向内部模型接口提交内部配置', async () => {
    let body: Record<string, unknown> | undefined
    server.use(http.patch('/admin/provider-models/71', async ({ request }) => {
      body = await request.json() as Record<string, unknown>
      return HttpResponse.json({ ...internalModel, ...body })
    }))
    const wrapper = await open()
    await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
    expect(wrapper.find('[data-test="internal-model-dialog"]').exists()).toBe(true)
    await wrapper.get('[data-test="model-type-video"]').trigger('click')
    await wrapper.get('[data-test="internal-input_price_per_million"]').setValue('3.00000001')
    setDialogInput('[data-test="internal-peak-input_price_per_million"]', '4')
    setDialogInput('[data-test="internal-off-peak-input_price_per_million"]', '2')
    setDialogInput('[data-test="provider-model-pricing-multiplier"]', '1.5')
    await wrapper.get('[data-test="internal-pricing-unit"]').setValue('money')
    await wrapper.get('[data-test="provider-model-reasoning"]').get('[value="false"]').trigger('click')
    document.querySelector('form')?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }))
    await flushPromises()
    expect(body).toMatchObject({ input_price_per_million: '3.00000001', peak_input_price_per_million: '4', off_peak_input_price_per_million: '2', long_context_input_price_per_million: null, pricing_multiplier: '1.5', pricing_unit: 'money', pi_reasoning: false, pi_context_window: 128000, model_types: ['text', 'image', 'audio', 'video'] })
    expect(body).not.toHaveProperty('upstream_name')
    expect(body).not.toHaveProperty('provider_id')
    expect(body).not.toHaveProperty('id')
    expect(wrapper.findAllComponents(ElDialog).find(dialog => dialog.props('title') === '配置供应商模型')?.props('modelValue')).toBe(false)
    wrapper.unmount()
  })

  it('列表快捷匹配短长上下文价格并单独快捷更新推理能力', async () => {
    let saved: Record<string, unknown> | undefined
    server.use(
      http.get('/admin/providers/:id', ({ params }) => HttpResponse.json({ id: Number(params.id), name: '供应商 11', cost_multiplier: '1.7' })),
      http.get('/admin/providers/11/models', () => HttpResponse.json([{ ...internalModel, upstream_name: 'gpt-6.3-astra' }])),
      http.patch('/admin/provider-models/71', async ({ request }) => {
        saved = await request.json() as Record<string, unknown>
        return HttpResponse.json({ ...internalModel, upstream_name: 'gpt-6.3-astra', ...saved })
      }),
    )
    const wrapper = await open()
    await wrapper.get('[data-test="quick-match-provider-price-71"]').trigger('click')
    await flushPromises()
    expect(saved).toMatchObject({
      input_price_per_million: '8', output_price_per_million: '40',
      long_context_input_price_per_million: '16', long_context_output_price_per_million: '60',
      long_context_peak_input_price_per_million: '16', long_context_peak_output_price_per_million: '60',
      long_context_off_peak_input_price_per_million: '16', long_context_off_peak_output_price_per_million: '60',
      pricing_unit: 'money',
    })
    expect(wrapper.get('[data-test="provider-model-row-71"]').text()).toContain('1.7×')
    saved = undefined
    await wrapper.get('[data-test="toggle-provider-reasoning-71"]').trigger('click')
    await flushPromises()
    expect(saved).toEqual({ pi_reasoning: false })
    wrapper.unmount()
  })

  it('快捷匹配 DeepSeek 时保留不同的高峰与低峰费率', async () => {
    server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([{ ...internalModel, upstream_name: 'deepseek-v4-flash' }])))
    let saved: Record<string, unknown> | undefined
    server.use(http.patch('/admin/provider-models/71', async ({ request }) => {
      saved = await request.json() as Record<string, unknown>
      return HttpResponse.json({ ...internalModel, ...saved })
    }))
    const wrapper = await open()
    await wrapper.get('[data-test="quick-match-provider-price-71"]').trigger('click')
    await flushPromises()
    expect(saved).toMatchObject({
      input_price_per_million: '0.15', peak_input_price_per_million: '0.3',
      off_peak_input_price_per_million: '0.15', cache_read_price_per_million: '0.003',
      peak_cache_read_price_per_million: '0.006', off_peak_cache_read_price_per_million: '0.003',
      long_context_input_price_per_million: null,
    })
    wrapper.unmount()
  })

  it.each(['-1', 'NaN', '1.123456789', '1000000000000'])('拒绝非法内部价格 %s', async (value) => {
    let saves = 0
    server.use(http.patch('/admin/provider-models/71', () => { saves++; return HttpResponse.json(internalModel) }))
    const wrapper = await open()
    await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
    await wrapper.get('[data-test="internal-input_price_per_million"]').setValue(value)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(saves).toBe(0)
    expect(wrapper.get('[role="alert"]').text()).toContain('非负价格或积分')
    wrapper.unmount()
  })

  it('手动添加支持积分及明确的零价格和未配置价格', async () => {
    let body: Record<string, unknown> | undefined
    server.use(http.post('/admin/providers/11/models', async ({ request }) => {
      body = await request.json() as Record<string, unknown>
      return HttpResponse.json({ ...internalModel, ...body }, { status: 201 })
    }))
    const wrapper = await open()
    await wrapper.get('[data-test="create-provider-model"]').trigger('click')
    await wrapper.get('[data-test="internal-upstream-name"]').setValue('new-native')
    await wrapper.get('[data-test="internal-pricing-unit"]').setValue('points')
    await wrapper.get('[data-test="internal-input_price_per_million"]').setValue('0')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(body).toMatchObject({ upstream_name: 'new-native', pricing_unit: 'points', input_price_per_million: '0', output_price_per_million: null })
    wrapper.unmount()
  })

  it('关联已存在对外模型时只创建关联和默认权重', async () => {
    let body: Record<string, unknown> | undefined
    server.use(http.post('/admin/model-routes', async ({ request }) => {
      body = await request.json() as Record<string, unknown>
      return HttpResponse.json({ id: 101, ...body, provider_id: 11, upstream_model: 'native-chat' })
    }))
    const wrapper = await open()
    await wrapper.get('select[aria-label="选择对外模型"]').setValue('4')
    const associate = wrapper.findAll('button').find(button => button.text() === '关联')
    if (associate === undefined) throw new Error('未找到关联按钮')
    await associate.trigger('click')
    await flushPromises()
    expect(body).toEqual({ model_id: 4, provider_model_id: 71, weight: 100 })
    wrapper.unmount()
  })

  it('从供应商模型创建公共模型并自动关联', async () => {
    let body: Record<string, unknown> | undefined
    server.use(http.post('/admin/provider-models/71/public-model', async ({ request }) => {
      body = await request.json() as Record<string, unknown>
      return HttpResponse.json({ id: 9, canonical_name: 'public-native', display_name: 'Public Native', category: 'openai', input_price_per_million: '3', output_price_per_million: '4' }, { status: 201 })
    }))
    const wrapper = await open()
    await wrapper.get('[data-test="create-public-model-71"]').trigger('click')
    await wrapper.get('[data-test="public-canonical-name"]').setValue('public-native')
    await wrapper.get('[data-test="public-input-price"]').setValue('3')
    await wrapper.get('[data-test="public-output-price"]').setValue('4')
    await wrapper.get('[data-test="save-public-model"]').trigger('click')
    await flushPromises()
    expect(body).toMatchObject({ canonical_name: 'public-native', input_price_per_million: '3', output_price_per_million: '4', category: 'custom' })
    expect(wrapper.findAllComponents(ElDialog).find(dialog => dialog.props('title') === '创建公共模型并关联')?.props('modelValue')).toBe(false)
    wrapper.unmount()
  })

  it.each([['public-canonical-name', ' ', '公共模型名称'], ['public-display-name', '', '公共模型名称'], ['public-input-price', '-1', '非负价格'], ['public-output-price', '1.123456789', '非负价格']])('创建公共模型拒绝非法字段 %s', async (field, value, message) => {
    let calls = 0
    server.use(http.post('/admin/provider-models/71/public-model', () => { calls++; return HttpResponse.json({}) }))
    const wrapper = await open()
    await wrapper.get('[data-test="create-public-model-71"]').trigger('click')
    await wrapper.get(`[data-test="${field}"]`).setValue(value)
    await wrapper.get('[data-test="save-public-model"]').trigger('click')
    expect(calls).toBe(0)
    expect(wrapper.get('[role="alert"]').text()).toContain(message)
    wrapper.unmount()
  })

  it.each([409, 503])('创建接口失败 %s 时保留草稿并提示错误', async (status) => {
    server.use(http.post('/admin/provider-models/71/public-model', () => HttpResponse.json({ detail: { code: status === 409 ? 'model_conflict' : 'database_unavailable', message: 'failed' } }, { status })))
    const wrapper = await open()
    await wrapper.get('[data-test="create-public-model-71"]').trigger('click')
    await wrapper.get('[data-test="public-canonical-name"]').setValue('new-public')
    await wrapper.get('[data-test="save-public-model"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[role="alert"]').text()).toContain(status === 409 ? '名称已存在' : '暂时不可用')
    expect((wrapper.get('[data-test="public-canonical-name"]').element as HTMLInputElement).value).toBe('new-public')
    wrapper.unmount()
  })

  it('创建成功后重新加载关联公共模型名称', async () => {
    let created = false
    server.use(
      http.post('/admin/provider-models/71/public-model', () => { created = true; return HttpResponse.json({ id: 99, display_name: '新公共模型' }, { status: 201 }) }),
      http.get('/admin/models', () => HttpResponse.json(created ? [{ id: 99, display_name: '新公共模型' }] : [])),
      http.get('/admin/model-routes', () => HttpResponse.json(created ? [{ id: 111, model_id: 99, provider_model_id: 71, provider_id: 11 }] : [])),
    )
    const wrapper = await open()
    await wrapper.get('[data-test="create-public-model-71"]').trigger('click')
    await wrapper.get('[data-test="save-public-model"]').trigger('click')
    await flushPromises()
    expect(wrapper.get('[data-test="linked-public-models-71"]').text()).toContain('新公共模型')
    wrapper.unmount()
  })
})

it('匹配和切换模式保留自定义上下文分界，同时填入短长两档', async () => {
  server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
    { ...internalModel, upstream_name: 'gpt-6.3-astra', short_context_max_tokens: 128000 },
  ])))
  const wrapper = await open()
  await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
  await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
  const limit = wrapper.get('[data-test="short-context-limit"] input')
  expect((limit.element as HTMLInputElement).value).toBe('128000')
  expect(wrapper.text()).toContain('输入 > 128,000 Token 时使用')
  await limit.setValue('64000')
  await limit.trigger('change')
  await wrapper.get('[data-test="provider-price-variant"]').setValue('fast')
  await wrapper.get('[data-test="apply-provider-price-preset"]').trigger('click')
  expect((limit.element as HTMLInputElement).value).toBe('64000')
  expect((wrapper.get('[data-test="internal-input_price_per_million"]').element as HTMLInputElement).value).toBe('16')
  expect((wrapper.get('[data-test="internal-long_context_input_price_per_million"]').element as HTMLInputElement).value).toBe('32')
  wrapper.unmount()
})

it('Gemini 3.1 Pro 匹配已核对的两档报价和 200k 分界', async () => {
  server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
    { ...internalModel, upstream_name: 'gemini-3.1-pro-preview' },
  ])))
  const wrapper = await open()
  await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
  await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
  expect((wrapper.get('[data-test="internal-input_price_per_million"]').element as HTMLInputElement).value).toBe('2')
  expect((wrapper.get('[data-test="internal-long_context_input_price_per_million"]').element as HTMLInputElement).value).toBe('4')
  expect((wrapper.get('[data-test="internal-long_context_output_price_per_million"]').element as HTMLInputElement).value).toBe('18')
  expect((wrapper.get('[data-test="short-context-limit"] input').element as HTMLInputElement).value).toBe('200000')
  wrapper.unmount()
})

it.each([
  ['claude-opus-5-5', '4', '20', '0.2', '20'],
  ['claude-sonnet-5-5', '2', '10', '0.1', '10'],
  ['claude-haiku-5-5', '0.1', '0.5', '0.01', '2.5'],
  ['claude-fable-5-2', '8', '40', '0.2', '40'],
  ['gemini-4-carbon', '4', '20', '0.2', '20'],
  ['gemini-4-neon', '3', '15', '0.15', '15'],
  ['gemini-4-hydrogen', '1.5', '7.5', '0.075', '7.5'],
  ['grok-4.7', '2', '6', '0.5', '12'],
])('%s 快速匹配新模型时填入短长上下文和缓存读取价格', async (modelName, input, output, cached, longOutput) => {
  server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
    { ...internalModel, upstream_name: modelName },
  ])))
  const wrapper = await open()
  await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
  await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
  expect((wrapper.get('[data-test="internal-input_price_per_million"]').element as HTMLInputElement).value).toBe(input)
  expect((wrapper.get('[data-test="internal-output_price_per_million"]').element as HTMLInputElement).value).toBe(output)
  expect((wrapper.get('[data-test="internal-cache_read_price_per_million"]').element as HTMLInputElement).value).toBe(cached)
  expect((wrapper.get('[data-test="internal-long_context_output_price_per_million"]').element as HTMLInputElement).value).toBe(longOutput)
  if (modelName === 'claude-haiku-5-5') {
    expect((wrapper.get('[data-test="short-context-limit"] input').element as HTMLInputElement).value).toBe('100000')
    expect((wrapper.get('[data-test="internal-long_context_cache_write_30m_price_per_million"]').element as HTMLInputElement).value).toBe('0.625')
    expect((wrapper.get('[data-test="internal-long_context_cache_write_12h_price_per_million"]').element as HTMLInputElement).value).toBe('1')
  }
  if (modelName === 'grok-4.7') {
    expect((wrapper.get('[data-test="short-context-limit"] input').element as HTMLInputElement).value).toBe('199999')
  }
  wrapper.unmount()
})

it('Claude Batch 模式匹配同步更新 Batch 输入输出和缓存写入报价', async () => {
  server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
    { ...internalModel, upstream_name: 'claude-opus-5-5' },
  ])))
  const wrapper = await open()
  await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
  await wrapper.get('[data-test="provider-price-variant"]').setValue('batch')
  await wrapper.get('[data-test="apply-provider-price-preset"]').trigger('click')
  expect((wrapper.get('[data-test="internal-input_price_per_million"]').element as HTMLInputElement).value).toBe('2')
  expect((wrapper.get('[data-test="internal-output_price_per_million"]').element as HTMLInputElement).value).toBe('10')
  expect((wrapper.get('[data-test="internal-cache_write_30m_price_per_million"]').element as HTMLInputElement).value).toBe('2.5')
  expect((wrapper.get('[data-test="internal-cache_write_12h_price_per_million"]').element as HTMLInputElement).value).toBe('4')
  const additionalRateValues = wrapper.findAll('.additional-rate-editor input').map(input => (input.element as HTMLInputElement).value)
  expect(additionalRateValues).toContain('5-minute cache write')
  expect(additionalRateValues).toContain('2.5')
  wrapper.unmount()
})

it('Gemini 4 匹配后可选择 Priority 模式应用官方费率', async () => {
  server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
    { ...internalModel, upstream_name: 'gemini-4-carbon' },
  ])))
  const wrapper = await open()
  await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
  await wrapper.get('[data-test="provider-price-variant"]').setValue('priority')
  await wrapper.get('[data-test="apply-provider-price-preset"]').trigger('click')
  expect((wrapper.get('[data-test="internal-input_price_per_million"]').element as HTMLInputElement).value).toBe('7.2')
  expect((wrapper.get('[data-test="internal-output_price_per_million"]').element as HTMLInputElement).value).toBe('36')
  expect((wrapper.get('[data-test="internal-long_context_input_price_per_million"]').element as HTMLInputElement).value).toBe('7.2')
  wrapper.unmount()
})

it.each([
  ['standard', ['10', '50', '1', '12.5', '25'], ['20', '75', '2', '25', '50']],
  ['fast', ['20', '100', '2', '25', '50'], ['40', '150', '4', '50', '100']],
  ['ultrafast', ['60', '300', '6', '75', '150'], ['120', '450', '12', '150', '300']],
  ['batch', ['5', '25', '0.5', '6.25', '12.5'], ['10', '37.5', '1', '12.5', '25']],
  ['flex', ['5', '25', '0.5', '6.25', '12.5'], ['10', '37.5', '1', '12.5', '25']],
])('GPT-6 Astra %s 按模型应用完整短长档位及峰谷字段', async (mode, short, long) => {
  server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
    { ...internalModel, upstream_name: 'gpt-6-astra', short_context_max_tokens: 128000 },
  ])))
  const wrapper = await open()
  await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
  const select = wrapper.get('[data-test="provider-price-variant"]')
  expect(select.findAll('option').map(option => option.text())).toEqual(['标准', '快速', '超快速', 'Batch', 'Flex'])
  await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
  await select.setValue(mode)
  await wrapper.get('[data-test="apply-provider-price-preset"]').trigger('click')
  const fields = ['input_price_per_million', 'output_price_per_million', 'cache_read_price_per_million', 'cache_write_30m_price_per_million', 'cache_write_12h_price_per_million']
  for (const [index, field] of fields.entries()) {
    for (const prefix of ['', 'peak-', 'off-peak-']) {
      expect((wrapper.get(`[data-test="internal-${prefix}${field}"]`).element as HTMLInputElement).value).toBe(short[index])
    }
    for (const prefix of ['long_context_', 'long-peak_', 'long-off_peak_']) {
      expect((wrapper.get(`[data-test="internal-${prefix}${field}"]`).element as HTMLInputElement).value).toBe(long[index])
    }
  }
  expect((wrapper.get('[data-test="short-context-limit"] input').element as HTMLInputElement).value).toBe('128000')
  await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
  expect((select.element as HTMLSelectElement).value).toBe('standard')
  expect((wrapper.get('[data-test="internal-long-peak_input_price_per_million"]').element as HTMLInputElement).value).toBe('20')
  wrapper.unmount()
})

it('未公布长档报价的模式清空旧长档值，避免套用其他模式', async () => {
  server.use(http.get('/admin/providers/11/models', () => HttpResponse.json([
    { ...internalModel, upstream_name: 'gpt-5.4' },
  ])))
  const wrapper = await open()
  await wrapper.get('[data-test="edit-provider-model-71"]').trigger('click')
  await wrapper.get('[data-test="auto-match-provider-price"]').trigger('click')
  expect((wrapper.get('[data-test="internal-long_context_input_price_per_million"]').element as HTMLInputElement).value).toBe('5')
  await wrapper.get('[data-test="provider-price-variant"]').setValue('fast')
  await wrapper.get('[data-test="apply-provider-price-preset"]').trigger('click')
  for (const prefix of ['long_context_', 'long-peak_', 'long-off_peak_']) {
    expect((wrapper.get(`[data-test="internal-${prefix}input_price_per_million"]`).element as HTMLInputElement).value).toBe('')
  }
  wrapper.unmount()
})
