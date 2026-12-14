import { describe, expect, it } from 'vitest'

import {
  findProviderModelPricePreset,
  groupProviderModelPricePresets,
} from '@/data/provider-model-price-presets'

describe('provider model price presets', () => {
  it.each([
    ['claude-fable-5-2', '8', '40', '0.2', '10', '16'],
    ['claude-opus-5-5', '4', '20', '0.2', '5', '8'],
    ['claude-sonnet-5-5', '2', '10', '0.1', '2.5', '4'],
    ['claude-haiku-5-5', '0.1', '0.5', '0.01', '0.125', '0.2'],
  ])('matches the current Claude price for %s', (model, input, output, cached, cache5m, cache1h) => {
    const preset = findProviderModelPricePreset(model)

    expect(preset).toMatchObject({ provider: 'Anthropic Claude', input_price_per_million: input, output_price_per_million: output, cache_read_price_per_million: cached })
    expect(preset?.cache_write_30m_price_per_million).toBe(cache5m)
    expect(preset?.cache_write_12h_price_per_million).toBe(cache1h)
    expect(preset?.additional_rates).toContainEqual({ label: '5-minute cache write', price: cache5m, unit: 'million_tokens', modality: 'text', mode: 'standard' })
    expect(preset?.additional_rates).toContainEqual({ label: '1-hour cache write', price: cache1h, unit: 'million_tokens', modality: 'text', mode: 'standard' })
  })

  it('matches Claude Haiku 5.5 long-context pricing above the 100k prompt threshold', () => {
    const preset = findProviderModelPricePreset('claude-haiku-5-5')

    expect(preset).toMatchObject({
      short_context_max_tokens: 100000,
      long_context_input_price_per_million: '0.5',
      long_context_output_price_per_million: '2.5',
      long_context_cache_read_price_per_million: '0.05',
      long_context_cache_write_30m_price_per_million: '0.625',
      long_context_cache_write_12h_price_per_million: '1',
    })
    expect(preset?.additional_rates).toContainEqual({ label: 'Long prompt · 5-minute cache write', price: '0.625', unit: 'million_tokens', modality: 'text', mode: 'standard' })
    expect(preset?.additional_rates).toContainEqual({ label: 'Long prompt · 1-hour cache write', price: '1', unit: 'million_tokens', modality: 'text', mode: 'standard' })
  })

  it.each([
    ['gemini-4-carbon', '4', '20', '0.2', ['standard', 'batch', 'flex', 'priority']],
    ['gemini-4-neon', '3', '15', '0.15', ['standard', 'batch', 'flex', 'priority']],
    ['gemini-4-hydrogen', '1.5', '7.5', '0.075', ['standard', 'batch', 'flex', 'priority']],
  ])('matches Gemini 4 pricing modes for %s', (model, input, output, cached, modes) => {
    const preset = findProviderModelPricePreset(model)

    expect(preset).toMatchObject({ provider: 'Google Gemini', input_price_per_million: input, output_price_per_million: output, cache_read_price_per_million: cached, long_context_input_price_per_million: input, long_context_output_price_per_million: output, long_context_cache_read_price_per_million: cached })
    expect(preset?.variants?.map(variant => variant.id)).toEqual(modes)
  })

  it('matches Grok 4.7 short and long context prices at the published threshold', () => {
    const preset = findProviderModelPricePreset('grok-4.7')

    expect(preset).toMatchObject({
      provider: 'xAI Grok',
      input_price_per_million: '2',
      output_price_per_million: '6',
      cache_read_price_per_million: '0.5',
      short_context_max_tokens: 199999,
      long_context_input_price_per_million: '4',
      long_context_output_price_per_million: '12',
      long_context_cache_read_price_per_million: '1',
    })
  })

  it('uses Gemini 3.8 Flash current promotional rates through December 2026', () => {
    const preset = findProviderModelPricePreset('gemini-3.8-flash')

    expect(preset).toMatchObject({ input_price_per_million: '0.75', output_price_per_million: '3.75', cache_read_price_per_million: '0.075' })
  })

  it('groups superseded price presets separately and can hide them without breaking explicit selection', () => {
    const all = groupProviderModelPricePresets(false)
    const visible = groupProviderModelPricePresets(true)
    const selectedLegacy = groupProviderModelPricePresets(true, 'claude-opus-4-7')

    expect(all.find(group => group.provider === 'Anthropic Claude' && group.deprecated)?.presets.map(item => item.id)).toContain('claude-opus-4-7')
    expect(all.find(group => group.provider === 'Google Gemini' && group.deprecated)?.presets.map(item => item.id)).toContain('gemini-3-1-pro')
    expect(visible.flatMap(group => group.presets.map(item => item.id))).not.toContain('claude-opus-4-7')
    expect(visible.flatMap(group => group.presets.map(item => item.id))).not.toContain('gemini-3-1-pro')
    expect(selectedLegacy.flatMap(group => group.presets.map(item => item.id))).toContain('claude-opus-4-7')
    expect(selectedLegacy.flatMap(group => group.presets.map(item => item.id))).toContain('claude-opus-5-5')
  })
})
