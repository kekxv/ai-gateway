<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { ElButton, ElEmpty } from 'element-plus'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-empty.css'

import { listModels, listModelRoutes } from '@/api/models'
import { listProviderModels, listProviders } from '@/api/providers'
import type { ModelResponse, ModelRouteResponse, ProviderModel, ProviderResponse } from '@/api/types'
import PageHeader from '@/components/common/PageHeader.vue'
import { multiplyDecimals } from '@/utils/decimal'

const metrics = [
  ['input', 'input_price_per_million', '输入'],
  ['output', 'output_price_per_million', '输出'],
  ['cacheRead', 'cache_read_price_per_million', '缓存读取'],
  ['cacheWrite', 'cache_write_price_per_million', '缓存写入'],
  ['cacheWrite30m', 'cache_write_30m_price_per_million', '30 分钟缓存写入'],
  ['cacheWrite12h', 'cache_write_12h_price_per_million', '12 小时缓存写入'],
] as const
type Metric = typeof metrics[number][0]
type Prices = Record<Metric, string>
type Pricing = Pick<ProviderModel, typeof metrics[number][1]>
interface ComparisonRow { key: string; modelId: number; name: string; type: string; tier: string; provider: string; unit: string; prices: Prices }
const models = ref<ModelResponse[]>([])
const routes = ref<ModelRouteResponse[]>([])
const providers = ref<ProviderResponse[]>([])
const providerModels = ref<ProviderModel[]>([])
const selectedIds = ref<number[]>([])
const loading = ref(true)
const error = ref('')
let controller: AbortController | undefined
let generation = 0
let initialized = false
const selectedModels = computed(() => models.value.filter(model => selectedIds.value.includes(model.id)))
const providerById = computed(() => new Map(providers.value.map(provider => [provider.id, provider])))
const providerModelById = computed(() => new Map(providerModels.value.map(model => [model.id, model])))

function availableRoutes(modelId: number): ModelRouteResponse[] {
  return routes.value.filter(route => {
    const provider = providerById.value.get(route.provider_id)
    return route.model_id === modelId && route.enabled && route.weight > 0 && provider?.enabled === true && provider.protocols.some(protocol => protocol.enabled)
  })
}
function normalize(value: string): string {
  return multiplyDecimals(value).replace(/0+$/, '').replace(/\.$/, '') || '0'
}
function range(values: string[]): string {
  if (!values.length) return '未配置'
  const sorted = [...values].map(value => multiplyDecimals(value)).sort((a, b) => {
    const left = BigInt(a.replace('.', ''))
    const right = BigInt(b.replace('.', ''))
    return left < right ? -1 : left > right ? 1 : 0
  })
  const first = normalize(sorted[0] ?? '0')
  const last = normalize(sorted.at(-1) ?? '0')
  return first === last ? first : `${first} – ${last}`
}
function internalFor(route: ModelRouteResponse): ProviderModel | undefined {
  const item = route.provider_model_id == null ? undefined : providerModelById.value.get(route.provider_model_id)
  return item?.provider_id === route.provider_id ? item : undefined
}
function publicPrices(source: Partial<Pricing>, model: ModelResponse): Prices {
  const modelRoutes = availableRoutes(model.id)
  const factors = modelRoutes.map(route => providerById.value.get(route.provider_id)?.public_multiplier ?? '1')
  const price = (value: string) => range((factors.length ? factors : ['1']).map(factor => multiplyDecimals(value, model.price_multiplier, factor)))
  return Object.fromEntries(metrics.map(([key, field]) => {
    const value = source[field] ?? (key === 'cacheWrite30m' ? multiplyDecimals(source.input_price_per_million ?? '0', '1.25') : key === 'cacheWrite12h' ? multiplyDecimals(source.input_price_per_million ?? '0', '2.5') : '0')
    return [key, price(value)]
  })) as Prices
}
function rowsForModel(model: ModelResponse): ComparisonRow[] {
  const publicRow = (suffix: string, tier: string, source: Partial<Pricing>, type: string): ComparisonRow => ({
    key: `${String(model.id)}-${suffix}`, modelId: model.id, name: model.display_name, type, tier, provider: '适用供应商售价区间', unit: '货币', prices: publicPrices(source, model),
  })
  const rows = [publicRow('base', 'Model 基础价格', model, '公共价格')]
  for (const tier of model.price_tiers ?? []) rows.push(publicRow(`tier-${String(tier.id)}`, tier.max_input_tokens == null ? '不限长度' : `输入 ≤ ${String(tier.max_input_tokens)} Tokens`, tier, '公共价格 · 分段'))
  const days = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
  for (const rule of model.time_price_rules ?? []) {
    const label = `${rule.weekdays.map(day => days[day]).join('、')} ${rule.start_time}–${rule.end_time}${rule.effective_at ? ` · ${rule.effective_at} 起` : ''}`
    rows.push(publicRow(`time-${String(rule.id)}`, label, rule, '公共价格 · 时段规则'))
  }
  for (const route of availableRoutes(model.id)) {
    const internal = internalFor(route)
    rows.push({
      key: `${String(model.id)}-internal-${String(route.id)}`, modelId: model.id, name: model.display_name, type: '供应商内部价格', tier: '内部基础价格', provider: providerById.value.get(route.provider_id)?.name ?? '未知供应商', unit: internal?.pricing_unit === 'points' ? '积分' : '货币',
      prices: Object.fromEntries(metrics.map(([key, field]) => [key, internal?.[field] == null ? '未配置' : normalize(internal[field])])) as Prices,
    })
  }
  return rows
}
const rows = computed(() => selectedModels.value.flatMap(rowsForModel))
const availableProviderCount = computed(() => new Set(selectedModels.value.flatMap(model => availableRoutes(model.id).map(route => route.provider_id))).size)
const costRanges = computed(() => {
  const groups = new Map<string, { input: string[]; output: string[] }>()
  for (const model of selectedModels.value) for (const route of availableRoutes(model.id)) {
    const item = internalFor(route)
    if (!item) continue
    const unit = item.pricing_unit === 'points' ? '积分' : '货币'
    const group = groups.get(unit) ?? { input: [], output: [] }
    if (item.input_price_per_million != null) group.input.push(item.input_price_per_million)
    if (item.output_price_per_million != null) group.output.push(item.output_price_per_million)
    groups.set(unit, group)
  }
  return [...groups.entries()].map(([unit, values]) => `${unit}：输入 ${range(values.input)} / 输出 ${range(values.output)}`).join('；') || '未配置'
})
async function load(): Promise<void> {
  controller?.abort()
  const current = new AbortController()
  controller = current
  const requestGeneration = ++generation
  loading.value = true
  error.value = ''
  try {
    const [loadedModels, loadedRoutes, loadedProviders] = await Promise.all([listModels(current.signal), listModelRoutes({}, current.signal), listProviders(current.signal)])
    const loadedProviderModels = (await Promise.all(loadedProviders.map(provider => listProviderModels(provider.id, current.signal)))).flat()
    if (current.signal.aborted || requestGeneration !== generation) return
    models.value = loadedModels
    routes.value = loadedRoutes
    providers.value = loadedProviders
    providerModels.value = loadedProviderModels
    selectedIds.value = initialized ? selectedIds.value.filter(id => loadedModels.some(model => model.id === id)) : loadedModels.slice(0, 2).map(model => model.id)
    initialized = true
  } catch (cause) {
    if (!current.signal.aborted && requestGeneration === generation) error.value = cause instanceof Error ? cause.message : '价格对比数据加载失败'
  } finally { if (requestGeneration === generation) loading.value = false }
}
function toggleModel(modelId: number): void {
  selectedIds.value = selectedIds.value.includes(modelId) ? selectedIds.value.filter(id => id !== modelId) : [...selectedIds.value, modelId]
}
onMounted(() => { void load() })
onBeforeUnmount(() => { generation += 1; controller?.abort() })
</script>

<template>
  <div class="comparison-page">
    <PageHeader title="模型价格对比" description="比较公共模型售价和供应商内部价格，每百万 Token 计价。公共售价计入模型与供应商对外倍率；积分单独展示。" />
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status" aria-label="正在加载价格对比">正在加载价格…</p>
    <section class="selector" aria-label="选择要比较的模型">
      <h2>选择公共模型</h2>
      <label v-for="model in models" :key="model.id" class="model-option">
        <input type="checkbox" :checked="selectedIds.includes(model.id)" :aria-label="`选择模型 ${model.display_name}`" @change="toggleModel(model.id)">
        <span>{{ model.display_name }}</span><small>{{ model.category ?? 'custom' }} · {{ model.canonical_name }}</small>
      </label>
      <p v-if="models.length === 0 && !loading">暂无可比较的公共模型。</p>
    </section>
    <section class="comparison" aria-label="价格比较结果">
      <h2>比较结果</h2>
      <div data-test="comparison-summary"><p>已选 {{ selectedModels.length }} 个模型 · 可用供应商 {{ availableProviderCount }} 家</p><p>内部成本区间：{{ costRanges }}</p></div>
      <p>公共价格由公共模型、分段和时段规则配置；内部价格来自关联供应商模型。内部未配置时不推算成本。</p>
      <div v-if="rows.length" class="table-wrap" tabindex="0" aria-label="可横向滚动的价格比较表">
        <table aria-label="模型公共价格与供应商内部价格比较">
          <caption>各模型公共售价区间与供应商内部价格 · 每百万 Token</caption>
          <thead><tr><th scope="col">模型</th><th scope="col">价格类型</th><th scope="col">分段 / 时段</th><th scope="col">供应商</th><th scope="col">单位</th><th v-for="[key, , label] in metrics" :key="key" scope="col">{{ label }}</th></tr></thead>
          <tbody><tr v-for="row in rows" :key="row.key" :data-test="`comparison-row-${row.key}`"><th scope="row">{{ row.name }}</th><td>{{ row.type }}</td><td>{{ row.tier }}</td><td>{{ row.provider }}</td><td>{{ row.unit }}</td><td v-for="[key] in metrics" :key="key" :data-price="key">{{ row.prices[key] }}</td></tr></tbody>
        </table>
      </div>
      <ElEmpty v-else-if="!loading" description="请选择一个或多个公共模型以查看价格对比" />
    </section>
    <ElButton data-test="comparison-refresh" :loading="loading" @click="load">刷新价格</ElButton>
  </div>
</template>

<style scoped>
.comparison-page { display: grid; gap: 1.25rem; }
.selector, .comparison { display: grid; gap: .75rem; padding: 1rem; border: 1px solid var(--gateway-border); border-radius: .8rem; background: var(--gateway-surface, white); }
h2 { margin: 0; font-size: 1rem; }
.model-option { display: flex; flex-wrap: wrap; gap: .6rem; align-items: center; }
.model-option small, .comparison p { color: var(--gateway-muted); }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: .875rem; }
caption { padding: .6rem; text-align: left; }
th, td { padding: .65rem; text-align: left; border: 1px solid var(--gateway-border); white-space: nowrap; }
thead { background: var(--gateway-bg); }
</style>
