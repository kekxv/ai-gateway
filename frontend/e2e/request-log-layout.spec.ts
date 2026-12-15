import { expect, test, type Page } from '@playwright/test'
import { mkdir } from 'node:fs/promises'
import { join } from 'node:path'
import type { RequestLogSummary, ToolRiskSummary } from '../src/api/types'

const risk: ToolRiskSummary = {
  version: 1, level: 'high', incomplete: false,
  findings: [{ rule: 'system_read', level: 'high', reason: '访问系统账号或安全配置文件' }],
  calls: [{ tool: 'exec_command', kind: 'shell', arguments: { cmd: 'cat /etc/passwd' } }],
}

const baseLog: RequestLogSummary = {
  id: '11111111-1111-4111-8111-111111111111',
  user_id: 1, user_email: 'admin@example.test', api_key_id: 31,
  api_key_name: '开发工作站', api_key_prefix: 'sk-gw-preview-',
  model_id: 21, model_name: 'gpt-6.1-sol', requested_model: 'gpt-6.1-sol', resolved_model: 'gpt-6.1-sol',
  provider_id: 11, provider_name: 'OpenAI 主线路', model_route_id: 201, route_upstream_model: 'gpt-6.1-sol',
  inbound_protocol: 'openai', outbound_protocol: 'openai', transport: 'http', stream: true,
  session_affinity_status: 'no_binding_or_expired', status: 'completed', http_status: 200,
  prompt_tokens: 5913, completion_tokens: 548, cache_read_tokens: 6272, cache_write_tokens: 0,
  cache_write_tokens_30m: 0, cache_write_tokens_12h: 0,
  usage_source: 'provider', cost: '0.00246913', cost_amount: '0.00123457',
  latency_ms: 4291, first_token_ms: 2731, error_code: null,
  created_at: '2026-12-15T04:52:00Z', completed_at: '2026-12-15T04:52:04Z',
  tool_risk_level: 'none', tool_risk: { version: 1, level: 'none', findings: [], incomplete: false },
}

const logs: RequestLogSummary[] = [
  baseLog,
  { ...baseLog, id: '22222222-2222-4222-8222-222222222222', prompt_tokens: 174, completion_tokens: 313,
    cache_read_tokens: 71808, session_affinity_status: 'matched',
    cost: '0.00085865', cost_amount: '0.00042932', created_at: '2026-12-15T04:37:00Z' },
  { ...baseLog, id: '33333333-3333-4333-8333-333333333333', model_name: 'claude-opus-5.5',
    requested_model: 'claude-opus-5.5', resolved_model: 'claude-opus-5.5', route_upstream_model: 'claude-opus-5.5',
    provider_name: 'Claude 备用线路', inbound_protocol: 'claude', outbound_protocol: 'claude',
    prompt_tokens: 125320, completion_tokens: 2400, cache_read_tokens: 88000,
    cache_write_tokens: 12300, cache_write_tokens_30m: 10200, cache_write_tokens_12h: 1800,
    cost: '1.28345678', cost_amount: '0.64172839', tool_risk_level: 'high', tool_risk: risk,
    latency_ms: 12450, first_token_ms: 861, created_at: '2026-12-15T04:30:00Z' },
  { ...baseLog, id: '44444444-4444-4444-8444-444444444444',
    cost: '9007199254740993.123456789012345678', cost_amount: '9007199254740992.000000000000000001',
    prompt_tokens: 123456789, completion_tokens: 987654321, cache_read_tokens: 0,
    status: 'failed', http_status: 502, error_code: 'upstream_temporarily_unavailable',
    session_affinity_status: 'bound_provider_unavailable', tool_risk_level: null, tool_risk: null,
    created_at: '2026-12-15T04:20:00Z' },
]

async function mockLogs(page: Page): Promise<URL[]> {
  const queries: URL[] = []
  await page.addInitScript(() => {
    localStorage.setItem('gateway.access_token', 'request-log-layout-preview')
  })
  await page.route('**/*', async route => {
    const url = new URL(route.request().url())
    const json = async (value: unknown) => route.fulfill({ json: value })
    if (url.pathname === '/auth/me') return json({ id: 1, email: 'admin@example.test', role: 'admin', is_active: true, totp_enabled: false })
    if (url.pathname === '/admin/request-logs') {
      queries.push(url)
      return json({ items: logs, next_cursor: null })
    }
    if (url.pathname.startsWith('/admin/request-logs/')) {
      return json({ ...logs[2], request_detail: { body: { model: 'claude-opus-5.5' } }, response_detail: null })
    }
    if (url.pathname === '/admin/users') return json([{ id: 1, email: 'admin@example.test' }])
    if (url.pathname === '/admin/api-keys') return json([{ id: 31, user_id: 1, name: '开发工作站' }])
    if (url.pathname === '/admin/models') return json([{ id: 21, display_name: 'GPT 6.1 Sol' }])
    if (url.pathname === '/admin/model-routes') return json([{
      id: 201, model_id: 21, provider_id: 11, upstream_model: 'gpt-6.1-sol', weight: 100,
      enabled: true, source: 'manual', runtime_state: 'closed', consecutive_failures: 0,
      disabled_until: null, last_error_code: null, last_error_at: null,
    }])
    if (url.pathname === '/admin/providers') return json([{ id: 11, name: 'OpenAI 主线路' }])
    return route.continue()
  })
  return queries
}

for (const viewport of [
  { name: 'desktop', width: 1920, height: 1100 },
  { name: 'laptop', width: 1280, height: 1000 },
  { name: 'mobile', width: 390, height: 844 },
]) {
  test(`request log tags, exact amounts and wrapping stay contained on ${viewport.name}`, async ({ page }) => {
    await page.setViewportSize(viewport)
    await mockLogs(page)
    await page.goto('request-logs')
    await expect(page.getByTestId(`request-log-${baseLog.id}`)).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    const filters = page.locator('.filter-panel label')
    await expect(filters.nth(0)).toContainText('供应商')
    await expect(filters.nth(1)).toContainText('模型')
    const first = page.getByTestId(`request-log-${baseLog.id}`)
    await expect(first.getByTestId('tool-risk-status')).toHaveCount(0)
    await expect(page.locator('.log-table thead th')).toHaveCount(8)
    await expect(first.getByTestId('log-usage-cost')).toContainText('输入')
    await expect(first.getByTestId('log-usage-cost')).toContainText('¥0.00246913')
    await expect(first.getByTestId('log-cache-write-details')).toHaveCount(0)
    await expect(first.getByTestId('session-affinity-no_binding_or_expired')).toHaveAttribute('title', /会话 ID 或密钥已变更/)
    const riskyRow = page.getByTestId('request-log-33333333-3333-4333-8333-333333333333')
    await expect(riskyRow.getByTestId('log-request-info').getByTestId('tool-risk-badge')).toHaveText('工具高风险')
    await expect(riskyRow.getByTestId('log-cache-write-details')).toContainText('30 分钟 10200')
    await expect(riskyRow.getByTestId('log-cache-write-details')).toContainText('12 小时 1800')
    await expect(riskyRow.getByTestId('log-cache-write-details')).toContainText('未区分 300')
    await expect(page.locator('.log-table thead')).not.toContainText('工具调用风险')
    await expect(page.getByTestId('request-log-44444444-4444-4444-8444-444444444444').getByTestId('log-user-cost')).toContainText('¥9007199254740993.123456789012345678')
    expect(await page.locator('.usage-cell, .cost-cell, .request-info-cell').evaluateAll(cells =>
      cells.every(cell => cell.scrollWidth <= cell.clientWidth + 1),
    )).toBe(true)
    const directory = process.env.REQUEST_LOG_SCREENSHOT_DIR
    if (directory) {
      // Show typical usage in previews after checking the extreme-value fixture above.
      await page.route(url => url.pathname === '/admin/request-logs', route =>
        route.fulfill({ json: { items: logs.slice(0, 3), next_cursor: null } }),
      )
      await page.getByRole('button', { name: '刷新请求日志' }).click()
      await expect(page.getByTestId('request-log-44444444-4444-4444-8444-444444444444')).toHaveCount(0)
      await expect(page.locator('.request-info-tags .el-tag').first()).toBeVisible()
      await page.waitForFunction(() => [...document.querySelectorAll('.request-info-tags .el-tag')].every(tag =>
        getComputedStyle(tag).opacity === '1' && !/enter-(from|active)/.test(tag.className),
      ))
      await page.mouse.move(0, 0)
      await mkdir(directory, { recursive: true })
      await page.screenshot({ path: join(directory, `request-logs-${viewport.name}.png`), fullPage: true, animations: 'disabled' })
      if (viewport.name === 'desktop') {
        await page.locator('.log-panel').screenshot({ path: join(directory, 'request-logs-table.png'), animations: 'disabled' })
      }
    }
  })
}

test('risk tag opens the existing details and sends the combined risk filter', async ({ page }) => {
  const queries = await mockLogs(page)
  await page.goto('request-logs')
  await page.getByTestId('log-tool-risk').selectOption('risky')
  await expect.poll(() => queries.at(-1)?.searchParams.get('tool_risk_level')).toBe('risky')
  await page.getByRole('button', { name: '查看工具调用风险详情' }).click()
  await expect(page.getByTestId('tool-risk-call-0')).toContainText('cat /etc/passwd')
})
