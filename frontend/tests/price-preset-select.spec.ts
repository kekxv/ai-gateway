import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it } from 'vitest'

import PricePresetSelect from '@/components/models/PricePresetSelect.vue'

describe('price preset selection', () => {
  beforeEach(() => { localStorage.removeItem('gateway.price-presets.hide-deprecated') })

  it('groups older models and remembers whether to hide them', async () => {
    const wrapper = mount(PricePresetSelect, { props: { modelValue: '' } })
    expect(wrapper.get('optgroup[label="Anthropic Claude · 过时模型"]').text()).toContain('Claude Opus 4.7')
    await wrapper.get('input[type="checkbox"]').setValue(true)
    expect(wrapper.find('option[value="claude-opus-4-7"]').exists()).toBe(false)
    expect(wrapper.find('option[value="claude-opus-5-5"]').exists()).toBe(true)
    expect(localStorage.getItem('gateway.price-presets.hide-deprecated')).toBe('true')
    wrapper.unmount()

    const reopened = mount(PricePresetSelect, { props: { modelValue: '' } })
    expect((reopened.get('input').element as HTMLInputElement).checked).toBe(true)
    expect(reopened.find('option[value="claude-opus-4-7"]').exists()).toBe(false)
    reopened.unmount()
  })

  it('keeps the explicitly selected older model visible and emits new selections', async () => {
    localStorage.setItem('gateway.price-presets.hide-deprecated', 'true')
    const wrapper = mount(PricePresetSelect, { props: { modelValue: 'claude-opus-4-7' } })
    expect((wrapper.get('select').element as HTMLSelectElement).value).toBe('claude-opus-4-7')
    await wrapper.get('select').setValue('claude-opus-5-5')
    expect(wrapper.emitted('update:modelValue')).toEqual([['claude-opus-5-5']])
    await wrapper.setProps({ modelValue: 'claude-opus-5-5' })
    await flushPromises()
    expect(wrapper.find('option[value="claude-opus-4-7"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
