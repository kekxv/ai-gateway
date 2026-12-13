import type { ProviderModelCreate } from '@/api/types'

type PriceFields = Pick<ProviderModelCreate,
  | 'long_context_input_price_per_million' | 'long_context_output_price_per_million'
  | 'long_context_cache_read_price_per_million' | 'long_context_cache_write_price_per_million'
  | 'long_context_cache_write_30m_price_per_million' | 'long_context_cache_write_12h_price_per_million'
  | 'input_price_per_million' | 'output_price_per_million'
  | 'cache_read_price_per_million' | 'cache_write_price_per_million'
  | 'cache_write_30m_price_per_million' | 'cache_write_12h_price_per_million'
  | 'peak_input_price_per_million' | 'peak_output_price_per_million'
  | 'peak_cache_read_price_per_million' | 'peak_cache_write_price_per_million'
  | 'peak_cache_write_30m_price_per_million' | 'peak_cache_write_12h_price_per_million'
  | 'off_peak_input_price_per_million' | 'off_peak_output_price_per_million'
  | 'off_peak_cache_read_price_per_million' | 'off_peak_cache_write_price_per_million'
  | 'off_peak_cache_write_30m_price_per_million' | 'off_peak_cache_write_12h_price_per_million'
>

export interface ProviderModelPricePreset extends PriceFields {
  id: string
  provider: string
  model: string
  aliases: string[]
  source: string
  note?: string
  variants?: ProviderModelPriceVariant[]
}

export interface ProviderModelPriceVariant {
  id: string
  label: string
  prices: PriceFields
}

function rate(input: string, output: string, cacheRead: string | null = null): PriceFields {
  return {
    long_context_input_price_per_million: null, long_context_output_price_per_million: null,
    long_context_cache_read_price_per_million: null, long_context_cache_write_price_per_million: null,
    long_context_cache_write_30m_price_per_million: null, long_context_cache_write_12h_price_per_million: null,
    input_price_per_million: input, output_price_per_million: output,
    cache_read_price_per_million: cacheRead, cache_write_price_per_million: null,
    cache_write_30m_price_per_million: null, cache_write_12h_price_per_million: null,
    peak_input_price_per_million: input, peak_output_price_per_million: output,
    peak_cache_read_price_per_million: cacheRead, peak_cache_write_price_per_million: null,
    peak_cache_write_30m_price_per_million: null, peak_cache_write_12h_price_per_million: null,
    off_peak_input_price_per_million: input, off_peak_output_price_per_million: output,
    off_peak_cache_read_price_per_million: cacheRead, off_peak_cache_write_price_per_million: null,
    off_peak_cache_write_30m_price_per_million: null, off_peak_cache_write_12h_price_per_million: null,
  }
}

function preset(
  id: string, provider: string, model: string, aliases: string[], values: PriceFields,
  source: string, note?: string, variants?: ProviderModelPriceVariant[],
): ProviderModelPricePreset {
  return {
    id, provider, model, aliases, ...values, source,
    ...(note ? { note } : {}), ...(variants ? { variants } : {}),
  }
}

type OpenAIPrice = readonly [input: string, output: string, cachedInput?: string | null, cache30m?: string | null, cache12h?: string | null]
type OpenAIPriceVariant = ProviderModelPriceVariant

function openAiRates([input, output, cachedInput = null, cache30m = null, cache12h = null]: OpenAIPrice): PriceFields {
  const result = rate(input, output, cachedInput)
  result.cache_write_30m_price_per_million = cache30m
  result.cache_write_12h_price_per_million = cache12h
  result.peak_cache_write_30m_price_per_million = cache30m
  result.peak_cache_write_12h_price_per_million = cache12h
  result.off_peak_cache_write_30m_price_per_million = cache30m
  result.off_peak_cache_write_12h_price_per_million = cache12h
  return result
}

function openAiVariant(id: string, label: string, values: OpenAIPrice): OpenAIPriceVariant {
  return { id, label, prices: openAiRates(values) }
}

function openAiPreset(
  id: string, model: string, aliases: string[], variants: OpenAIPriceVariant[], note?: string,
): ProviderModelPricePreset {
  const standard = variants.find(variant => variant.id === 'standard-short') ?? variants[0]
  if (!standard) throw new Error(`OpenAI preset ${id} has no pricing variants`)
  const long = variants.find(variant => variant.id === 'standard-long')
  const values = { ...standard.prices }
  if (long) {
    for (const key of [
      'input_price_per_million', 'output_price_per_million', 'cache_read_price_per_million',
      'cache_write_price_per_million', 'cache_write_30m_price_per_million',
      'cache_write_12h_price_per_million',
    ] as const) values[`long_context_${key}`] = long.prices[key]
  }
  return preset(id, 'OpenAI', model, aliases, values, openai, note, variants)
}

const openai = 'https://developers.openai.com/api/docs/pricing.md'
const claude = 'https://docs.anthropic.com/en/docs/about-claude/pricing'
const gemini = 'https://ai.google.dev/gemini-api/docs/pricing'
const deepseek = 'https://api-docs.deepseek.com/quick_start/pricing/'
const qwen = 'https://www.alibabacloud.com/help/en/model-studio/model-pricing'
const xai = 'https://docs.x.ai/docs/models'
const openAiPricingNote = '来自 OpenAI 官方定价表；价格单位为 USD / 百万 Token。长上下文指输入超过 272k Token。快速、超快速、Batch、Flex 为独立计价模式。部分型号另有后台任务折扣、区域处理费及 Private Inference 附加费；GPT-6.2 Astra/Sol 超快速表价优惠截至 2027-02-28。以上特殊计费不在预设费率内，请按供应商实际账单调整。'

/** OpenAI official token rates, USD per million; source checked against caller-provided pricing data. */
export const PROVIDER_MODEL_PRICE_PRESETS: ProviderModelPricePreset[] = [
  preset('deepseek-v4-flash', 'DeepSeek', 'DeepSeek V4.1 Flash', ['deepseek-flash', 'deepseek-v4-flash', 'deepseek-v4-flash-1017', 'deepseek-v4-flash-vision-exp'], {
    ...rate('0.15', '0.6'), peak_input_price_per_million: '0.3', peak_output_price_per_million: '1.2',
    off_peak_input_price_per_million: '0.15', off_peak_output_price_per_million: '0.6',
    peak_cache_read_price_per_million: '0.006', off_peak_cache_read_price_per_million: '0.003',
    cache_read_price_per_million: '0.003',
  }, deepseek, '官方分别列出峰时与非峰时价格；缓存命中价格单独列示。'),
  preset('deepseek-v4-pro', 'DeepSeek', 'DeepSeek V4 Pro', ['deepseek-v4-pro', 'deepseek-v4-pro-0813'], {
    ...rate('0.66', '1.98'), peak_input_price_per_million: '1.32', peak_output_price_per_million: '3.96',
    off_peak_input_price_per_million: '0.66', off_peak_output_price_per_million: '1.98',
    peak_cache_read_price_per_million: '0.044', off_peak_cache_read_price_per_million: '0.022',
    cache_read_price_per_million: '0.022',
  }, deepseek, '官方分别列出峰时与非峰时价格；缓存命中价格单独列示。'),
  openAiPreset('openai-gpt-6-3-astra', 'GPT-6.3 Astra', ['gpt-6.3-astra'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['8', '40', '0.4', '10', '20']),
    openAiVariant('standard-long', '标准 · 长上下文', ['16', '60', '0.8', '20', '40']),
    openAiVariant('fast-short', '快速 · 短上下文', ['16', '80', '0.8', '20', '40']),
    openAiVariant('fast-long', '快速 · 长上下文', ['32', '120', '1.6', '40', '80']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['4', '20', '0.2', '5', '10']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['8', '30', '0.4', '10', '20']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-2-sol', 'GPT-6.2 Sol', ['gpt-6.2-sol'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['2', '10', '0.1', '2.5', '5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['4', '15', '0.2', '5', '10']),
    openAiVariant('fast-short', '快速 · 短上下文', ['4', '20', '0.2', '5', '10']),
    openAiVariant('fast-long', '快速 · 长上下文', ['8', '30', '0.4', '10', '20']),
    openAiVariant('ultrafast-short', '超快速 · 短上下文', ['6', '30', '0.3', '7.5', '15']),
    openAiVariant('ultrafast-long', '超快速 · 长上下文', ['12', '45', '0.6', '15', '30']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['1', '5', '0.05', '1.25', '2.5']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['2', '7.5', '0.1', '2.5', '5']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['1', '5', '0.1', '1.25', '2.5']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['2', '7.5', '0.2', '2.5', '5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-1-terra', 'GPT-6.1 Terra', ['gpt-6.1-terra'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['1', '5', '0.05', '1.25', '2.5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['2', '7.5', '0.1', '2.5', '5']),
    openAiVariant('fast-short', '快速 · 短上下文', ['2', '10', '0.1', '2.5', '5']),
    openAiVariant('fast-long', '快速 · 长上下文', ['4', '15', '0.2', '5', '10']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['0.5', '2.5', '0.025', '0.625', '1.25']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['1', '3.75', '0.05', '1.25', '2.5']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['0.5', '2.5', '0.025', '0.625', '1.25']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['1', '3.75', '0.05', '1.25', '2.5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-luna', 'GPT-6 Luna', ['gpt-6-luna'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['0.1', '0.5', '0.01', '0.125', '0.25']),
    openAiVariant('standard-long', '标准 · 长上下文', ['0.2', '0.75', '0.02', '0.25', '0.5']),
    openAiVariant('fast-short', '快速 · 短上下文', ['0.2', '1', '0.02', '0.25', '0.5']),
    openAiVariant('fast-long', '快速 · 长上下文', ['0.4', '1.5', '0.04', '0.5', '1']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['0.05', '0.25', '0.005', '0.0625', '0.125']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['0.1', '0.375', '0.01', '0.125', '0.25']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['0.05', '0.25', '0.005', '0.0625', '0.125']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['0.1', '0.375', '0.01', '0.125', '0.25']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-2-astra', 'GPT-6.2 Astra', ['gpt-6.2-astra'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['8', '40', '0.4', '10', '20']),
    openAiVariant('standard-long', '标准 · 长上下文', ['16', '60', '0.8', '20', '40']),
    openAiVariant('fast-short', '快速 · 短上下文', ['16', '80', '0.8', '20', '40']),
    openAiVariant('fast-long', '快速 · 长上下文', ['32', '120', '1.6', '40', '80']),
    openAiVariant('ultrafast-short', '超快速 · 短上下文', ['24', '120', '1.2', '30', '60']),
    openAiVariant('ultrafast-long', '超快速 · 长上下文', ['48', '180', '2.4', '60', '120']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['4', '20', '0.2', '5', '10']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['8', '30', '0.4', '10', '20']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-astra', 'GPT-6 Astra', ['gpt-6-astra'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['10', '50', '1', '12.5', '25']),
    openAiVariant('standard-long', '标准 · 长上下文', ['20', '75', '2', '25', '50']),
    openAiVariant('fast-short', '快速 · 短上下文', ['20', '100', '2', '25', '50']),
    openAiVariant('fast-long', '快速 · 长上下文', ['40', '150', '4', '50', '100']),
    openAiVariant('ultrafast-short', '超快速 · 短上下文', ['60', '300', '6', '75', '150']),
    openAiVariant('ultrafast-long', '超快速 · 长上下文', ['120', '450', '12', '150', '300']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['5', '25', '0.5', '6.25', '12.5']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['10', '37.5', '1', '12.5', '25']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['5', '25', '0.5', '6.25', '12.5']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['10', '37.5', '1', '12.5', '25']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-1-sol', 'GPT-6.1 Sol', ['gpt-6.1-sol'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['2', '10', '0.1', '2.5', '5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['4', '15', '0.2', '5', '10']),
    openAiVariant('fast-short', '快速 · 短上下文', ['4', '20', '0.2', '5', '10']),
    openAiVariant('fast-long', '快速 · 长上下文', ['8', '30', '0.4', '10', '20']),
    openAiVariant('ultrafast-short', '超快速 · 短上下文', ['12', '60', '0.6', '15', '30']),
    openAiVariant('ultrafast-long', '超快速 · 长上下文', ['24', '90', '1.2', '30', '60']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['1', '5', '0.05', '1.25', '2.5']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['2', '7.5', '0.1', '2.5', '5']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['1', '5', '0.05', '1.25', '2.5']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['2', '7.5', '0.1', '2.5', '5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-sol', 'GPT-6 Sol', ['gpt-6-sol'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['2', '10', '0.2', '2.5', '5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['4', '15', '0.4', '5', '10']),
    openAiVariant('fast-short', '快速 · 短上下文', ['4', '20', '0.4', '5', '10']),
    openAiVariant('fast-long', '快速 · 长上下文', ['8', '30', '0.8', '10', '20']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['1', '5', '0.1', '1.25', '2.5']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['2', '7.5', '0.2', '2.5', '5']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['1', '5', '0.1', '1.25', '2.5']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['2', '7.5', '0.2', '2.5', '5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-6-sol', 'GPT-5.6 Sol', ['gpt-5.6-sol'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['5', '30', '0.5', '6.25', '12.5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['10', '45', '1', '12.5', '25']),
    openAiVariant('fast-short', '快速 · 短上下文', ['10', '60', '1', '12.5', '25']),
    openAiVariant('fast-long', '快速 · 长上下文', ['20', '90', '2', '25', '50']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['2.5', '15', '0.25', '3.125', '6.25']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['5', '22.5', '0.5', '6.25', '12.5']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['2.5', '15', '0.25', '3.125', '6.25']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['5', '22.5', '0.5', '6.25', '12.5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-6-terra', 'GPT-5.6 Terra', ['gpt-5.6-terra'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['2', '12', '0.2', '2.5', '5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['4', '18', '0.4', '5', '10']),
    openAiVariant('fast-short', '快速 · 短上下文', ['4', '24', '0.4', '5', '10']),
    openAiVariant('fast-long', '快速 · 长上下文', ['8', '36', '0.8', '10', '20']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['1', '6', '0.1', '1.25', '2.5']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['2', '9', '0.2', '2.5', '5']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['1', '6', '0.1', '1.25', '2.5']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['2', '9', '0.2', '2.5', '5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-6-luna', 'GPT-5.6 Luna', ['gpt-5.6-luna'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['0.2', '1.2', '0.02', '0.25', '0.5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['0.4', '1.8', '0.04', '0.5', '1']),
    openAiVariant('fast-short', '快速 · 短上下文', ['0.4', '2.4', '0.04', '0.5', '1']),
    openAiVariant('fast-long', '快速 · 长上下文', ['0.8', '3.6', '0.08', '1', '2']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['0.1', '0.6', '0.01', '0.125', '0.25']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['0.2', '0.9', '0.02', '0.25', '0.5']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['0.1', '0.6', '0.01', '0.125', '0.25']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['0.2', '0.9', '0.02', '0.25', '0.5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-5', 'GPT-5.5', ['gpt-5.5'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['5', '30', '0.5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['10', '45', '1']),
    openAiVariant('fast-short', '快速 · 短上下文', ['12.5', '75', '1.25']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['2.5', '15', '0.25']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['5', '22.5', '0.5']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['2.5', '15', '0.25']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['5', '22.5', '0.5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-5-pro', 'GPT-5.5 Pro', ['gpt-5.5-pro'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['30', '180']),
    openAiVariant('standard-long', '标准 · 长上下文', ['60', '270']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['15', '90']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-4', 'GPT-5.4', ['gpt-5.4'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['2.5', '15', '0.25']),
    openAiVariant('standard-long', '标准 · 长上下文', ['5', '22.5', '0.5']),
    openAiVariant('fast-short', '快速 · 短上下文', ['5', '30', '0.5']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['1.25', '7.5', '0.13']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['2.5', '11.25', '0.25']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['1.25', '7.5', '0.13']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['2.5', '11.25', '0.25']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-4-pro', 'GPT-5.4 Pro', ['gpt-5.4-pro'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['30', '180']),
    openAiVariant('standard-long', '标准 · 长上下文', ['60', '270']),
    openAiVariant('batch-short', 'Batch · 短上下文', ['15', '90']),
    openAiVariant('batch-long', 'Batch · 长上下文', ['30', '135']),
    openAiVariant('flex-short', 'Flex · 短上下文', ['15', '90']),
    openAiVariant('flex-long', 'Flex · 长上下文', ['30', '135']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-4-mini', 'GPT-5.4 mini', ['gpt-5.4-mini'], [
    openAiVariant('standard', '标准', ['0.75', '4.5', '0.075']),
    openAiVariant('fast', '快速', ['1.5', '9', '0.15']),
    openAiVariant('batch', 'Batch', ['0.375', '2.25', '0.0375']),
    openAiVariant('flex', 'Flex', ['0.375', '2.25', '0.0375']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-4-nano', 'GPT-5.4 nano', ['gpt-5.4-nano'], [
    openAiVariant('standard', '标准', ['0.2', '1.25', '0.02']),
    openAiVariant('batch', 'Batch', ['0.1', '0.625', '0.01']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-2', 'GPT-5.2', ['gpt-5.2'], [
    openAiVariant('standard', '标准', ['1.75', '14', '0.175']),
    openAiVariant('fast', '快速', ['3.5', '28', '0.35']),
    openAiVariant('batch', 'Batch', ['0.875', '7', '0.0875']),
    openAiVariant('flex', 'Flex', ['0.875', '7', '0.0875']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-2-pro', 'GPT-5.2 Pro', ['gpt-5.2-pro'], [
    openAiVariant('standard', '标准', ['21', '168']),
    openAiVariant('batch', 'Batch', ['10.5', '84']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-1', 'GPT-5.1', ['gpt-5.1'], [
    openAiVariant('standard', '标准', ['1.25', '10', '0.125']),
    openAiVariant('fast', '快速', ['2.5', '20', '0.25']),
    openAiVariant('batch', 'Batch', ['0.625', '5', '0.0625']),
    openAiVariant('flex', 'Flex', ['0.625', '5', '0.0625']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-4-1', 'GPT-4.1', ['gpt-4.1'], [
    openAiVariant('standard', '标准', ['2', '8', '0.5']),
    openAiVariant('fast', '快速', ['3.5', '14', '0.875']),
    openAiVariant('batch', 'Batch', ['1', '4']),
    openAiVariant('flex', 'Flex', ['1', '4']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-4-1-mini', 'GPT-4.1 mini', ['gpt-4.1-mini'], [
    openAiVariant('standard', '标准', ['0.4', '1.6', '0.1']),
    openAiVariant('fast', '快速', ['0.7', '2.8', '0.175']),
    openAiVariant('batch', 'Batch', ['0.2', '0.8']),
    openAiVariant('flex', 'Flex', ['0.2', '0.8']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-4o', 'GPT-4o', ['gpt-4o'], [
    openAiVariant('standard', '标准', ['2.5', '10', '1.25']),
    openAiVariant('fast', '快速', ['4.25', '17', '2.125']),
    openAiVariant('batch', 'Batch', ['1.25', '5']),
    openAiVariant('flex', 'Flex', ['1.25', '5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-4o-mini', 'GPT-4o mini', ['gpt-4o-mini'], [
    openAiVariant('standard', '标准', ['0.15', '0.6', '0.075']),
    openAiVariant('fast', '快速', ['0.25', '1', '0.125']),
    openAiVariant('batch', 'Batch', ['0.075', '0.3']),
  ], openAiPricingNote),
  preset('claude-opus-4-7', 'Anthropic Claude', 'Claude Opus 4.7', ['claude-opus-4-7', 'claude-opus-4-7-2026'], rate('5', '25', '0.5'), claude),
  preset('claude-sonnet-4-6', 'Anthropic Claude', 'Claude Sonnet 4.6', ['claude-sonnet-4-6', 'claude-sonnet-4-6-2026'], rate('3', '15', '0.3'), claude),
  preset('claude-sonnet-4-5', 'Anthropic Claude', 'Claude Sonnet 4.5', ['claude-sonnet-4-5'], rate('3', '15', '0.3'), claude),
  preset('claude-haiku-4-5', 'Anthropic Claude', 'Claude Haiku 4.5', ['claude-haiku-4-5'], rate('1', '5', '0.1'), claude),
  preset('gemini-3-8-flash', 'Google Gemini', 'Gemini 3.8 Flash', ['gemini-3.8-flash'], rate('1.5', '7.5', '0.15'), gemini, '按 2027-01-01 起标准价；2026-12-31 前官方有促销价。'),
  preset('gemini-3-1-pro', 'Google Gemini', 'Gemini 3.1 Pro Preview', ['gemini-3.1-pro-preview', 'gemini-3.1-pro-preview-customtools'], rate('2', '12', '0.2'), gemini, '标准价按输入提示不超过 200k Token；长提示采用更高阶价。'),
  preset('gemini-3-5-flash-lite', 'Google Gemini', 'Gemini 3.5 Flash-Lite', ['gemini-3.5-flash-lite'], rate('0.3', '2.5', '0.03'), gemini),
  preset('gemini-3-flash', 'Google Gemini', 'Gemini 3 Flash Preview', ['gemini-3-flash-preview'], rate('0.5', '3', '0.05'), gemini),
  preset('qwen-4-max', 'Alibaba Qwen', 'Qwen4-Max', ['qwen4-max'], rate('1.5', '4.5'), qwen, '国际站美元标准价；批处理有单独折扣。'),
  preset('qwen-3-8-max', 'Alibaba Qwen', 'Qwen3.8-Max', ['qwen3.8-max', 'qwen3.8-max-0902'], rate('2', '6'), qwen, '国际站美元标准价；批处理有单独折扣。'),
  preset('qwen-3-7-max', 'Alibaba Qwen', 'Qwen3.7-Max', ['qwen3.7-max', 'qwen3.7-max-2026-05-20', 'qwen3.7-max-2026-06-08'], rate('2.5', '7.5'), qwen),
  preset('xai-grok-4', 'xAI Grok', 'Grok 4', ['grok-4'], rate('2', '6'), xai),
]

export const PROVIDER_MODEL_PRICE_PRESET_CHECKED_AT = '2026-12-13'
