import type { AdditionalModelRate, ProviderModelCreate } from '@/api/types'

type PriceFields = Pick<ProviderModelCreate,
  | 'long_context_input_price_per_million' | 'long_context_output_price_per_million'
  | 'long_context_cache_read_price_per_million' | 'long_context_cache_write_price_per_million'
  | 'long_context_cache_write_30m_price_per_million' | 'long_context_cache_write_12h_price_per_million'
  | 'long_context_peak_input_price_per_million' | 'long_context_peak_output_price_per_million'
  | 'long_context_peak_cache_read_price_per_million' | 'long_context_peak_cache_write_price_per_million'
  | 'long_context_peak_cache_write_30m_price_per_million' | 'long_context_peak_cache_write_12h_price_per_million'
  | 'long_context_off_peak_input_price_per_million' | 'long_context_off_peak_output_price_per_million'
  | 'long_context_off_peak_cache_read_price_per_million' | 'long_context_off_peak_cache_write_price_per_million'
  | 'long_context_off_peak_cache_write_30m_price_per_million' | 'long_context_off_peak_cache_write_12h_price_per_million'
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
  short_context_max_tokens?: number | null
  additional_rates?: AdditionalModelRate[]
  /** Older generation hidden only when the manual preset selector opts in. */
  deprecated?: boolean
}

export interface ProviderModelPricePresetGroup {
  provider: string
  deprecated: boolean
  label: string
  presets: ProviderModelPricePreset[]
}

export interface ProviderModelPriceVariant {
  id: string
  label: string
  prices: PriceFields
  additional_rates?: AdditionalModelRate[]
}

function rate(input: string, output: string, cacheRead: string | null = null): PriceFields {
  return {
    long_context_input_price_per_million: null, long_context_output_price_per_million: null,
    long_context_cache_read_price_per_million: null, long_context_cache_write_price_per_million: null,
    long_context_cache_write_30m_price_per_million: null, long_context_cache_write_12h_price_per_million: null,
    long_context_peak_input_price_per_million: null, long_context_peak_output_price_per_million: null,
    long_context_peak_cache_read_price_per_million: null, long_context_peak_cache_write_price_per_million: null,
    long_context_peak_cache_write_30m_price_per_million: null, long_context_peak_cache_write_12h_price_per_million: null,
    long_context_off_peak_input_price_per_million: null, long_context_off_peak_output_price_per_million: null,
    long_context_off_peak_cache_read_price_per_million: null, long_context_off_peak_cache_write_price_per_million: null,
    long_context_off_peak_cache_write_30m_price_per_million: null, long_context_off_peak_cache_write_12h_price_per_million: null,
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
  const modes: ProviderModelPriceVariant[] = []
  for (const variant of variants) {
    const id = variant.id.replace(/-(?:short|long)$/, '')
    if (modes.some(mode => mode.id === id)) continue
    const short = variants.find(value => value.id === `${id}-short`)
      ?? variants.find(value => value.id === id)
    if (!short) continue
    const long = variants.find(value => value.id === `${id}-long`)
    const prices = { ...short.prices }
    for (const key of [
      'input_price_per_million', 'output_price_per_million', 'cache_read_price_per_million',
      'cache_write_price_per_million', 'cache_write_30m_price_per_million',
      'cache_write_12h_price_per_million',
    ] as const) {
      prices[`long_context_${key}`] = long?.prices[key] ?? null
      prices[`long_context_peak_${key}`] = long?.prices[key] ?? null
      prices[`long_context_off_peak_${key}`] = long?.prices[key] ?? null
    }
    modes.push({ id, label: short.label.replace(/ · (?:短|长)上下文$/, ''), prices })
  }
  const standard = modes.find(mode => mode.id === 'standard') ?? modes[0]
  if (!standard) throw new Error(`OpenAI preset ${id} has no pricing modes`)
  return {
    ...preset(id, 'OpenAI', model, aliases, standard.prices, openai, note, modes),
    short_context_max_tokens: standard.prices.long_context_input_price_per_million != null ? 272000 : null,
  }
}

const openai = 'https://developers.openai.com/api/docs/pricing.md'
const claude = 'https://platform.claude.com/docs/en/about-claude/pricing'
const gemini = 'https://ai.google.dev/gemini-api/docs/pricing'
const deepseek = 'https://api-docs.deepseek.com/quick_start/pricing/'
const qwen = 'https://www.alibabacloud.com/help/en/model-studio/model-pricing'
const xai = 'https://docs.x.ai/developers/pricing'
const openAiPricingNote = '来自 OpenAI 官方定价表；价格单位为 USD / 百万 Token。长上下文指输入超过 272k Token。快速、超快速、Batch、Flex 为独立计价模式。部分型号另有后台任务折扣、区域处理费及 Private Inference 附加费；GPT-6.2 Astra/Sol 超快速表价优惠截至 2027-02-28。以上特殊计费不在预设费率内，请按供应商实际账单调整。'

function additionalRate(label: string, price: string, unit: AdditionalModelRate['unit'], modality: AdditionalModelRate['modality'], mode: AdditionalModelRate['mode'] = 'standard'): AdditionalModelRate {
  return { label, price, unit, modality, mode }
}

function multimodalPreset(name: string, rates: AdditionalModelRate[], input: string | null = null, output: string | null = null, cached: string | null = null): ProviderModelPricePreset {
  const values = rate(input ?? '0', output ?? '0', cached)
  for (const prefix of ['', 'peak_', 'off_peak_'] as const) {
    values[`${prefix}input_price_per_million`] = input
    values[`${prefix}output_price_per_million`] = output
  }
  return { ...preset(`openai-${name}`, 'OpenAI', name, [name], values, openai, '按报价列示的模态和单位计价；不同单位分别对比。'), additional_rates: rates }
}

type ClaudeRate = { input: string; output: string; cached: string; write5m: string; write1h: string }

function claudeVariant(
  id: string,
  label: string,
  short: ClaudeRate,
  long: ClaudeRate = short,
): ProviderModelPriceVariant {
  const prices = rate(short.input, short.output, short.cached)
  prices.cache_write_price_per_million = short.write5m
  prices.cache_write_30m_price_per_million = short.write5m
  prices.cache_write_12h_price_per_million = short.write1h
  for (const key of ['input', 'output', 'cache_read'] as const) {
    const field = `${key}_price_per_million` as const
    prices[`long_context_${field}`] = long[ key === 'cache_read' ? 'cached' : key ]
  }
  prices.long_context_cache_write_price_per_million = long.write5m
  prices.long_context_cache_write_30m_price_per_million = long.write5m
  prices.long_context_cache_write_12h_price_per_million = long.write1h
  const additional_rates = [
    additionalRate('5-minute cache write', short.write5m, 'million_tokens', 'text'),
    additionalRate('1-hour cache write', short.write1h, 'million_tokens', 'text'),
  ]
  if (long !== short) {
    additional_rates.push(
      additionalRate('Long prompt · 5-minute cache write', long.write5m, 'million_tokens', 'text'),
      additionalRate('Long prompt · 1-hour cache write', long.write1h, 'million_tokens', 'text'),
    )
  }
  return { id, label, prices, additional_rates }
}

function claudePreset(
  id: string,
  model: string,
  aliases: string[],
  variants: ProviderModelPriceVariant[],
  note: string,
  shortContextMaxTokens?: number,
): ProviderModelPricePreset {
  const standard = variants.find(variant => variant.id === 'standard') ?? variants[0]
  if (!standard) throw new Error(`Claude preset ${id} has no pricing variants`)
  return {
    ...preset(id, 'Anthropic Claude', model, aliases, standard.prices, claude, note, variants),
    ...(standard.additional_rates ? { additional_rates: standard.additional_rates } : {}),
    ...(shortContextMaxTokens == null ? {} : { short_context_max_tokens: shortContextMaxTokens }),
  }
}

function gemini4Preset(
  id: string,
  model: string,
  aliases: string[],
  standard: OpenAIPrice,
  batch: OpenAIPrice,
  priority: OpenAIPrice,
): ProviderModelPricePreset {
  const mode = (modeId: string, label: string, values: OpenAIPrice): ProviderModelPriceVariant => {
    const prices = openAiRates(values)
    for (const key of ['input', 'output', 'cache_read'] as const) {
      const field = `${key}_price_per_million` as const
      prices[`long_context_${field}`] = values[key === 'cache_read' ? 2 : key === 'output' ? 1 : 0] ?? null
    }
    return { id: modeId, label, prices }
  }
  const variants = [
    mode('standard', '标准', standard),
    mode('batch', 'Batch', batch),
    mode('flex', 'Flex', batch),
    mode('priority', 'Priority', priority),
  ]
  const standardPrices = variants[0]?.prices ?? openAiRates(standard)
  return preset(id, 'Google Gemini', model, aliases, standardPrices, gemini,
    'Google Gemini API 官方价格，USD / 百万 Token。1M 上下文范围内价格一致；缓存写入另计。', [
      ...variants,
    ])
}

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
  openAiPreset('openai-gpt-6-cyber', 'gpt-6-cyber', ['gpt-6-cyber'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['20', '100', '2', '25', '50']),
    openAiVariant('standard-long', '标准 · 长上下文', ['40', '150', '4', '50', '100']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5.6-cyber', 'gpt-5.6-cyber', ['gpt-5.6-cyber'], [
    openAiVariant('standard', '标准', ['12.5', '75', '1.25', '15.625', '31.25']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5.5-cyber-preview', 'gpt-5.5-cyber-preview', ['gpt-5.5-cyber-preview'], [
    openAiVariant('standard', '标准', ['12.5', '75', '1.25']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-rosalind', 'gpt-6-rosalind', ['gpt-6-rosalind'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['10', '50', '1', '12.5', '25']),
    openAiVariant('standard-long', '标准 · 长上下文', ['20', '75', '2', '25', '50']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-rosalind-research', 'gpt-rosalind-research', ['gpt-rosalind-research'], [
    openAiVariant('standard', '标准', ['5', '25', '0.5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-rosalind-discovery', 'gpt-rosalind-discovery', ['gpt-rosalind-discovery'], [
    openAiVariant('standard', '标准', ['5', '25', '0.5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6.2-astra-law', 'gpt-6.2-astra-law', ['gpt-6.2-astra-law'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['8', '40', '0.4', '10', '20']),
    openAiVariant('standard-long', '标准 · 长上下文', ['16', '60', '0.8', '20', '40']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-astra-law', 'gpt-6-astra-law', ['gpt-6-astra-law'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['10', '50', '1']),
    openAiVariant('standard-long', '标准 · 长上下文', ['20', '75', '2']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6.3-astra-healthcare', 'gpt-6.3-astra-healthcare', ['gpt-6.3-astra-healthcare'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['8', '40', '0.4', '10', '20']),
    openAiVariant('standard-long', '标准 · 长上下文', ['16', '60', '0.8', '20', '40']),
    openAiVariant('fast-short', '快速 · 短上下文', ['16', '80', '0.8']),
    openAiVariant('fast-long', '快速 · 长上下文', ['32', '120', '1.6']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6.2-astra-healthcare', 'gpt-6.2-astra-healthcare', ['gpt-6.2-astra-healthcare'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['8', '40', '0.4', '10', '20']),
    openAiVariant('standard-long', '标准 · 长上下文', ['16', '60', '0.8', '20', '40']),
    openAiVariant('fast-short', '快速 · 短上下文', ['16', '80', '0.8']),
    openAiVariant('fast-long', '快速 · 长上下文', ['32', '120', '1.6']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6.2-sol-healthcare', 'gpt-6.2-sol-healthcare', ['gpt-6.2-sol-healthcare'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['2', '10', '0.1', '2.5', '5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['4', '15', '0.2', '5', '10']),
    openAiVariant('fast-short', '快速 · 短上下文', ['4', '20', '0.2']),
    openAiVariant('fast-long', '快速 · 长上下文', ['8', '30', '0.4']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-astra-healthcare', 'gpt-6-astra-healthcare', ['gpt-6-astra-healthcare'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['10', '50', '1']),
    openAiVariant('standard-long', '标准 · 长上下文', ['20', '75', '2']),
    openAiVariant('fast-short', '快速 · 短上下文', ['20', '100', '2']),
    openAiVariant('fast-long', '快速 · 长上下文', ['40', '150', '4']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6.1-sol-healthcare', 'gpt-6.1-sol-healthcare', ['gpt-6.1-sol-healthcare'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['2', '10', '0.1']),
    openAiVariant('standard-long', '标准 · 长上下文', ['4', '15', '0.2']),
    openAiVariant('fast-short', '快速 · 短上下文', ['4', '20', '0.2']),
    openAiVariant('fast-long', '快速 · 长上下文', ['8', '30', '0.4']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6.1-terra-healthcare', 'gpt-6.1-terra-healthcare', ['gpt-6.1-terra-healthcare'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['1', '5', '0.05', '1.25', '2.5']),
    openAiVariant('standard-long', '标准 · 长上下文', ['2', '7.5', '0.1', '2.5', '5']),
    openAiVariant('fast-short', '快速 · 短上下文', ['2', '10', '0.1']),
    openAiVariant('fast-long', '快速 · 长上下文', ['4', '15', '0.2']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-6-luna-healthcare', 'gpt-6-luna-healthcare', ['gpt-6-luna-healthcare'], [
    openAiVariant('standard-short', '标准 · 短上下文', ['0.1', '0.5', '0.01', '0.125', '0.25']),
    openAiVariant('standard-long', '标准 · 长上下文', ['0.2', '0.75', '0.02', '0.25', '0.5']),
    openAiVariant('fast-short', '快速 · 短上下文', ['0.2', '1', '0.02']),
    openAiVariant('fast-long', '快速 · 长上下文', ['0.4', '1.5', '0.04']),
  ], openAiPricingNote),
  openAiPreset('openai-chat-latest', 'chat-latest', ['chat-latest'], [
    openAiVariant('standard', '标准', ['5', '30', '0.5']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5.3-codex', 'gpt-5.3-codex', ['gpt-5.3-codex'], [
    openAiVariant('standard', '标准', ['1.75', '14', '0.175']),
    openAiVariant('fast', '快速', ['3.50', '28', '0.350']),
  ], openAiPricingNote),
  openAiPreset('openai-gpt-5-search-api', 'gpt-5-search-api', ['gpt-5-search-api'], [
    openAiVariant('standard', '标准', ['1.25', '10', '0.125']),
  ], openAiPricingNote),
  openAiPreset('openai-text-embedding-3-small', 'text-embedding-3-small', ['text-embedding-3-small'], [
    openAiVariant('standard', '标准', ['0.02', '0']),
  ], openAiPricingNote),
  openAiPreset('openai-text-embedding-3-large', 'text-embedding-3-large', ['text-embedding-3-large'], [
    openAiVariant('standard', '标准', ['0.13', '0']),
  ], openAiPricingNote),
  openAiPreset('openai-text-embedding-ada-002', 'text-embedding-ada-002', ['text-embedding-ada-002'], [
    openAiVariant('standard', '标准', ['0.1', '0']),
  ], openAiPricingNote),
  openAiPreset('openai-omni-moderation-latest', 'omni-moderation-latest', ['omni-moderation-latest'], [
    openAiVariant('standard', '标准', ['0', '0']),
  ], openAiPricingNote),
  multimodalPreset('gpt-image-2.6-sunburst', [
    additionalRate('图像输入', '8', 'million_tokens', 'image', 'standard'),
    additionalRate('图像输出', '30', 'million_tokens', 'image', 'standard'),
    additionalRate('图像缓存输入', '2', 'million_tokens', 'image', 'standard'),
    additionalRate('文本输入', '5', 'million_tokens', 'text', 'standard'),
    additionalRate('文本缓存输入', '1.25', 'million_tokens', 'text', 'standard'),
    additionalRate('图像输入', '4.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像输出', '15.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像缓存输入', '1.0', 'million_tokens', 'image', 'batch'),
    additionalRate('文本输入', '2.5', 'million_tokens', 'text', 'batch'),
    additionalRate('文本缓存输入', '0.625', 'million_tokens', 'text', 'batch'),
  ], '5', null, '1.25'),
  multimodalPreset('gpt-image-2.6-flare', [
    additionalRate('图像输入', '8', 'million_tokens', 'image', 'standard'),
    additionalRate('图像输出', '30', 'million_tokens', 'image', 'standard'),
    additionalRate('图像缓存输入', '2', 'million_tokens', 'image', 'standard'),
    additionalRate('文本输入', '5', 'million_tokens', 'text', 'standard'),
    additionalRate('文本缓存输入', '1.25', 'million_tokens', 'text', 'standard'),
    additionalRate('图像输入', '4.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像输出', '15.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像缓存输入', '1.0', 'million_tokens', 'image', 'batch'),
    additionalRate('文本输入', '2.5', 'million_tokens', 'text', 'batch'),
    additionalRate('文本缓存输入', '0.625', 'million_tokens', 'text', 'batch'),
  ], '5', null, '1.25'),
  multimodalPreset('gpt-image-2.5-sunburst', [
    additionalRate('图像输入', '8', 'million_tokens', 'image', 'standard'),
    additionalRate('图像输出', '30', 'million_tokens', 'image', 'standard'),
    additionalRate('图像缓存输入', '2', 'million_tokens', 'image', 'standard'),
    additionalRate('文本输入', '5', 'million_tokens', 'text', 'standard'),
    additionalRate('文本缓存输入', '1.25', 'million_tokens', 'text', 'standard'),
    additionalRate('图像输入', '4.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像输出', '15.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像缓存输入', '1.0', 'million_tokens', 'image', 'batch'),
    additionalRate('文本输入', '2.5', 'million_tokens', 'text', 'batch'),
    additionalRate('文本缓存输入', '0.625', 'million_tokens', 'text', 'batch'),
  ], '5', null, '1.25'),
  multimodalPreset('gpt-image-2.5-flare', [
    additionalRate('图像输入', '8', 'million_tokens', 'image', 'standard'),
    additionalRate('图像输出', '30', 'million_tokens', 'image', 'standard'),
    additionalRate('图像缓存输入', '2', 'million_tokens', 'image', 'standard'),
    additionalRate('文本输入', '5', 'million_tokens', 'text', 'standard'),
    additionalRate('文本缓存输入', '1.25', 'million_tokens', 'text', 'standard'),
    additionalRate('图像输入', '4.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像输出', '15.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像缓存输入', '1.0', 'million_tokens', 'image', 'batch'),
    additionalRate('文本输入', '2.5', 'million_tokens', 'text', 'batch'),
    additionalRate('文本缓存输入', '0.625', 'million_tokens', 'text', 'batch'),
  ], '5', null, '1.25'),
  multimodalPreset('gpt-image-2', [
    additionalRate('图像输入', '8', 'million_tokens', 'image', 'standard'),
    additionalRate('图像输出', '30', 'million_tokens', 'image', 'standard'),
    additionalRate('图像缓存输入', '2', 'million_tokens', 'image', 'standard'),
    additionalRate('文本输入', '5', 'million_tokens', 'text', 'standard'),
    additionalRate('文本缓存输入', '1.25', 'million_tokens', 'text', 'standard'),
    additionalRate('图像输入', '4.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像输出', '15.0', 'million_tokens', 'image', 'batch'),
    additionalRate('图像缓存输入', '1.0', 'million_tokens', 'image', 'batch'),
    additionalRate('文本输入', '2.5', 'million_tokens', 'text', 'batch'),
    additionalRate('文本缓存输入', '0.625', 'million_tokens', 'text', 'batch'),
  ], '5', null, '1.25'),
  multimodalPreset('gpt-live-1.1', [additionalRate('活跃', '0.05', 'minute', 'audio'), additionalRate('待机', '0.02', 'minute', 'audio', 'standby')]),
  multimodalPreset('gpt-live-1', [additionalRate('活跃', '0.05', 'minute', 'audio'), additionalRate('待机', '0.02', 'minute', 'audio', 'standby')]),
  multimodalPreset('gpt-realtime-2.1', [
    additionalRate('音频输入', '32', 'million_tokens', 'audio'),
    additionalRate('音频输出', '64', 'million_tokens', 'audio'),
    additionalRate('音频缓存输入', '0.4', 'million_tokens', 'audio'),
    additionalRate('图像输入', '5', 'million_tokens', 'image'),
    additionalRate('图像缓存输入', '0.5', 'million_tokens', 'image'),
  ], '4', '24', '0.4'),
  multimodalPreset('gpt-realtime-2.1-mini', [
    additionalRate('音频输入', '10', 'million_tokens', 'audio'),
    additionalRate('音频输出', '20', 'million_tokens', 'audio'),
    additionalRate('音频缓存输入', '0.3', 'million_tokens', 'audio'),
    additionalRate('图像输入', '0.8', 'million_tokens', 'image'),
    additionalRate('图像缓存输入', '0.08', 'million_tokens', 'image'),
  ], '0.6', '2.4', '0.06'),
  multimodalPreset('gpt-realtime-2', [
    additionalRate('音频输入', '32', 'million_tokens', 'audio'),
    additionalRate('音频输出', '64', 'million_tokens', 'audio'),
    additionalRate('音频缓存输入', '0.4', 'million_tokens', 'audio'),
    additionalRate('图像输入', '5', 'million_tokens', 'image'),
    additionalRate('图像缓存输入', '0.5', 'million_tokens', 'image'),
  ], '4', '24', '0.4'),
  multimodalPreset('gpt-realtime-1.5', [
    additionalRate('音频输入', '32', 'million_tokens', 'audio'),
    additionalRate('音频输出', '64', 'million_tokens', 'audio'),
    additionalRate('音频缓存输入', '0.4', 'million_tokens', 'audio'),
    additionalRate('图像输入', '5', 'million_tokens', 'image'),
    additionalRate('图像缓存输入', '0.5', 'million_tokens', 'image'),
  ], '4', '16', '0.4'),
  multimodalPreset('gpt-realtime-mini', [
    additionalRate('音频输入', '10', 'million_tokens', 'audio'),
    additionalRate('音频输出', '20', 'million_tokens', 'audio'),
    additionalRate('音频缓存输入', '0.3', 'million_tokens', 'audio'),
    additionalRate('图像输入', '0.8', 'million_tokens', 'image'),
    additionalRate('图像缓存输入', '0.08', 'million_tokens', 'image'),
  ], '0.6', '2.4', '0.06'),
  multimodalPreset('gpt-realtime', [
    additionalRate('音频输入', '32', 'million_tokens', 'audio'),
    additionalRate('音频输出', '64', 'million_tokens', 'audio'),
    additionalRate('音频缓存输入', '0.4', 'million_tokens', 'audio'),
    additionalRate('图像输入', '5', 'million_tokens', 'image'),
    additionalRate('图像缓存输入', '0.5', 'million_tokens', 'image'),
  ], '4', '16', '0.4'),
  multimodalPreset('gpt-realtime-translate', [additionalRate('音频', '0.034', 'minute', 'audio')]),
  multimodalPreset('gpt-live-transcribe', [additionalRate('音频', '0.017', 'minute', 'audio')]),
  multimodalPreset('gpt-realtime-whisper', [additionalRate('音频', '0.017', 'minute', 'audio')]),
  multimodalPreset('gpt-transcribe', [additionalRate('音频', '0.0045', 'minute', 'audio')]),
  multimodalPreset('whisper-1', [additionalRate('音频', '0.006', 'minute', 'audio')]),
  multimodalPreset('gpt-4o-transcribe', [additionalRate('预估音频费用', '0.006', 'minute', 'audio')], '2.5', '10'),
  multimodalPreset('gpt-4o-mini-transcribe', [additionalRate('预估音频费用', '0.003', 'minute', 'audio')], '1.25', '5'),
  multimodalPreset('gpt-4o-transcribe-diarize', [additionalRate('预估音频费用', '0.006', 'minute', 'audio')], '2.5', '10'),
  multimodalPreset('gpt-audio-1.5', [additionalRate('音频输入', '32', 'million_tokens', 'audio'), additionalRate('音频输出', '64', 'million_tokens', 'audio')], '2.5', '10'),
  multimodalPreset('gpt-audio-mini', [additionalRate('音频输入', '10', 'million_tokens', 'audio'), additionalRate('音频输出', '20', 'million_tokens', 'audio')], '0.6', '2.4'),
  multimodalPreset('gpt-audio', [additionalRate('音频输入', '32', 'million_tokens', 'audio'), additionalRate('音频输出', '64', 'million_tokens', 'audio')], '2.5', '10'),
  multimodalPreset('gpt-4o-mini-tts', [additionalRate('音频输出', '12', 'million_tokens', 'audio')], '0.6'),
  multimodalPreset('tts-1', [additionalRate('文本输入', '15', 'million_characters', 'text')]),
  multimodalPreset('tts-1-hd', [additionalRate('文本输入', '30', 'million_characters', 'text')]),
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
    openAiVariant('flex-short', 'Flex · 短上下文', ['15', '90']),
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
  claudePreset('claude-fable-5-2', 'Claude Fable 5.2', ['claude-fable-5-2'], [
    claudeVariant('standard', '标准', { input: '8', output: '40', cached: '0.2', write5m: '10', write1h: '16' }),
    claudeVariant('fast', '快速', { input: '16', output: '80', cached: '0.4', write5m: '20', write1h: '32' }),
    claudeVariant('batch', 'Batch', { input: '4', output: '20', cached: '0.1', write5m: '5', write1h: '8' }),
  ], 'Claude API 官方价格，USD / 百万 Token。上下文窗口 1M，缓存写入分别为 5 分钟和 1 小时；快速模式及 Batch 价格单独列出。'),
  claudePreset('claude-fable-5-1', 'Claude Fable 5.1', ['claude-fable-5-1'], [
    claudeVariant('standard', '标准', { input: '10', output: '50', cached: '0.25', write5m: '12.5', write1h: '20' }),
    claudeVariant('batch', 'Batch', { input: '5', output: '25', cached: '0.125', write5m: '6.25', write1h: '10' }),
  ], 'Claude API 官方价格，USD / 百万 Token。缓存命中为基础输入价的 2.5%；上下文窗口 1M。'),
  claudePreset('claude-opus-5-5', 'Claude Opus 5.5', ['claude-opus-5-5'], [
    claudeVariant('standard', '标准', { input: '4', output: '20', cached: '0.2', write5m: '5', write1h: '8' }),
    claudeVariant('fast', '快速', { input: '8', output: '40', cached: '0.4', write5m: '10', write1h: '16' }),
    claudeVariant('batch', 'Batch', { input: '2', output: '10', cached: '0.1', write5m: '2.5', write1h: '4' }),
  ], 'Claude API 官方价格，USD / 百万 Token。上下文窗口 1M，缓存写入分别为 5 分钟和 1 小时；快速模式及 Batch 价格单独列出。'),
  claudePreset('claude-opus-5', 'Claude Opus 5', ['claude-opus-5'], [
    claudeVariant('standard', '标准', { input: '5', output: '25', cached: '0.5', write5m: '6.25', write1h: '10' }),
    claudeVariant('batch', 'Batch', { input: '2.5', output: '12.5', cached: '0.25', write5m: '3.125', write1h: '5' }),
  ], 'Claude API 官方价格，USD / 百万 Token。上下文窗口 1M。'),
  claudePreset('claude-opus-4-8', 'Claude Opus 4.8', ['claude-opus-4-8'], [
    claudeVariant('standard', '标准', { input: '5', output: '25', cached: '0.5', write5m: '6.25', write1h: '10' }),
    claudeVariant('batch', 'Batch', { input: '2.5', output: '12.5', cached: '0.25', write5m: '3.125', write1h: '5' }),
  ], 'Claude API 官方价格，USD / 百万 Token。上下文窗口 1M。'),
  claudePreset('claude-opus-4-7', 'Claude Opus 4.7', ['claude-opus-4-7', 'claude-opus-4-7-2026'], [
    claudeVariant('standard', '标准', { input: '5', output: '25', cached: '0.5', write5m: '6.25', write1h: '10' }),
    claudeVariant('batch', 'Batch', { input: '2.5', output: '12.5', cached: '0.25', write5m: '3.125', write1h: '5' }),
  ], 'Claude API 官方价格，USD / 百万 Token。上下文窗口 1M。'),
  claudePreset('claude-sonnet-5-5', 'Claude Sonnet 5.5', ['claude-sonnet-5-5'], [
    claudeVariant('standard', '标准', { input: '2', output: '10', cached: '0.1', write5m: '2.5', write1h: '4' }),
    claudeVariant('batch', 'Batch', { input: '1', output: '5', cached: '0.05', write5m: '1.25', write1h: '2' }),
  ], 'Claude API 官方价格，USD / 百万 Token。上下文窗口 1M，缓存写入分别为 5 分钟和 1 小时。'),
  claudePreset('claude-sonnet-5', 'Claude Sonnet 5', ['claude-sonnet-5'], [
    claudeVariant('standard', '标准', { input: '2', output: '10', cached: '0.2', write5m: '2.5', write1h: '4' }),
    claudeVariant('batch', 'Batch', { input: '1', output: '5', cached: '0.1', write5m: '1.25', write1h: '2' }),
  ], 'Claude API 官方价格，USD / 百万 Token。上下文窗口 1M。'),
  preset('claude-sonnet-4-6', 'Anthropic Claude', 'Claude Sonnet 4.6', ['claude-sonnet-4-6', 'claude-sonnet-4-6-2026'], rate('3', '15', '0.3'), claude),
  preset('claude-sonnet-4-5', 'Anthropic Claude', 'Claude Sonnet 4.5', ['claude-sonnet-4-5'], rate('3', '15', '0.3'), claude),
  claudePreset('claude-haiku-5-5', 'Claude Haiku 5.5', ['claude-haiku-5-5'], [
    claudeVariant('standard', '标准',
      { input: '0.1', output: '0.5', cached: '0.01', write5m: '0.125', write1h: '0.2' },
      { input: '0.5', output: '2.5', cached: '0.05', write5m: '0.625', write1h: '1' }),
    claudeVariant('batch', 'Batch',
      { input: '0.05', output: '0.25', cached: '0.005', write5m: '0.0625', write1h: '0.1' },
      { input: '0.25', output: '1.25', cached: '0.025', write5m: '0.3125', write1h: '0.5' }),
  ], 'Claude API 官方价格，USD / 百万 Token。提示词 ≤100k 时使用短上下文价，超过 100k 时整次请求使用长上下文价；缓存写入分别为 5 分钟和 1 小时。', 100000),
  preset('claude-haiku-4-5', 'Anthropic Claude', 'Claude Haiku 4.5', ['claude-haiku-4-5'], rate('1', '5', '0.1'), claude),
  gemini4Preset('gemini-4-carbon', 'Gemini 4 Carbon', ['gemini-4-carbon'], ['4', '20', '0.2'], ['2', '10', '0.1'], ['7.2', '36', '0.36']),
  gemini4Preset('gemini-4-neon', 'Gemini 4 Neon', ['gemini-4-neon'], ['3', '15', '0.15'], ['1.5', '7.5', '0.075'], ['5.4', '27', '0.27']),
  gemini4Preset('gemini-4-hydrogen', 'Gemini 4 Hydrogen', ['gemini-4-hydrogen'], ['1.5', '7.5', '0.075'], ['0.75', '3.75', '0.0375'], ['2.7', '13.5', '0.135']),
  preset('gemini-3-8-flash', 'Google Gemini', 'Gemini 3.8 Flash', ['gemini-3.8-flash'], rate('0.75', '3.75', '0.075'), gemini, 'Google 官方促销价适用于 2026-12-31 前；2027-01-01 起标准价为 $1.50 / $7.50 / $0.15（输入 / 输出 / 缓存读取），USD / 百万 Token。'),
  { ...preset('gemini-3-1-pro', 'Google Gemini', 'Gemini 3.1 Pro Preview', ['gemini-3.1-pro-preview', 'gemini-3.1-pro-preview-customtools'], {
    ...rate('2', '12', '0.2'), long_context_input_price_per_million: '4', long_context_output_price_per_million: '18', long_context_cache_read_price_per_million: '0.4',
  }, gemini, '标准价：输入 ≤ 200k Token 为短上下文，超过后使用长上下文价格；缓存存储费另计。'), short_context_max_tokens: 200000 },
  preset('gemini-3-5-flash-lite', 'Google Gemini', 'Gemini 3.5 Flash-Lite', ['gemini-3.5-flash-lite'], rate('0.3', '2.5', '0.03'), gemini),
  preset('gemini-3-flash', 'Google Gemini', 'Gemini 3 Flash Preview', ['gemini-3-flash-preview'], rate('0.5', '3', '0.05'), gemini),
  preset('qwen-4-max', 'Alibaba Qwen', 'Qwen4-Max', ['qwen4-max'], rate('1.5', '4.5'), qwen, '国际站美元标准价；批处理有单独折扣。'),
  preset('qwen-3-8-max', 'Alibaba Qwen', 'Qwen3.8-Max', ['qwen3.8-max', 'qwen3.8-max-0902'], rate('2', '6'), qwen, '国际站美元标准价；批处理有单独折扣。'),
  preset('qwen-3-7-max', 'Alibaba Qwen', 'Qwen3.7-Max', ['qwen3.7-max', 'qwen3.7-max-2026-05-20', 'qwen3.7-max-2026-06-08'], rate('2.5', '7.5'), qwen),
  { ...preset('xai-grok-4-7', 'xAI Grok', 'Grok 4.7', ['grok-4.7', 'grok-4.7-latest'], {
    ...rate('2', '6', '0.5'),
    long_context_input_price_per_million: '4',
    long_context_output_price_per_million: '12',
    long_context_cache_read_price_per_million: '1',
  }, 'https://docs.x.ai/developers/pricing', 'xAI 官方价格，USD / 百万 Token。提示词达到 200k Token 后整次请求使用长上下文价；上下文窗口 500k。'), short_context_max_tokens: 199999 },
  preset('xai-grok-4', 'xAI Grok', 'Grok 4', ['grok-4'], rate('2', '6'), xai),
]

const DEPRECATED_PRICE_PRESET_IDS = new Set([
  'openai-gpt-5.6-cyber', 'openai-gpt-5.5-cyber-preview',
  'openai-gpt-5.3-codex', 'openai-gpt-5-6-sol', 'openai-gpt-5-6-terra',
  'openai-gpt-5-6-luna', 'openai-gpt-5-5', 'openai-gpt-5-5-pro',
  'openai-gpt-5-4', 'openai-gpt-5-4-pro', 'openai-gpt-5-4-mini',
  'openai-gpt-5-4-nano', 'openai-gpt-5-2', 'openai-gpt-5-2-pro',
  'openai-gpt-5-1', 'openai-gpt-4-1', 'openai-gpt-4-1-mini',
  'openai-gpt-4o', 'openai-gpt-4o-mini', 'openai-gpt-image-2-5-sunburst',
  'openai-gpt-image-2-5-flare', 'openai-gpt-live-1', 'openai-gpt-realtime-2',
  'openai-gpt-realtime-1-5', 'openai-gpt-realtime-mini', 'openai-gpt-realtime',
  'openai-gpt-4o-transcribe', 'openai-gpt-4o-mini-transcribe',
  'openai-gpt-4o-transcribe-diarize', 'openai-gpt-audio-mini', 'openai-gpt-audio',
  'openai-gpt-4o-mini-tts', 'openai-gpt-transcribe', 'openai-whisper-1',
  'openai-gpt-realtime-translate', 'openai-gpt-live-transcribe',
  'openai-gpt-realtime-whisper', 'openai-tts-1', 'openai-tts-1-hd',
  'claude-fable-5-1', 'claude-opus-5', 'claude-opus-4-8', 'claude-opus-4-7',
  'claude-sonnet-5', 'claude-sonnet-4-6', 'claude-sonnet-4-5', 'claude-haiku-4-5',
  'gemini-3-8-flash', 'gemini-3-1-pro', 'gemini-3-5-flash-lite', 'gemini-3-flash',
  'qwen-3-8-max', 'qwen-3-7-max', 'xai-grok-4',
])

for (const item of PROVIDER_MODEL_PRICE_PRESETS) {
  item.deprecated = DEPRECATED_PRICE_PRESET_IDS.has(item.id)
}

export function groupProviderModelPricePresets(
  hideDeprecated = false,
  selectedPresetId = '',
): ProviderModelPricePresetGroup[] {
  const groups = new Map<string, ProviderModelPricePresetGroup>()
  for (const item of PROVIDER_MODEL_PRICE_PRESETS) {
    const deprecated = item.deprecated === true
    if (hideDeprecated && deprecated && item.id !== selectedPresetId) continue
    const key = `${item.provider}:${deprecated ? 'deprecated' : 'current'}`
    let group = groups.get(key)
    if (!group) {
      group = {
        provider: item.provider,
        deprecated,
        label: `${item.provider} · ${deprecated ? '过时模型' : '当前模型'}`,
        presets: [],
      }
      groups.set(key, group)
    }
    group.presets.push(item)
  }
  return [...groups.values()]
}

const DEPRECATED_MODEL_NAME_PREFIXES = [
  'gpt-4o', 'gpt-4.1', 'gpt-5.1', 'gpt-5.2', 'gpt-5.3', 'gpt-5.4', 'gpt-5.5', 'gpt-5.6',
  'gpt-image-2', 'gpt-realtime', 'gpt-audio', 'gpt-live', 'gpt-4o-transcribe',
  'claude-opus-4-', 'claude-sonnet-4-', 'claude-haiku-4-', 'claude-fable-5-1',
  'claude-opus-5', 'claude-sonnet-5', 'gemini-3-', 'gemini-3.', 'qwen3.', 'grok-4',
]

export function isDeprecatedModelName(name: string): boolean {
  const normalized = name.trim().toLowerCase()
  const preset = findProviderModelPricePreset(normalized)
  if (preset) return preset.deprecated === true
  return DEPRECATED_MODEL_NAME_PREFIXES.some(prefix => normalized.startsWith(prefix))
}

export function findProviderModelPricePreset(value: string): ProviderModelPricePreset | undefined {
  const modelName = value.toLowerCase().replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
  if (!modelName) return undefined
  return PROVIDER_MODEL_PRICE_PRESETS.flatMap(item => item.aliases.map(alias => ({
    item,
    alias: alias.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''),
  })))
    .filter(({ alias }) => modelName === alias || new RegExp(`^${alias}-\\d{4}-\\d{2}-\\d{2}$`).test(modelName))
    .sort((left, right) => right.alias.length - left.alias.length)[0]?.item
}

export const PROVIDER_MODEL_PRICE_PRESET_CHECKED_AT = '2026-12-14'

const astraAudioPreset = PROVIDER_MODEL_PRICE_PRESETS.find(item => item.id === 'openai-gpt-6-3-astra')
if (astraAudioPreset) astraAudioPreset.additional_rates = [additionalRate('音频理解输入', '8', 'million_tokens', 'audio'), additionalRate('音频理解缓存输入', '0.4', 'million_tokens', 'audio')]
