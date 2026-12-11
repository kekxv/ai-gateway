import type { Server } from 'node:http'
import { WebSocketServer, type RawData } from 'ws'

import { responsesEvents, responsesResponse, toolResult, wantsTool } from './mock-protocol-responses.ts'

export interface MockSocketReceipt {
  path: string
  authorization: string | undefined
  protocols: string[]
  queryModel: string | null
  frames: Record<string, unknown>[]
}
export function rawText(raw: RawData): string {
  return Buffer.isBuffer(raw) ? raw.toString('utf8')
    : raw instanceof ArrayBuffer ? Buffer.from(raw).toString('utf8') : Buffer.concat(raw).toString('utf8')
}
export function attachMockWebSockets(server: Server, options: { apiKey: string; model: string; responseContent: string }): {
  receipts: MockSocketReceipt[]; close: () => void
} {
  const receipts: MockSocketReceipt[] = []
  const sockets = new WebSocketServer({ noServer: true })
  server.on('upgrade', (request, socket, head) => {
    const url = new URL(request.url ?? '/', 'http://localhost')
    if (!['/realtime', '/responses'].includes(url.pathname) ||
      request.headers.authorization !== `Bearer ${options.apiKey}` ||
      url.searchParams.has('model') && url.searchParams.get('model') !== options.model) {
      socket.end('HTTP/1.1 401 Unauthorized\r\nConnection: close\r\n\r\n')
      return
    }
    sockets.handleUpgrade(request, socket, head, websocket => sockets.emit('connection', websocket, request))
  })
  sockets.on('connection', (socket, request) => {
    const url = new URL(request.url ?? '/', 'http://localhost')
    const receipt: MockSocketReceipt = {
      path: url.pathname, authorization: request.headers.authorization,
      queryModel: url.searchParams.get('model'),
      protocols: request.headers['sec-websocket-protocol']?.split(',').map(item => item.trim()) ?? [], frames: [],
    }
    receipts.push(receipt)
    let session: Record<string, unknown> = { model: options.model }
    let realtimeResult: Record<string, unknown> | undefined
    socket.on('error', () => { /* A client may disconnect before consuming the terminal frame. */ })
    socket.on('message', raw => {
      let frame: Record<string, unknown>
      try {
        const value: unknown = JSON.parse(rawText(raw))
        if (typeof value !== 'object' || value === null || Array.isArray(value)) throw new Error('object required')
        frame = value as Record<string, unknown>
      } catch { socket.close(1007, 'invalid json frame'); return }
      receipt.frames.push(frame)
      if (receipt.path === '/responses') {
        if (frame.type === 'response.cancel') return
        if (frame.model !== options.model) { socket.close(1008, 'unknown model'); return }
        const result = toolResult(frame)
        if (result !== null && (result.id !== 'call_mock' || result.output === '')) { socket.close(1008, 'invalid tool result'); return }
        const events = responsesEvents(frame, options)
        for (const event of events) socket.send(JSON.stringify(event))
      } else {
        if (frame.type === 'session.update') {
          const updated = frame.session as Record<string, unknown> | undefined
          if (updated?.model !== undefined && updated.model !== options.model) { socket.close(1008, 'unknown model'); return }
          session = { ...session, ...updated }
          socket.send(JSON.stringify({ type: 'session.updated', session: { id: 'sess_mock', ...session } }))
          return
        }
        if (frame.type === 'conversation.item.create') {
          const item = frame.item as Record<string, unknown> | undefined
          if (item?.type === 'function_call_output') {
            if (item.call_id !== 'call_mock' || typeof item.output !== 'string' || item.output === '') { socket.close(1008, 'invalid tool result'); return }
            realtimeResult = item
          }
          socket.send(JSON.stringify({ type: 'conversation.item.created', item }))
          return
        }
        if (frame.type === 'response.cancel') return
        if (frame.type !== 'response.create') {
          socket.send(JSON.stringify({ type: 'error', error: { type: 'invalid_request_error', message: 'Unsupported mock Realtime event' } }))
          return
        }
        const payload = { ...session, ...frame.response as Record<string, unknown> | undefined,
          ...realtimeResult ? { input: [realtimeResult] } : {} }
        const tool = wantsTool(payload)
        const result = responsesResponse(payload, options)
        const output = result.output
        const call = (output as Record<string, unknown>[])[0]
        if (tool) {
          socket.send(JSON.stringify({ type: 'response.function_call_arguments.delta', call_id: 'call_mock', delta: '{"city":' }))
          socket.send(JSON.stringify({ type: 'response.function_call_arguments.delta', call_id: 'call_mock', delta: '"Shanghai"}' }))
          socket.send(JSON.stringify({ type: 'response.function_call_arguments.done', call_id: 'call_mock', name: call?.name, arguments: '{"city":"Shanghai"}' }))
        }
        socket.send(JSON.stringify({ type: 'response.done', response: {
          id: 'resp_ws_mock', model: options.model, status: 'completed', output,
          usage: { input_tokens: 3, output_tokens: 2, total_tokens: 5 },
        } }))
      }
    })
  })
  return { receipts, close: () => { for (const socket of sockets.clients) socket.terminate(); sockets.close() } }
}
