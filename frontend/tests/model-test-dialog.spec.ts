import { flushPromises, mount } from '@vue/test-utils'
import { http, HttpResponse } from 'msw'
import { setupServer } from 'msw/node'
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest'

import ModelTestDialog from '@/components/common/ModelTestDialog.vue'

const server = setupServer()

beforeAll(() => { server.listen({ onUnhandledRequest: 'error' }) })
afterAll(() => { server.close() })
afterEach(() => {
  server.resetHandlers()
  document.body.innerHTML = ''
})

describe('ModelTestDialog', () => {
  it('creates a model-scoped key, tests Responses, then disables the key', async () => {
    const calls: string[] = []
    server.use(
      http.post('/user/api-keys', async ({ request }) => {
        calls.push('create')
        const payload = await request.json() as Record<string, unknown>
        expect(payload).toMatchObject({ scope: 'models', model_ids: [42] })
        expect(typeof payload.expires_at).toBe('string')
        return HttpResponse.json({
          id: 91,
          user_id: 7,
          name: 'model test',
          key_prefix: 'sk-gw-test',
          key: 'sk-gw-temporary',
          scope: 'models',
          is_active: true,
          expires_at: payload.expires_at,
          last_used_at: null,
          created_at: '2026-12-17T00:00:00Z',
          provider_ids: [],
          model_ids: [42],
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
      http.patch('/user/api-keys/91', async ({ request }) => {
        calls.push('disable')
        expect(await request.json()).toEqual({ is_active: false })
        return HttpResponse.json({ id: 91, is_active: false })
      }),
    )

    const wrapper = mount(ModelTestDialog, {
      props: { modelValue: true, modelName: 'gpt-test', modelId: 42 },
      attachTo: document.body,
    })
    await flushPromises()
    await wrapper.get('textarea[data-test="model-test-message"]').setValue('hello')
    await wrapper.get('[data-test="model-test-submit"]').trigger('click')
    await flushPromises()

    expect(calls).toEqual(['create', 'request', 'disable'])
    expect(wrapper.get('[data-test="model-test-result"]').text()).toContain('hello')
    expect(wrapper.find('[data-test="model-test-api-key"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
