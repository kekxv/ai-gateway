<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Delete, Plus } from '@element-plus/icons-vue'
import {
  ElButton,
  ElCheckboxButton,
  ElCheckboxGroup,
  ElDrawer,
  ElForm,
  ElFormItem,
  ElIcon,
  ElInput,
  ElInputNumber,
  ElSwitch,
} from 'element-plus'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-checkbox-button.css'
import 'element-plus/theme-chalk/el-checkbox-group.css'
import 'element-plus/theme-chalk/el-drawer.css'
import 'element-plus/theme-chalk/el-form.css'
import 'element-plus/theme-chalk/el-form-item.css'
import 'element-plus/theme-chalk/el-input.css'
import 'element-plus/theme-chalk/el-input-number.css'
import 'element-plus/theme-chalk/el-overlay.css'
import 'element-plus/theme-chalk/el-switch.css'

import type {
  ModelCreate,
  ModelPriceTierInput,
  ModelResponse,
  ModelTimePriceRuleInput,
  ModelType,
  ModelUpdate,
} from '@/api/types'
import {
  findProviderModelPricePreset,
  PROVIDER_MODEL_PRICE_PRESETS,
  type ProviderModelPricePreset,
} from '@/data/provider-model-price-presets'

interface PriceTierRow {
  key: number
  maxInputValue: number | null
  maxInputUnit: TierLimitUnit
  inputPrice: string
  outputPrice: string
  cacheReadPrice: string
  cacheWritePrice: string
  cacheWrite30mPrice: string
  cacheWrite12hPrice: string
  error: string
}

interface TimePriceRuleRow {
  key: number
  maxInputValue: number | null
  maxInputUnit: TierLimitUnit
  weekdays: number[]
  startTime: string
  endTime: string
  effectiveAt: string
  inputPrice: string
  outputPrice: string
  cacheReadPrice: string
  cacheWritePrice: string
  cacheWrite30mPrice: string
  cacheWrite12hPrice: string
  error: string
}

type TierLimitUnit = 'token' | 'k'

const TOKENS_PER_K = 1000

const props = defineProps<{
  modelValue: boolean
  model: ModelResponse | null
  submitting: boolean
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  submit: [payload: ModelCreate | ModelUpdate]
}>()

const decimalPattern = /^\d{1,12}(\.\d{1,8})?$/
const signedScientificZeroPattern = /^[+-]?0+(?:\.0+)?[eE][+-]?\d+$/
const scientificDecimalPattern = /^\+?(\d+)(?:\.(\d+))?[eE]([+-]?)(\d+)$/
const canonicalName = ref('')
const displayName = ref('')
const category = ref('custom')
const modelTypes = ref<ModelType[]>(['text'])
const piContextWindow = ref<number | null>(null)
const piMaxTokens = ref<number | null>(null)
const piReasoning = ref<'unset' | 'true' | 'false'>('unset')
const inputPrice = ref('0')
const outputPrice = ref('0')
const cacheReadPrice = ref('0')
const cacheWritePrice = ref('0')
const cacheWrite30mPrice = ref('')
const cacheWrite12hPrice = ref('')
const selectedPricePresetId = ref('')
const selectedPriceVariantId = ref('')
const priceMultiplier = ref(1.0)
const enabled = ref(true)
const priceTiers = ref<PriceTierRow[]>([])
const timePriceRules = ref<TimePriceRuleRow[]>([])
const canonicalNameError = ref('')
const displayNameError = ref('')
const modelTypesError = ref('')
const inputPriceError = ref('')
const outputPriceError = ref('')
const cacheReadPriceError = ref('')
const cacheWritePriceError = ref('')
const formContent = ref<HTMLElement | null>(null)
let nextTierKey = 1
let nextTimeRuleKey = 1
const weekdayLabels = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

const editing = computed(() => props.model !== null)
const drawerTitle = computed(() => (editing.value ? '编辑模型' : '新建模型'))
const matchingPricePreset = computed(() => findProviderModelPricePreset(canonicalName.value))
const selectedPricePreset = computed(() => PROVIDER_MODEL_PRICE_PRESETS.find(item => item.id === selectedPricePresetId.value))
const selectedPriceVariants = computed(() => selectedPricePreset.value?.variants ?? [])

watch(selectedPricePresetId, id => {
  const preset = PROVIDER_MODEL_PRICE_PRESETS.find(item => item.id === id)
  selectedPriceVariantId.value = preset?.variants?.find(item => item.id === 'standard')?.id
    ?? preset?.variants?.[0]?.id
    ?? ''
})

function responseModelTypes(model: ModelResponse): ModelType[] {
  return model.model_types?.length ? model.model_types : [model.model_type ?? 'text']
}

function tierLimitState(maxInputTokens: number | null): {
  value: number | null
  unit: TierLimitUnit
} {
  if (maxInputTokens === null) return { value: null, unit: 'k' }
  return maxInputTokens % TOKENS_PER_K === 0
    ? { value: maxInputTokens / TOKENS_PER_K, unit: 'k' }
    : { value: maxInputTokens, unit: 'token' }
}

function tierLimitTokens(row: Pick<PriceTierRow, 'maxInputValue' | 'maxInputUnit'>): number | null {
  if (row.maxInputValue === null) return null
  if (row.maxInputUnit === 'token') return row.maxInputValue

  const source = String(row.maxInputValue)
  const match = /^([+-]?)(\d+)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(source)
  if (match === null) return row.maxInputValue * TOKENS_PER_K

  const sign = match[1] === '-' ? -1n : 1n
  const whole = match[2] ?? '0'
  const fraction = match[3] ?? ''
  const exponent = Number(match[4] ?? '0')
  const shift = exponent - fraction.length + 3
  const digits = sign * BigInt(`${whole}${fraction}`)
  if (shift >= 0) return Number(digits * 10n ** BigInt(shift))

  const divisor = 10n ** BigInt(-shift)
  if (digits % divisor !== 0n) return row.maxInputValue * TOKENS_PER_K
  return Number(digits / divisor)
}

function changeTierLimitUnit(row: Pick<PriceTierRow, 'maxInputValue' | 'maxInputUnit'>, event: Event): void {
  const target = event.target
  if (!(target instanceof HTMLSelectElement)) return
  const nextUnit: TierLimitUnit = target.value === 'k' ? 'k' : 'token'
  const tokens = tierLimitTokens(row)
  row.maxInputUnit = nextUnit
  if (tokens !== null) {
    row.maxInputValue = nextUnit === 'k' ? tokens / TOKENS_PER_K : tokens
  }
}

function normalizeDecimalInput(value: string): string {
  const trimmed = value.trim()
  if (signedScientificZeroPattern.test(trimmed)) return '0'
  const match = scientificDecimalPattern.exec(trimmed)
  if (match === null) return value

  let integer = match[1] ?? ''
  let fraction = match[2] ?? ''
  if (/^0+$/.test(`${integer}${fraction}`)) return '0'

  let remaining = (match[4] ?? '').replace(/^0+/, '')
  if (remaining.length > 3 || (remaining.length === 3 && remaining > '100')) return trimmed
  const decrement = (): void => {
    const digits = '0123456789'
    let next = ''
    let borrow = true
    for (let index = remaining.length - 1; index >= 0; index -= 1) {
      const digit = remaining[index] ?? '0'
      if (!borrow) {
        next = `${digit}${next}`
        continue
      }
      if (digit === '0') next = `9${next}`
      else {
        next = `${digits.charAt(digits.indexOf(digit) - 1)}${next}`
        borrow = false
      }
    }
    remaining = next.replace(/^0+/, '')
  }

  while (remaining !== '') {
    if (match[3] === '-') {
      const moved = integer.slice(-1)
      integer = integer.slice(0, -1)
      fraction = `${moved === '' ? '0' : moved}${fraction}`
    } else {
      const moved = fraction.slice(0, 1)
      integer = `${integer}${moved === '' ? '0' : moved}`
      fraction = fraction.slice(1)
    }
    decrement()
  }

  const normalizedInteger = integer.replace(/^0+(?=\d)/, '') || '0'
  return fraction === '' ? normalizedInteger : `${normalizedInteger}.${fraction}`
}

function optionalPrice(value: string | null | undefined): string | null {
  return value == null || value.trim() === '' ? null : normalizeDecimalInput(value.trim())
}

function resetErrors(): void {
  canonicalNameError.value = ''
  displayNameError.value = ''
  modelTypesError.value = ''
  inputPriceError.value = ''
  outputPriceError.value = ''
  cacheReadPriceError.value = ''
  cacheWritePriceError.value = ''
  for (const row of priceTiers.value) row.error = ''
  for (const row of timePriceRules.value) row.error = ''
}

function clearDraft(): void {
  canonicalName.value = ''
  displayName.value = ''
  category.value = 'custom'
  modelTypes.value = ['text']
  piContextWindow.value = null
  piMaxTokens.value = null
  piReasoning.value = 'unset'
  inputPrice.value = '0'
  outputPrice.value = '0'
  cacheReadPrice.value = '0'
  cacheWritePrice.value = '0'
  cacheWrite30mPrice.value = ''
  cacheWrite12hPrice.value = ''
  selectedPricePresetId.value = ''
  selectedPriceVariantId.value = ''
  priceMultiplier.value = 1.0
  enabled.value = true
  priceTiers.value = []
  timePriceRules.value = []
  resetErrors()
}

function resetForm(): void {
  const model = props.model
  canonicalName.value = model?.canonical_name ?? ''
  displayName.value = model?.display_name ?? ''
  category.value = model?.category ?? 'custom'
  modelTypes.value = model === null ? ['text'] : responseModelTypes(model)
  piContextWindow.value = model?.pi_context_window ?? null
  piMaxTokens.value = model?.pi_max_tokens ?? null
  const modelReasoning = model === null ? null : model.pi_reasoning
  piReasoning.value = modelReasoning === null || modelReasoning === undefined ? 'unset' : modelReasoning ? 'true' : 'false'
  inputPrice.value = normalizeDecimalInput(model?.input_price_per_million ?? '0')
  outputPrice.value = normalizeDecimalInput(model?.output_price_per_million ?? '0')
  cacheReadPrice.value = normalizeDecimalInput(model?.cache_read_price_per_million ?? '0')
  cacheWritePrice.value = normalizeDecimalInput(model?.cache_write_price_per_million ?? '0')
  cacheWrite30mPrice.value = model?.cache_write_30m_price_per_million == null ? '' : normalizeDecimalInput(model.cache_write_30m_price_per_million)
  cacheWrite12hPrice.value = model?.cache_write_12h_price_per_million == null ? '' : normalizeDecimalInput(model.cache_write_12h_price_per_million)
  selectedPricePresetId.value = ''
  selectedPriceVariantId.value = ''
  priceMultiplier.value = Number(model?.price_multiplier ?? 1.0)
  enabled.value = model?.enabled ?? true
  priceTiers.value =
    model?.price_tiers?.map((tier) => {
      const limit = tierLimitState(tier.max_input_tokens)
      return {
        key: nextTierKey++,
        maxInputValue: limit.value,
        maxInputUnit: limit.unit,
        inputPrice: normalizeDecimalInput(tier.input_price_per_million),
        outputPrice: normalizeDecimalInput(tier.output_price_per_million),
        cacheReadPrice: normalizeDecimalInput(tier.cache_read_price_per_million),
        cacheWritePrice: normalizeDecimalInput(tier.cache_write_price_per_million),
        cacheWrite30mPrice: tier.cache_write_30m_price_per_million == null ? '' : normalizeDecimalInput(tier.cache_write_30m_price_per_million),
        cacheWrite12hPrice: tier.cache_write_12h_price_per_million == null ? '' : normalizeDecimalInput(tier.cache_write_12h_price_per_million),
        error: '',
      }
    }) ?? []
  timePriceRules.value =
    model?.time_price_rules?.map((rule) => ({
      key: nextTimeRuleKey++,
      ...(() => {
        const state = tierLimitState(rule.max_input_tokens ?? null)
        return { maxInputValue: state.value, maxInputUnit: state.unit }
      })(),
      weekdays: [...rule.weekdays],
      startTime: rule.start_time,
      endTime: rule.end_time,
      effectiveAt: rule.effective_at === null || rule.effective_at === undefined ? '' : rule.effective_at.slice(0, 16),
      inputPrice: normalizeDecimalInput(rule.input_price_per_million),
      outputPrice: normalizeDecimalInput(rule.output_price_per_million),
      cacheReadPrice: normalizeDecimalInput(rule.cache_read_price_per_million),
      cacheWritePrice: normalizeDecimalInput(rule.cache_write_price_per_million),
      cacheWrite30mPrice: rule.cache_write_30m_price_per_million == null ? '' : normalizeDecimalInput(rule.cache_write_30m_price_per_million),
      cacheWrite12hPrice: rule.cache_write_12h_price_per_million == null ? '' : normalizeDecimalInput(rule.cache_write_12h_price_per_million),
      error: '',
    })) ?? []
  resetErrors()
}

function applyPricePreset(preset: ProviderModelPricePreset): void {
  const variant = preset.variants?.find(item => item.id === selectedPriceVariantId.value)
    ?? preset.variants?.find(item => item.id === 'standard')
    ?? preset.variants?.[0]
  const prices = variant?.prices ?? preset
  inputPrice.value = prices.input_price_per_million ?? '0'
  outputPrice.value = prices.output_price_per_million ?? '0'
  cacheReadPrice.value = prices.cache_read_price_per_million ?? '0'
  cacheWritePrice.value = prices.cache_write_price_per_million ?? '0'
  cacheWrite30mPrice.value = prices.cache_write_30m_price_per_million ?? ''
  cacheWrite12hPrice.value = prices.cache_write_12h_price_per_million ?? ''

  const longInput = prices.long_context_input_price_per_million
  if (longInput != null) {
    const limit = preset.short_context_max_tokens ?? 272000
    const longPrice = (key: 'input_price_per_million' | 'output_price_per_million' | 'cache_read_price_per_million' | 'cache_write_price_per_million') =>
      prices[`long_context_${key}`] ?? prices[key] ?? '0'
    priceTiers.value = [
      {
        key: nextTierKey++, maxInputValue: limit % TOKENS_PER_K === 0 ? limit / TOKENS_PER_K : limit,
        maxInputUnit: limit % TOKENS_PER_K === 0 ? 'k' : 'token',
        inputPrice: prices.input_price_per_million ?? '0',
        outputPrice: prices.output_price_per_million ?? '0',
        cacheReadPrice: prices.cache_read_price_per_million ?? '0',
        cacheWritePrice: prices.cache_write_price_per_million ?? '0',
        cacheWrite30mPrice: prices.cache_write_30m_price_per_million ?? '',
        cacheWrite12hPrice: prices.cache_write_12h_price_per_million ?? '', error: '',
      },
      {
        key: nextTierKey++, maxInputValue: null, maxInputUnit: 'k',
        inputPrice: longPrice('input_price_per_million'),
        outputPrice: longPrice('output_price_per_million'),
        cacheReadPrice: longPrice('cache_read_price_per_million'),
        cacheWritePrice: longPrice('cache_write_price_per_million'),
        cacheWrite30mPrice: prices.long_context_cache_write_30m_price_per_million ?? '',
        cacheWrite12hPrice: prices.long_context_cache_write_12h_price_per_million ?? '', error: '',
      },
    ]
  } else {
    priceTiers.value = []
  }
  const periodKeys = ['input_price_per_million', 'output_price_per_million', 'cache_read_price_per_million', 'cache_write_price_per_million', 'cache_write_30m_price_per_million', 'cache_write_12h_price_per_million'] as const
  const hasPeakRate = periodKeys.some(key => prices[`peak_${key}`] !== prices[key] || prices[`off_peak_${key}`] !== prices[key])
    || periodKeys.some(key => prices[`long_context_peak_${key}`] !== prices[`long_context_${key}`] || prices[`long_context_off_peak_${key}`] !== prices[`long_context_${key}`])
  if (hasPeakRate) {
    const allDays = [0, 1, 2, 3, 4, 5, 6]
    const buildRule = (startTime: string, endTime: string, period: 'peak' | 'off_peak', maxInputTokens: number | null, isLong: boolean): TimePriceRuleRow => {
      const baseField = (key: typeof periodKeys[number]) => isLong ? `long_context_${key}` as const : key
      const periodField = (key: typeof periodKeys[number]) => isLong ? `long_context_${period}_${key}` as const : `${period}_${key}` as const
      const base = (key: typeof periodKeys[number]) => prices[baseField(key)] ?? prices[key]
      const pick = (key: typeof periodKeys[number]) => prices[periodField(key)] ?? base(key) ?? ''
      const limit = tierLimitState(maxInputTokens)
      return {
      key: nextTimeRuleKey++, weekdays: allDays, startTime, endTime, effectiveAt: '',
      maxInputValue: limit.value, maxInputUnit: limit.unit,
      inputPrice: pick('input_price_per_million') || '0',
      outputPrice: pick('output_price_per_million') || '0',
      cacheReadPrice: pick('cache_read_price_per_million') || '0',
      cacheWritePrice: pick('cache_write_price_per_million') || '0',
      cacheWrite30mPrice: pick('cache_write_30m_price_per_million'),
      cacheWrite12hPrice: pick('cache_write_12h_price_per_million'),
      error: '',
      }
    }
    const times = [['00:00:00', '09:00:00', 'off_peak'], ['09:00:00', '21:00:00', 'peak'], ['21:00:00', '23:59:59', 'off_peak']] as const
    const shortLimit = longInput == null ? null : preset.short_context_max_tokens ?? 272000
    timePriceRules.value = times.flatMap(([start, end, period]) => [
      buildRule(start, end, period, shortLimit, false),
      ...(longInput == null ? [] : [buildRule(start, end, period, null, true)]),
    ])
  } else if (longInput == null) {
    timePriceRules.value = []
  }
  selectedPricePresetId.value = preset.id
}

function applyMatchingPricePreset(): void {
  if (matchingPricePreset.value) {
    selectedPricePresetId.value = matchingPricePreset.value.id
    selectedPriceVariantId.value = matchingPricePreset.value.variants?.find(item => item.id === 'standard')?.id
      ?? matchingPricePreset.value.variants?.[0]?.id
      ?? ''
    applyPricePreset(matchingPricePreset.value)
  }
}

watch(
  () => [props.modelValue, props.model?.id] as const,
  ([open]) => {
    if (props.submitting) return
    if (open) resetForm()
    else clearDraft()
  },
  { immediate: true, flush: 'sync' },
)

onBeforeUnmount(() => {
  if (!props.submitting) clearDraft()
})

function addPriceTier(): void {
  const row: PriceTierRow = {
    key: nextTierKey++,
    maxInputValue: null,
    maxInputUnit: 'k',
    inputPrice: inputPrice.value,
    outputPrice: outputPrice.value,
    cacheReadPrice: cacheReadPrice.value,
    cacheWritePrice: cacheWritePrice.value,
    cacheWrite30mPrice: cacheWrite30mPrice.value,
    cacheWrite12hPrice: cacheWrite12hPrice.value,
    error: '',
  }
  if (priceTiers.value.length === 0) priceTiers.value.push(row)
  else priceTiers.value.splice(priceTiers.value.length - 1, 0, row)
}

function removePriceTier(index: number): void {
  priceTiers.value.splice(index, 1)
  const last = priceTiers.value.at(-1)
  if (last !== undefined) last.maxInputValue = null
}

function addTimePriceRule(): void {
  timePriceRules.value.push({
    key: nextTimeRuleKey++,
    maxInputValue: null,
    maxInputUnit: 'k',
    weekdays: [0, 1, 2, 3, 4],
    startTime: '09:00:00',
    endTime: '12:00:00',
    effectiveAt: '',
    inputPrice: inputPrice.value,
    outputPrice: outputPrice.value,
    cacheReadPrice: cacheReadPrice.value,
    cacheWritePrice: cacheWritePrice.value,
    cacheWrite30mPrice: cacheWrite30mPrice.value,
    cacheWrite12hPrice: cacheWrite12hPrice.value,
    error: '',
  })
}

function removeTimePriceRule(index: number): void {
  timePriceRules.value.splice(index, 1)
}

function requestClose(): void {
  if (props.submitting) return
  clearDraft()
  emit('update:modelValue', false)
}

function handleModelValueUpdate(value: boolean): void {
  if (!value) {
    if (props.submitting) return
    clearDraft()
  }
  emit('update:modelValue', value)
}

function handleBeforeClose(done: () => void): void {
  if (props.submitting) return
  clearDraft()
  done()
}

async function focusInvalidField(selector: string): Promise<void> {
  await nextTick()
  const target = formContent.value?.querySelector<HTMLElement>(selector)
  if (target === undefined || target === null) return
  if (typeof target.scrollIntoView === 'function') target.scrollIntoView({ block: 'center' })
  target.focus()
}

function tierPayload(): ModelPriceTierInput[] {
  return priceTiers.value.map((row, index) => ({
    max_input_tokens: index === priceTiers.value.length - 1 ? null : tierLimitTokens(row),
    input_price_per_million: row.inputPrice,
    output_price_per_million: row.outputPrice,
    cache_read_price_per_million: row.cacheReadPrice,
    cache_write_price_per_million: row.cacheWritePrice,
    cache_write_30m_price_per_million: row.cacheWrite30mPrice.trim() === '' ? null : row.cacheWrite30mPrice.trim(),
    cache_write_12h_price_per_million: row.cacheWrite12hPrice.trim() === '' ? null : row.cacheWrite12hPrice.trim(),
  }))
}

function timePriceRulePayload(): ModelTimePriceRuleInput[] {
  return timePriceRules.value.map((rule) => ({
    weekdays: [...rule.weekdays].sort((left, right) => left - right),
    start_time: rule.startTime,
    end_time: rule.endTime,
    effective_at: rule.effectiveAt === '' ? null : rule.effectiveAt,
    max_input_tokens: tierLimitTokens(rule),
    input_price_per_million: rule.inputPrice,
    output_price_per_million: rule.outputPrice,
    cache_read_price_per_million: rule.cacheReadPrice,
    cache_write_price_per_million: rule.cacheWritePrice,
    cache_write_30m_price_per_million: rule.cacheWrite30mPrice.trim() === '' ? null : rule.cacheWrite30mPrice.trim(),
    cache_write_12h_price_per_million: rule.cacheWrite12hPrice.trim() === '' ? null : rule.cacheWrite12hPrice.trim(),
  }))
}

function timePriceRulesChanged(model: ModelResponse): boolean {
  const stored = (model.time_price_rules ?? []).map((rule) => ({
    weekdays: rule.weekdays,
    start_time: rule.start_time,
    end_time: rule.end_time,
    effective_at:
      rule.effective_at === null || rule.effective_at === undefined
        ? null
        : rule.effective_at.slice(0, 16),
    max_input_tokens: rule.max_input_tokens ?? null,
    input_price_per_million: normalizeDecimalInput(rule.input_price_per_million),
    output_price_per_million: normalizeDecimalInput(rule.output_price_per_million),
    cache_read_price_per_million: normalizeDecimalInput(rule.cache_read_price_per_million),
    cache_write_price_per_million: normalizeDecimalInput(rule.cache_write_price_per_million),
    cache_write_30m_price_per_million: optionalPrice(rule.cache_write_30m_price_per_million),
    cache_write_12h_price_per_million: optionalPrice(rule.cache_write_12h_price_per_million),
  }))
  return JSON.stringify(timePriceRulePayload()) !== JSON.stringify(stored)
}

function priceTiersChanged(model: ModelResponse): boolean {
  const original = model.price_tiers ?? []
  const current = tierPayload()
  if (original.length !== current.length) return true
  return current.some((tier, index) => {
    const stored = original[index]
    return (
      stored === undefined ||
      tier.max_input_tokens !== stored.max_input_tokens ||
      normalizeDecimalInput(tier.input_price_per_million) !==
        normalizeDecimalInput(stored.input_price_per_million) ||
      normalizeDecimalInput(tier.output_price_per_million) !==
        normalizeDecimalInput(stored.output_price_per_million) ||
      normalizeDecimalInput(tier.cache_read_price_per_million) !==
        normalizeDecimalInput(stored.cache_read_price_per_million) ||
      normalizeDecimalInput(tier.cache_write_price_per_million) !==
        normalizeDecimalInput(stored.cache_write_price_per_million) ||
      optionalPrice(tier.cache_write_30m_price_per_million) !== optionalPrice(stored.cache_write_30m_price_per_million) ||
      optionalPrice(tier.cache_write_12h_price_per_million) !== optionalPrice(stored.cache_write_12h_price_per_million)
    )
  })
}

function validate(): string | null {
  resetErrors()
  const canonical = canonicalName.value.trim()
  if (canonical === '') canonicalNameError.value = '请输入规范模型名'
  if (displayName.value.trim() === '') displayNameError.value = '请输入显示名称'
  if (modelTypes.value.length === 0) modelTypesError.value = '请至少选择一种模型类型'
  if (!decimalPattern.test(inputPrice.value)) {
    inputPriceError.value = '请输入非负价格，最多 12 位整数和 8 位小数'
  }
  if (!decimalPattern.test(outputPrice.value)) {
    outputPriceError.value = '请输入非负价格，最多 12 位整数和 8 位小数'
  }
  if (!decimalPattern.test(cacheReadPrice.value)) {
    cacheReadPriceError.value = '请输入非负价格，最多 12 位整数和 8 位小数'
  }
  if (!decimalPattern.test(cacheWritePrice.value)) {
    cacheWritePriceError.value = '请输入非负价格，最多 12 位整数和 8 位小数'
  }

  if ([cacheWrite30mPrice.value, cacheWrite12hPrice.value].some((price) => price.trim() !== '' && !decimalPattern.test(price.trim()))) {
    cacheWritePriceError.value = 'TTL 价格需留空或填写非负价格，最多 8 位小数'
  }
  let previousLimit = 0
  for (const [index, row] of priceTiers.value.entries()) {
    const prices = [row.inputPrice, row.outputPrice, row.cacheReadPrice, row.cacheWritePrice]
    if ([row.cacheWrite30mPrice, row.cacheWrite12hPrice].some((price) => price.trim() !== '' && !decimalPattern.test(price.trim())) || prices.some((price) => !decimalPattern.test(price))) {
      row.error = '四项价格均需为非负小数，最多 8 位小数'
      continue
    }
    if (index < priceTiers.value.length - 1) {
      const limit = tierLimitTokens(row)
      if (limit === null || !Number.isSafeInteger(limit) || limit <= previousLimit) {
        row.error = '长度上限换算后必须是严格递增的正安全整数'
        continue
      }
      previousLimit = limit
    }
  }
  for (const row of timePriceRules.value) {
    if (
      row.weekdays.length === 0 ||
      row.startTime >= row.endTime ||
      (row.maxInputValue !== null && (!Number.isSafeInteger(tierLimitTokens(row)) || (tierLimitTokens(row) ?? 0) < 1)) ||
      [row.cacheWrite30mPrice, row.cacheWrite12hPrice].some((price) => price.trim() !== '' && !decimalPattern.test(price.trim())) ||
      [row.inputPrice, row.outputPrice, row.cacheReadPrice, row.cacheWritePrice].some(
        (price) => !decimalPattern.test(price),
      )
    ) {
      row.error = '请选择星期、填写有效时间段与四项非负价格'
    }
  }

  if (canonicalNameError.value !== '') return '[data-validation="model-canonical-name"] input'
  if (displayNameError.value !== '') return '[data-validation="model-display-name"] input'
  if (modelTypesError.value !== '') return '[data-validation="model-types"] input'
  if (inputPriceError.value !== '') return '[data-validation="model-input-price"] input'
  if (outputPriceError.value !== '') return '[data-validation="model-output-price"] input'
  if (cacheReadPriceError.value !== '') {
    return '[data-validation="model-cache-read-price"] input'
  }
  if (cacheWritePriceError.value !== '') {
    return '[data-validation="model-cache-write-price"] input'
  }
  const invalidTier = priceTiers.value.findIndex((row) => row.error !== '')
  if (invalidTier !== -1) {
    return `[data-validation="model-price-tier-${String(invalidTier)}"] input`
  }
  const invalidTimeRule = timePriceRules.value.findIndex((row) => row.error !== '')
  if (invalidTimeRule !== -1) {
    return '[data-test="model-time-rule-start-' + String(invalidTimeRule) + '"]'
  }
  return null
}

function submitForm(): void {
  if (props.submitting) return
  const invalidSelector = validate()
  if (invalidSelector !== null) {
    void focusInvalidField(invalidSelector)
    return
  }

  const canonical = canonicalName.value.trim()
  const display = displayName.value.trim()
  if (!editing.value) {
    emit('submit', {
      canonical_name: canonical,
      display_name: display,
      ...(category.value.trim() === '' || category.value.trim() === 'custom' ? {} : { category: category.value.trim() }),
      model_types: modelTypes.value,
      ...(piContextWindow.value === null ? {} : { pi_context_window: piContextWindow.value }),
      ...(piMaxTokens.value === null ? {} : { pi_max_tokens: piMaxTokens.value }),
      ...(piReasoning.value === 'unset' ? {} : { pi_reasoning: piReasoning.value === 'true' }),
      input_price_per_million: inputPrice.value,
      output_price_per_million: outputPrice.value,
      cache_read_price_per_million: cacheReadPrice.value,
      cache_write_price_per_million: cacheWritePrice.value,
      cache_write_30m_price_per_million: cacheWrite30mPrice.value.trim() === '' ? null : cacheWrite30mPrice.value.trim(),
      cache_write_12h_price_per_million: cacheWrite12hPrice.value.trim() === '' ? null : cacheWrite12hPrice.value.trim(),
      price_multiplier: priceMultiplier.value,
      enabled: enabled.value,
      routing_strategy: 'weighted_random',
      price_tiers: tierPayload(),
      time_price_rules: timePriceRulePayload(),
    })
    return
  }

  const model = props.model
  if (model === null) return
  const payload: ModelUpdate = {}
  if (canonical !== model.canonical_name) payload.canonical_name = canonical
  if (display !== model.display_name) payload.display_name = display
  if (category.value.trim() !== (model.category ?? 'custom')) payload.category = category.value.trim() || 'custom'
  if (modelTypes.value.join(',') !== responseModelTypes(model).join(',')) {
    payload.model_types = modelTypes.value
  }
  if (piContextWindow.value !== (model.pi_context_window ?? null)) payload.pi_context_window = piContextWindow.value
  if (piMaxTokens.value !== (model.pi_max_tokens ?? null)) payload.pi_max_tokens = piMaxTokens.value
  const reasoning = piReasoning.value === 'unset' ? null : piReasoning.value === 'true'
  if (reasoning !== (model.pi_reasoning ?? null)) payload.pi_reasoning = reasoning
  if (inputPrice.value !== normalizeDecimalInput(model.input_price_per_million)) {
    payload.input_price_per_million = inputPrice.value
  }
  if (outputPrice.value !== normalizeDecimalInput(model.output_price_per_million)) {
    payload.output_price_per_million = outputPrice.value
  }
  if (cacheReadPrice.value !== normalizeDecimalInput(model.cache_read_price_per_million)) {
    payload.cache_read_price_per_million = cacheReadPrice.value
  }
  if (cacheWritePrice.value !== normalizeDecimalInput(model.cache_write_price_per_million)) {
    payload.cache_write_price_per_million = cacheWritePrice.value
  }
  const write30m = cacheWrite30mPrice.value.trim() === '' ? null : cacheWrite30mPrice.value.trim()
  const write12h = cacheWrite12hPrice.value.trim() === '' ? null : cacheWrite12hPrice.value.trim()
  if (write30m !== optionalPrice(model.cache_write_30m_price_per_million)) payload.cache_write_30m_price_per_million = write30m
  if (write12h !== optionalPrice(model.cache_write_12h_price_per_million)) payload.cache_write_12h_price_per_million = write12h
  if (priceMultiplier.value !== Number(model.price_multiplier)) {
    payload.price_multiplier = priceMultiplier.value
  }
  if (enabled.value !== model.enabled) payload.enabled = enabled.value
  if (priceTiersChanged(model)) payload.price_tiers = tierPayload()
  if (timePriceRulesChanged(model)) payload.time_price_rules = timePriceRulePayload()
  emit('submit', payload)
}
</script>

<template>
  <ElDrawer
    :model-value="modelValue"
    size="min(94vw, 46rem)"
    :close-on-click-modal="false"
    :close-on-press-escape="!submitting"
    :show-close="!submitting"
    :before-close="handleBeforeClose"
    destroy-on-close
    @update:model-value="handleModelValueUpdate"
  >
    <template #header>
      <div>
        <h2 class="drawer-heading">{{ drawerTitle }}</h2>
        <p class="drawer-description">配置统一模型名称与每百万令牌价格。</p>
      </div>
    </template>

    <ElForm :disabled="submitting" label-position="top" @submit.prevent="submitForm">
      <div ref="formContent">
        <section class="price-preset-panel" aria-label="价格匹配">
          <div>
            <strong>{{ matchingPricePreset ? `识别到 ${matchingPricePreset.provider} ${matchingPricePreset.model}` : '按公共模型名称匹配公开价格' }}</strong>
            <p>自动匹配会填入基础价格；如果官方单独列出长上下文价格，也会创建对应的分段价格。</p>
            <p v-if="selectedPricePreset?.note">{{ selectedPricePreset.note }}</p>
          </div>
          <div class="price-preset-controls">
            <select v-model="selectedPricePresetId" data-test="model-price-preset">
              <option value="">选择价格预设…</option>
              <optgroup v-for="brand in [...new Set(PROVIDER_MODEL_PRICE_PRESETS.map(item => item.provider))]" :key="brand" :label="brand">
                <option v-for="item in PROVIDER_MODEL_PRICE_PRESETS.filter(value => value.provider === brand)" :key="item.id" :value="item.id">{{ item.model }}</option>
              </optgroup>
            </select>
            <select v-if="selectedPriceVariants.length" v-model="selectedPriceVariantId" data-test="model-price-variant" aria-label="计价模式">
              <option v-for="variant in selectedPriceVariants" :key="variant.id" :value="variant.id">{{ variant.label }}</option>
            </select>
            <ElButton size="small" :disabled="!matchingPricePreset" data-test="auto-match-model-price" @click="applyMatchingPricePreset">自动匹配</ElButton>
            <ElButton size="small" plain :disabled="!selectedPricePreset" data-test="apply-model-price-preset" @click="selectedPricePreset && applyPricePreset(selectedPricePreset)">应用预设</ElButton>
          </div>
          <a v-if="selectedPricePreset" :href="selectedPricePreset.source" target="_blank" rel="noopener noreferrer">查看价格来源 ↗</a>
        </section>
        <div class="form-grid">
          <ElFormItem
            data-validation="model-canonical-name"
            label="规范模型名"
            :error="canonicalNameError"
          >
            <ElInput v-model="canonicalName" data-test="model-canonical-name" maxlength="255" />
          </ElFormItem>
          <ElFormItem data-validation="model-types" label="模型类型" :error="modelTypesError">
            <ElCheckboxGroup v-model="modelTypes" size="small" data-test="model-type-group" class="model-type-checkboxes">
              <ElCheckboxButton value="text" data-test="model-type-text">文本</ElCheckboxButton>
              <ElCheckboxButton value="image" data-test="model-type-image">图像理解</ElCheckboxButton>
              <ElCheckboxButton value="text_to_image" data-test="model-type-text_to_image">文生图</ElCheckboxButton>
              <ElCheckboxButton value="audio" data-test="model-type-audio">音频</ElCheckboxButton>
              <ElCheckboxButton value="video" data-test="model-type-video">视频</ElCheckboxButton>
              <ElCheckboxButton value="embedding" data-test="model-type-embedding">向量嵌入</ElCheckboxButton>
            </ElCheckboxGroup>
          </ElFormItem>
          <ElFormItem
            data-validation="model-display-name"
            label="显示名称"
            :error="displayNameError"
          >
            <ElInput v-model="displayName" data-test="model-display-name" maxlength="255" />
          </ElFormItem>
          <ElFormItem label="模型分类" data-validation="model-category">
            <ElInput v-model="category" data-test="model-category" list="public-model-category-options" maxlength="64" placeholder="选择或输入自定义分类" />
            <datalist id="public-model-category-options"><option v-for="item in ['openai', 'ollama', 'claude', 'gemini', 'custom']" :key="item" :value="item" /></datalist>
          </ElFormItem>
          <ElFormItem
            data-validation="model-input-price"
            label="输入价格（每百万令牌）"
            :error="inputPriceError"
          >
            <ElInput
              v-model="inputPrice"
              data-test="model-input-price"
              inputmode="decimal"
              spellcheck="false"
            />
          </ElFormItem>
          <ElFormItem
            data-validation="model-output-price"
            label="输出价格（每百万令牌）"
            :error="outputPriceError"
          >
            <ElInput
              v-model="outputPrice"
              data-test="model-output-price"
              inputmode="decimal"
              spellcheck="false"
            />
          </ElFormItem>
          <ElFormItem
            data-validation="model-cache-read-price"
            label="缓存读取价格（每百万令牌）"
            :error="cacheReadPriceError"
          >
            <ElInput
              v-model="cacheReadPrice"
              data-test="model-cache-read-price"
              inputmode="decimal"
              spellcheck="false"
            />
          </ElFormItem>
          <ElFormItem
            data-validation="model-cache-write-price"
            label="缓存写入价格（每百万令牌）"
            :error="cacheWritePriceError"
          >
            <ElInput
              v-model="cacheWritePrice"
              data-test="model-cache-write-price"
              inputmode="decimal"
              spellcheck="false"
            />
          </ElFormItem>
          <ElFormItem label="缓存写入价格（30 分钟 TTL，每百万令牌）" hint="留空使用输入价格 × 1.25；0 表示免费">
            <ElInput v-model="cacheWrite30mPrice" data-test="model-cache-write-30m-price" inputmode="decimal" placeholder="自动（输入价 × 1.25）" />
          </ElFormItem>
          <ElFormItem label="缓存写入价格（12 小时 TTL，每百万令牌）" hint="留空使用输入价格 × 2.5；0 表示免费">
            <ElInput v-model="cacheWrite12hPrice" data-test="model-cache-write-12h-price" inputmode="decimal" placeholder="自动（输入价 × 2.5）" />
          </ElFormItem>
          <ElFormItem
            data-test="price-multiplier-field"
            data-validation="price-multiplier"
            label="价格倍率"
          >
            <ElInputNumber
              v-model="priceMultiplier"
              data-test="model-price-multiplier"
              :min="0.10"
              :max="10.00"
              :step="0.1"
              :precision="2"
              :placeholder="'1.00'"
              controls-position="right"
            />
            <div class="form-help">
              应用于该模型的价格倍率（0.10 ~ 10.00）
            </div>
          </ElFormItem>
        </div>

        <section class="pi-settings" aria-labelledby="pi-settings-heading">
          <h3 id="pi-settings-heading">Pi 模型参数（可选）</h3>
          <div class="form-grid">
            <ElFormItem label="上下文窗口（Tokens）"><ElInputNumber v-model="piContextWindow" data-test="model-pi-context-window" :min="1" :controls="false" placeholder="留空则省略" /></ElFormItem>
            <ElFormItem label="最大输出 Tokens"><ElInputNumber v-model="piMaxTokens" data-test="model-pi-max-tokens" :min="1" :controls="false" placeholder="留空则省略" /></ElFormItem>
            <ElFormItem label="推理模式"><select v-model="piReasoning" data-test="model-pi-reasoning"><option value="unset">未配置</option><option value="true">启用</option><option value="false">关闭</option></select></ElFormItem>
          </div>
        </section>
        <section class="tier-section" aria-labelledby="model-tier-heading">
          <div class="section-heading">
            <div>
              <h3 id="model-tier-heading">分段计费</h3>
              <p>按输入上下文长度（输入 + 缓存读写令牌）选价，边界按“长度 ≤ 上限”计算。</p>
            </div>
            <ElButton data-test="add-model-price-tier" plain :disabled="submitting" @click="addPriceTier">
              <ElIcon><Plus /></ElIcon>添加分段
            </ElButton>
          </div>
          <div v-if="priceTiers.length === 0" class="empty-note">未启用分段计费，使用基础价格。</div>
          <div
            v-for="(row, index) in priceTiers"
            :key="row.key"
            class="tier-row"
            :data-validation="`model-price-tier-${String(index)}`"
          >
            <div class="tier-row__header">
              <div class="tier-row__title">
                <strong>分段 {{ String(index + 1) }}</strong>
                <span>每百万令牌价格</span>
              </div>
              <ElFormItem class="tier-limit-field" label="长度上限" :error="row.error">
                <span v-if="index === priceTiers.length - 1" class="tier-unbounded">不限长度（最终分段）</span>
                <div v-else class="tier-limit-input">
                  <ElInputNumber
                    v-model="row.maxInputValue"
                    :data-test="`model-tier-limit-${String(index)}`"
                    :min="row.maxInputUnit === 'k' ? 0.001 : 1"
                    :step="1"
                    controls-position="right"
                  />
                  <select
                    :value="row.maxInputUnit"
                    :data-test="`model-tier-limit-unit-${String(index)}`"
                    class="tier-limit-unit"
                    :aria-label="`分段 ${String(index + 1)} 长度单位`"
                    :disabled="submitting"
                    @change="changeTierLimitUnit(row, $event)"
                  >
                    <option value="token">无单位</option>
                    <option value="k">K</option>
                  </select>
                </div>
              </ElFormItem>
              <ElButton
                class="tier-remove"
                text
                type="danger"
                :aria-label="`移除分段 ${String(index + 1)}`"
                :data-test="`remove-model-price-tier-${String(index)}`"
                @click="removePriceTier(index)"
              >
                <ElIcon><Delete /></ElIcon>移除
              </ElButton>
            </div>
            <div class="tier-price-grid">
              <ElFormItem label="输入价格"><ElInput v-model="row.inputPrice" :data-test="`model-tier-input-${String(index)}`" inputmode="decimal" spellcheck="false" /></ElFormItem>
              <ElFormItem label="输出价格"><ElInput v-model="row.outputPrice" :data-test="`model-tier-output-${String(index)}`" inputmode="decimal" spellcheck="false" /></ElFormItem>
              <ElFormItem label="缓存读取价格"><ElInput v-model="row.cacheReadPrice" :data-test="`model-tier-cache-read-${String(index)}`" inputmode="decimal" spellcheck="false" /></ElFormItem>
              <ElFormItem label="缓存写入价格"><ElInput v-model="row.cacheWritePrice" :data-test="`model-tier-cache-write-${String(index)}`" inputmode="decimal" spellcheck="false" /></ElFormItem>
              <ElFormItem label="30 分钟缓存写入（留空自动）"><ElInput v-model="row.cacheWrite30mPrice" :data-test="`model-tier-cache-write-30m-${String(index)}`" inputmode="decimal" placeholder="输入价 × 1.25" /></ElFormItem>
              <ElFormItem label="12 小时缓存写入（留空自动）"><ElInput v-model="row.cacheWrite12hPrice" :data-test="`model-tier-cache-write-12h-${String(index)}`" inputmode="decimal" placeholder="输入价 × 2.5" /></ElFormItem>
            </div>
          </div>
        </section>

        <section class="tier-section" aria-labelledby="model-time-price-heading">
          <div class="section-heading">
            <div>
              <h3 id="model-time-price-heading">按时段计费</h3>
              <p>按北京时间和输入上下文长度匹配。预设默认按 09:00–21:00 高峰、其余时段低峰填入；请按供应商实际计价时段调整。</p>
            </div>
            <ElButton data-test="add-model-time-price-rule" plain :disabled="submitting" @click="addTimePriceRule">
              <ElIcon><Plus /></ElIcon>添加时段
            </ElButton>
          </div>
          <div v-if="timePriceRules.length === 0" class="empty-note">未配置时段规则</div>
          <div v-for="(rule, index) in timePriceRules" :key="rule.key" class="tier-row">
            <div class="tier-row__header">
              <div class="tier-row__title"><strong>时段 {{ String(index + 1) }}</strong><span>北京时间</span></div>
              <ElButton text type="danger" :data-test="`remove-model-time-price-rule-${String(index)}`" @click="removeTimePriceRule(index)">
                <ElIcon><Delete /></ElIcon>移除
              </ElButton>
            </div>
            <ElFormItem label="上下文长度上限（可选）" hint="留空表示不限长度；可与短、长上下文分段同时使用。">
              <div class="tier-limit-input">
                <ElInputNumber v-model="rule.maxInputValue" :data-test="`model-time-rule-context-limit-${String(index)}`" :min="rule.maxInputUnit === 'k' ? 0.001 : 1" :step="1" controls-position="right" placeholder="不限长度" />
                <select :value="rule.maxInputUnit" class="tier-limit-unit" :data-test="`model-time-rule-context-unit-${String(index)}`" :aria-label="`时段 ${String(index + 1)} 长度单位`" :disabled="submitting" @change="changeTierLimitUnit(rule, $event)">
                  <option value="token">Token</option><option value="k">K</option>
                </select>
              </div>
            </ElFormItem>
            <ElFormItem label="适用星期" :error="rule.error">
              <div class="weekday-checkboxes">
                <label v-for="(label, day) in weekdayLabels" :key="label">
                  <input v-model="rule.weekdays" type="checkbox" :value="day" :data-test="`model-time-rule-day-${String(index)}-${String(day)}`" />
                  {{ label }}
                </label>
              </div>
            </ElFormItem>
            <div class="tier-price-grid">
              <ElFormItem label="开始时间"><ElInput v-model="rule.startTime" :data-test="`model-time-rule-start-${String(index)}`" placeholder="09:00:00" /></ElFormItem>
              <ElFormItem label="结束时间"><ElInput v-model="rule.endTime" :data-test="`model-time-rule-end-${String(index)}`" placeholder="12:00:00" /></ElFormItem>
              <ElFormItem label="生效时间（可选）"><ElInput v-model="rule.effectiveAt" type="datetime-local" /></ElFormItem>
              <ElFormItem label="输入价格"><ElInput v-model="rule.inputPrice" :data-test="`model-time-rule-input-${String(index)}`" inputmode="decimal" /></ElFormItem>
              <ElFormItem label="输出价格"><ElInput v-model="rule.outputPrice" inputmode="decimal" /></ElFormItem>
              <ElFormItem label="缓存读取价格"><ElInput v-model="rule.cacheReadPrice" inputmode="decimal" /></ElFormItem>
              <ElFormItem label="缓存写入价格"><ElInput v-model="rule.cacheWritePrice" inputmode="decimal" /></ElFormItem>
              <ElFormItem label="30 分钟缓存写入（留空自动）"><ElInput v-model="rule.cacheWrite30mPrice" :data-test="`model-time-rule-cache-write-30m-${String(index)}`" inputmode="decimal" placeholder="输入价 × 1.25" /></ElFormItem>
              <ElFormItem label="12 小时缓存写入（留空自动）"><ElInput v-model="rule.cacheWrite12hPrice" :data-test="`model-time-rule-cache-write-12h-${String(index)}`" inputmode="decimal" placeholder="输入价 × 2.5" /></ElFormItem>
            </div>
          </div>
        </section>

        <div class="switch-row">
          <label>
            <span>启用模型</span>
            <ElSwitch v-model="enabled" data-test="model-enabled" />
          </label>
          <span class="strategy-note">路由策略：加权随机</span>
        </div>

      </div>
    </ElForm>

    <template #footer>
      <div class="drawer-actions">
        <ElButton data-test="model-cancel" :disabled="submitting" @click="requestClose">
          取消
        </ElButton>
        <ElButton
          data-test="model-submit"
          type="primary"
          :loading="submitting"
          :disabled="submitting"
          @click="submitForm"
        >
          保存模型
        </ElButton>
      </div>
    </template>
  </ElDrawer>
</template>

<style scoped>
.drawer-heading,
.section-heading h3 {
  margin: 0;
  color: var(--gateway-text);
}

.drawer-heading {
  font-size: 1.25rem;
}

.drawer-description,
.section-heading p {
  margin: 0.35rem 0 0;
  color: var(--gateway-muted);
  line-height: 1.5;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 1rem;
}

.price-preset-panel {
  display: grid;
  gap: .65rem;
  margin-bottom: 1rem;
  padding: .85rem;
  background: linear-gradient(135deg, #f6f9ff, #fbfdff);
  border: 1px solid #dfe8fa;
  border-radius: .7rem;
}

.price-preset-panel p { margin: .25rem 0 0; color: var(--gateway-muted); font-size: .8rem; line-height: 1.45; }
.price-preset-controls { display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; }
.price-preset-controls select { flex: 1 1 12rem; min-width: 0; height: 2rem; padding: 0 .5rem; border: 1px solid #d6deea; border-radius: .5rem; background: white; color: var(--gateway-text); }
.price-preset-panel > a { width: fit-content; color: #1d4ed8; font-size: .75rem; text-decoration: none; }

.model-type-checkboxes {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
}

.model-type-checkboxes :deep(.el-checkbox-button) {
  margin: 0;
}

.model-type-checkboxes :deep(.el-checkbox-button__inner) {
  border-radius: var(--el-border-radius-base);
}

.model-type-checkboxes :deep(.el-checkbox-button:not(:first-child) .el-checkbox-button__inner) {
  border-left: var(--el-border);
}

.model-type-checkboxes :deep(.el-checkbox-button.is-checked:not(:first-child) .el-checkbox-button__inner),
.model-type-checkboxes :deep(.el-checkbox-button.is-focus:not(:first-child) .el-checkbox-button__inner) {
  border-left-color: var(--el-checkbox-button-checked-border-color);
}

.model-type-checkboxes :deep(.el-checkbox-button.is-disabled:not(:first-child) .el-checkbox-button__inner) {
  border-left-color: var(--el-button-disabled-border-color, var(--el-border-color-light));
}

.switch-row,
.section-heading,
.drawer-actions {
  display: flex;
  gap: 1rem;
  align-items: center;
  justify-content: space-between;
}

.switch-row {
  margin-bottom: 1.5rem;
}

.switch-row label {
  display: flex;
  gap: 0.65rem;
  align-items: center;
  font-weight: 500;
}

.strategy-note,
.empty-note {
  color: var(--gateway-muted);
  font-size: 0.875rem;
}

.tier-section {
  padding-top: 1.25rem;
  border-top: 1px solid var(--gateway-border);
}

.tier-section {
  margin: 0.5rem 0 1.5rem;
}

.tier-row {
  margin-top: 0.75rem;
  padding: 0.75rem;
  background: #f8fafc;
  border: 1px solid var(--gateway-border);
  border-radius: 10px;
}

.tier-row__header {
  display: grid;
  grid-template-columns: minmax(7rem, 1fr) minmax(12rem, 16rem) auto;
  gap: 0.75rem;
  align-items: start;
  margin-bottom: 0.625rem;
}

.tier-row__title {
  display: flex;
  flex-direction: column;
  gap: 0.15rem;
  padding-top: 0.2rem;
}

.tier-row__title span {
  color: var(--gateway-muted);
  font-size: 0.75rem;
}

.tier-limit-field,
.tier-price-grid :deep(.el-form-item) {
  margin-bottom: 0;
}

.tier-limit-field :deep(.el-form-item__label),
.tier-price-grid :deep(.el-form-item__label) {
  height: auto;
  margin-bottom: 0.25rem;
  line-height: 1.25;
}

.tier-limit-field :deep(.el-input-number) {
  width: 100%;
}

.tier-limit-input {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 5.5rem;
  gap: 0.5rem;
  width: 100%;
}

.tier-limit-unit {
  min-width: 0;
  padding: 0 0.5rem;
  border: 1px solid var(--gateway-border);
  border-radius: 4px;
  background: var(--gateway-panel);
  color: var(--gateway-text);
}

.tier-limit-unit:focus {
  outline: none;
  border-color: var(--gateway-brand);
}

.tier-remove {
  margin-top: 1.25rem;
}

.tier-price-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.65rem 0.75rem;
}

.tier-unbounded {
  display: inline-flex;
  min-height: 32px;
  align-items: center;
  padding: 0 0.75rem;
  color: #475569;
  font-size: 0.8125rem;
  font-weight: 600;
  background: #eef2ff;
  border: 1px solid #c7d2fe;
  border-radius: 6px;
}

.empty-note {
  margin-top: 1rem;
  padding: 1rem;
  text-align: center;
  background: #f8fafc;
  border-radius: 10px;
}

.form-help {
  margin: 0.25rem 0 0;
  color: var(--gateway-muted);
  font-size: 0.75rem;
  line-height: 1.4;
}

.drawer-actions {
  justify-content: flex-end;
}

@media (max-width: 640px) {
  .form-grid {
    grid-template-columns: 1fr;
  }

  .tier-price-grid {
    grid-template-columns: 1fr;
  }

  .tier-row__header {
    grid-template-columns: minmax(0, 1fr) auto;
  }

  .tier-limit-field {
    grid-row: 2;
    grid-column: 1 / -1;
  }

  .tier-remove {
    grid-row: 1;
    grid-column: 2;
    margin-top: 0;
  }

  .section-heading {
    align-items: stretch;
    flex-direction: column;
  }

}
</style>
