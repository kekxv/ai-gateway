import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest'

import ModelTestDialog from '@/components/common/ModelTestDialog.vue'
import type { CurrentUser } from '@/api/types'
import { useAuthStore } from '@/stores/auth'

const server = setupServer()
const pinia = createPinia()
const user: CurrentUser = { id: 7, email: 'member@example.com', role: 'user', is_active: true, totp_enabled: false, created_at: '2026-12-17T00:00:00Z', updated_at: '2026-12-17T00:00:00Z' }

beforeAll(() => { server.listen({ onUnhandledRequest: 'error' }) })
afterAll(() => { server.close() })
beforeEach(() => {
  localStorage.clear()
  setActivePinia(pinia)
  useAuthStore().user = user
})
beforeEach(() => {
  localStorage.clear()
})
afterEach(() => {
  server.resetHandlers()
  document.body.innerHTML = ''
})

describe('ModelTestDialog', () => {
  it('creates and reuses one general key for repeated Responses tests', async () => {
    const calls: string[] = []
    server.use(
      http.post('/user/api-keys', async ({ request }) => {
        calls.push('create')
        const payload = await request.json() as Record<string, unknown>
        expect(payload).toEqual({ name: '模型测试' })
        return HttpResponse.json({
          id: 91,
          user_id: 7,
          name: 'model test',
          key_prefix: 'sk-gw-test',
          key: 'sk-gw-temporary',
          scope: 'all',
          is_active: true,
          expires_at: null,
          last_used_at: null,
          created_at: '2026-12-17T00:00:00Z',
          provider_ids: [],
          model_ids: [],
        })
      }),
      http.post('/v1/responses', async ({ request }) => {
        calls.push('request')
        expect(request.headers.get('authorization')).toBe('Bearer sk-gw-temporary')
        expect(await request.json()).toMatchObject({ model: 'gpt-test', input: 'hello' })
        return new HttpResponse(
          'event: response.output_text.delta\ndata: {"type":"response.output_text.delta","delta":"hello"}\n\nevent: response.completed\ndata: {"type":"response.completed"}\n\n',
          { headers: { 'content-type': 'text/event-stream' } },
        )
      }),
    )

    const wrapper = mount(ModelTestDialog, {
      props: { modelValue: true, modelName: 'gpt-test', modelId: 42, userId: 7 },
      global: { plugins: [pinia] },
      attachTo: document.body,
    })
    await flushPromises()
    await wrapper.get('textarea[data-test="model-test-message"]').setValue('hello')
    await wrapper.get('[data-test="model-test-submit"]').trigger('click')
    await flushPromises()

    expect(calls).toEqual(['create', 'request'])
    await wrapper.get('[data-test="model-test-submit"]').trigger('click')
    await flushPromises()
    expect(calls).toEqual(['create', 'request', 'request'])
    expect(wrapper.get('[data-test="model-test-result"]').text()).toContain('hello')
    expect(localStorage.getItem('gateway.model-test-key.7')).toContain('sk-gw-temporary')
    wrapper.unmount()
  })
})
