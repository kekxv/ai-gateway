import { randomUUID } from 'node:crypto'

import { expect, test, type Locator, type Page } from '@playwright/test'

import { startMockUpstreamService, type MockUpstreamService } from './support/mock-upstream-service'

const adminEmail = process.env.E2E_ADMIN_EMAIL
const adminPassword = process.env.E2E_ADMIN_PASSWORD

// The one-time user key is used for the real gateway request; never persist it in artifacts.
test.use({ screenshot: 'off', trace: 'off', video: 'off' })

async function login(page: Page): Promise<void> {
  if (adminEmail === undefined || adminPassword === undefined) {
    throw new Error('E2E_ADMIN_EMAIL and E2E_ADMIN_PASSWORD are required')
  }
  await page.goto('login')
  await page.getByTestId('email').fill(adminEmail)
  await page.getByTestId('password').fill(adminPassword)
  await page.getByTestId('submit').click()
  await expect(page.getByRole('heading', { level: 1, name: '控制台概览' })).toBeVisible()
}

async function idFromDataTest(locator: Locator, prefix: string): Promise<number> {
  const value = await locator.getAttribute('data-test')
  if (value === null || !value.startsWith(prefix)) throw new Error(`Missing ${prefix}<id>`)
  const id = Number(value.slice(prefix.length))
  if (!Number.isInteger(id) || id < 1) throw new Error(`Invalid id in ${value}`)
  return id
}

async function createProviderAndConfigureModel(
  page: Page,
  name: string,
  model: string,
  mock: MockUpstreamService,
): Promise<{ providerId: number; modelId: number }> {
  await page.goto('providers')
  await page.getByTestId('create-provider').click()
  await page.getByTestId('provider-name').fill(name)
  await page.getByTestId('provider-credential').fill(JSON.stringify({ api_key: mock.apiKey }))
  await page.getByTestId('protocol-base-url-0').fill(`${mock.baseUrl}/v1`)
  await page.getByTestId('provider-submit').click()
  await expect(page.getByTestId('provider-notice')).toContainText('供应商已创建')
  await page.getByTestId('provider-search').fill(name)
  const providerCard = page.locator('[data-test^="provider-card-"]').filter({ hasText: name })
  const providerId = await idFromDataTest(
    providerCard.locator('[data-test^="provider-models-"]'),
    'provider-models-',
  )

  await providerCard.locator('[data-test^="sync-provider-"]').click()
  const syncDialog = page.getByRole('dialog', { name: `选择同步的模型 — ${name}` })
  await expect(syncDialog.getByText(model)).toBeVisible()
  await syncDialog.getByRole('button', { name: /同步选中的模型/ }).click()
  await expect(page.getByTestId('provider-notice')).toContainText('新增供应商模型 1 个')

  await providerCard.locator('[data-test^="provider-models-"]').click()
  const providerModelRow = page.getByRole('row').filter({ hasText: model })
  const modelId = await idFromDataTest(
    providerModelRow.locator('[data-test^="edit-provider-model-"]'),
    'edit-provider-model-',
  )
  await providerModelRow.locator('[data-test^="edit-provider-model-"]').click()
  await page.getByTestId('internal-pricing-unit').selectOption('points')
  await page.getByTestId('internal-input_price_per_million').fill('7.5')
  await page.getByTestId('internal-output_price_per_million').fill('15')
  await page.getByTestId('save-internal-model').click()
  await expect(providerModelRow).toContainText('7.5')
  await expect(providerModelRow).toContainText('15')
  return { providerId, modelId }
}

test('console configuration selects, weights, disables and affinity-routes two mock providers', async ({ page }) => {
  const mockA = await startMockUpstreamService({
    apiKey: 'provider-a-secret', model: 'provider-a-native', responseContent: 'served by provider A',
  })
  let mockB: MockUpstreamService | undefined
  const suffix = randomUUID()
  const providerAName = `route-a-${suffix}`
  const providerBName = `route-b-${suffix}`
  const publicModelName = `public-route-${suffix}`
  const publicAlias = `alias-route-${suffix}`
  const userEmail = `route-user-${suffix}@example.test`
  const keyName = `route-key-${suffix}`
  let oneTimeKey = ''

  try {
    mockB = await startMockUpstreamService({
      apiKey: 'provider-b-secret', model: 'provider-b-native', responseContent: 'served by provider B',
    })
    await login(page)
    const configuredProviders: Array<{ providerId: number; modelId: number }> = []
    for (const [mock, name, nativeModel] of [
      [mockA, providerAName, 'provider-a-native'],
      [mockB, providerBName, 'provider-b-native'],
    ] as const) {
      const invalidCredential = await fetch(`${mock.baseUrl}/v1/models`, {
        headers: { authorization: 'Bearer gateway-client-key' },
      })
      expect(invalidCredential.status).toBe(401)
      const missingNativeModel = await fetch(`${mock.baseUrl}/v1/chat/completions`, {
        method: 'POST',
        headers: { authorization: `Bearer ${mock.apiKey}`, 'content-type': 'application/json' },
        body: JSON.stringify({ model: publicAlias, messages: [{ role: 'user', content: 'preflight' }] }),
      })
      expect(missingNativeModel.status).toBe(404)
      configuredProviders.push(await createProviderAndConfigureModel(page, name, nativeModel, mock))
    }
    const providerA = configuredProviders[0]
    const providerB = configuredProviders[1]
    if (providerA === undefined || providerB === undefined) throw new Error('Providers were not configured')

    await page.goto('models')
    await page.getByTestId('create-model').click()
    await page.getByTestId('model-canonical-name').fill(publicModelName)
    await page.getByTestId('model-display-name').fill(`Public ${suffix}`)
    await page.getByTestId('model-input-price').fill('1')
    await page.getByTestId('model-output-price').fill('2')
    await page.getByTestId('add-model-alias').click()
    await page.getByTestId('model-alias-0').fill(publicAlias)
    await page.getByTestId('model-submit').click()
    await expect(page.getByTestId('model-notice')).toContainText('模型已创建')
    await page.getByTestId('model-search').fill(publicAlias)
    const modelCard = page.locator('[data-test^="model-card-"]').filter({ hasText: publicModelName })
    const modelId = await idFromDataTest(modelCard.locator('[data-test^="edit-model-"]'), 'edit-model-')

    await modelCard.locator('[data-test^="create-route-"]').click()
    await page.getByTestId('route-provider').selectOption({ label: providerAName })
    await page.getByTestId('route-provider-model').selectOption({ label: 'provider-a-native (provider-a-native)' })
    await page.getByTestId('route-weight').locator('input').fill('275')
    await page.getByTestId('route-submit').click()
    await expect(page.getByTestId('route-notice')).toContainText('模型路由已创建')
    await modelCard.getByRole('button', { name: /模型路由/ }).click()
    const routeAItem = modelCard.locator('[data-test^="route-item-"]').filter({ hasText: 'provider-a-native' })
    const routeAId = await idFromDataTest(routeAItem, 'route-item-')
    await expect(routeAItem).toContainText('275')

    await page.goto('users')
    await page.getByTestId('create-user').click()
    await page.getByTestId('user-email').fill(userEmail)
    await page.getByTestId('user-password').fill('mock-route-user-password')
    await page.getByTestId('user-initial-balance').fill('10')
    await page.getByTestId('user-submit').click()
    await expect(page.getByTestId('user-notice')).toContainText('用户已创建')

    await page.goto('api-keys')
    await page.getByTestId('create-api-key').click()
    await page.getByTestId('api-key-owner').selectOption({ label: userEmail })
    await page.getByTestId('api-key-name').fill(keyName)
    await page.getByTestId('api-key-scope').selectOption('models')
    await page.getByTestId(`api-key-model-${String(modelId)}`).check()
    await page.getByTestId('api-key-submit').click()
    const oneTimeSecret = page.getByTestId('one-time-secret')
    await expect(oneTimeSecret).toBeVisible()
    oneTimeKey = (await oneTimeSecret.innerText()).trim()
    expect(oneTimeKey).not.toBe('')
    await page.getByTestId('secret-acknowledged').click()
    await page.getByTestId('secret-confirm-close').click()

    const gatewayUrl = new URL('/v1/chat/completions', process.env.CONSOLE_BASE_URL ?? 'http://127.0.0.1:8000/console/')
    const sessionId = `affinity-${suffix}`
    const requestIds = [randomUUID(), randomUUID(), randomUUID(), randomUUID()]
    async function sendMessage(requestId: string): Promise<string> {
      const response = await page.request.post(gatewayUrl.toString(), {
        headers: {
          authorization: `Bearer ${oneTimeKey}`,
          'x-session-id': sessionId,
          'x-request-id': requestId,
        },
        data: { model: publicAlias, messages: [{ role: 'user', content: 'verify actual provider route' }] },
      })
      expect(response.status(), await response.text()).toBe(200)
      const result = await response.json() as { choices: Array<{ message: { content: string } }> }
      return result.choices[0]?.message.content ?? ''
    }

    expect(await sendMessage(requestIds[0] ?? '')).toBe('served by provider A')

    await page.goto('models')
    await page.getByTestId('model-search').fill(publicAlias)
    await modelCard.locator('[data-test^="create-route-"]').click()
    await page.getByTestId('route-provider').selectOption({ label: providerBName })
    await page.getByTestId('route-provider-model').selectOption({ label: 'provider-b-native (provider-b-native)' })
    await page.getByTestId('route-weight').locator('input').fill('100')
    await page.getByTestId('route-submit').click()
    await expect(page.getByTestId('route-notice')).toContainText('模型路由已创建')
    await modelCard.getByRole('button', { name: /模型路由/ }).click()
    const routeBItem = modelCard.locator('[data-test^="route-item-"]').filter({ hasText: 'provider-b-native' })
    const routeBId = await idFromDataTest(routeBItem, 'route-item-')
    await expect(routeBItem).toContainText('100')

    expect(await sendMessage(requestIds[1] ?? '')).toBe('served by provider A')
    expect(mockA.requests).toHaveLength(2)
    expect(mockB.requests).toHaveLength(0)

    await routeAItem.getByRole('button', { name: '编辑路由 provider-a-native' }).click()
    await page.getByTestId('route-enabled').click()
    await page.getByTestId('route-submit').click()
    await expect(page.getByTestId('route-notice')).toContainText('模型路由已保存')
    expect(await sendMessage(requestIds[2] ?? '')).toBe('served by provider B')

    await modelCard.getByRole('button', { name: '编辑路由 provider-a-native' }).click()
    await page.getByTestId('route-enabled').click()
    await page.getByTestId('route-submit').click()
    await expect(page.getByTestId('route-notice')).toContainText('模型路由已保存')
    expect(await sendMessage(requestIds[3] ?? '')).toBe('served by provider B')

    expect(mockA.requests).toHaveLength(2)
    expect(mockB.requests).toHaveLength(2)
    expect(mockA.requests.every(item => item.authorization === 'Bearer provider-a-secret')).toBe(true)
    expect(mockB.requests.every(item => item.authorization === 'Bearer provider-b-secret')).toBe(true)
    for (const request of [...mockA.requests, ...mockB.requests]) {
      expect(request.path).toBe('/v1/chat/completions')
      expect(request.body.model).toMatch(/^provider-[ab]-native$/)
      expect(request.body.messages).toEqual([{ role: 'user', content: 'verify actual provider route' }])
    }

    const adminToken = await page.evaluate(() => localStorage.getItem('gateway.access_token'))
    if (adminToken === null) throw new Error('Admin session token is missing')
    const requestLogsResponse = await page.request.get(
      `/admin/request-logs?requested_model=${encodeURIComponent(publicAlias)}&page_size=50`,
      { headers: { authorization: `Bearer ${adminToken}` } },
    )
    expect(requestLogsResponse.status()).toBe(200)
    const logPayload = await requestLogsResponse.json() as {
      items: Array<{
        requested_model: string | null
        resolved_model: string | null
        provider_id: number | null
        model_route_id: number | null
        route_upstream_model: string | null
        session_affinity_status: string | null
        cost: string
        prompt_tokens: number
        completion_tokens: number
        status: string
      }>
    }
    const logsByRequest = logPayload.items.filter(item => item.requested_model === publicAlias)
    expect(logsByRequest).toHaveLength(4)
    expect(logsByRequest.map(item => item.resolved_model)).toEqual(Array(4).fill(publicModelName))
    const logsA = logsByRequest.filter(item => item.provider_id === providerA.providerId)
    const logsB = logsByRequest.filter(item => item.provider_id === providerB.providerId)
    expect(logsA).toHaveLength(2)
    expect(logsB).toHaveLength(2)
    expect(logsA.every(item => item.model_route_id === routeAId && item.route_upstream_model === 'provider-a-native')).toBe(true)
    expect(logsB.every(item => item.model_route_id === routeBId && item.route_upstream_model === 'provider-b-native')).toBe(true)
    expect(logsA.map(item => item.session_affinity_status).sort()).toEqual(['matched', 'no_binding_or_expired'])
    expect(logsB.map(item => item.session_affinity_status).sort()).toEqual(['bound_provider_unavailable', 'matched'])
    // 3 input tokens at 1/million + 2 output tokens at 2/million = 0.000007 per call.
    for (const entry of logsByRequest) {
      expect(entry.status).toBe('completed')
      expect(entry.prompt_tokens).toBe(3)
      expect(entry.completion_tokens).toBe(2)
      expect(entry.cost).toBe('0.00000700')
    }
    const usersResponse = await page.request.get('/admin/users', {
      headers: { authorization: `Bearer ${adminToken}` },
    })
    expect(usersResponse.status()).toBe(200)
    const users = await usersResponse.json() as Array<{ email: string; balance: string; total_spent: string }>
    const chargedUser = users.find(user => user.email === userEmail)
    expect(chargedUser?.balance).toBe('9.99997200')
    expect(chargedUser?.total_spent).toBe('0.00002800')

    await page.goto('providers')
    await page.getByTestId('provider-search').fill(providerAName)
    await page.locator('[data-test^="provider-card-"]').filter({ hasText: providerAName })
      .locator('[data-test^="provider-models-"]').click()
    const savedProviderModel = page.getByRole('row').filter({ hasText: 'provider-a-native' })
    await expect(savedProviderModel).toContainText('7.5')
    await expect(savedProviderModel).toContainText('15')
    await expect(savedProviderModel).toContainText('积分')

    await page.goto('models')
    await page.getByTestId('model-search').fill(publicAlias)
    await modelCard.getByRole('button', { name: /模型路由/ }).click()
    await expect(modelCard.locator(`[data-test="route-item-${String(routeAId)}"]`)).toContainText('275')
    await expect(modelCard.locator(`[data-test="route-item-${String(routeBId)}"]`)).toContainText('100')
    await modelCard.locator('[data-test^="edit-model-"]').click()
    await expect(page.getByTestId('model-input-price')).toHaveValue('1.00000000')
    await expect(page.getByTestId('model-output-price')).toHaveValue('2.00000000')
  } finally {
    oneTimeKey = ''
    try {
      const failures = await page.evaluate(async ({ keyName, publicModelName, providerAName, providerBName, userEmail }) => {
        const token = localStorage.getItem('gateway.access_token')
        if (token === null) return []
        const failures: string[] = []
        const groups = [
          { path: '/admin/api-keys', field: 'name', names: [keyName], payload: { is_active: false } },
          { path: '/admin/models', field: 'canonical_name', names: [publicModelName], payload: { enabled: false } },
          { path: '/admin/providers', field: 'name', names: [providerAName, providerBName], payload: { enabled: false } },
          { path: '/admin/users', field: 'email', names: [userEmail], payload: { is_active: false } },
        ]
        for (const group of groups) {
          try {
            const listed = await fetch(group.path, { headers: { authorization: `Bearer ${token}` } })
            if (!listed.ok) throw new Error('Could not list cleanup resources')
            const records = await listed.json() as Array<Record<string, unknown> & { id: number }>
            for (const record of records.filter(item => group.names.includes(String(item[group.field])))) {
              const result = await fetch(`${group.path}/${String(record.id)}`, {
                method: 'PATCH', headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
                body: JSON.stringify(group.payload),
              })
              if (!result.ok) failures.push(`${group.path}/${String(record.id)}`)
            }
          } catch { failures.push(group.path) }
        }
        return failures
      }, { keyName, publicModelName, providerAName, providerBName, userEmail })
      expect(failures, 'Could not disable all test resources').toEqual([])
    } finally {
      await Promise.all([mockA.close(), mockB?.close()])
    }
  }
})

test('creates a public model from a provider model and compares independent public and internal prices', async ({ page }) => {
  const suffix = randomUUID()
  const mock = await startMockUpstreamService({ apiKey: 'public-create-secret', model: 'public-create-native', responseContent: 'created public model reply' })
  try {
    await login(page)
    const configured = await createProviderAndConfigureModel(page, `public-create-${suffix}`, 'public-create-native', mock)
    const publicName = `created-public-${suffix}`
    await page.getByTestId(`create-public-model-${String(configured.modelId)}`).click()
    await page.getByTestId('public-canonical-name').fill(publicName)
    await page.getByTestId('public-display-name').fill(publicName)
    await page.getByTestId('public-input-price').fill('3')
    await page.getByTestId('public-output-price').fill('6')
    await page.getByTestId('public-category').fill('ollama')
    await page.getByTestId('save-public-model').click()
    await expect(page.getByTestId(`linked-public-models-${String(configured.modelId)}`)).toContainText(publicName)
    await page.goto('models')
    await page.getByTestId('model-search').fill(publicName)
    const card = page.locator('[data-test^="model-card-"]').filter({ hasText: publicName })
    await expect(card).toContainText('ollama')
    await expect(card).not.toContainText('7.5')
    const publicId = await idFromDataTest(card.locator('[data-test^="edit-model-"]'), 'edit-model-')
    await page.locator('a.comparison-link').click()
    await expect(page.getByRole('heading', { level: 1, name: '模型价格对比' })).toBeVisible()
    await page.getByRole('checkbox', { name: `选择模型 ${publicName}`, exact: true }).check()
    const publicRow = page.getByTestId(`comparison-row-${String(publicId)}-base`)
    await expect(publicRow.locator('[data-price="input"]')).toHaveText('3')
    const internalRow = page.locator(`[data-test^="comparison-row-${String(publicId)}-internal-"]`)
    await expect(internalRow).toHaveCount(1)
    await expect(internalRow).toContainText('积分')
    await expect(internalRow.locator('[data-price="input"]')).toHaveText('7.5')
  } finally { await mock.close() }
})
