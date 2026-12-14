import { expect, test, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'
import type { ModelResponse, ModelRouteResponse, ProviderModel, ProviderResponse } from '../src/api/types'

const providers: ProviderResponse[] = [11, 12].map((id, index) => ({
  id, name: index ? '企业代理线路' : 'DeepSeek 官方', enabled: true, has_credential: true,
  proxy: { mode: 'inherit', url: null, auth_type: null, has_auth: false },
  auto_load_models: true, model_sync_interval_seconds: 3600,
  last_model_sync_at: '2026-12-12T08:20:00Z', cost_multiplier: '1', public_multiplier: '1',
  protocols: [{ id: id * 10, protocol: 'openai', base_url: 'https://example.test/v1', websocket_url: null, has_extra_headers: false, supports_responses: true, enabled: true }],
}))
const internalModels: ProviderModel[] = [
  { id: 71, provider_id: 11, upstream_name: 'deepseek-v4-flash', display_name: 'Flash 标准线路', pricing_unit: 'money', input_price_per_million: '0.15000000', output_price_per_million: '0.60000000', peak_input_price_per_million: '0.30000000', peak_output_price_per_million: '1.20000000', off_peak_input_price_per_million: '0.15000000', off_peak_output_price_per_million: '0.60000000' },
  { id: 72, provider_id: 11, upstream_name: 'deepseek-v4-pro', display_name: 'Pro 高性能线路', pricing_unit: 'money', input_price_per_million: '1.72000000', output_price_per_million: '6.80000000' },
  { id: 73, provider_id: 11, upstream_name: 'deepseek-v4-flash-vision-experimental-2026-12-12', display_name: 'Flash Vision · 图像理解实验模型', pricing_unit: 'money', input_price_per_million: null, output_price_per_million: null },
  { id: 74, provider_id: 11, upstream_name: 'qwen3.7-plus', display_name: 'Qwen 通用线路', pricing_unit: 'points', input_price_per_million: '12', output_price_per_million: '36' },
  { id: 81, provider_id: 12, upstream_name: 'deepseek-v4-flash', display_name: 'Flash 企业专线', pricing_unit: 'money', input_price_per_million: '0.19000000', output_price_per_million: '0.31000000' },
  { id: 82, provider_id: 12, upstream_name: 'deepseek-v4-pro', display_name: 'Pro 企业专线', pricing_unit: 'money', input_price_per_million: '1.55', output_price_per_million: '6.2' },
  { id: 84, provider_id: 12, upstream_name: 'qwen3.7-plus', display_name: 'Qwen 企业专线', pricing_unit: 'points', input_price_per_million: '10', output_price_per_million: '30' },
].map(model => ({
  model_types: ['text'], pi_context_window: 128000, pi_max_tokens: 8192, pi_reasoning: true,
  long_context_input_price_per_million: null,
  long_context_output_price_per_million: null,
  long_context_cache_read_price_per_million: null,
  long_context_cache_write_price_per_million: null,
  long_context_cache_write_30m_price_per_million: null,
  long_context_cache_write_12h_price_per_million: null,
  pricing_multiplier: '1',
  cache_read_price_per_million: '0', cache_write_price_per_million: null,
  cache_write_30m_price_per_million: null, cache_write_12h_price_per_million: null,
  peak_input_price_per_million: null, peak_output_price_per_million: null,
  peak_cache_read_price_per_million: null, peak_cache_write_price_per_million: null,
  peak_cache_write_30m_price_per_million: null, peak_cache_write_12h_price_per_million: null,
  off_peak_input_price_per_million: null, off_peak_output_price_per_million: null,
  off_peak_cache_read_price_per_million: null, off_peak_cache_write_price_per_million: null,
  off_peak_cache_write_30m_price_per_million: null, off_peak_cache_write_12h_price_per_million: null,
  ...model,
} as ProviderModel))
const publicModels: ModelResponse[] = [
  ['deepseek-v4-flash', 'DeepSeek V4 Flash', 'deepseek', '0.28', '0.42'],
  ['deepseek-v4-pro', 'DeepSeek V4 Pro', 'deepseek', '2.10', '8.40'],
  ['qwen3.7-plus', 'Qwen 3.7 Plus', 'qwen', '0.80', '2.40'],
  ['claude-sonnet-4-6', 'Claude Sonnet 4.6', 'claude', '3', '15'],
  ['gpt-5-mini', 'GPT 5 Mini', 'openai', '0.25', '2'],
  ['deepseek-v4-flash-vision', 'DeepSeek Flash Vision', 'deepseek', '0.30', '0.60'],
].map(([canonical_name, display_name, category, input, output], index) => ({
  id: index + 1, canonical_name, display_name, category, input_price_per_million: input,
  output_price_per_million: output, cache_read_price_per_million: '0.05', cache_write_price_per_million: '0.22',
  enabled: true, routing_strategy: 'weighted_random', price_multiplier: '1',
  created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-12T00:00:00Z',
  price_tiers: [], time_price_rules: [], model_types: ['text'],
} as ModelResponse))
const modelRoutes: ModelRouteResponse[] = publicModels.map((model, index) => ({
  id: 201 + index, model_id: model.id, provider_id: 11, provider_model_id: index === 1 ? 72 : 71,
  upstream_model: index === 1 ? 'deepseek-v4-pro' : 'deepseek-v4-flash', weight: 100, enabled: true,
  source: 'manual', runtime_state: 'closed', consecutive_failures: 0, disabled_until: null,
  last_error_code: null, last_error_at: null,
}))
async function mockCatalog(page: Page): Promise<string[]> {
  const publicRequests: string[] = []
  await page.addInitScript(() => {
    localStorage.setItem('gateway.access_token', 'catalog-layout-preview')
    localStorage.setItem('gateway.refresh_token', 'catalog-layout-preview-refresh')
  })
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const json = async (value: unknown) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(value) })
    if (path === '/auth/me') return json({ id: 1, email: 'admin@example.test', role: 'admin', is_active: true, totp_enabled: false, created_at: '2026-12-12T00:00:00Z', updated_at: '2026-12-12T00:00:00Z' })
    if (path === '/auth/refresh') return json({ access_token: 'catalog-layout-preview', refresh_token: 'catalog-layout-preview-refresh', token_type: 'bearer' })
    if (path === '/admin/providers') return json(providers)
    const internal = /^\/admin\/providers\/(\d+)\/models$/.exec(path)
    if (internal) return json(internalModels.filter(model => model.provider_id === Number(internal[1])))
    const provider = /^\/admin\/providers\/(\d+)$/.exec(path)
    if (provider) return json(providers.find(item => item.id === Number(provider[1])))
    if (path === '/admin/models') { publicRequests.push(path); return json(publicModels) }
    if (path === '/admin/model-routes') { publicRequests.push(path); return json(modelRoutes) }
    return route.continue()
  })
  return publicRequests
}
async function screenshot(page: Page, name: string): Promise<void> {
  const directory = process.env.CATALOG_SCREENSHOT_DIR
  if (!directory) return
  await mkdir(directory, { recursive: true })
  await page.mouse.move(0, 0)
  await page.screenshot({ path: join(directory, name), fullPage: true, animations: 'disabled' })
}
async function expectContained(page: Page): Promise<void> {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
}

test('compact model rows keep fee and route details accessible', async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1100 })
  await mockCatalog(page)
  await page.goto('models')
  const row = page.getByTestId('model-card-1')
  await expect(row).toBeVisible()
  const bounds = await row.boundingBox()
  expect(bounds?.height).toBeLessThan(150)
  await expect(page.getByTestId('model-card-6')).toBeVisible()
  await page.getByTestId('compact-price-details-1').click()
  await expect(row.getByTestId('model-fee-panel')).toContainText('缓存读取价格')
  await page.getByTestId('compact-price-details-1').click()
  await row.locator('.routes-toggle').click()
  await expect(page.getByTestId('route-item-201')).toBeVisible()
  await row.locator('.routes-toggle').click()
  await expect(row.locator('.collapsed-route-tag')).toBeVisible()
  await expectContained(page)
  await screenshot(page, 'models-compact-desktop.png')
})

for (const empty of [false, true]) test(`provider list ${empty ? 'without' : 'with'} models has no critical or serious accessibility violations`, async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1100 })
  await mockCatalog(page)
  if (empty) await page.route('**/admin/providers', route => route.fulfill({ json: [] }))
  await page.goto('providers')
  await expect(page.getByRole('heading', { level: 1, name: '供应商管理' })).toBeVisible()
  await page.waitForLoadState('networkidle')
  await page.waitForFunction(() => document.getAnimations().every(animation => animation.playState === 'finished' || animation.playState === 'idle'))
  const results = await new AxeBuilder({ page }).analyze()
  const violations = results.violations.filter(item => item.impact === 'critical' || item.impact === 'serious')
  expect(violations.map(item => ({ id: item.id, help: item.help, nodes: item.nodes.map(node => node.target) }))).toEqual([])
})

test('provider model cards show configured units, long names and working actions', async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1100 })
  await mockCatalog(page)
  await page.goto('providers/11/models')
  await page.getByRole('group', { name: '供应商模型显示方式' }).getByRole('button', { name: '卡片' }).click()
  const card = page.getByTestId('provider-model-card-73')
  await expect(card).toContainText('未配置')
  await expect(card).toContainText('deepseek-v4-flash-vision-experimental-2026-12-12')
  await expect(card).toContainText('最大输出')
  await expect(card).toContainText('30 分钟缓存写入')
  await expect(page.getByTestId('provider-model-card-74')).toContainText('积分')
  await expect(page.getByTestId('provider-model-card-71').locator('option:checked')).toHaveText('选择已有公共模型')
  await page.getByTestId('edit-provider-model-73').click()
  const dialog = page.getByRole('dialog', { name: '配置供应商模型' })
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: '取消' }).click()
  await expectContained(page)
  await screenshot(page, 'provider-model-cards-desktop.png')
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(card).toBeAttached()
  await expectContained(page)
  const grid = page.locator('.models-card-grid')
  expect(await grid.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
  await screenshot(page, 'provider-model-cards-mobile.png')
})

test('provider model configuration opens as a polished dialog with multi-select model types', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 })
  await mockCatalog(page)
  await page.goto('providers/11/models')
  await expect(page.getByTestId('provider-model-row-71')).toContainText('文本')
  await expect(page.getByTestId('provider-model-row-71')).toContainText('上下文')
  await expect(page.getByTestId('provider-model-row-71')).toContainText('缓存读取')
  await expect(page.getByTestId('provider-model-row-71')).toContainText('高峰')
  await expect(page.getByTestId('provider-model-row-71')).toContainText('低峰')
  await screenshot(page, 'provider-model-list-desktop.png')
  await page.getByTestId('edit-provider-model-71').click()
  const dialog = page.getByRole('dialog', { name: '配置供应商模型' })
  await expect(dialog).toBeVisible()
  const reasoning = dialog.getByTestId('provider-model-reasoning')
  const buttons = reasoning.locator('.el-radio-button__inner')
  await expect(buttons).toHaveCount(3)
  const tops = await buttons.evaluateAll(elements => elements.map(element => element.getBoundingClientRect().top))
  expect(Math.max(...tops) - Math.min(...tops)).toBeLessThan(2)
  expect(await reasoning.locator('input').first().evaluate(element => getComputedStyle(element).opacity)).toBe('0')
  await dialog.getByTestId('short-context-limit').locator('input').fill('128000')
  await dialog.getByTestId('short-context-limit').locator('input').press('Tab')
  await expect(dialog).toContainText('输入 > 128,000 Token 时使用')
  const imageType = dialog.getByTestId('model-type-image')
  await imageType.click()
  await expect(imageType).toHaveAttribute('aria-pressed', 'true')
  await expect(dialog.getByTestId('model-type-text')).toHaveAttribute('aria-pressed', 'true')
  await expect(dialog.getByTestId('internal-cache_write_30m_price_per_million')).toBeVisible()
  await expect(dialog.getByTestId('internal-cache_write_12h_price_per_million')).toBeVisible()
  await dialog.getByTestId('auto-match-provider-price').click()
  await expect(dialog.locator('.rate-period.peak input').first()).toHaveValue('0.3')
  await expect(dialog.locator('.rate-period.off-peak input').nth(1)).toHaveValue('0.6')
  await screenshot(page, 'provider-model-config-dialog-desktop.png')
  await page.setViewportSize({ width: 390, height: 844 })
  await expectContained(page)
  await screenshot(page, 'provider-model-config-dialog-mobile.png')
})

test('comparison selects supplier models directly and preserves selection across filters', async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 1100 })
  const publicRequests = await mockCatalog(page)
  await page.goto('model-price-comparison')
  await expect(page.getByTestId('select-provider-model-84')).toBeVisible()
  await page.getByTestId('comparison-clear').click()
  for (const id of [71, 81, 72, 82, 74, 84]) await page.getByTestId(`select-provider-model-${String(id)}`).check()
  await page.getByTestId('comparison-search').fill('deepseek-v4')
  await expect(page.getByTestId('select-provider-model-74')).toHaveCount(0)
  await expect(page.getByTestId('comparison-provider-model-74')).toBeVisible()
  await expect(page.locator('[data-test^="comparison-provider-model-"]')).toHaveCount(6)
  expect(publicRequests).toEqual([])
  await expect(page.locator('.price-chart canvas').first()).toBeVisible()
  await page.getByTestId('price-chart-type').first().getByText('折线图').click()
  await page.getByTestId('price-chart-context').first().getByText('长上下文').click()
  await expectContained(page)
  await screenshot(page, 'provider-model-cost-comparison.png')
  await page.setViewportSize({ width: 390, height: 844 })
  await expectContained(page)
  await screenshot(page, 'provider-model-cost-comparison-mobile.png')
})

test('model preset selects one mode and fills both context tiers including long peak/off-peak', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1000 })
  await mockCatalog(page)
  await page.route('**/admin/providers/11/models', route => route.fulfill({ json: [
    { ...internalModels[0], upstream_name: 'gpt-6-astra', short_context_max_tokens: 128000 },
  ] }))
  await page.goto('providers/11/models')
  await page.getByTestId('edit-provider-model-71').click()
  const dialog = page.getByRole('dialog', { name: '配置供应商模型' })
  const mode = dialog.getByTestId('provider-price-variant')
  await expect(mode.locator('option')).toHaveText(['标准', '快速', '超快速', 'Batch', 'Flex'])
  await dialog.getByTestId('auto-match-provider-price').click()
  await expect(dialog.getByTestId('internal-input_price_per_million')).toHaveValue('10')
  await expect(dialog.getByTestId('internal-long_context_input_price_per_million')).toHaveValue('20')
  await expect(dialog.getByTestId('internal-long-peak_input_price_per_million')).toHaveValue('20')
  await expect(dialog.getByTestId('internal-long-off_peak_output_price_per_million')).toHaveValue('75')
  await mode.selectOption('fast')
  await dialog.getByTestId('apply-provider-price-preset').click()
  await expect(dialog.getByTestId('internal-input_price_per_million')).toHaveValue('20')
  await expect(dialog.getByTestId('internal-long_context_input_price_per_million')).toHaveValue('40')
  await expect(dialog.getByTestId('internal-long-peak_cache_write_12h_price_per_million')).toHaveValue('100')
  await expect(dialog.getByTestId('internal-long-off_peak_output_price_per_million')).toHaveValue('150')
  await expect(dialog.getByTestId('short-context-limit').locator('input')).toHaveValue('128000')
  await expectContained(page)
  await screenshot(page, 'provider-model-complete-context-presets.png')
})
