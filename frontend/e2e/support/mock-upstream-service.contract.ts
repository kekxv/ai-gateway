import assert from 'node:assert/strict'
import { test } from 'node:test'
import WebSocket from 'ws'

import { startMockUpstreamService } from './mock-upstream-service.ts'
import { rawText } from './mock-websocket.ts'

void test('mock HTTP contract: discovery, credentials, native model, Unicode and recorded traffic', async () => {
  const service = await startMockUpstreamService({
    apiKey: 'mock-upstream-secret', model: 'mock-native-model', responseContent: 'mock route reached',
  })
  try {
    const models = await fetch(`${service.baseUrl}/v1/models`, {
      headers: { authorization: 'Bearer mock-upstream-secret' },
    })
    assert.equal(models.status, 200)
    const listed = await models.json() as { data: Array<{ id: string }> }
    assert.deepEqual(listed.data.map(item => item.id), ['mock-native-model'])
    const send = (key: string, model: string) => fetch(`${service.baseUrl}/v1/chat/completions`, {
      method: 'POST', headers: { authorization: `Bearer ${key}`, 'content-type': 'application/json' },
      body: JSON.stringify({ model, messages: [{ role: 'user', content: '路由验证 UTF-8' }] }),
    })
    assert.equal((await send('client-key', 'mock-native-model')).status, 401)
    assert.equal((await send('mock-upstream-secret', 'public-alias')).status, 404)
    const valid = await send('mock-upstream-secret', 'mock-native-model')
    assert.equal(valid.status, 200)
    const body = await valid.json() as { usage: { prompt_tokens: number; completion_tokens: number } }
    assert.deepEqual(body.usage, { prompt_tokens: 3, completion_tokens: 2, total_tokens: 5 })
    assert.equal(service.requests.length, 1)
    assert.deepEqual(service.requests[0]?.body.messages, [{ role: 'user', content: '路由验证 UTF-8' }])
    const recorded = await fetch(`${service.baseUrl}/__mock__/requests`)
    assert.deepEqual(await recorded.json(), service.requests)
  } finally {
    await service.close()
  }
})

void test('mock HTTP contract covers every OpenAI and Claude HTTP surface plus tool calls', async () => {
  const service = await startMockUpstreamService({
    apiKey: 'protocol-secret', model: 'protocol-native-model', responseContent: 'protocol reply',
  })
  const headers = { authorization: 'Bearer protocol-secret', 'content-type': 'application/json' }
  const postJson = (path: string, payload: Record<string, unknown>) => fetch(`${service.baseUrl}${path}`, {
    method: 'POST', headers, body: JSON.stringify(payload),
  })
  const postClaude = (path: string, payload: Record<string, unknown>) => fetch(`${service.baseUrl}${path}`, {
    method: 'POST', headers: { 'x-api-key': 'protocol-secret', 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
    body: JSON.stringify(payload),
  })
  try {
    const openaiPaths: Array<[string, Record<string, unknown>]> = [
      ['/v1/responses', { model: service.model, input: 'responses input', stream: false }],
      ['/v1/embeddings', { model: service.model, input: 'embedding input' }],
      ['/v1/completions', { model: service.model, prompt: 'completion input' }],
      ['/v1/audio/speech', { model: service.model, input: 'speak this' }],
      ['/v1/images/generations', { model: service.model, prompt: 'draw this' }],
    ]
    for (const [path, payload] of openaiPaths) assert.equal((await postJson(path, payload)).status, 200, path)
    const toolCall = await postJson('/v1/chat/completions', {
      model: service.model,
      messages: [{ role: 'user', content: 'call the tool' }],
      tools: [{ type: 'function', function: { name: 'lookup_weather', parameters: { type: 'object' } } }],
      tool_choice: 'auto',
    })
    assert.equal(toolCall.status, 200)
    const toolPayload = await toolCall.json() as { choices: Array<{ message: { tool_calls: Array<{ function: unknown }> } }> }
    assert.deepEqual(toolPayload.choices[0]?.message.tool_calls[0]?.function, {
      name: 'lookup_weather', arguments: '{"city":"Shanghai"}',
    })
    const toolStream = await postJson('/v1/chat/completions', {
      model: service.model, stream: true, tools: [{ type: 'function', function: { name: 'lookup_weather' } }],
      messages: [{ role: 'user', content: 'stream tool' }],
    })
    assert.equal(toolStream.headers.get('content-type')?.startsWith('text/event-stream'), true)
    assert.match(await toolStream.text(), /tool_calls/)

    const responseTool = await postJson('/v1/responses', {
      model: service.model, input: 'call a response tool',
      tools: [{ type: 'function', name: 'lookup_weather', parameters: { type: 'object' } }],
    })
    assert.deepEqual((await responseTool.json() as { output: Array<{ type: string; call_id: string; arguments: string }> }).output[0], {
      type: 'function_call', id: 'fc_mock', call_id: 'call_mock', name: 'lookup_weather',
      arguments: '{"city":"Shanghai"}', status: 'completed',
    })
    const responseStream = await postJson('/v1/responses', { model: service.model, input: 'stream response', stream: true })
    assert.equal(responseStream.headers.get('content-type')?.startsWith('text/event-stream'), true)
    assert.match(await responseStream.text(), /response.completed/)
    const completionStream = await postJson('/v1/completions', { model: service.model, prompt: 'legacy', stream: true })
    assert.match(await completionStream.text(), /\[DONE\]/)

    const multipart = new FormData()
    multipart.set('model', service.model)
    multipart.set('prompt', 'transcribe this')
    multipart.set('file', new Blob([new Uint8Array([0, 1, 2, 255])], { type: 'audio/wav' }), 'sample.wav')
    const transcription = await fetch(`${service.baseUrl}/v1/audio/transcriptions`, {
      method: 'POST', headers: { authorization: 'Bearer protocol-secret' }, body: multipart,
    })
    assert.equal(transcription.status, 200, await transcription.text())
    const imageEdit = new FormData()
    imageEdit.set('model', service.model)
    imageEdit.set('prompt', 'edit image')
    imageEdit.set('image', new Blob([new Uint8Array([1, 2, 3])], { type: 'image/png' }), 'sample.png')
    const edited = await fetch(`${service.baseUrl}/v1/images/edits`, {
      method: 'POST', headers: { authorization: 'Bearer protocol-secret' }, body: imageEdit,
    })
    assert.equal(edited.status, 200)
    const speech = await postJson('/v1/audio/speech', { model: service.model, input: 'hello', response_format: 'wav' })
    assert.equal(speech.headers.get('content-type'), 'audio/wav')
    assert.deepEqual([...new Uint8Array(await speech.arrayBuffer())].slice(0, 4), [82, 73, 70, 70])

    const claude = await postClaude('/v1/messages', {
      model: service.model, max_tokens: 64, stream: false,
      messages: [{ role: 'user', content: 'use a Claude tool' }],
      tools: [{ name: 'lookup_weather', input_schema: { type: 'object' } }],
    })
    assert.equal(claude.status, 200)
    const claudePayload = await claude.json() as { content: unknown[] }
    assert.deepEqual(claudePayload.content[0], {
      type: 'tool_use', id: 'toolu_mock', name: 'lookup_weather', input: { city: 'Shanghai' },
    })
    const wrongClaudeHeader = await fetch(`${service.baseUrl}/v1/messages`, {
      method: 'POST', headers: { authorization: 'Bearer protocol-secret', 'content-type': 'application/json', 'anthropic-version': '2023-06-01' },
      body: JSON.stringify({ model: service.model, max_tokens: 10, messages: [] }),
    })
    assert.equal(wrongClaudeHeader.status, 401)
    const claudeDiscovery = await fetch(`${service.baseUrl}/v1/models`, {
      headers: { 'x-api-key': 'protocol-secret', 'anthropic-version': '2023-06-01' },
    })
    assert.deepEqual((await claudeDiscovery.json() as { data: Array<{ type: string }> }).data[0], {
      id: service.model, type: 'model', display_name: service.model, created_at: '2026-01-01T00:00:00Z',
    })
    const claudeStream = await postClaude('/v1/messages', {
      model: service.model, max_tokens: 64, stream: true,
      messages: [{ role: 'user', content: 'stream Claude tool' }],
      tools: [{ name: 'lookup_weather', input_schema: { type: 'object' } }],
    })
    assert.equal(claudeStream.headers.get('content-type')?.startsWith('text/event-stream'), true)
    assert.match(await claudeStream.text(), /content_block_delta/)
    for (const path of ['/v1/messages/count_tokens', '/anthropic/v1/messages/count_tokens']) {
      const countTokens = await postClaude(path, { model: service.model, max_tokens: 64, messages: [] })
      assert.equal(countTokens.status, 200)
      assert.deepEqual(await countTokens.json(), { input_tokens: 4 })
    }
  } finally {
    await service.close()
  }
})

void test('mock WebSocket contract supports Realtime and Responses sockets with strict model routing', async () => {
  const service = await startMockUpstreamService({ apiKey: 'ws-secret', model: 'ws-native-model', responseContent: 'socket reply' })
  const connect = (path: string, model?: string) => new Promise<WebSocket>((resolve, reject) => {
    const url = new URL(path, service.baseUrl)
    if (model !== undefined) url.searchParams.set('model', model)
    const socket = new WebSocket(url.toString().replace(/^http/, 'ws'), ['realtime'], { headers: { authorization: 'Bearer ws-secret' } })
    socket.once('open', () => { resolve(socket); })
    socket.once('error', reject)
  })
  try {
    const realtime = await connect('/realtime', 'ws-native-model')
    const realtimeReply = new Promise<string>(resolve => realtime.once('message', value => { resolve(rawText(value)); }))
    realtime.send(JSON.stringify({ type: 'session.update', session: { model: 'ws-native-model' } }))
    assert.equal((JSON.parse(await realtimeReply) as { type: string }).type, 'session.updated')
    const done = new Promise<string>(resolve => realtime.once('message', value => { resolve(rawText(value)) }))
    realtime.send(JSON.stringify({ type: 'response.create' }))
    assert.equal((JSON.parse(await done) as { type: string }).type, 'response.done')
    realtime.close()

    const responses = await connect('/responses')
    const responseFrames = new Promise<string[]>(resolve => {
      const received: string[] = []
      responses.on('message', value => {
        const frame = JSON.parse(rawText(value)) as { type: string }
        received.push(frame.type)
        if (frame.type === 'response.completed') resolve(received)
      })
    })
    responses.send(JSON.stringify({ type: 'response.create', model: 'ws-native-model', input: 'hello' }))
    assert.deepEqual(await responseFrames, ['response.created', 'response.in_progress', 'response.output_item.added', 'response.content_part.added', 'response.output_text.delta', 'response.output_text.done', 'response.content_part.done', 'response.output_item.done', 'response.completed'])
    responses.close()
    assert.deepEqual(service.websocketRequests.map(item => item.path), ['/realtime', '/responses'])
  } finally {
    await service.close()
  }
})

void test('OpenAI operation routes reject Claude credentials even with anthropic-version', async () => {
  const service = await startMockUpstreamService({ apiKey: 'strict-secret', model: 'strict-native', responseContent: 'strict reply' })
  try {
    const result = await fetch(`${service.baseUrl}/v1/chat/completions`, {
      method: 'POST', headers: { 'x-api-key': 'strict-secret', 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
      body: JSON.stringify({ model: service.model, messages: [{ role: 'user', content: 'hi' }] }),
    })
    assert.equal(result.status, 401)
  } finally { await service.close() }
})

void test('tool result continuations reject mismatched ids and use the supplied result', async () => {
  const service = await startMockUpstreamService({ apiKey: 'strict-secret', model: 'strict-native', responseContent: 'strict reply' })
  try {
    for (const shape of ['chat', 'responses', 'claude']) {
      const path = shape === 'chat' ? '/v1/chat/completions' : shape === 'responses' ? '/v1/responses' : '/v1/messages'
      const expectedId = shape === 'claude' ? 'toolu_mock' : 'call_mock'
      const send = (id: string) => {
        const result = shape === 'chat' ? { messages: [{ role: 'tool', tool_call_id: id, content: 'rainy' }] }
          : shape === 'responses' ? { input: [{ type: 'function_call_output', call_id: id, output: 'rainy' }] }
            : { messages: [{ role: 'user', content: [{ type: 'tool_result', tool_use_id: id, content: 'rainy' }] }] }
        return fetch(`${service.baseUrl}${path}`, { method: 'POST',
          headers: shape === 'claude' ? { 'x-api-key': 'strict-secret', 'anthropic-version': '2023-06-01', 'content-type': 'application/json' }
            : { authorization: 'Bearer strict-secret', 'content-type': 'application/json' },
          body: JSON.stringify({ model: service.model, ...result }),
        })
      }
      assert.equal((await send('wrong-id')).status, 400, `${shape} mismatched id`)
      const accepted = await send(expectedId)
      assert.equal(accepted.status, 200)
      assert.match(await accepted.text(), /Tool result received: rainy/)
    }
  } finally { await service.close() }
})
