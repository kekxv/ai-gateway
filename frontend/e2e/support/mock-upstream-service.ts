import { createServer, type IncomingMessage, type Server, type ServerResponse } from 'node:http'
import { expectedToolCallIds, serveProtocolResponse, toolResult } from './mock-protocol-responses.ts'
import { attachMockWebSockets, type MockSocketReceipt } from './mock-websocket.ts'

export interface MockUpstreamRequest {
  authorization: string | undefined
  body: Record<string, unknown>
  method: string | undefined
  path: string | undefined
  apiKey?: string
  anthropicVersion?: string
  files?: Record<string, { filename: string; contentType: string; base64: string }>
}

export interface MockUpstreamService {
  apiKey: string
  baseUrl: string
  close: () => Promise<void>
  model: string
  requests: MockUpstreamRequest[]
  websocketRequests: MockSocketReceipt[]
  responseContent: string
}

export interface MockUpstreamOptions {
  apiKey: string
  model: string
  responseContent: string
  port?: number
}

async function readJson(request: IncomingMessage): Promise<Record<string, unknown>> {
  let body = ''
  request.setEncoding('utf8')
  for await (const chunk of request) {
    body += String(chunk)
    if (body.length > 1_048_576) throw new Error('Mock request exceeds one MiB')
  }
  const parsed: unknown = JSON.parse(body)
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    throw new Error('Expected an object request body')
  }
  return parsed as Record<string, unknown>
}

async function readBody(request: IncomingMessage): Promise<{ body: Record<string, unknown>; files: Record<string, { filename: string; contentType: string; base64: string }> }> {
  const contentType = request.headers['content-type'] ?? 'application/json'
  if (!contentType.startsWith('multipart/form-data')) return { body: await readJson(request), files: {} }
  const chunks: Uint8Array[] = []
  let size = 0
  for await (const chunk of request) {
    const bytes = chunk as Uint8Array
    size += bytes.length
    if (size > 1_048_576) throw new Error('Mock request exceeds one MiB')
    chunks.push(bytes)
  }
  const data = new Uint8Array(size)
  let offset = 0
  for (const bytes of chunks) { data.set(bytes, offset); offset += bytes.length }
  const form = await new Response(data, { headers: { 'content-type': contentType } }).formData()
  const body: Record<string, unknown> = {}
  const files: Record<string, { filename: string; contentType: string; base64: string }> = {}
  for (const [name, value] of form.entries()) {
    if (typeof value === 'string') body[name] = value
    else files[name] = { filename: value.name, contentType: value.type, base64: Buffer.from(await value.arrayBuffer()).toString('base64') }
  }
  return { body, files }
}

function sendJson(response: ServerResponse, status: number, payload: unknown): void {
  response.writeHead(status, { 'content-type': 'application/json' })
  response.end(JSON.stringify(payload))
}

export async function startMockUpstreamService({
  apiKey,
  model,
  responseContent,
  port = 0,
}: MockUpstreamOptions): Promise<MockUpstreamService> {
  const requests: MockUpstreamRequest[] = []
  const protocolOptions = { model, responseContent }
  async function handleRequest(request: IncomingMessage, response: ServerResponse): Promise<void> {
    const path = new URL(request.url ?? '/', 'http://localhost').pathname
    if (request.method === 'GET' && request.url === '/__mock__/requests') {
      sendJson(response, 200, requests)
      return
    }
    const sharedModelCatalog = path === '/v1/models' || path.startsWith('/v1/models/')
    const claude = path.startsWith('/anthropic/') || path.endsWith('/messages') ||
      path.endsWith('/messages/count_tokens') || sharedModelCatalog && Boolean(request.headers['anthropic-version'])
    const normalized = path.replace(/^\/anthropic/, '')
    const supported = ['/v1/models', `/v1/models/${model}`, '/v1/chat/completions', '/v1/responses', '/v1/embeddings', '/v1/completions',
      '/v1/audio/speech', '/v1/audio/transcriptions', '/v1/audio/translations', '/v1/images/generations', '/v1/images/edits', '/v1/images/variations', '/v1/messages', '/v1/messages/count_tokens']
    if (!supported.includes(normalized)) {
      sendJson(response, 404, { error: { message: 'mock route not found' } })
      return
    }
    const authorized = claude
      ? request.headers['x-api-key'] === apiKey && request.headers['anthropic-version'] === '2023-06-01'
      : request.headers.authorization === `Bearer ${apiKey}`
    if (!authorized) {
      sendJson(response, 401, { error: { message: 'invalid mock upstream credential' } })
      return
    }
    const modelObject = claude ? { id: model, type: 'model', display_name: model, created_at: '2026-01-01T00:00:00Z' }
      : { id: model, object: 'model', created: 1_800_000_000, owned_by: 'mock-service' }
    if (request.method === 'GET' && normalized === `/v1/models/${model}`) { sendJson(response, 200, modelObject); return }
    if (request.method === 'GET' && normalized === '/v1/models') {
      sendJson(response, 200, {
        object: 'list',
        data: [modelObject], has_more: false, first_id: model, last_id: model,
      })
      return
    }
    if (request.method !== 'POST') {
      sendJson(response, 405, { error: { message: 'method not allowed' } })
      return
    }

    try {
      const { body, files } = await readBody(request)
      if (body.model !== model) {
        sendJson(response, 404, { error: { message: `unknown mock model: ${String(body.model)}` } })
        return
      }
      const continuation = toolResult(body)
      if (continuation !== null) {
        const expectedIds = expectedToolCallIds(body, claude ? 'toolu_mock' : 'call_mock')
        if (!expectedIds.includes(continuation.id) || continuation.output === '') {
          sendJson(response, 400, { error: { message: 'invalid tool result reference or output' } })
          return
        }
      }
      const requiredUpload = normalized === '/v1/audio/transcriptions' || normalized === '/v1/audio/translations' ? 'file'
        : normalized === '/v1/images/edits' || normalized === '/v1/images/variations' ? 'image' : null
      if (requiredUpload !== null && files[requiredUpload] === undefined) {
        sendJson(response, 400, { error: { message: `missing multipart ${requiredUpload}` } })
        return
      }
      requests.push({
        authorization: request.headers.authorization,
        body,
        method: request.method,
        path: request.url,
        ...claude ? { apiKey: String(request.headers['x-api-key'] ?? ''), anthropicVersion: String(request.headers['anthropic-version'] ?? '') } : {},
        ...Object.keys(files).length ? { files } : {},
      })
      serveProtocolResponse(normalized, body, response, protocolOptions)
    } catch (error) {
      sendJson(response, 400, { error: { message: error instanceof Error ? error.message : 'invalid mock request' } })
    }
  }
  const server: Server = createServer((request, response) => {
    void handleRequest(request, response)
  })
  const websocket = attachMockWebSockets(server, { apiKey, model, responseContent })

  await new Promise<void>((resolve, reject) => {
    server.once('error', reject)
    server.listen(port, '127.0.0.1', () => {
      server.off('error', reject)
      resolve()
    })
  })
  const address = server.address()
  if (address === null || typeof address === 'string') throw new Error('Mock upstream failed to bind')
  return {
    apiKey,
    baseUrl: `http://127.0.0.1:${String(address.port)}`,
    close: () => new Promise((resolve, reject) => {
      server.close(error => {
        if (error) reject(error)
        else resolve()
      })
      server.closeAllConnections()
      websocket.close()
    }),
    model,
    requests,
    websocketRequests: websocket.receipts,
    responseContent,
  }
}
