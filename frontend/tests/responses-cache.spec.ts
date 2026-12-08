import { flushPromises, mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import ModelFormDrawer from '@/components/models/ModelFormDrawer.vue'
import ProviderFormDrawer from '@/components/providers/ProviderFormDrawer.vue'
import type { ModelResponse, ProviderResponse } from '@/api/types'

const model: ModelResponse = {
  id: 1, canonical_name: 'test', display_name: 'Test', enabled: true,
  input_price_per_million: '2', output_price_per_million: '3', cache_read_price_per_million: '1',
  cache_write_price_per_million: '4', cache_write_30m_price_per_million: '0',
  cache_write_12h_price_per_million: '5', price_multiplier: 1, aliases: [],
  routing_strategy: 'weighted_random', created_at: '', updated_at: '',
}

describe('Responses cache configuration', () => {
  it('clears an explicit TTL price to null and preserves an explicit zero', async () => {
    const wrapper = mount(ModelFormDrawer, { props: { modelValue: true, model, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="model-cache-write-12h-price"]').setValue('')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('submit')?.[0]?.[0]).toEqual({ cache_write_12h_price_per_million: null })
    wrapper.unmount()
  })
  it('saves zero and automatic rates for base, tier and time rules', async () => {
    const wrapper = mount(ModelFormDrawer, { props: { modelValue: true, model: null, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="model-canonical-name"]').setValue('new')
    await wrapper.get('[data-test="model-display-name"]').setValue('New')
    await wrapper.get('[data-test="model-cache-write-30m-price"]').setValue('0')
    await wrapper.get('[data-test="add-model-price-tier"]').trigger('click')
    expect((wrapper.get('[data-test="model-tier-cache-write-30m-0"]').element as HTMLInputElement).value).toBe('0')
    await wrapper.get('[data-test="model-tier-cache-write-30m-0"]').setValue('')
    await wrapper.get('[data-test="model-tier-cache-write-12h-0"]').setValue('0')
    await wrapper.get('[data-test="add-model-time-price-rule"]').trigger('click')
    expect((wrapper.get('[data-test="model-time-rule-cache-write-30m-0"]').element as HTMLInputElement).value).toBe('0')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('submit')?.[0]?.[0]).toMatchObject({
      cache_write_30m_price_per_million: '0', cache_write_12h_price_per_million: null,
      price_tiers: [{ cache_write_30m_price_per_million: null, cache_write_12h_price_per_million: '0' }],
      time_price_rules: [{ cache_write_30m_price_per_million: '0', cache_write_12h_price_per_million: null }],
    })
    wrapper.unmount()
  })
  it('rejects a negative TTL price', async () => {
    const wrapper = mount(ModelFormDrawer, { props: { modelValue: true, model, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="model-cache-write-30m-price"]').setValue('-1')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('submit')).toBeUndefined()
    wrapper.unmount()
  })
  it('rejects invalid TTL prices in a subsequent time rule', async () => {
    const wrapper = mount(ModelFormDrawer, { props: { modelValue: true, model, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="add-model-time-price-rule"]').trigger('click')
    await wrapper.get('[data-test="add-model-time-price-rule"]').trigger('click')
    const focus = vi.spyOn(wrapper.get('[data-test="model-time-rule-start-1"]').element as HTMLInputElement, 'focus')
    await wrapper.get('[data-test="model-time-rule-cache-write-12h-1"]').setValue('-1')
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submit')).toBeUndefined()
    expect(focus).toHaveBeenCalled()
    wrapper.unmount()
  })
  it('edits Responses and Realtime URLs independently', async () => {
    const provider: ProviderResponse = {
      id: 1, name: 'Test', has_credential: false, enabled: true, auto_load_models: false,
      proxy: { mode: 'direct', url: null, auth_type: null, has_auth: false },
      model_sync_interval_seconds: 3600, last_model_sync_at: null, cost_multiplier: 1, public_multiplier: 1,
      protocols: [{ id: 1, protocol: 'openai', base_url: 'https://example.com/v1',
        websocket_url: 'wss://example.com/realtime', responses_websocket_url: 'wss://example.com/responses',
        supports_responses: true, enabled: true, has_extra_headers: false }],
    }
    const wrapper = mount(ProviderFormDrawer, { props: { modelValue: true, provider, submitting: false } })
    await flushPromises()
    await wrapper.get('[data-test="protocol-responses-websocket-url-0"]').setValue('wss://new.example.com/responses')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('submit')?.[0]?.[0]).toMatchObject({ protocols: [{
      responses_websocket_url: 'wss://new.example.com/responses', websocket_url: 'wss://example.com/realtime',
    }] })
    wrapper.unmount()
  })
})
