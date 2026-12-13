import type { ProviderModelCreate } from '@/api/types'

type PriceFields = Pick<ProviderModelCreate,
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
}

function rate(input: string, output: string, cacheRead: string | null = null): PriceFields {
  return {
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
  source: string, note?: string,
): ProviderModelPricePreset {
  return { id, provider, model, aliases, ...values, source, ...(note ? { note } : {}) }
}

const openai = 'https://developers.openai.com/api/docs/pricing.md'
const claude = 'https://docs.anthropic.com/en/docs/about-claude/pricing'
const gemini = 'https://ai.google.dev/gemini-api/docs/pricing'
const deepseek = 'https://api-docs.deepseek.com/quick_start/pricing/'
const qwen = 'https://www.alibabacloud.com/help/en/model-studio/model-pricing'
const xai = 'https://docs.x.ai/docs/models'
const openaiGpt63Astra = 'https://openrouter.ai/openai/gpt-6.3-astra'

/** Official list prices in USD per million tokens; checked 2026-12-13. */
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
  preset('openai-gpt-6-3-astra', 'OpenAI', 'GPT-6.3 Astra', ['gpt-6.3-astra'], rate('8', '40', '0.4'), openaiGpt63Astra, 'API ID：gpt-6.3-astra；OpenRouter 列价为输入 $8、缓存输入 $0.40、输出 $40 / 百万 Token。'),
  preset('openai-gpt-5-5', 'OpenAI', 'GPT-5.5', ['gpt-5.5'], rate('5', '30', '0.5'), openai),
  preset('openai-gpt-5-4', 'OpenAI', 'GPT-5.4', ['gpt-5.4'], rate('2.5', '15', '0.25'), openai),
  preset('openai-gpt-5-4-mini', 'OpenAI', 'GPT-5.4 mini', ['gpt-5.4-mini'], rate('0.75', '4.5', '0.075'), openai),
  preset('openai-gpt-5-4-nano', 'OpenAI', 'GPT-5.4 nano', ['gpt-5.4-nano'], rate('0.2', '1.25', '0.02'), openai),
  preset('openai-gpt-5-2', 'OpenAI', 'GPT-5.2', ['gpt-5.2'], rate('1.75', '14', '0.175'), openai),
  preset('openai-gpt-5-1', 'OpenAI', 'GPT-5.1', ['gpt-5.1'], rate('1.25', '10', '0.125'), openai),
  preset('openai-gpt-4-1', 'OpenAI', 'GPT-4.1', ['gpt-4.1'], rate('2', '8', '0.5'), openai),
  preset('openai-gpt-4-1-mini', 'OpenAI', 'GPT-4.1 mini', ['gpt-4.1-mini'], rate('0.4', '1.6', '0.1'), openai),
  preset('openai-gpt-4o', 'OpenAI', 'GPT-4o', ['gpt-4o'], rate('2.5', '10', '1.25'), openai),
  preset('openai-gpt-4o-mini', 'OpenAI', 'GPT-4o mini', ['gpt-4o-mini'], rate('0.15', '0.6', '0.075'), openai),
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
