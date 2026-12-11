import { startMockUpstreamService } from './mock-upstream-service.ts'

const port = Number(process.env.MOCK_PORT ?? '19001')
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('MOCK_PORT must be 1..65535')
const service = await startMockUpstreamService({
  apiKey: process.env.MOCK_API_KEY ?? 'mock-upstream-secret',
  model: process.env.MOCK_MODEL ?? 'mock-native-model',
  responseContent: process.env.MOCK_RESPONSE ?? 'mock route reached',
  port,
})
process.stdout.write(`OpenAI / Claude mock: ${service.baseUrl}/v1\nRealtime: ${service.baseUrl.replace(/^http/, 'ws')}/realtime\nResponses WS: ${service.baseUrl.replace(/^http/, 'ws')}/responses\nRequests: ${service.baseUrl}/__mock__/requests\n`)
for (const signal of ['SIGINT', 'SIGTERM'] as const) {
  process.once(signal, () => { void service.close() })
}
