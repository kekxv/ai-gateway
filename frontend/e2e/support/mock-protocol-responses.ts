import type { ServerResponse } from 'node:http'

type Payload = Record<string, unknown>
export interface MockProtocolOptions { model: string; responseContent: string }
export const mockArguments = { city: 'Shanghai' }
export const mockPng = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=', 'base64')
export const mockWav = Buffer.from('524946462600000057415645666d74201000000001000100401f0000803e00000200100064617461020000000000', 'hex')

export interface MockToolResult { id: string; output: string }

function object(value: unknown): Payload {
  return typeof value === 'object' && value !== null && !Array.isArray(value) ? value as Payload : {}
}
function string(value: unknown): string { return typeof value === 'string' ? value : '' }
export function toolResult(body: Payload): MockToolResult | null {
  const messages: unknown[] = Array.isArray(body.messages) ? body.messages : []
  const input: unknown[] = Array.isArray(body.input) ? body.input : []
  for (const item of [...messages, ...input]) {
    const value = object(item)
    if (value.role === 'tool') return { id: string(value.tool_call_id), output: textContent(value.content) }
    if (value.type === 'function_call_output') return { id: string(value.call_id), output: textContent(value.output) }
    if (Array.isArray(value.content)) {
      const result = value.content.map(object).find(block => block.type === 'tool_result')
      if (result !== undefined) return { id: string(result.tool_use_id), output: textContent(result.content) }
    }
  }
  return null
}
export function expectedToolCallIds(body: Payload, fallback: string): string[] {
  const messages: unknown[] = Array.isArray(body.messages) ? body.messages : []
  const input: unknown[] = Array.isArray(body.input) ? body.input : []
  const ids: string[] = []
  for (const item of [...messages, ...input]) {
    const value = object(item)
    if (value.type === 'function_call') ids.push(string(value.call_id))
    if (value.role !== 'assistant') continue
    if (Array.isArray(value.tool_calls)) ids.push(...value.tool_calls.map(call => string(object(call).id)))
    if (Array.isArray(value.content)) ids.push(...value.content.map(object).filter(block => block.type === 'tool_use').map(block => string(block.id)))
  }
  return ids.length ? ids : [fallback]
}
function textContent(value: unknown): string {
  if (typeof value === 'string') return value.trim()
  if (Array.isArray(value)) return value.map(item => object(item).text).filter((item): item is string => typeof item === 'string').join(' ').trim()
  return ''
}
export function wantsTool(body: Payload): boolean {
  if (body.tool_choice === 'none' || object(body.tool_choice).type === 'none') return false
  return Array.isArray(body.tools) && body.tools.length > 0 && toolResult(body) === null
}
function toolName(body: Payload): string {
  const tools = body.tools as unknown[]
  const tool = object(tools[0])
  const name = tool.name ?? object(tool.function).name
  return typeof name === 'string' ? name : 'lookup_weather'
}
function content(body: Payload, options: MockProtocolOptions): string {
  const result = toolResult(body)
  return result === null ? options.responseContent : `Tool result received: ${result.output}`
}
export function json(response: ServerResponse, status: number, payload: unknown): void {
  response.writeHead(status, { 'content-type': 'application/json' })
  response.end(JSON.stringify(payload))
}
export function sse(response: ServerResponse, events: Array<Payload | string>, named = false): void {
  response.writeHead(200, { 'content-type': 'text/event-stream', 'cache-control': 'no-cache' })
  for (const event of events) {
    if (named && typeof event !== 'string') response.write(`event: ${String(event.type)}\n`)
    response.write(`data: ${typeof event === 'string' ? event : JSON.stringify(event)}\n\n`)
  }
  response.end()
}
export function chatResponse(body: Payload, options: MockProtocolOptions): Payload {
  const tool = wantsTool(body)
  return {
    id: 'chatcmpl_mock', object: 'chat.completion', created: 1_800_000_000, model: options.model,
    choices: [{ index: 0, finish_reason: tool ? 'tool_calls' : 'stop', message: tool ? {
      role: 'assistant', content: null, tool_calls: [{ id: 'call_mock', type: 'function',
        function: { name: toolName(body), arguments: JSON.stringify(mockArguments) } }],
    } : { role: 'assistant', content: content(body, options) } }],
    usage: { prompt_tokens: 3, completion_tokens: 2, total_tokens: 5 },
  }
}
export function chatEvents(body: Payload, options: MockProtocolOptions): Array<Payload | string> {
  const tool = wantsTool(body)
  const chunk = (delta: Payload, finish: string | null = null): Payload => ({
    id: 'chatcmpl_mock', object: 'chat.completion.chunk', created: 1_800_000_000, model: options.model,
    choices: [{ index: 0, delta, finish_reason: finish }],
  })
  return [chunk({ role: 'assistant', content: '' }), ...tool ? [
    chunk({ tool_calls: [{ index: 0, id: 'call_mock', type: 'function', function: { name: toolName(body), arguments: '{"city":' } }] }),
    chunk({ tool_calls: [{ index: 0, function: { arguments: '"Shanghai"}' } }] }),
  ] : [chunk({ content: content(body, options) })],
  chunk({}, tool ? 'tool_calls' : 'stop'),
  { id: 'chatcmpl_mock', object: 'chat.completion.chunk', created: 1_800_000_000, model: options.model,
    choices: [], usage: { prompt_tokens: 3, completion_tokens: 2, total_tokens: 5 } }, '[DONE]']
}
export function responsesResponse(body: Payload, options: MockProtocolOptions): Payload {
  const tool = wantsTool(body)
  return {
    id: 'resp_mock', object: 'response', created_at: 1_800_000_000, status: 'completed', model: options.model,
    error: null, incomplete_details: null, output: tool ? [{
      type: 'function_call', id: 'fc_mock', call_id: 'call_mock', name: toolName(body),
      arguments: JSON.stringify(mockArguments), status: 'completed',
    }] : [{ type: 'message', id: 'msg_mock', role: 'assistant', status: 'completed',
      content: [{ type: 'output_text', text: content(body, options), annotations: [] }] }],
    usage: { input_tokens: 3, output_tokens: 2, total_tokens: 5, input_tokens_details: { cached_tokens: 0 },
      output_tokens_details: { reasoning_tokens: 0 } },
  }
}
export function responsesEvents(body: Payload, options: MockProtocolOptions): Payload[] {
  const final = responsesResponse(body, options)
  const item = (final.output as Payload[])[0] ?? {}
  const common = { response_id: 'resp_mock', item_id: item.id, output_index: 0 }
  const events: Payload[] = [
    { type: 'response.created', response: { ...final, status: 'in_progress', output: [], usage: null } },
    { type: 'response.in_progress', response: { ...final, status: 'in_progress', output: [], usage: null } },
    { type: 'response.output_item.added', output_index: 0, item: { ...item, status: 'in_progress', ...wantsTool(body) ? { arguments: '' } : { content: [] } } },
  ]
  if (wantsTool(body)) {
    events.push(
      { type: 'response.function_call_arguments.delta', ...common, call_id: 'call_mock', delta: '{"city":' },
      { type: 'response.function_call_arguments.delta', ...common, call_id: 'call_mock', delta: '"Shanghai"}' },
      { type: 'response.function_call_arguments.done', ...common, call_id: 'call_mock', arguments: JSON.stringify(mockArguments) },
    )
  } else {
    events.push(
      { type: 'response.content_part.added', ...common, content_index: 0, part: { type: 'output_text', text: '', annotations: [] } },
      { type: 'response.output_text.delta', ...common, content_index: 0, delta: content(body, options) },
      { type: 'response.output_text.done', ...common, content_index: 0, text: content(body, options) },
      { type: 'response.content_part.done', ...common, content_index: 0, part: { type: 'output_text', text: content(body, options), annotations: [] } },
    )
  }
  events.push({ type: 'response.output_item.done', output_index: 0, item }, { type: 'response.completed', response: final })
  return events.map((event, sequence_number) => ({ ...event, sequence_number }))
}
export function claudeResponse(body: Payload, options: MockProtocolOptions): Payload {
  const tool = wantsTool(body)
  return {
    id: 'msg_mock', type: 'message', role: 'assistant', model: options.model,
    content: tool ? [{ type: 'tool_use', id: 'toolu_mock', name: toolName(body), input: mockArguments }]
      : [{ type: 'text', text: content(body, options) }],
    stop_reason: tool ? 'tool_use' : 'end_turn', stop_sequence: null,
    usage: { input_tokens: 3, output_tokens: 2, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 },
  }
}
export function claudeEvents(body: Payload, options: MockProtocolOptions): Payload[] {
  const final = claudeResponse(body, options)
  const tool = wantsTool(body)
  return [
    { type: 'message_start', message: { ...final, content: [], stop_reason: null, usage: { input_tokens: 3, output_tokens: 0 } } },
    { type: 'ping' },
    { type: 'content_block_start', index: 0, content_block: tool ?
      { type: 'tool_use', id: 'toolu_mock', name: toolName(body), input: {} } : { type: 'text', text: '' } },
    ...tool ? [
      { type: 'content_block_delta', index: 0, delta: { type: 'input_json_delta', partial_json: '{"city":' } },
      { type: 'content_block_delta', index: 0, delta: { type: 'input_json_delta', partial_json: '"Shanghai"}' } },
    ] : [{ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: content(body, options) } }],
    { type: 'content_block_stop', index: 0 },
    { type: 'message_delta', delta: { stop_reason: tool ? 'tool_use' : 'end_turn', stop_sequence: null }, usage: { output_tokens: 2 } },
    { type: 'message_stop' },
  ]
}
export function serveProtocolResponse(path: string, body: Payload, response: ServerResponse, options: MockProtocolOptions): void {
  if (path === '/v1/chat/completions') {
    if (body.stream === true) sse(response, chatEvents(body, options))
    else json(response, 200, chatResponse(body, options))
  } else if (path === '/v1/responses') {
    if (body.stream === true) sse(response, responsesEvents(body, options), true)
    else json(response, 200, responsesResponse(body, options))
  } else if (path.endsWith('/messages/count_tokens')) json(response, 200, { input_tokens: 4 })
  else if (path.endsWith('/messages')) {
    if (body.stream === true) sse(response, claudeEvents(body, options), true)
    else json(response, 200, claudeResponse(body, options))
  } else if (path === '/v1/completions') {
    const result = { id: 'cmpl_mock', object: 'text_completion', created: 1_800_000_000, model: options.model,
      choices: [{ index: 0, text: options.responseContent, logprobs: null, finish_reason: 'stop' }],
      usage: { prompt_tokens: 3, completion_tokens: 2, total_tokens: 5 } }
    if (body.stream === true) sse(response, [result, '[DONE]'])
    else json(response, 200, result)
  } else if (path === '/v1/embeddings') {
    const inputs = Array.isArray(body.input) && typeof body.input[0] === 'string' ? body.input : [body.input]
    json(response, 200, { object: 'list', model: options.model,
      data: inputs.map((_, index) => ({ object: 'embedding', index, embedding: [0.1, 0.2, 0.3] })),
      usage: { prompt_tokens: 3, total_tokens: 3 } })
  } else if (path === '/v1/audio/speech') {
    response.writeHead(200, { 'content-type': 'audio/wav' }); response.end(mockWav)
  } else if (path.startsWith('/v1/audio/')) json(response, 200, { text: 'Mock transcript: hello Shanghai', usage: { type: 'tokens', input_tokens: 3, output_tokens: 2, total_tokens: 5 } })
  else if (path.startsWith('/v1/images/')) json(response, 200, { created: 1_800_000_000, data: [{ b64_json: mockPng.toString('base64') }], usage: { input_tokens: 3, output_tokens: 2, total_tokens: 5 } })
  else json(response, 404, { error: { message: 'mock route not found' } })
}
