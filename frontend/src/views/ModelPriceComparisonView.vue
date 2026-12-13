<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { BarChart, LineChart } from 'echarts/charts'
import { AriaComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { use } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import type { EChartsOption } from 'echarts'
import { Close, Refresh, Search } from '@element-plus/icons-vue'
import { ElButton, ElEmpty, ElIcon, ElInput, ElRadioButton, ElRadioGroup } from 'element-plus'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-empty.css'
import 'element-plus/theme-chalk/el-input.css'
import 'element-plus/theme-chalk/el-radio-button.css'
import 'element-plus/theme-chalk/el-radio-group.css'
import VChart from 'vue-echarts'
import { listProviderModels, listProviders } from '@/api/providers'
import type { ProviderModel, ProviderResponse } from '@/api/types'
import PageHeader from '@/components/common/PageHeader.vue'
import { multiplyDecimals } from '@/utils/decimal'

use([AriaComponent, BarChart, CanvasRenderer, GridComponent, LegendComponent, LineChart, TooltipComponent])

const metrics = [
  ['input', 'input_price_per_million', '输入'],
  ['output', 'output_price_per_million', '输出'],
  ['cacheRead', 'cache_read_price_per_million', '缓存读取'],
  ['cacheWrite', 'cache_write_price_per_million', '缓存写入'],
  ['cacheWrite30m', 'cache_write_30m_price_per_million', '30 分钟缓存写入'],
  ['cacheWrite12h', 'cache_write_12h_price_per_million', '12 小时缓存写入'],
] as const
const periodMetrics = [
  ...metrics.map(([key, field, label]) => ({ key, field, label, period: 'standard', title: '标准' })),
  ...metrics.map(([key, field, label]) => ({ key: `peak-${key}`, field: `peak_${field}` as const, label, period: 'peak', title: '高峰' })),
  ...metrics.map(([key, field, label]) => ({ key: `off-peak-${key}`, field: `off_peak_${field}` as const, label, period: 'off_peak', title: '低峰' })),
  ...metrics.map(([key, field, label]) => ({ key: `long-${key}`, field: `long_context_${field}` as const, label, period: 'long', title: '长上下文' })),
  ...metrics.map(([key, field, label]) => ({ key: `long-peak-${key}`, field: `long_context_peak_${field}` as const, label, period: 'long-peak', title: '长上下文高峰' })),
  ...metrics.map(([key, field, label]) => ({ key: `long-off-peak-${key}`, field: `long_context_off_peak_${field}` as const, label, period: 'long-off-peak', title: '长上下文低峰' })),
]
const providers = ref<ProviderResponse[]>([])
const providerModels = ref<ProviderModel[]>([])
const selectedIds = ref<number[]>([])
const search = ref('')
const providerFilter = ref('all')
const unitFilter = ref('all')
const pricingFilter = ref('all')
const chartType = ref<'bar' | 'line'>('bar')
const chartContext = ref<'short' | 'long'>('short')
const chartPeriod = ref<'standard' | 'peak' | 'off_peak'>('standard')
const loading = ref(true)
const error = ref('')
let controller: AbortController | undefined
let generation = 0
let initialized = false

const providerById = computed(() => new Map(providers.value.map(provider => [provider.id, provider])))
function providerName(model: ProviderModel): string {
  return providerById.value.get(model.provider_id)?.name ?? `供应商 ${String(model.provider_id)}`
}
function hasBasePrices(model: ProviderModel): boolean {
  return model.input_price_per_million != null && model.output_price_per_million != null
}
function unitLabel(unit: ProviderModel['pricing_unit']): string { return unit === 'points' ? '积分' : '货币' }
function normalize(value: string): string {
  return multiplyDecimals(value).replace(/0+$/, '').replace(/\.$/, '') || '0'
}
function effectiveMultiplier(model: ProviderModel): string {
  const providerMultiplier = providerById.value.get(model.provider_id)?.cost_multiplier ?? 1
  return normalize(multiplyDecimals(String(providerMultiplier), String(model.pricing_multiplier)))
}
function effectivePrice(model: ProviderModel, field: keyof ProviderModel): string | null {
  const value = model[field]
  if (typeof value !== 'string') return null
  const providerMultiplier = providerById.value.get(model.provider_id)?.cost_multiplier ?? 1
  return multiplyDecimals(value, String(providerMultiplier), String(model.pricing_multiplier))
}
function price(model: ProviderModel, field: keyof ProviderModel): string {
  const value = effectivePrice(model, field)
  return value == null ? '未配置' : normalize(value)
}
function effectiveRange(models: ProviderModel[], field: keyof ProviderModel): string {
  return priceRange(models.flatMap(model => { const value = effectivePrice(model, field); return value == null ? [] : [value] }))
}
function priceRange(values: string[]): string {
  if (!values.length) return '未配置'
  const sorted = values.map(value => multiplyDecimals(value)).sort((a, b) => {
    const left = BigInt(a.replace('.', ''))
    const right = BigInt(b.replace('.', ''))
    return left < right ? -1 : left > right ? 1 : 0
  })
  const first = normalize(sorted[0] ?? '0')
  const last = normalize(sorted.at(-1) ?? '0')
  return first === last ? first : `${first} – ${last}`
}
const filteredModels = computed(() => {
  const query = search.value.trim().toLocaleLowerCase('zh-CN')
  return providerModels.value.filter(model => {
    if (providerFilter.value !== 'all' && String(model.provider_id) !== providerFilter.value) return false
    if (unitFilter.value !== 'all' && model.pricing_unit !== unitFilter.value) return false
    if (pricingFilter.value === 'configured' && !hasBasePrices(model)) return false
    if (pricingFilter.value === 'missing' && hasBasePrices(model)) return false
    return [model.upstream_name, model.display_name ?? '', providerName(model)]
      .some(value => value.toLocaleLowerCase('zh-CN').includes(query))
  })
})
const selectedModels = computed(() => {
  const byId = new Map(providerModels.value.map(model => [model.id, model]))
  return selectedIds.value.flatMap(id => { const model = byId.get(id); return model ? [model] : [] })
})
const comparedProviderCount = computed(() => new Set(selectedModels.value.map(model => model.provider_id)).size)
const costGroups = computed(() => (['money', 'points'] as const).flatMap(unit => {
  const models = selectedModels.value.filter(model => model.pricing_unit === unit)
  if (!models.length) return []
  return [{ unit, label: unitLabel(unit), models,
    input: effectiveRange(models, 'input_price_per_million'),
    output: effectiveRange(models, 'output_price_per_million'),
    peakInput: effectiveRange(models, 'peak_input_price_per_million'),
    peakOutput: effectiveRange(models, 'peak_output_price_per_million'),
    offPeakInput: effectiveRange(models, 'off_peak_input_price_per_million'),
    offPeakOutput: effectiveRange(models, 'off_peak_output_price_per_million'),
    longInput: effectiveRange(models, 'long_context_input_price_per_million'),
    longOutput: effectiveRange(models, 'long_context_output_price_per_million'),
  }]
}))
const additionalGroups = computed(() => {
  const groups = new Map<string, { label: string; rows: { model: ProviderModel; price: string }[] }>()
  for (const model of selectedModels.value) for (const rate of model.additional_rates ?? []) {
    const key = JSON.stringify([model.pricing_unit, rate.unit, rate.modality, rate.mode, rate.label])
    const unit = { million_tokens: '百万 Token', minute: '分钟', million_characters: '百万字符', call: '次调用', image: '张图像' }[rate.unit]
    const group = groups.get(key) ?? { label: `${unitLabel(model.pricing_unit)} / ${unit} · ${rate.modality} · ${rate.mode} · ${rate.label}`, rows: [] }
    const multiplier = providerById.value.get(model.provider_id)?.cost_multiplier ?? 1
    group.rows.push({ model, price: normalize(multiplyDecimals(rate.price, String(multiplier), String(model.pricing_multiplier))) })
    groups.set(key, group)
  }
  return [...groups.entries()].map(([key, group]) => ({ key, ...group }))
})
function chartPrice(model: ProviderModel, baseField: string): string | null {
  const period = chartPeriod.value === 'standard' ? '' : `${chartPeriod.value}_`
  const prefixes = chartContext.value === 'long' ? [`long_context_${period}`, 'long_context_', period, ''] : [period, '']
  for (const prefix of prefixes) {
    const value = effectivePrice(model, `${prefix}${baseField}` as keyof ProviderModel)
    if (value !== null) return value
  }
  return null
}
function chartOption(models: ProviderModel[]): EChartsOption {
  const compared = models.map(model => ({
    label: `${model.upstream_name} · ${providerName(model)}`,
    input: chartPrice(model, 'input_price_per_million'),
    output: chartPrice(model, 'output_price_per_million'),
  }))
  return {
    aria: { enabled: true, decal: { show: true } },
    grid: { left: 52, right: 20, top: 40, bottom: 64 },
    legend: { top: 2 },
    tooltip: { trigger: 'axis' },
    xAxis: { type: 'category', data: compared.map(item => item.label), axisLabel: { rotate: 25, hideOverlap: true } },
    yAxis: { type: 'value', name: models[0]?.pricing_unit === 'points' ? '积分 / 百万 Token' : '价格 / 百万 Token', min: 0 },
    series: [
      { name: '输入', type: chartType.value, data: compared.map(item => item.input == null ? null : Number(item.input)), smooth: chartType.value === 'line' },
      { name: '输出', type: chartType.value, data: compared.map(item => item.output == null ? null : Number(item.output)), smooth: chartType.value === 'line' },
    ],
  }
}
function toggleModel(id: number): void {
  selectedIds.value = selectedIds.value.includes(id) ? selectedIds.value.filter(item => item !== id) : [...selectedIds.value, id]
}
function selectFiltered(): void {
  selectedIds.value = [...new Set([...selectedIds.value, ...filteredModels.value.map(model => model.id)])]
}
function resetFilters(): void {
  search.value = ''; providerFilter.value = 'all'; unitFilter.value = 'all'; pricingFilter.value = 'all'
}
async function load(): Promise<void> {
  controller?.abort()
  const current = new AbortController()
  controller = current
  const requestGeneration = ++generation
  loading.value = true
  error.value = ''
  try {
    const loadedProviders = await listProviders(current.signal)
    const loadedModels = (await Promise.all(loadedProviders.map(provider => listProviderModels(provider.id, current.signal)))).flat()
    if (current.signal.aborted || requestGeneration !== generation) return
    providers.value = loadedProviders
    providerModels.value = loadedModels
    selectedIds.value = initialized
      ? selectedIds.value.filter(id => loadedModels.some(model => model.id === id))
      : loadedModels.slice(0, 2).map(model => model.id)
    initialized = true
  } catch (cause) {
    if (!current.signal.aborted && requestGeneration === generation) error.value = cause instanceof Error ? cause.message : '供应商模型加载失败'
  } finally { if (requestGeneration === generation) loading.value = false }
}
onMounted(() => { void load() })
onBeforeUnmount(() => { generation += 1; controller?.abort() })
</script>

<template>
  <div class="comparison-page">
    <PageHeader title="供应商成本对比" description="选择上游模型，比较不同供应商的配置价格。每百万 Token 计价，货币和积分分别展示。">
      <template #actions><ElButton data-test="comparison-refresh" :loading="loading" @click="load"><ElIcon><Refresh /></ElIcon>刷新价格</ElButton></template>
    </PageHeader>
    <p v-if="error" class="error-banner" role="alert">{{ error }}</p>
    <div class="comparison-workspace" :aria-busy="loading">
      <section class="selector" aria-label="选择供应商模型">
        <div class="section-heading"><div><h2>供应商模型</h2><p>按名称、供应商与计价单位筛选</p></div><span class="count-badge">{{ providerModels.length }}</span></div>
        <ElInput v-model="search" clearable data-test="comparison-search" aria-label="搜索供应商模型" placeholder="搜索上游模型、内部名称或供应商"><template #prefix><ElIcon><Search /></ElIcon></template></ElInput>
        <div class="filters">
          <select v-model="providerFilter" data-test="comparison-provider-filter" aria-label="按供应商筛选"><option value="all">全部供应商</option><option v-for="provider in providers" :key="provider.id" :value="String(provider.id)">{{ provider.name }}{{ provider.enabled ? '' : ' · 已停用' }}</option></select>
          <select v-model="unitFilter" data-test="comparison-unit-filter" aria-label="按计价单位筛选"><option value="all">全部计价单位</option><option value="money">货币</option><option value="points">积分</option></select>
          <select v-model="pricingFilter" data-test="comparison-pricing-filter" aria-label="按价格配置筛选"><option value="all">全部价格状态</option><option value="configured">基础价格已配置</option><option value="missing">基础价格未完整配置</option></select>
          <button class="text-button" data-test="comparison-reset-filters" @click="resetFilters">重置筛选</button>
        </div>
        <div class="selector-meta"><span>匹配 {{ filteredModels.length }} 个</span><button class="text-button" data-test="comparison-select-filtered" :disabled="loading || !filteredModels.length" @click="selectFiltered">选择筛选结果</button></div>
        <div v-if="loading" class="selector-empty" role="status" aria-label="正在加载价格对比">正在加载供应商模型…</div>
        <div v-else class="model-options">
          <label v-for="model in filteredModels" :key="model.id" class="model-option" :class="{ selected: selectedIds.includes(model.id) }">
            <input type="checkbox" :checked="selectedIds.includes(model.id)" :data-test="`select-provider-model-${model.id}`" :aria-label="`选择供应商模型 ${providerName(model)} ${model.upstream_name}`" @change="toggleModel(model.id)">
            <div class="option-content"><strong>{{ model.display_name || model.upstream_name }}</strong><code>{{ model.upstream_name }}</code><span class="option-provider">{{ providerName(model) }}<small v-if="!providerById.get(model.provider_id)?.enabled">已停用</small></span></div>
            <span class="unit-chip" :class="{ points: model.pricing_unit === 'points' }">{{ unitLabel(model.pricing_unit) }}</span>
          </label>
          <p v-if="!filteredModels.length" class="selector-empty">{{ providerModels.length ? '没有匹配的供应商模型' : '暂无供应商模型，请先在供应商管理中添加或同步' }}</p>
        </div>
        <div class="selector-footer">已选 {{ selectedModels.length }} 个 · 切换筛选保留选择</div>
      </section>
      <section class="comparison" aria-label="价格比较结果">
        <div class="section-heading"><div><h2>成本对比</h2><p>直接读取供应商模型配置，未配置的项目单独标记</p></div><button class="text-button" data-test="comparison-clear" :disabled="loading || !selectedModels.length" @click="selectedIds = []">清空选择</button></div>
        <div class="selected-models" aria-label="已选择的供应商模型">
          <button v-for="model in selectedModels" :key="model.id" class="selected-chip" :data-test="`remove-provider-model-${model.id}`" :aria-label="`移除 ${providerName(model)} ${model.upstream_name}`" @click="toggleModel(model.id)"><span>{{ providerName(model) }} · {{ model.upstream_name }}</span><ElIcon><Close /></ElIcon></button>
        </div>
        <div v-if="selectedModels.length" class="comparison-summary" data-test="comparison-summary">
          <div class="summary-count"><strong>{{ selectedModels.length }}</strong><span>个供应商模型 · {{ comparedProviderCount }} 家供应商</span></div>
          <div v-for="group in costGroups" :key="group.unit" class="summary-range"><span class="unit-chip" :class="{ points: group.unit === 'points' }">{{ group.label }}</span><span>短上下文 <b>{{ group.input }} / {{ group.output }}</b></span><span>长上下文 <b>{{ group.longInput }} / {{ group.longOutput }}</b></span><span>高峰 <b>{{ group.peakInput }} / {{ group.peakOutput }}</b></span><span>低峰 <b>{{ group.offPeakInput }} / {{ group.offPeakOutput }}</b></span></div>
        </div>
        <div v-for="group in costGroups" :key="group.unit" class="cost-group">
          <div class="table-heading"><h3>{{ group.label }}价格</h3><span>{{ group.models.length }} 个模型 · 每百万 Token</span></div>
          <div class="chart-controls" :aria-label="`${group.label}图表设置`">
            <ElRadioGroup v-model="chartType" size="small" aria-label="价格图表类型" data-test="price-chart-type"><ElRadioButton value="bar">柱状图</ElRadioButton><ElRadioButton value="line">折线图</ElRadioButton></ElRadioGroup>
            <ElRadioGroup v-model="chartContext" size="small" aria-label="上下文价格档位" data-test="price-chart-context"><ElRadioButton value="short">短上下文</ElRadioButton><ElRadioButton value="long">长上下文</ElRadioButton></ElRadioGroup>
            <ElRadioGroup v-model="chartPeriod" size="small" aria-label="价格时段" data-test="price-chart-period"><ElRadioButton value="standard">标准</ElRadioButton><ElRadioButton value="peak">高峰</ElRadioButton><ElRadioButton value="off_peak">低峰</ElRadioButton></ElRadioGroup>
          </div>
          <VChart class="price-chart" :option="chartOption(group.models)" autoresize aria-label="供应商模型价格图表" />
          <div class="table-wrap" tabindex="0" :aria-label="`${group.label}价格比较表，可横向滚动`">
            <table :aria-label="`供应商模型${group.label}价格比较`">
              <thead><tr><th scope="col">上游模型 / 供应商 · 倍率</th><th v-for="column in periodMetrics" :key="column.key" :data-period="column.period" scope="col">{{ column.title }} {{ column.label }}</th></tr></thead>
              <tbody><tr v-for="model in group.models" :key="model.id" :data-test="`comparison-provider-model-${model.id}`"><th scope="row"><strong>{{ model.upstream_name }}</strong><span>{{ providerName(model) }}<small>{{ providerById.get(model.provider_id)?.cost_multiplier ?? 1 }} × {{ model.pricing_multiplier ?? 1 }} = {{ effectiveMultiplier(model) }}×</small><small v-if="!providerById.get(model.provider_id)?.enabled" class="disabled-badge">已停用</small></span></th><td v-for="column in periodMetrics" :key="column.key" :data-price="column.key" :class="{ missing: effectivePrice(model, column.field) == null }">{{ price(model, column.field) }}</td></tr></tbody>
            </table>
          </div>
        </div>
        <div v-for="group in additionalGroups" :key="group.key" class="cost-group" data-test="additional-rate-comparison"><div class="table-heading"><h3>{{ group.label }}</h3></div><div class="table-wrap" tabindex="0" :aria-label="group.label"><table><thead><tr><th scope="col">供应商 / 上游模型</th><th scope="col">综合倍率后单价</th></tr></thead><tbody><tr v-for="row in group.rows" :key="row.model.id"><th scope="row">{{ providerName(row.model) }} / {{ row.model.upstream_name }}</th><td>{{ row.price }}</td></tr></tbody></table></div></div>
        <ElEmpty v-if="!loading && !selectedModels.length" description="选择供应商模型开始对比" />
        <p v-if="selectedModels.length" class="comparison-note">有效价格 = 原始费率 × 供应商倍率 × 供应商模型倍率；0 表示免费，“未配置”表示暂无报价。长上下文费率按供应商阈值使用，峰/低峰时段以对应上游约定为准。</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.comparison-page { display: grid; grid-template-columns: minmax(0, 1fr); min-width: 0; max-width: 100%; gap: 1.1rem; }
.comparison-workspace { display: grid; grid-template-columns: 330px minmax(0, 1fr); gap: 1.1rem; align-items: start; }
.comparison-workspace, .cost-group { min-width: 0; max-width: 100%; }
.comparison { grid-template-columns: minmax(0, 1fr); }
.chart-controls { display: flex; flex-wrap: wrap; gap: .6rem; margin-bottom: .7rem; }
.price-chart { width: 100%; min-width: 0; height: 300px; }
.selector, .comparison { display: grid; gap: 1rem; min-width: 0; padding: 1.1rem; border: 1px solid #e2e8f0; border-radius: 1rem; background: white; box-shadow: 0 4px 20px #0f172a05; }
.selector { gap: .8rem; }
.section-heading { display: flex; align-items: center; justify-content: space-between; gap: .75rem; }
h2 { margin: 0; color: #172033; font-size: 1rem; letter-spacing: -.02em; }
.section-heading p { margin: .35rem 0 0; color: #64748b; font-size: .76rem; line-height: 1.6; }
.count-badge { padding: .25rem .55rem; color: #1d4ed8; font-size: .78rem; font-weight: 650; background: #eff6ff; border-radius: 7px; }
.filters { display: grid; grid-template-columns: 1fr 1fr; gap: .5rem; }
.filters select { min-width: 0; width: 100%; height: 2.1rem; padding: 0 .45rem; color: #475569; font-size: .76rem; background: #fff; border: 1px solid #dbe3ed; border-radius: .45rem; }
.text-button { flex-shrink: 0; padding: .2rem 0; color: #1d4ed8; font: inherit; font-size: .76rem; background: transparent; border: 0; cursor: pointer; }
.text-button:disabled { color: #94a3b8; cursor: default; }
.selector-meta { display: flex; justify-content: space-between; align-items: center; color: #64748b; font-size: .75rem; }
.model-options { display: grid; align-content: start; gap: .5rem; max-height: 495px; overflow-y: auto; scrollbar-gutter: stable; }
.model-option { display: flex; gap: .6rem; align-items: flex-start; min-width: 0; padding: .7rem .65rem; background: #fff; border: 1px solid #e8edf4; border-radius: .65rem; cursor: pointer; }
.model-option.selected { background: #f5f9ff; border-color: #bfdbfe; }
.model-option input { flex-shrink: 0; width: 1rem; height: 1rem; margin: .1rem 0 0; accent-color: #2563eb; }
.option-content { display: grid; flex: 1; gap: .25rem; min-width: 0; }
.option-content strong { color: #1e293b; font-size: .8rem; font-weight: 600; overflow-wrap: anywhere; }
.option-content code { color: #64748b; font-size: .68rem; overflow-wrap: anywhere; }
.option-provider { display: flex; gap: .4rem; color: #64748b; font-size: .7rem; }
.option-provider small { color: #9a6700; }
.unit-chip { display: inline-flex; flex-shrink: 0; align-items: center; padding: .2rem .4rem; color: #1e40af; font-size: .65rem; font-weight: 600; background: #eff6ff; border-radius: 5px; }
.unit-chip.points { color: #92400e; background: #fffbeb; }
.selector-empty { padding: 1rem .5rem; color: #64748b; font-size: .8rem; line-height: 1.6; }
.selector-footer { padding-top: .7rem; color: #64748b; font-size: .72rem; border-top: 1px solid #edf1f6; }
.selected-models { display: flex; flex-wrap: wrap; gap: .4rem; max-height: 110px; overflow: auto; }
.selected-models:empty { display: none; }
.selected-chip { display: inline-flex; gap: .35rem; align-items: center; max-width: 100%; padding: .35rem .5rem; color: #1d4ed8; font: inherit; font-size: .7rem; background: #eff6ff; border: 1px solid #dbeafe; border-radius: 6px; cursor: pointer; }
.selected-chip span { min-width: 0; overflow-wrap: anywhere; }
.selected-chip .el-icon { flex-shrink: 0; }
.comparison-summary { display: flex; flex-wrap: wrap; gap: .8rem 1.3rem; align-items: center; padding: .9rem 1rem; background: #f8fafc; border: 1px solid #e8edf4; border-radius: .7rem; }
.summary-count { display: grid; gap: .2rem; }
.summary-count strong { color: #172033; font-size: 1.3rem; }
.summary-count span { color: #64748b; font-size: .7rem; }
.summary-range { display: flex; gap: .65rem; flex-wrap: wrap; align-items: center; color: #64748b; font-size: .73rem; }
.summary-range b { color: #1e293b; font-variant-numeric: tabular-nums; }
.table-heading { display: flex; justify-content: space-between; align-items: center; gap: .5rem; margin: .15rem 0 .6rem; }
.table-heading h3 { margin: 0; color: #334155; font-size: .8rem; }
.table-heading > span { color: #64748b; font-size: .7rem; }
.table-wrap { min-width: 0; max-width: 100%; overflow: auto; max-height: 560px; border: 1px solid #e7edf5; border-radius: .7rem; }
table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: .75rem; }
th, td { padding: .75rem .7rem; text-align: left; border-bottom: 1px solid #edf1f6; white-space: nowrap; }
thead th { position: sticky; top: 0; color: #64748b; font-size: .68rem; font-weight: 600; background: #f8fafc; }
tbody tr:hover { background: #f8fbff; }
tbody tr:last-child th, tbody tr:last-child td { border-bottom: 0; }
tbody th { min-width: 180px; max-width: 245px; white-space: normal; overflow-wrap: anywhere; }
tbody th > strong { display: block; color: #172033; font-size: .78rem; }
tbody th > span { display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; margin-top: .35rem; color: #64748b; font-size: .7rem; font-weight: 400; }
td { color: #172033; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-variant-numeric: tabular-nums; }
td.missing { color: #94a3b8; font-family: inherit; font-size: .7rem; }
.disabled-badge { padding: .1rem .3rem; color: #92400e; font-size: .62rem; background: #fffbeb; border-radius: 4px; }
.comparison-note { margin: 0; color: #64748b; font-size: .72rem; line-height: 1.7; }
.error-banner { margin: 0; padding: .8rem 1rem; color: #b91c1c; background: #fef2f2; border: 1px solid #fecaca; border-radius: .7rem; }
@media (max-width: 1100px) { .comparison-workspace { grid-template-columns: 280px minmax(0, 1fr); gap: .8rem; } .selector, .comparison { padding: .85rem; } }
@media (max-width: 760px) { .comparison-workspace { grid-template-columns: minmax(0, 1fr); } .model-options { max-height: 290px; } }
</style>
