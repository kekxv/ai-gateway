import { randomUUID } from 'node:crypto'
import { expect, test, type APIResponse } from '@playwright/test'
import WebSocket from 'ws'

import { mockPng, mockWav } from './support/mock-protocol-responses'
import { startMockUpstreamService } from './support/mock-upstream-service'
import { rawText } from './support/mock-websocket'

type Payload = Record<string, unknown>
test.use({ screenshot: 'off', trace: 'off', video: 'off' })

function events(text: string): Payload[] {
  return text.split(/\r?\n/).filter(line => line.startsWith('data: ') && line !== 'data: [DONE]')
    .map(line => JSON.parse(line.slice(6)) as Payload)
}
async function jsonBody(response: APIResponse): Promise<Payload> {
  expect(response.status(), await response.text()).toBe(200)
  return await response.json() as Payload
}

test('all supported OpenAI and Claude APIs reach configured upstream including streamed tools and files', async ({ page }) => {
  test.setTimeout(120_000)
  const suffix = randomUUID()
  const mock = await startMockUpstreamService({ apiKey: 'matrix-upstream-secret', model: 'matrix-native', responseContent: 'matrix response' })
  const base = new URL(process.env.CONSOLE_BASE_URL ?? 'http://127.0.0.1:8000/console/')
  const providerName = `protocol-provider-${suffix}`
  const alias = `protocol-alias-${suffix}`
  const cleanup: Array<[string, Payload]> = []
  let adminToken = ''
  let key = ''
  try {
    await page.goto('login')
    await page.getByTestId('email').fill(process.env.E2E_ADMIN_EMAIL ?? '')
    await page.getByTestId('password').fill(process.env.E2E_ADMIN_PASSWORD ?? '')
    await page.getByTestId('submit').click()
    await expect(page.getByRole('heading', { name: '控制台概览', level: 1 })).toBeVisible()
    adminToken = await page.evaluate(() => localStorage.getItem('gateway.access_token') ?? '')
    const adminHeaders = { authorization: `Bearer ${adminToken}` }
    await page.goto('providers')
    await page.getByTestId('create-provider').click()
    await page.getByTestId('provider-name').fill(providerName)
    await page.getByTestId('provider-credential').fill(JSON.stringify({ api_key: mock.apiKey }))
    await page.getByTestId('protocol-base-url-0').fill(`${mock.baseUrl}/v1`)
    await page.getByTestId('protocol-websocket-url-0').fill(`${mock.baseUrl.replace(/^http/, 'ws')}/realtime`)
    await page.getByTestId('protocol-responses-websocket-url-0').fill(`${mock.baseUrl.replace(/^http/, 'ws')}/responses`)
    await page.getByTestId('add-protocol').click()
    await page.getByTestId('protocol-type-1').selectOption('claude')
    await page.getByTestId('protocol-base-url-1').fill(`${mock.baseUrl}/v1`)
    await page.getByTestId('provider-submit').click()
    await expect(page.getByTestId('provider-notice')).toContainText('供应商已创建')
    const providers = await (await page.request.get('/admin/providers', { headers: adminHeaders })).json() as Array<{ id: number; name: string }>
    const provider = providers.find(item => item.name === providerName)
    if (provider === undefined) throw new Error('Configured provider not persisted')
    cleanup.push([`/admin/providers/${String(provider.id)}`, { enabled: false }])
    const pm = await page.request.post(`/admin/providers/${String(provider.id)}/models`, { headers: adminHeaders, data: { upstream_name: mock.model, pricing_unit: 'points', input_price_per_million: '10' } })
    expect(pm.status()).toBe(201)
    const providerModel = await pm.json() as { id: number }
    const publicModel = await page.request.post('/admin/models', { headers: adminHeaders, data: {
      canonical_name: `protocol-public-${suffix}`, display_name: `Protocol ${suffix}`, aliases: [alias], input_price_per_million: '1', output_price_per_million: '2',
    } })
    expect(publicModel.status(), await publicModel.text()).toBe(201)
    const model = await publicModel.json() as { id: number }
    cleanup.push([`/admin/models/${String(model.id)}`, { enabled: false }])
    const route = await page.request.post('/admin/model-routes', { headers: adminHeaders, data: { model_id: model.id, provider_model_id: providerModel.id, weight: 321 } })
    expect(route.status()).toBe(201)
    const userResponse = await page.request.post('/admin/users', { headers: adminHeaders, data: { email: `matrix-${suffix}@example.test`, password: `Matrix-${suffix}`, initial_balance: '100' } })
    expect(userResponse.status()).toBe(201)
    const user = await userResponse.json() as { id: number }
    cleanup.push([`/admin/users/${String(user.id)}`, { is_active: false }])
    const keyResponse = await page.request.post('/admin/api-keys', { headers: adminHeaders, data: { user_id: user.id, name: `matrix-key-${suffix}`, scope: 'models', model_ids: [model.id] } })
    expect(keyResponse.status(), await keyResponse.text()).toBe(201)
    const generated = await keyResponse.json() as { id: number; key: string }
    key = generated.key
    cleanup.push([`/admin/api-keys/${String(generated.id)}`, { is_active: false }])
    const openaiHeaders = { authorization: `Bearer ${key}` }
    const claudeHeaders = { 'x-api-key': key, 'anthropic-version': '2023-06-01' }
    const post = (path: string, data: Payload, claude = false) => page.request.post(new URL(path, base).toString(), { headers: claude ? claudeHeaders : openaiHeaders, data: { model: alias, ...data } })

    for (const path of ['/v1/models', '/anthropic/v1/models']) {
      const result = await jsonBody(await page.request.get(new URL(path, base).toString(), { headers: path.includes('anthropic') ? claudeHeaders : openaiHeaders }))
      expect((result.data as Array<{ id: string }>).map(item => item.id)).toContain(alias)
      expect((result.data as Array<{ id: string }>).map(item => item.id)).not.toContain(mock.model)
      const detail = await jsonBody(await page.request.get(new URL(`${path}/${alias}`, base).toString(), { headers: path.includes('anthropic') ? claudeHeaders : openaiHeaders }))
      expect(detail.id).toBe(alias)
    }
    const schema = { type: 'object', properties: { city: { type: 'string' } }, required: ['city'] }
    const chatTools = [{ type: 'function', function: { name: 'lookup_weather', parameters: schema } }]
    const responsesTools = [{ type: 'function', name: 'lookup_weather', parameters: schema }]
    const claudeTools = [{ name: 'lookup_weather', input_schema: schema }]
    for (const stream of [false, true]) {
      const chat = await post('/v1/chat/completions', { messages: [{ role: 'user', content: 'hello chat' }], stream })
      if (stream) { const text = await chat.text(); expect(text).toContain('matrix response'); expect(text).toContain('[DONE]') }
      else expect((await jsonBody(chat)).choices).toMatchObject([{ message: { content: 'matrix response' } }])
      const chatTool = await post('/v1/chat/completions', { messages: [{ role: 'user', content: 'weather?' }], tools: chatTools, stream })
      if (stream) {
        const chunks = events(await chatTool.text())
        const calls = chunks.flatMap(chunk => (chunk.choices as Array<{ delta?: { tool_calls?: Array<{ id?: string; function: { arguments?: string } }> } }>)[0]?.delta?.tool_calls ?? [])
        expect(calls.find(call => call.id)?.id).toBe('call_mock')
        expect(JSON.parse(calls.map(call => call.function.arguments ?? '').join('')) as unknown).toEqual({ city: 'Shanghai' })
      } else expect((await jsonBody(chatTool)).choices).toMatchObject([{ finish_reason: 'tool_calls', message: { tool_calls: [{ id: 'call_mock', function: { name: 'lookup_weather', arguments: '{"city":"Shanghai"}' } }] } }])
      const chatFinal = await jsonBody(await post('/v1/chat/completions', { tools: chatTools, messages: [
        { role: 'user', content: 'weather?' },
        { role: 'assistant', content: null, tool_calls: [{ id: 'call_mock', type: 'function', function: { name: 'lookup_weather', arguments: '{"city":"Shanghai"}' } }] },
        { role: 'tool', tool_call_id: 'call_mock', content: 'sunny' },
      ] }))
      expect(chatFinal.choices).toMatchObject([{ finish_reason: 'stop', message: { content: 'Tool result received: sunny' } }])

      const response = await post('/v1/responses', { input: 'hello responses', stream })
      if (stream) {
        const frames = events(await response.text())
        expect(frames.filter(frame => frame.type === 'response.output_text.delta').map(frame => frame.delta).join('')).toBe('matrix response')
        expect(frames.at(-1)?.type).toBe('response.completed')
      }
      else expect((await jsonBody(response)).output).toMatchObject([{ content: [{ text: 'matrix response' }] }])
      const responseTool = await post('/v1/responses', { input: 'weather?', tools: responsesTools, stream })
      if (stream) {
        const chunks = events(await responseTool.text())
        expect(JSON.parse(chunks.filter(chunk => chunk.type === 'response.function_call_arguments.delta').map(chunk => String(chunk.delta)).join('')) as unknown).toEqual({ city: 'Shanghai' })
        expect(chunks.at(-1)?.type).toBe('response.completed')
      } else expect((await jsonBody(responseTool)).output).toMatchObject([{ type: 'function_call', call_id: 'call_mock', name: 'lookup_weather', arguments: '{"city":"Shanghai"}' }])
      expect((await jsonBody(await post('/v1/responses', { tools: responsesTools, input: [{ type: 'function_call_output', call_id: 'call_mock', output: 'sunny' }] }))).output).toMatchObject([{ content: [{ text: 'Tool result received: sunny' }] }])

      for (const path of ['/v1/messages', '/anthropic/v1/messages']) {
        const message = await post(path, { max_tokens: 64, messages: [{ role: 'user', content: 'hello Claude' }], stream }, true)
        if (stream) {
          const frames = events(await message.text())
          expect(frames.filter(frame => (frame.delta as Payload | undefined)?.type === 'text_delta')
            .map(frame => (frame.delta as Payload).text).join('')).toBe('matrix response')
          expect(frames.at(-1)?.type).toBe('message_stop')
        }
        else expect((await jsonBody(message)).content).toMatchObject([{ type: 'text', text: 'matrix response' }])
        const tool = await post(path, { max_tokens: 64, messages: [{ role: 'user', content: 'weather?' }], tools: claudeTools, stream }, true)
        if (stream) {
          const chunks = events(await tool.text())
          const deltas = chunks.filter(chunk => chunk.type === 'content_block_delta').map(chunk => (chunk.delta as { partial_json: string }).partial_json).join('')
          expect(JSON.parse(deltas) as unknown).toEqual({ city: 'Shanghai' })
          expect(chunks.find(chunk => chunk.type === 'content_block_start')?.content_block).toMatchObject({ type: 'tool_use', id: 'toolu_mock', name: 'lookup_weather' })
          expect(chunks.at(-1)?.type).toBe('message_stop')
        } else expect((await jsonBody(tool)).content).toEqual([{ type: 'tool_use', id: 'toolu_mock', name: 'lookup_weather', input: { city: 'Shanghai' } }])
        const result = await jsonBody(await post(path, { max_tokens: 64, tools: claudeTools, messages: [
          { role: 'assistant', content: [{ type: 'tool_use', id: 'toolu_mock', name: 'lookup_weather', input: { city: 'Shanghai' } }] },
          { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'toolu_mock', content: 'sunny' }] },
        ] }, true))
        expect(result.stop_reason).toBe('end_turn')
        expect(result.content).toEqual([{ type: 'text', text: 'Tool result received: sunny' }])
      }
      const legacy = await post('/v1/completions', { prompt: 'legacy prompt', stream })
      if (stream) expect(await legacy.text()).toContain('[DONE]')
      else expect((await jsonBody(legacy)).choices).toMatchObject([{ text: 'matrix response' }])
    }
    const embedding = await jsonBody(await post('/v1/embeddings', { input: ['one', 'two'] }))
    expect(embedding.data).toEqual([{ object: 'embedding', index: 0, embedding: [0.1, 0.2, 0.3] }, { object: 'embedding', index: 1, embedding: [0.1, 0.2, 0.3] }])
    const speech = await post('/v1/audio/speech', { input: 'hello speech', voice: 'alloy', response_format: 'wav' })
    expect(speech.status()).toBe(200)
    expect(await speech.body()).toEqual(mockWav)
    for (const path of ['/v1/audio/transcriptions', '/v1/audio/translations']) {
      const result = await page.request.post(new URL(path, base).toString(), { headers: openaiHeaders, multipart: { model: alias, file: { name: 'test.wav', mimeType: 'audio/wav', buffer: mockWav } } })
      expect((await jsonBody(result)).text).toBe('Mock transcript: hello Shanghai')
    }
    expect((await jsonBody(await post('/v1/images/generations', { prompt: 'draw a dot' }))).data).toMatchObject([{ b64_json: mockPng.toString('base64') }])
    for (const path of ['/v1/images/edits', '/v1/images/variations']) {
      const result = await page.request.post(new URL(path, base).toString(), { headers: openaiHeaders, multipart: { model: alias, prompt: 'edit dot', image: { name: 'test.png', mimeType: 'image/png', buffer: mockPng } } })
      expect((await jsonBody(result)).data).toMatchObject([{ b64_json: mockPng.toString('base64') }])
    }
    const beforeCount = mock.requests.length
    for (const path of ['/v1/messages/count_tokens', '/anthropic/v1/messages/count_tokens']) {
      expect((await jsonBody(await post(path, { messages: [{ role: 'user', content: 'count me' }] }, true))).input_tokens).toBeGreaterThan(0)
    }
    expect(mock.requests.length).toBe(beforeCount) // Counting and public model catalogs are gateway-local.

    for (const path of ['/v1/realtime', '/v1/responses']) {
      const url = new URL(path, base); url.protocol = 'ws:'
      if (path.endsWith('realtime')) url.searchParams.set('model', alias)
      const terminal = path.endsWith('realtime') ? 'response.done' : 'response.completed'
      const received = await new Promise<Payload[]>((resolve, reject) => {
        const socket = new WebSocket(url, { headers: openaiHeaders })
        const chunks: Payload[] = []
        let round = 0
        const timer = setTimeout(() => { socket.terminate(); reject(new Error(`Timed out on ${path}`)) }, 10_000)
        socket.once('error', error => { clearTimeout(timer); reject(error) })
        socket.once('open', () => { socket.send(JSON.stringify(path.endsWith('realtime')
          ? { type: 'session.update', session: { model: alias, tools: responsesTools } }
          : { type: 'response.create', model: alias, input: 'hello websocket', tools: responsesTools })); })
        socket.on('message', raw => {
          try {
          const frame = JSON.parse(rawText(raw)) as Payload
          chunks.push(frame)
          if (frame.type === 'session.updated') socket.send(JSON.stringify({ type: 'response.create' }))
          if (frame.type === terminal) {
            if (round === 0) {
              const firstResponse = frame.response as { output: Array<{ type: string; call_id: string; arguments: string }> }
              expect(firstResponse.output[0]).toMatchObject({ type: 'function_call', call_id: 'call_mock', arguments: '{"city":"Shanghai"}' })
              round += 1
              const result = { type: 'function_call_output', call_id: 'call_mock', output: 'sunny' }
              if (path.endsWith('realtime')) {
                socket.send(JSON.stringify({ type: 'conversation.item.create', item: result }))
                socket.send(JSON.stringify({ type: 'response.create' }))
              } else socket.send(JSON.stringify({ type: 'response.create', model: alias, tools: responsesTools, input: [result] }))
            } else { clearTimeout(timer); socket.close(); resolve(chunks) }
          }
          } catch (error) { clearTimeout(timer); socket.terminate(); reject(error instanceof Error ? error : new Error(String(error))) }
        })
        socket.once('close', () => { if (!chunks.some(item => item.type === terminal)) { clearTimeout(timer); reject(new Error(`Closed before ${terminal}`)) } })
      })
      expect(received.at(-1)?.type).toBe(terminal)
      const argumentDeltas = received.filter(frame => frame.type === 'response.function_call_arguments.delta')
      expect(argumentDeltas.map(frame => frame.delta).join('')).toBe('{"city":"Shanghai"}')
      expect(argumentDeltas.every(frame => frame.call_id === 'call_mock')).toBe(true)
      expect((received.at(-1)?.response as { output: unknown[] }).output).toMatchObject([{ type: 'message', content: [{ text: 'Tool result received: sunny' }] }])
    }
    expect(mock.websocketRequests.map(item => item.path)).toEqual(['/realtime', '/responses'])
    expect(mock.websocketRequests.every(item => item.authorization === 'Bearer matrix-upstream-secret')).toBe(true)
    expect(mock.websocketRequests[0]?.queryModel).toBe('matrix-native')
    expect(mock.websocketRequests[1]?.frames[0]?.model).toBe('matrix-native')
    expect(mock.requests.every(item => item.body.model === 'matrix-native')).toBe(true)
    const claudeReceipts = mock.requests.filter(item => item.path?.includes('/messages'))
    expect(claudeReceipts.length).toBeGreaterThan(0)
    expect(claudeReceipts.every(item => item.apiKey === 'matrix-upstream-secret' && item.anthropicVersion === '2023-06-01')).toBe(true)
    for (const path of ['/v1/audio/transcriptions', '/v1/audio/translations']) {
      expect(mock.requests.find(item => item.path === path)?.files?.file)
        .toMatchObject({ filename: 'test.wav', contentType: 'audio/wav', base64: mockWav.toString('base64') })
    }
    for (const path of ['/v1/images/edits', '/v1/images/variations']) {
      expect(mock.requests.find(item => item.path === path)?.files?.image)
        .toMatchObject({ filename: 'test.png', contentType: 'image/png', base64: mockPng.toString('base64') })
    }

    const selectedProvider = await page.request.get(`/admin/providers/${String(provider.id)}`, { headers: adminHeaders })
    const protocols = (await selectedProvider.json() as { protocols: Array<{ id: number; protocol: string; base_url: string; supports_responses: boolean; websocket_url: string | null; responses_websocket_url: string | null; enabled: boolean }> }).protocols
    for (const enabledProtocol of ['openai', 'claude']) {
      const switched = await page.request.patch(`/admin/providers/${String(provider.id)}`, {
        headers: adminHeaders, data: { protocols: protocols.map(item => ({
          id: item.id, protocol: item.protocol, base_url: item.base_url,
          supports_responses: item.supports_responses, websocket_url: item.websocket_url,
          responses_websocket_url: item.responses_websocket_url,
          enabled: item.protocol === enabledProtocol,
        })) },
      })
      expect(switched.status(), await switched.text()).toBe(200)
      for (const stream of [false, true]) {
        if (enabledProtocol === 'openai') {
          const converted = await post('/anthropic/v1/messages', { max_tokens: 64, messages: [{ role: 'user', content: 'convert a tool' }], tools: claudeTools, stream }, true)
          expect(converted.status(), await converted.text()).toBe(200)
          if (stream) {
            const frames = events(await converted.text())
            expect(frames.some(frame => frame.type === 'content_block_start' && (frame.content_block as Payload).type === 'tool_use')).toBe(true)
            expect(JSON.parse(frames.filter(frame => (frame.delta as Payload | undefined)?.type === 'input_json_delta').map(frame => (frame.delta as Payload).partial_json).join('')) as unknown).toEqual({ city: 'Shanghai' })
          } else expect((await jsonBody(converted)).content).toMatchObject([{ type: 'tool_use', id: 'call_mock', name: 'lookup_weather', input: { city: 'Shanghai' } }])
          expect(mock.requests.at(-1)?.path).toBe('/v1/chat/completions')
          expect(mock.requests.at(-1)?.body.tools).toMatchObject([{ type: 'function', function: { name: 'lookup_weather' } }])
          const final = await jsonBody(await post('/anthropic/v1/messages', { max_tokens: 64, tools: claudeTools, messages: [
            { role: 'assistant', content: [{ type: 'tool_use', id: 'call_mock', name: 'lookup_weather', input: { city: 'Shanghai' } }] },
            { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'call_mock', content: 'converted-rainy' }] },
          ] }, true))
          expect(final.content).toMatchObject([{ type: 'text', text: 'Tool result received: converted-rainy' }])
          expect(mock.requests.at(-1)?.body.messages).toMatchObject([
            { role: 'assistant', tool_calls: [{ id: 'call_mock' }] },
            { role: 'tool', tool_call_id: 'call_mock' },
          ])
        } else {
          const converted = await post('/v1/chat/completions', { messages: [{ role: 'user', content: 'convert a tool' }], tools: chatTools, stream })
          expect(converted.status(), await converted.text()).toBe(200)
          if (stream) {
            const frames = events(await converted.text())
            const calls = frames.flatMap(frame => (frame.choices as Array<{ delta?: { tool_calls?: Array<{ function: { arguments?: string } }> } }>)[0]?.delta?.tool_calls ?? [])
            expect(JSON.parse(calls.map(call => call.function.arguments ?? '').join('')) as unknown).toEqual({ city: 'Shanghai' })
          } else expect((await jsonBody(converted)).choices).toMatchObject([{ message: { tool_calls: [{ id: 'toolu_mock', function: { name: 'lookup_weather' } }] } }])
          expect(mock.requests.at(-1)?.path).toBe('/v1/messages')
          expect(mock.requests.at(-1)?.body.tools).toMatchObject([{ name: 'lookup_weather', input_schema: schema }])
          const final = await jsonBody(await post('/v1/chat/completions', { tools: chatTools, messages: [
            { role: 'assistant', content: null, tool_calls: [{ id: 'toolu_mock', type: 'function', function: { name: 'lookup_weather', arguments: '{"city":"Shanghai"}' } }] },
            { role: 'tool', tool_call_id: 'toolu_mock', content: 'converted-rainy' },
          ] }))
          expect(final.choices).toMatchObject([{ message: { content: 'Tool result received: converted-rainy' } }])
          expect(mock.requests.at(-1)?.body.messages).toMatchObject([
            { role: 'assistant', content: [{ type: 'tool_use', id: 'toolu_mock' }] },
            { role: 'user', content: [{ type: 'tool_result', tool_use_id: 'toolu_mock', content: 'converted-rainy' }] },
          ])
          const portableResponse = await post('/v1/responses', { input: 'convert response tool', tools: responsesTools, stream })
          expect(portableResponse.status(), await portableResponse.text()).toBe(200)
          if (stream) expect(events(await portableResponse.text()).at(-1)?.type).toBe('response.completed')
          else expect((await jsonBody(portableResponse)).output).toMatchObject([{ type: 'function_call', call_id: 'toolu_mock', name: 'lookup_weather' }])
        }
      }
    }
  } finally {
    key = ''
    try {
      for (const [path, payload] of cleanup.reverse()) {
        const response = await page.request.patch(path, { headers: { authorization: `Bearer ${adminToken}` }, data: payload })
        expect(response.status(), `Cleanup ${path}`).toBe(200)
      }
    } finally { await mock.close() }
  }
})
