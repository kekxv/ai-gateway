<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, RouterLink } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { ElButton, ElDialog, ElEmpty, ElIcon, ElInput, ElInputNumber, ElMessage, ElRadioButton, ElRadioGroup, ElTag } from 'element-plus'
import { Plus, Search, Setting } from '@element-plus/icons-vue'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-dialog.css'
import 'element-plus/theme-chalk/el-input.css'
import 'element-plus/theme-chalk/el-input-number.css'
import 'element-plus/theme-chalk/el-radio-button.css'
import 'element-plus/theme-chalk/el-radio-group.css'
import 'element-plus/theme-chalk/el-tag.css'
import 'element-plus/theme-chalk/el-empty.css'
import { createProviderModel, createPublicModelForProviderModel, getProvider, listProviderModels, updateProviderModel } from '@/api/providers'
import { createModelRoute, listModels, listModelRoutes } from '@/api/models'
import { ApiError } from '@/api/client'
import type { AdditionalModelRate, ModelType, ProviderModel, ProviderModelCreate } from '@/api/types'
import PageHeader from '@/components/common/PageHeader.vue'
import PricePresetSelect from '@/components/models/PricePresetSelect.vue'
import ViewStyleToggle from '@/components/common/ViewStyleToggle.vue'
import ModelTestDialog from '@/components/common/ModelTestDialog.vue'
import { multiplyDecimals } from '@/utils/decimal'
import { isDeprecatedModelName, PROVIDER_MODEL_PRICE_PRESETS, PROVIDER_MODEL_PRICE_PRESET_CHECKED_AT, type ProviderModelPricePreset } from '@/data/provider-model-price-presets'

const route = useRoute()
const auth = useAuthStore()
const providerId = computed(() => Number(route.params.providerId))
const name = ref('供应商')
const supplierMultiplier = ref('1')
const models = ref<ProviderModel[]>([])
const publicModels = ref<import('@/api/types').ModelResponse[]>([])
const routes = ref<import('@/api/types').ModelRouteResponse[]>([])
const selectedPublicModels = ref<Record<number, number | null>>({})
const associating = ref<number | null>(null)
const publicCreating = ref<number | null>(null)
const publicFormOpen = ref(false)
const publicTarget = ref<ProviderModel | null>(null)
const testDialogOpen = ref(false)
const testModelName = ref('')
const testModelId = ref<number | null>(null)
const publicDraft = ref({ canonical_name: '', display_name: '', input_price_per_million: '0', output_price_per_million: '0', category: 'custom', model_type: 'text' as const })
const loading = ref(true)
const error = ref('')
const saving = ref(false)
const quickPricing = ref<number | null>(null)
const reasoningUpdating = ref<number | null>(null)
const editing = ref<ProviderModel | null>(null)
const formOpen = ref(false)
const search = ref('')
const hideDeprecatedProviderModels = ref(localStorage.getItem('gateway.provider-models.hide-deprecated') === 'true')
watch(hideDeprecatedProviderModels, value => { localStorage.setItem('gateway.provider-models.hide-deprecated', String(value)) })
const viewStyle = ref<'list' | 'card'>(localStorage.getItem('gateway.provider-models.view') === 'card' ? 'card' : 'list')
const selectedPresetId = ref('')
const selectedPriceVariantId = ref('')
function saveViewStyle(value: 'list' | 'card'): void {
  viewStyle.value = value
  localStorage.setItem('gateway.provider-models.view', value)
}
let controller = new AbortController()
let generation = 0
let publicGeneration = 0
let publicController: AbortController | undefined
const modelTypeOptions: { value: ModelType; label: string }[] = [
  { value: 'text', label: '文本' }, { value: 'image', label: '图像理解' },
  { value: 'text_to_image', label: '文生图' }, { value: 'audio', label: '音频' },
  { value: 'video', label: '视频' }, { value: 'embedding', label: '向量' },
]
function typeLabel(type: ModelType): string { return modelTypeOptions.find(option => option.value === type)?.label ?? type }
function additionalRateUnit(unit: AdditionalModelRate['unit']): string { return { million_tokens: '百万 Token', minute: '分钟', million_characters: '百万字符', call: '次调用', image: '张图像' }[unit] }
function tokens(value: number | null): string { return value == null ? '未配置' : new Intl.NumberFormat('zh-CN').format(value) }
function reasoning(value: boolean | null): string { return value == null ? '未指定' : value ? '支持推理' : '不支持推理' }
const priceFields = [
  ['input_price_per_million', '输入'], ['output_price_per_million', '输出'],
  ['cache_read_price_per_million', '缓存读取'], ['cache_write_price_per_million', '缓存写入'],
  ['cache_write_30m_price_per_million', '30 分钟缓存写入'],
  ['cache_write_12h_price_per_million', '12 小时缓存写入'],
] as const
const ratePeriods = [
  { key: 'peak', label: '高峰', prefix: 'peak_' },
  { key: 'off_peak', label: '低峰', prefix: 'off_peak_' },
] as const
const periodPriceFields = [
  ['input_price_per_million', '输入'], ['output_price_per_million', '输出'],
  ['cache_read_price_per_million', '缓存读取'], ['cache_write_price_per_million', '缓存写入'],
  ['cache_write_30m_price_per_million', '缓存写入（30 分钟）'],
  ['cache_write_12h_price_per_million', '缓存写入（12 小时）'],
] as const
const longContextPriceFields = [
  ['long_context_input_price_per_million', '输入'], ['long_context_output_price_per_million', '输出'],
  ['long_context_cache_read_price_per_million', '缓存读取'], ['long_context_cache_write_price_per_million', '缓存写入'],
  ['long_context_cache_write_30m_price_per_million', '缓存写入（30 分钟）'],
  ['long_context_cache_write_12h_price_per_million', '缓存写入（12 小时）'],
] as const
const allPriceFieldKeys = [
  ...periodPriceFields.map(([key]) => key),
  ...longContextPriceFields.map(([key]) => key),
  ...periodPriceFields.map(([key]) => `long_context_peak_${key}` as const),
  ...periodPriceFields.map(([key]) => `long_context_off_peak_${key}` as const),
  ...periodPriceFields.map(([key]) => `peak_${key}` as const),
  ...periodPriceFields.map(([key]) => `off_peak_${key}` as const),
]
const matchingPreset = computed(() => findPricePreset(editing.value?.upstream_name ?? draft.value.upstream_name))
const selectedPreset = computed(() => PROVIDER_MODEL_PRICE_PRESETS.find(item => item.id === selectedPresetId.value))
const selectedPriceVariants = computed(() => selectedPreset.value?.variants ?? [])
watch(selectedPresetId, id => {
  const item = PROVIDER_MODEL_PRICE_PRESETS.find(value => value.id === id)
  const defaultVariant = item?.variants?.find(variant => variant.id === 'standard')
    ?? item?.variants?.[0]
  selectedPriceVariantId.value = defaultVariant?.id ?? ''
})
function normalizeModelName(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '')
}
function findPricePreset(value: string): ProviderModelPricePreset | undefined {
  const modelName = normalizeModelName(value)
  if (!modelName) return undefined
  return PROVIDER_MODEL_PRICE_PRESETS.flatMap(item => item.aliases.map(alias => ({
    item, alias: normalizeModelName(alias),
  })))
    .filter(({ alias }) => modelName === alias || new RegExp(`^${alias}-\\d{4}-\\d{2}-\\d{2}$`).test(modelName))
    .sort((left, right) => right.alias.length - left.alias.length)[0]?.item
}
function presetPrices(item: ProviderModelPricePreset, variantId: string): Partial<ProviderModelCreate> {
  const variant = item.variants?.find(value => value.id === variantId)
  const values = variant?.prices ?? item
  const prices = Object.fromEntries(allPriceFieldKeys.map(key => [key, null])) as Partial<ProviderModelCreate>
  for (const [key] of periodPriceFields) {
    prices[key] = values[key]
    prices[`long_context_${key}`] = values[`long_context_${key}`]
    prices[`peak_${key}`] = values[`peak_${key}`] ?? values[key]
    prices[`off_peak_${key}`] = values[`off_peak_${key}`] ?? values[key]
    // Presets without distinct time-of-day rates use the same long-context quote.
    prices[`long_context_peak_${key}`] = values[`long_context_${key}`]
    prices[`long_context_off_peak_${key}`] = values[`long_context_${key}`]
  }
  prices.short_context_max_tokens = item.short_context_max_tokens ?? null
  prices.additional_rates = variant?.additional_rates?.map(rate => ({ ...rate }))
    ?? item.additional_rates?.map(rate => ({ ...rate })) ?? null
  return prices
}
function applyPricePreset(item: ProviderModelPricePreset, variantId: string): void {
  const threshold = draft.value.short_context_max_tokens
  Object.assign(draft.value, presetPrices(item, variantId))
  if (threshold != null) draft.value.short_context_max_tokens = threshold
  draft.value.pricing_unit = 'money'
  selectedPresetId.value = item.id
  selectedPriceVariantId.value = variantId
}
function applyMatchingPreset(): void {
  const matched = matchingPreset.value
  if (!matched) return
  const standard = matched.variants?.find(variant => variant.id === 'standard')
    ?? matched.variants?.[0]
  applyPricePreset(matched, standard?.id ?? '')
}
function applySelectedPreset(): void {
  if (selectedPreset.value) applyPricePreset(selectedPreset.value, selectedPriceVariantId.value)
}
function effectiveMultiplier(modelMultiplier: string | number): string {
  return multiplyDecimals(supplierMultiplier.value, String(modelMultiplier)).replace(/0+$/, '').replace(/\.$/, '') || '0'
}
function effectivePrice(value: string | null | undefined, multiplier: string | number): string {
  return value == null ? '未配置' : multiplyDecimals(value, supplierMultiplier.value, String(multiplier)).replace(/0+$/, '').replace(/\.$/, '') || '0'
}
async function quickMatchPrice(model: ProviderModel): Promise<void> {
  const matched = findPricePreset(model.upstream_name)
  if (!matched || loading.value || formOpen.value || quickPricing.value !== null || reasoningUpdating.value !== null || saving.value) return
  const standard = matched.variants?.find(variant => variant.id === 'standard')
    ?? matched.variants?.[0]
  const prices = presetPrices(matched, standard?.id ?? '')
  if (model.short_context_max_tokens != null) prices.short_context_max_tokens = model.short_context_max_tokens
  prices.pricing_unit = 'money'
  quickPricing.value = model.id
  error.value = ''
  const requestGeneration = generation
  const requestProviderId = providerId.value
  try {
    const updated = await updateProviderModel(model.id, prices)
    if (requestGeneration !== generation || requestProviderId !== providerId.value) return
    models.value = models.value.map(item => item.id === model.id ? updated : item)
    ElMessage.success(`${matched.model} ${matched.long_context_input_price_per_million != null ? '短、长上下文报价已匹配' : '已匹配公开报价；暂无独立长上下文报价'}`)
  } catch (e) {
    if (requestGeneration !== generation || requestProviderId !== providerId.value) return
    error.value = e instanceof Error ? e.message : '快速匹配价格失败'
  } finally {
    if (requestGeneration === generation) quickPricing.value = null
  }
}
async function toggleReasoning(model: ProviderModel): Promise<void> {
  if (loading.value || formOpen.value || reasoningUpdating.value !== null || quickPricing.value !== null || saving.value) return
  reasoningUpdating.value = model.id
  error.value = ''
  const requestGeneration = generation
  const requestProviderId = providerId.value
  try {
    const updated = await updateProviderModel(model.id, { pi_reasoning: model.pi_reasoning !== true })
    if (requestGeneration !== generation || requestProviderId !== providerId.value) return
    models.value = models.value.map(item => item.id === model.id ? updated : item)
    ElMessage.success(updated.pi_reasoning ? '已开启推理能力' : '已关闭推理能力')
  } catch (e) {
    if (requestGeneration !== generation || requestProviderId !== providerId.value) return
    error.value = e instanceof Error ? e.message : '更新推理能力失败'
  } finally {
    if (requestGeneration === generation) reasoningUpdating.value = null
  }
}
function empty(): ProviderModelCreate {
  return { upstream_name: '', display_name: null, pricing_unit: 'money', model_types: null,
    pi_context_window: null, pi_max_tokens: null, pi_reasoning: null, pricing_multiplier: '1',
    short_context_max_tokens: null, peak_start_hour: null, peak_end_hour: null,
    pricing_timezone: 'Asia/Shanghai', additional_rates: null,
    long_context_peak_input_price_per_million: null,
    long_context_peak_output_price_per_million: null,
    long_context_peak_cache_read_price_per_million: null,
    long_context_peak_cache_write_price_per_million: null,
    long_context_peak_cache_write_30m_price_per_million: null,
    long_context_peak_cache_write_12h_price_per_million: null,
    long_context_off_peak_input_price_per_million: null,
    long_context_off_peak_output_price_per_million: null,
    long_context_off_peak_cache_read_price_per_million: null,
    long_context_off_peak_cache_write_price_per_million: null,
    long_context_off_peak_cache_write_30m_price_per_million: null,
    long_context_off_peak_cache_write_12h_price_per_million: null,

    long_context_input_price_per_million: null, long_context_output_price_per_million: null,
    long_context_cache_read_price_per_million: null, long_context_cache_write_price_per_million: null,
    long_context_cache_write_30m_price_per_million: null, long_context_cache_write_12h_price_per_million: null,
    input_price_per_million: null, output_price_per_million: null,
    cache_read_price_per_million: null, cache_write_price_per_million: null,
    cache_write_30m_price_per_million: null, cache_write_12h_price_per_million: null,
    peak_input_price_per_million: null, peak_output_price_per_million: null,
    peak_cache_read_price_per_million: null, peak_cache_write_price_per_million: null,
    peak_cache_write_30m_price_per_million: null, peak_cache_write_12h_price_per_million: null,
    off_peak_input_price_per_million: null, off_peak_output_price_per_million: null,
    off_peak_cache_read_price_per_million: null, off_peak_cache_write_price_per_million: null,
    off_peak_cache_write_30m_price_per_million: null, off_peak_cache_write_12h_price_per_million: null }
}
function normalizeInternalPrice(value: string): string | null {
  const trimmed = value.trim()
  if (trimmed === '') return null
  if (!/^\d{1,12}(?:\.\d{1,8})?$/.test(trimmed)) return null
  return trimmed
}
const draft = ref<ProviderModelCreate>(empty())
const reasoningSelection = computed({
  get: () => draft.value.pi_reasoning == null ? 'unset' : String(draft.value.pi_reasoning),
  set: (value: string) => { draft.value.pi_reasoning = value === 'unset' ? null : value === 'true' },
})
const filtered = computed(() => models.value.filter(m =>
  (!hideDeprecatedProviderModels.value || !isDeprecatedModelName(m.upstream_name))
  && [m.upstream_name, m.display_name ?? ''].some(v => v.toLowerCase().includes(search.value.toLowerCase()))))
async function load(): Promise<void> {
  if (saving.value || quickPricing.value !== null || reasoningUpdating.value !== null) return
  controller.abort()
  controller = new AbortController()
  const current = controller
  const requestGeneration = ++generation
  loading.value = true
  error.value = ''
  try {
    const [provider, rows, publicRows, routeRows] = await Promise.all([
      getProvider(providerId.value, current.signal),
      listProviderModels(providerId.value, current.signal),
      listModels(current.signal),
      listModelRoutes({ provider_id: providerId.value }, current.signal),
    ])
    if (current.signal.aborted || requestGeneration !== generation) return
    name.value = provider.name
    supplierMultiplier.value = String(provider.cost_multiplier)
    models.value = rows
    selectedPublicModels.value = Object.fromEntries(rows.map(model => [model.id, selectedPublicModels.value[model.id] ?? null]))
    publicModels.value = publicRows
    routes.value = routeRows
  } catch (e) { if (!current.signal.aborted && requestGeneration === generation) error.value = e instanceof Error ? e.message : '加载失败' }
  finally { if (requestGeneration === generation) loading.value = false }
}
function edit(model: ProviderModel | null): void {
  if (loading.value || quickPricing.value !== null || reasoningUpdating.value !== null || saving.value) return
  publicFormOpen.value = false
  editing.value = model
  draft.value = model === null ? empty() : { ...empty(), ...model, additional_rates: model.additional_rates?.map(rate => ({ ...rate })) ?? null, model_types: model.model_types ? [...model.model_types] : null }
  selectedPresetId.value = model === null ? '' : findPricePreset(model.upstream_name)?.id ?? ''
  formOpen.value = true
  error.value = ''
}
async function save(): Promise<void> {
  if (saving.value || quickPricing.value !== null || reasoningUpdating.value !== null) return
  error.value = ''
  const payload: ProviderModelCreate = Object.fromEntries(
    Object.keys(empty()).map(key => [key, draft.value[key as keyof ProviderModelCreate]]),
  ) as ProviderModelCreate
  payload.display_name = payload.display_name?.trim() || null
  payload.model_types = payload.model_types?.length ? payload.model_types : null
  const multiplier = Number(payload.pricing_multiplier)
  if (!Number.isFinite(multiplier) || multiplier < 0.1 || multiplier > 10) {
    error.value = '费率倍率范围为 0.10–10.00'
    return
  }
  for (const key of allPriceFieldKeys) {
    const value = payload[key] ?? null
    if (value === '' || value === null) payload[key] = null
    else {
      const normalized = normalizeInternalPrice(value)
      if (normalized === null) { error.value = '请填写非负价格或积分，最多 8 位小数'; return }
      payload[key] = normalized
    }
  }
  for (const rate of payload.additional_rates ?? []) {
    if (!rate.label.trim() || normalizeInternalPrice(rate.price) === null) { error.value = '请填写附加报价名称和非负价格，最多 8 位小数'; return }
  }
  if ((payload.peak_start_hour == null) !== (payload.peak_end_hour == null) || (payload.peak_start_hour != null && payload.peak_start_hour === payload.peak_end_hour)) { error.value = '请配置不同的高峰开始和结束小时，或同时留空'; return }
  if (!payload.upstream_name.trim()) { error.value = '请输入上游模型名称'; return }
  saving.value = true
  try {
    if (editing.value === null) await createProviderModel(providerId.value, payload)
    else {
      const update: Partial<ProviderModelCreate> = { ...payload }
      delete update.upstream_name
      await updateProviderModel(editing.value.id, update)
    }
    formOpen.value = false
    saving.value = false
    ElMessage.success('内部配置已保存')
    await load()
  } catch (e) { error.value = e instanceof Error ? e.message : '保存失败' }
  finally { saving.value = false }
}
function editRow(row: ProviderModel): void { edit(row) }
function openPublicCreate(model: ProviderModel): void {
  if (saving.value || publicCreating.value !== null) return
  formOpen.value = false
  publicTarget.value = model
  publicDraft.value = { canonical_name: model.upstream_name, display_name: model.display_name ?? model.upstream_name, input_price_per_million: '0', output_price_per_million: '0', category: 'custom', model_type: 'text' }
  publicFormOpen.value = true
  error.value = ''
}
async function createPublic(): Promise<void> {
  const target = publicTarget.value
  if (target === null || publicCreating.value !== null) return
  error.value = ''
  if (!publicDraft.value.canonical_name.trim() || !publicDraft.value.display_name.trim()) { error.value = '请输入公共模型名称'; return }
  if (!/^\d{1,12}(?:\.\d{1,8})?$/.test(publicDraft.value.input_price_per_million) || !/^\d{1,12}(?:\.\d{1,8})?$/.test(publicDraft.value.output_price_per_million)) { error.value = '请输入合法的非负价格，最多 8 位小数'; return }
  publicCreating.value = target.id
  const requestProviderId = providerId.value
  const currentGeneration = ++publicGeneration
  const current = new AbortController()
  publicController = current
  try {
    await createPublicModelForProviderModel(target.id, { ...publicDraft.value, canonical_name: publicDraft.value.canonical_name.trim(), display_name: publicDraft.value.display_name.trim(), category: publicDraft.value.category.trim() || 'custom', model_type: 'text' }, current.signal)
    if (current.signal.aborted || currentGeneration !== publicGeneration || requestProviderId !== providerId.value) return
    publicFormOpen.value = false
    ElMessage.success('公共模型已创建并关联')
    await load()
  } catch (e) {
    if (current.signal.aborted || currentGeneration !== publicGeneration) return
    error.value = e instanceof ApiError && e.status === 409 ? '公共模型名称已存在，请更换规范名称' : e instanceof Error ? e.message : '创建公共模型失败'
  } finally { if (currentGeneration === publicGeneration) publicCreating.value = null }
}
const publicNamesById = computed(() => new Map(publicModels.value.map(model => [model.id, model.display_name])))
function linkedModels(id: number): string[] {
  return routes.value.filter(item => item.provider_model_id === id)
    .map(item => publicNamesById.value.get(item.model_id) ?? `模型 ${String(item.model_id)}`)
}
function openModelTest(model: ProviderModel): void {
  if (saving.value || quickPricing.value !== null || reasoningUpdating.value !== null) return
  const linkedRoute = routes.value.find(item => item.provider_model_id === model.id)
  const linked = linkedRoute === undefined ? undefined : publicModels.value.find(item => item.id === linkedRoute.model_id)
  testModelName.value = linked?.canonical_name ?? model.upstream_name
  testModelId.value = linked?.id ?? null
  testDialogOpen.value = true
}
async function associate(id: number): Promise<void> {
  const modelId = selectedPublicModels.value[id]
  if (modelId == null || associating.value !== null) return
  associating.value = id
  error.value = ''
  try {
    const created = await createModelRoute({
      model_id: modelId, provider_model_id: id, weight: 100,
    })
    routes.value = [...routes.value, created]
    ElMessage.success('已关联对外模型')
  } catch (e) { error.value = e instanceof Error ? e.message : '关联失败' }
  finally { associating.value = null }
}
watch(providerId, () => {
  quickPricing.value = null
  reasoningUpdating.value = null
  publicGeneration += 1
  publicController?.abort()
  publicCreating.value = null
  publicTarget.value = null
  publicFormOpen.value = false
  formOpen.value = false
  selectedPublicModels.value = {}
  void load()
}, { immediate: true })
onBeforeUnmount(() => { generation += 1; publicGeneration += 1; controller.abort(); publicController?.abort() })
</script>

<template>
  <div class="provider-models">
    <RouterLink to="/providers">← 供应商管理</RouterLink>
    <PageHeader :title="`${name} · 供应商模型`" description="配置上游模型的内部价格或积分，在对外模型页面关联使用。" />
    <div class="toolbar">
      <div class="toolbar-search"><ElInput v-model="search" placeholder="搜索上游模型、内部名称" aria-label="搜索上游模型"><template #prefix><ElIcon><Search /></ElIcon></template></ElInput></div>
      <div class="toolbar-actions">
        <ViewStyleToggle :model-value="viewStyle" label="供应商模型" @update:model-value="saveViewStyle" />
        <label class="deprecated-filter"><input v-model="hideDeprecatedProviderModels" type="checkbox" data-test="hide-deprecated-provider-models">隐藏过时模型</label>
        <ElButton type="primary" data-test="create-provider-model" :disabled="saving" @click="edit(null)"><ElIcon><Plus /></ElIcon>添加模型</ElButton>
        <ElButton :loading="loading" :disabled="saving" @click="load">刷新</ElButton>
      </div>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <div v-if="loading" class="model-loading" role="status">正在加载供应商模型…</div>
    <ElEmpty v-else-if="filtered.length === 0" description="暂无匹配的供应商模型" />
    <div v-else-if="viewStyle === 'list'" class="models-table-wrap">
      <table class="models-table">
        <thead><tr><th>上游模型</th><th>计价单位</th><th>输入 / 百万 Token</th><th>输出 / 百万 Token</th><th>关联公共模型</th><th>操作</th></tr></thead>
        <tbody v-for="row in filtered" :key="row.id" :data-test="`provider-model-row-${row.id}`"><tr>
          <th><div class="model-primary">{{ row.upstream_name }} <ElTag v-if="isDeprecatedModelName(row.upstream_name)" size="small" type="info" effect="plain">过时模型</ElTag></div><div class="model-secondary">{{ row.display_name || '未设置内部名称' }}</div></th>
          <td><ElTag size="small" :type="row.pricing_unit === 'points' ? 'warning' : 'info'">{{ row.pricing_unit === 'points' ? '积分' : '价格' }}</ElTag></td>
          <td class="numeric">{{ effectivePrice(row.input_price_per_million, row.pricing_multiplier) }}</td><td class="numeric">{{ effectivePrice(row.output_price_per_million, row.pricing_multiplier) }}</td>
          <td><div :data-test="`linked-public-models-${row.id}`" class="linked-list">{{ linkedModels(row.id).join('、') || '未关联公共模型' }}</div><div class="association"><select v-model.number="selectedPublicModels[row.id]" aria-label="选择对外模型"><option :value="null">选择已有模型</option><option v-for="model in publicModels" :key="model.id" :value="model.id">{{ model.display_name }}</option></select><ElButton size="small" :disabled="selectedPublicModels[row.id] == null || associating !== null" :loading="associating === row.id" @click="associate(row.id)">关联</ElButton></div></td>
          <td><div class="row-actions"><ElButton size="small" plain :data-test="`test-provider-model-${row.id}`" :disabled="saving || quickPricing !== null || reasoningUpdating !== null" @click="openModelTest(row)">测试</ElButton><ElButton v-if="findPricePreset(row.upstream_name)" size="small" :loading="quickPricing === row.id" :disabled="quickPricing !== null || reasoningUpdating !== null || saving" :data-test="`quick-match-provider-price-${row.id}`" @click="quickMatchPrice(row)">匹配价格</ElButton><ElButton size="small" :data-test="`edit-provider-model-${row.id}`" :disabled="saving || quickPricing !== null || reasoningUpdating !== null" @click="editRow(row)"><ElIcon><Setting /></ElIcon>配置</ElButton><ElButton size="small" type="primary" plain :data-test="`create-public-model-${row.id}`" :disabled="saving || publicCreating !== null" @click="openPublicCreate(row)">创建关联</ElButton></div></td>
        </tr><tr class="model-detail-row"><td colspan="6"><div class="model-detail-content">
          <div class="model-detail-types"><span class="detail-label">模型类型</span><ElTag v-for="type in row.model_types ?? []" :key="type" size="small" effect="plain">{{ typeLabel(type) }}</ElTag><span v-if="!row.model_types?.length" class="detail-muted">未配置</span></div>
          <div class="model-detail-meta"><span>上下文 <b>{{ tokens(row.pi_context_window) }}</b></span><span>最大输出 <b>{{ tokens(row.pi_max_tokens) }}</b></span><span>推理 <b>{{ reasoning(row.pi_reasoning) }}</b><ElButton link size="small" :loading="reasoningUpdating === row.id" :disabled="reasoningUpdating !== null || quickPricing !== null || saving" :data-test="`toggle-provider-reasoning-${row.id}`" @click="toggleReasoning(row)">{{ row.pi_reasoning === true ? '关闭' : '开启' }}推理</ElButton></span></div>
          <div class="model-detail-cache"><span>倍率 <b>{{ supplierMultiplier }} × {{ row.pricing_multiplier }} = {{ effectiveMultiplier(row.pricing_multiplier) }}×</b></span><span v-for="[key, label] in priceFields.slice(2)" :key="key">{{ label }} <b>{{ effectivePrice(row[key], row.pricing_multiplier) }}</b></span></div>
          <div class="context-price-line"><b>短上下文</b><span v-for="[key, label] in priceFields" :key="key">{{ label }} {{ effectivePrice(row[key], row.pricing_multiplier) }}</span></div>
          <div class="context-price-line" v-if="row.additional_rates?.length"><b>其他单位报价</b><span v-for="(rate, index) in row.additional_rates" :key="index">{{ rate.label }} · {{ rate.modality }} · {{ rate.mode }}：{{ effectivePrice(rate.price, row.pricing_multiplier) }} / {{ additionalRateUnit(rate.unit) }}</span></div><div class="context-price-line"><b>长上下文 <small v-if="row.short_context_max_tokens">&gt; {{ tokens(row.short_context_max_tokens) }} Token</small></b><span v-for="[key, label] in longContextPriceFields" :key="key">{{ label }} {{ effectivePrice(row[key], row.pricing_multiplier) }}</span></div>
          <div class="model-detail-periods"><span v-for="period in ratePeriods" :key="period.key"><b>{{ period.label }}</b><template v-for="[key, label] in priceFields" :key="key"> · {{ label }} {{ effectivePrice(row[`${period.prefix}${key}`], row.pricing_multiplier) }}</template></span></div>
        </div></td></tr></tbody>
      </table>
    </div>
    <div v-else class="models-card-grid">
      <article v-for="row in filtered" :key="row.id" class="upstream-card" :data-test="`provider-model-card-${row.id}`">
        <div class="upstream-card-head">
          <div class="upstream-identity"><h3>{{ row.display_name || row.upstream_name }} <ElTag v-if="isDeprecatedModelName(row.upstream_name)" size="small" type="info" effect="plain">过时模型</ElTag></h3><code>{{ row.upstream_name }}</code></div>
          <ElTag size="small" :type="row.pricing_unit === 'points' ? 'warning' : 'primary'" effect="light">{{ row.pricing_unit === 'points' ? '积分' : '货币' }}</ElTag>
        </div>
        <div class="model-capabilities" aria-label="模型类型"><ElTag v-for="type in row.model_types ?? []" :key="type" size="small" effect="plain">{{ typeLabel(type) }}</ElTag><span v-if="!row.model_types?.length">类型未配置</span></div>
        <div class="model-meta-grid"><div><span>上下文窗口</span><strong>{{ tokens(row.pi_context_window) }}</strong></div><div><span>最大输出</span><strong>{{ tokens(row.pi_max_tokens) }}</strong></div><div><span>推理能力</span><strong>{{ reasoning(row.pi_reasoning) }}</strong><ElButton link size="small" :loading="reasoningUpdating === row.id" :disabled="reasoningUpdating !== null || quickPricing !== null || saving" :data-test="`toggle-provider-reasoning-${row.id}`" @click="toggleReasoning(row)">{{ row.pi_reasoning === true ? '关闭推理' : '开启推理' }}</ElButton></div></div>
        <section class="upstream-pricing" aria-label="供应商模型内部费率">
          <div class="price-caption">内部费率 <span>每百万 Token</span></div>
          <div class="multiplier-caption">综合倍率 {{ supplierMultiplier }} × {{ row.pricing_multiplier }} = <b>{{ effectiveMultiplier(row.pricing_multiplier) }}×</b></div>
          <div class="context-price-line"><b>短上下文</b><span v-for="[key, label] in priceFields" :key="key">{{ label }} {{ effectivePrice(row[key], row.pricing_multiplier) }}</span></div>
          <div class="context-price-line" v-if="row.additional_rates?.length"><b>其他单位报价</b><span v-for="(rate, index) in row.additional_rates" :key="index">{{ rate.label }} · {{ rate.modality }} · {{ rate.mode }}：{{ effectivePrice(rate.price, row.pricing_multiplier) }} / {{ additionalRateUnit(rate.unit) }}</span></div><div class="context-price-line"><b>长上下文 <small v-if="row.short_context_max_tokens">&gt; {{ tokens(row.short_context_max_tokens) }} Token</small></b><span v-for="[key, label] in longContextPriceFields" :key="key">{{ label }} {{ effectivePrice(row[key], row.pricing_multiplier) }}</span></div>
        </section>
        <section class="peak-pricing" aria-label="高峰与低峰价格"><div v-for="period in ratePeriods" :key="period.key"><span>{{ period.label }}</span><strong v-for="[key, label] in priceFields" :key="key">{{ label }} {{ effectivePrice(row[`${period.prefix}${key}`], row.pricing_multiplier) }}</strong></div></section>
        <div class="upstream-linked">
          <div class="linked-heading"><span>关联公共模型</span><span>{{ linkedModels(row.id).length }} 个</span></div>
          <div :data-test="`linked-public-models-${row.id}`" class="linked-tags"><span v-for="(linked, index) in linkedModels(row.id)" :key="index" :title="linked">{{ linked }}</span><small v-if="!linkedModels(row.id).length">暂无关联，可选择已有模型</small></div>
          <div class="association"><select v-model.number="selectedPublicModels[row.id]" aria-label="选择对外模型"><option :value="null">选择已有公共模型</option><option v-for="model in publicModels" :key="model.id" :value="model.id">{{ model.display_name }}</option></select><ElButton size="small" :disabled="selectedPublicModels[row.id] == null || associating !== null" :loading="associating === row.id" @click="associate(row.id)">关联</ElButton></div>
        </div>
        <div class="row-actions card-footer"><ElButton size="small" plain :data-test="`test-provider-model-${row.id}`" :disabled="saving || quickPricing !== null || reasoningUpdating !== null" @click="openModelTest(row)">测试</ElButton><ElButton v-if="findPricePreset(row.upstream_name)" size="small" :loading="quickPricing === row.id" :disabled="quickPricing !== null || reasoningUpdating !== null || saving" :data-test="`quick-match-provider-price-${row.id}`" @click="quickMatchPrice(row)">快速匹配价格</ElButton><ElButton size="small" :data-test="`edit-provider-model-${row.id}`" :disabled="saving || quickPricing !== null || reasoningUpdating !== null" @click="editRow(row)"><ElIcon><Setting /></ElIcon>快速配置</ElButton><ElButton size="small" type="primary" plain :data-test="`create-public-model-${row.id}`" :disabled="saving || publicCreating !== null" @click="openPublicCreate(row)">创建公共模型并关联</ElButton></div>
      </article>
    </div>
    <ElDialog v-model="formOpen" class="provider-model-config-dialog" :title="editing === null ? '添加供应商模型' : '配置供应商模型'" width="min(94vw, 60rem)" :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" :teleported="false" destroy-on-close data-test="internal-model-dialog" @close="error = ''">
      <div class="dialog-intro"><span class="dialog-intro-icon"><ElIcon><Setting /></ElIcon></span><div><strong>{{ editing?.upstream_name ?? '配置上游模型' }}</strong><p>完善模型能力和供应商侧内部费率，对外价格请在模型管理中设置。</p></div></div>
      <form class="model-editor-form" @submit.prevent="save">
        <section class="editor-section"><div class="editor-section-heading"><span>01</span><div><h3>基本信息</h3><p>上游名称、模型类型和上下文能力</p></div></div>
        <div class="basic-grid">
        <label>上游模型名称<ElInput v-model="draft.upstream_name" :disabled="editing !== null || saving" data-test="internal-upstream-name" /></label>
        <label>内部展示名称<ElInput v-model="draft.display_name" :disabled="saving" /></label>
        </div>
        <fieldset class="type-picker" :disabled="saving"><legend>模型类型 <small>可多选</small></legend><div class="type-options"><button v-for="option in modelTypeOptions" :key="option.value" type="button" :aria-pressed="draft.model_types?.includes(option.value) ?? false" :data-test="`model-type-${option.value}`" @click="draft.model_types = (draft.model_types ?? []).includes(option.value) ? (draft.model_types ?? []).filter(type => type !== option.value) : [...(draft.model_types ?? []), option.value]"><span class="type-check">✓</span>{{ option.label }}</button></div></fieldset>
        <div class="basic-grid"><label>上下文窗口<ElInputNumber v-model="draft.pi_context_window" :min="1" :disabled="saving" controls-position="right" /></label><label>最大输出 Token<ElInputNumber v-model="draft.pi_max_tokens" :min="1" :disabled="saving" controls-position="right" /></label><fieldset class="reasoning-picker" :disabled="saving"><legend>推理能力</legend><ElRadioGroup v-model="reasoningSelection" aria-label="推理能力" data-test="provider-model-reasoning"><ElRadioButton value="unset">未指定</ElRadioButton><ElRadioButton value="true">支持推理</ElRadioButton><ElRadioButton value="false">不支持</ElRadioButton></ElRadioGroup></fieldset></div></section>
        <section class="editor-section"><div class="editor-section-heading"><span>02</span><div><h3>内部费率</h3><p>每百万 Token；留空表示未配置，0 表示免费</p></div><select v-model="draft.pricing_unit" :disabled="saving" data-test="internal-pricing-unit"><option value="money">货币</option><option value="points">积分</option></select></div>
        <div class="preset-panel"><div><span class="preset-kicker">PRICE PRESETS · {{ PROVIDER_MODEL_PRICE_PRESET_CHECKED_AT }}</span><strong>{{ matchingPreset ? `识别到 ${matchingPreset.provider} ${matchingPreset.model}` : '匹配厂商公开参考价' }}</strong><p v-if="selectedPreset && selectedPreset.long_context_input_price_per_million == null" data-test="missing-long-price">当前预设未提供独立长上下文报价，请按供应商报价填写。</p><p v-if="matchingPreset?.note">{{ matchingPreset.note }}</p><p>{{ draft.pricing_unit === 'points' ? '价格为积分 / 百万 Token；' : '价格为 USD / 百万 Token；' }}按模型匹配，一次填入所选模式的短、长上下文及对应峰谷价格。未单独公布峰谷价时使用相同报价；供应商折扣请手动调整。</p></div><div class="preset-controls"><PricePresetSelect v-model="selectedPresetId" data-test="provider-price-preset" /><select v-if="selectedPriceVariants.length" v-model="selectedPriceVariantId" data-test="provider-price-variant" aria-label="计价模式"><option v-for="variant in selectedPriceVariants" :key="variant.id" :value="variant.id">{{ variant.label }}</option></select><ElButton size="small" :disabled="!matchingPreset" data-test="auto-match-provider-price" @click="applyMatchingPreset">自动匹配</ElButton><ElButton size="small" type="primary" plain :disabled="!selectedPresetId" data-test="apply-provider-price-preset" @click="applySelectedPreset">应用预设</ElButton></div><a v-if="selectedPresetId" :href="selectedPreset?.source" target="_blank" rel="noopener noreferrer">查看价格来源 ↗</a></div>
        <div class="rate-period"><div class="rate-period-heading"><strong>短上下文费率</strong><span>{{ draft.short_context_max_tokens ? `输入 ≤ ${tokens(draft.short_context_max_tokens)} Token` : '未设置上下文分界' }} · {{ draft.pricing_unit === 'points' ? '积分' : 'USD' }} / 百万 Token</span></div><div class="price-grid"><label v-for="[key, title] in periodPriceFields" :key="key"><span>{{ title }}</span><ElInput v-model="draft[key]" :data-test="`internal-${key}`" :disabled="saving" inputmode="decimal" placeholder="未配置" /></label></div></div>
        <div class="pricing-rules basic-grid"><label>上下文价格分界（输入 Token）<ElInputNumber :model-value="draft.short_context_max_tokens ?? null" @update:model-value="draft.short_context_max_tokens = $event ?? null" :min="1" :max="2147483647" :precision="0" :disabled="saving" data-test="short-context-limit" placeholder="不区分上下文档位" /></label><label>计价时区<ElInput v-model="draft.pricing_timezone" :disabled="saving" data-test="pricing-timezone" /></label><label>高峰开始小时（含）<ElInputNumber :model-value="draft.peak_start_hour ?? null" @update:model-value="draft.peak_start_hour = $event ?? null" :min="0" :max="23" :disabled="saving" data-test="peak-start-hour" /></label><label>高峰结束小时（不含）<ElInputNumber :model-value="draft.peak_end_hour ?? null" @update:model-value="draft.peak_end_hour = $event ?? null" :min="0" :max="23" :disabled="saving" data-test="peak-end-hour" /></label><p>上下文分界可按供应商设置，等于分界值使用短上下文价格，超过后使用长上下文价格；匹配价格保留已设分界。
不设时段时使用标准价格；开始小时大于结束小时表示跨午夜。未配置的峰谷价格沿用标准价格。</p></div>
        <div class="rate-period long-context"><div class="rate-period-heading"><strong>长上下文费率</strong><span>{{ draft.short_context_max_tokens ? `输入 > ${tokens(draft.short_context_max_tokens)} Token 时使用` : '请设置上下文分界以启用长上下文计价' }}</span></div><div class="price-grid"><label v-for="[key, title] in longContextPriceFields" :key="key"><span>{{ title }}</span><ElInput v-model="draft[key]" :data-test="`internal-${key}`" :disabled="saving" inputmode="decimal" placeholder="未配置" /></label></div></div>
        <div class="rate-period peak"><div class="rate-period-heading"><strong>高峰费率</strong><span>高峰时段由上游定义</span></div><div class="price-grid"><label v-for="[key, title] in periodPriceFields" :key="key"><span>{{ title }}</span><ElInput v-model="draft[`peak_${key}`]" :data-test="`internal-peak-${key}`" :disabled="saving" inputmode="decimal" placeholder="未配置" /></label></div></div>
        <div class="rate-period off-peak"><div class="rate-period-heading"><strong>低峰费率</strong><span>低峰时段由上游定义</span></div><div class="price-grid"><label v-for="[key, title] in periodPriceFields" :key="key"><span>{{ title }}</span><ElInput v-model="draft[`off_peak_${key}`]" :data-test="`internal-off-peak-${key}`" :disabled="saving" inputmode="decimal" placeholder="未配置" /></label></div></div>
        <div v-for="period in ratePeriods" :key="`long-${period.key}`" class="rate-period"><div class="rate-period-heading"><strong>长上下文 · {{ period.label }}费率</strong><span>留空沿用长上下文标准价格</span></div><div class="price-grid"><label v-for="[key, title] in periodPriceFields" :key="key"><span>{{ title }}</span><ElInput v-model="draft[`long_context_${period.prefix}${key}`]" :data-test="`internal-long-${period.prefix}${key}`" :disabled="saving" inputmode="decimal" placeholder="沿用长上下文标准价" /></label></div></div>
        <div class="rate-period"><div class="rate-period-heading"><strong>多模态与其他单位报价</strong><ElButton :disabled="saving" data-test="add-additional-rate" @click="draft.additional_rates = [...(draft.additional_rates ?? []), { label: '', unit: 'minute', modality: 'audio', mode: 'standard', price: '0' }]">添加报价</ElButton></div><div v-for="(rate, index) in draft.additional_rates" :key="index" class="additional-rate-editor"><ElInput v-model="rate.label" placeholder="报价名称" :disabled="saving" /><select v-model="rate.modality" :disabled="saving" aria-label="报价模态"><option value="general">通用</option><option value="text">文本</option><option value="audio">音频</option><option value="image">图像</option></select><select v-model="rate.unit" :disabled="saving" aria-label="报价单位"><option value="million_tokens">每百万 Token</option><option value="minute">每分钟</option><option value="million_characters">每百万字符</option><option value="call">每次调用</option><option value="image">每张图像</option></select><select v-model="rate.mode" :disabled="saving" aria-label="报价模式"><option value="standard">标准</option><option value="fast">快速</option><option value="ultrafast">超快速</option><option value="batch">Batch</option><option value="flex">Flex</option><option value="standby">待机</option></select><ElInput v-model="rate.price" placeholder="单价" :disabled="saving" inputmode="decimal" /><ElButton :disabled="saving" @click="draft.additional_rates?.splice(index, 1)">删除</ElButton></div></div>
        <div class="multiplier-row"><div><strong>供应商模型倍率</strong><p>综合倍率 = 供应商倍率 {{ supplierMultiplier }} × 模型倍率</p></div><ElInput v-model="draft.pricing_multiplier" data-test="provider-model-pricing-multiplier" :disabled="saving" inputmode="decimal" /></div></section>
        <div v-if="error" class="dialog-error" role="alert">{{ error }}</div>
        <div class="dialog-footer"><ElButton :disabled="saving" @click="formOpen = false">取消</ElButton><ElButton native-type="submit" type="primary" :loading="saving" data-test="save-internal-model">保存配置</ElButton></div>
      </form>
    </ElDialog>
    <ElDialog v-model="publicFormOpen" title="创建公共模型并关联" width="min(94vw, 38rem)" :close-on-click-modal="publicCreating === null" :close-on-press-escape="publicCreating === null" :show-close="publicCreating === null" :teleported="false" destroy-on-close data-test="public-model-dialog">
      <form class="model-editor-form" @submit.prevent="createPublic">
        <label>公共规范名称<ElInput v-model="publicDraft.canonical_name" :disabled="publicCreating !== null" maxlength="255" data-test="public-canonical-name" /></label>
        <label>公共显示名称<ElInput v-model="publicDraft.display_name" :disabled="publicCreating !== null" maxlength="255" data-test="public-display-name" /></label>
        <label>公共输入价格 / 百万 Token<ElInput v-model="publicDraft.input_price_per_million" :disabled="publicCreating !== null" data-test="public-input-price" inputmode="decimal" /></label>
        <label>公共输出价格 / 百万 Token<ElInput v-model="publicDraft.output_price_per_million" :disabled="publicCreating !== null" data-test="public-output-price" inputmode="decimal" /></label>
        <label>分类<ElInput v-model="publicDraft.category" :disabled="publicCreating !== null" maxlength="64" data-test="public-category" /></label>
        <div v-if="error" class="dialog-error" role="alert">{{ error }}</div>
        <div class="dialog-footer"><ElButton :disabled="publicCreating !== null" @click="publicFormOpen = false">取消</ElButton><ElButton native-type="submit" type="primary" :loading="publicCreating !== null" data-test="save-public-model">创建并关联</ElButton></div>
      </form>
    </ElDialog>
    <ModelTestDialog v-model="testDialogOpen" :model-name="testModelName" :model-id="testModelId" :user-id="auth.user?.id ?? 0" />
  </div>
</template>

<style scoped>
.additional-rate-editor { display: flex; flex-wrap: wrap; gap: .5rem; margin-top: .5rem; }
.additional-rate-editor > * { flex: 1 1 8rem; min-width: 0; }
.pricing-rules p { grid-column: 1 / -1; font-size: .75rem; color: #64748b; overflow-wrap: anywhere; }
.provider-models { display: grid; grid-template-columns: minmax(0, 1fr); min-width: 0; max-width: 100%; gap: 1.25rem; }
.toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: .75rem; padding: 1rem; background: var(--gateway-surface, white); border: 1px solid var(--gateway-border); border-radius: 1rem; }
.toolbar-search { flex: 1 1 18rem; max-width: 32rem; }
.toolbar-actions, .row-actions { display: flex; gap: .5rem; align-items: center; flex-wrap: wrap; }
.models-table-wrap { min-width: 0; max-width: 100%; overflow: auto; background: white; border: 1px solid var(--gateway-border); border-radius: 1rem; }
.models-table { width: 100%; border-collapse: collapse; text-align: left; }
.models-table th, .models-table td { padding: .8rem 1rem; border-bottom: 1px solid #e8edf4; }
.models-table thead th { color: #64748b; font-size: .77rem; font-weight: 700; background: #f8fafc; white-space: nowrap; }
.models-table tbody tr:hover { background: #f8fbff; }
.models-table tbody th { min-width: 13rem; font-weight: 600; }
.model-primary { color: #172033; font: 600 .9rem ui-monospace, SFMono-Regular, Menlo, monospace; }
.model-secondary { margin-top: .25rem; color: #64748b; font-size: .77rem; font-weight: 400; }
.numeric { color: #172033; font: 600 .85rem ui-monospace, SFMono-Regular, Menlo, monospace; font-variant-numeric: tabular-nums; white-space: nowrap; }
.linked-list { max-width: 20rem; color: #52627a; font-size: .82rem; line-height: 1.5; }
.model-detail-row td { padding-top: .25rem; background: #fbfdff; }
.model-detail-content { display: flex; flex-wrap: wrap; gap: .7rem 1.25rem; align-items: center; color: #52627a; font-size: .75rem; }
.model-detail-types, .model-detail-meta, .model-detail-cache { display: flex; flex-wrap: wrap; gap: .4rem .65rem; align-items: center; }
.detail-label { font-weight: 700; color: #334155; }
.model-detail-meta span, .model-detail-cache span { color: #64748b; }
.model-detail-meta b, .model-detail-cache b { color: #334155; font-weight: 600; }
.model-detail-periods { display: flex; flex-wrap: wrap; gap: .6rem; color: #475569; }
.model-detail-periods span { padding: .22rem .45rem; background: #f1f5f9; border-radius: .35rem; }
.context-price-line { display: flex; flex-wrap: wrap; gap: .35rem .7rem; min-width: 0; padding: .45rem .6rem; color: #475569; font-size: .72rem; background: #f1f5f9; border-radius: .4rem; }
.context-price-line b { color: #334155; }
.upstream-pricing .context-price-line { margin: .45rem; }
.multiplier-caption { padding: .45rem .7rem; color: #64748b; font-size: .7rem; }
.reasoning-picker { grid-column: 1 / -1; min-width: 0; margin: 0; padding: .65rem; border: 1px solid #e5eaf1; border-radius: .6rem; }
.reasoning-picker legend { color: #334155; font-size: .76rem; }
.detail-muted { color: #94a3b8; }
.models-card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 310px), 1fr)); gap: 1rem; align-items: stretch; }
.upstream-card { display: flex; flex-direction: column; gap: .8rem; min-width: 0; padding: 1rem; background: white; border: 1px solid #e2e8f0; border-radius: .85rem; box-shadow: 0 3px 12px #0f172a04; }
.upstream-card-head { display: flex; justify-content: space-between; gap: .6rem; align-items: flex-start; }
.upstream-identity { min-width: 0; }
.upstream-card h3 { margin: 0; color: #172033; font-size: .95rem; line-height: 1.5; overflow-wrap: anywhere; }
.upstream-card code { display: block; margin-top: .25rem; color: #64748b; font-size: .7rem; overflow-wrap: anywhere; }
.upstream-card-head > .el-tag { flex-shrink: 0; }
.model-capabilities { display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; color: #64748b; font-size: .7rem; }
.model-capabilities > span { color: #64748b; }
.model-meta-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: .45rem; }
.model-meta-grid > div { display: grid; gap: .2rem; padding: .55rem .6rem; background: #f8fafc; border: 1px solid #edf1f6; border-radius: .55rem; }
.model-meta-grid span { color: #64748b; font-size: .65rem; }
.model-meta-grid strong { color: #263449; font-size: .75rem; font-weight: 650; overflow-wrap: anywhere; }
.upstream-pricing { overflow: hidden; background: #f8fafc; border: 1px solid #e8edf4; border-radius: .65rem; }
.price-caption { display: flex; justify-content: space-between; padding: .5rem .7rem 0; color: #475569; font-size: .7rem; }
.price-caption > span { color: #64748b; font-size: .65rem; }
.upstream-price-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: .6rem; padding: .65rem .7rem; }
.upstream-price-grid > div { display: grid; gap: .3rem; min-width: 0; }
.upstream-price-grid span { color: #64748b; font-size: .7rem; }
.upstream-price-grid strong { color: #172033; font: 600 1.2rem ui-monospace, SFMono-Regular, Menlo, monospace; overflow-wrap: anywhere; }
.cache-prices { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .45rem .75rem; padding: .55rem .7rem; color: #64748b; font-size: .68rem; border-top: 1px solid #e8edf4; }
.cache-prices b { margin-left: .2rem; color: #334155; font-weight: 600; }
.peak-pricing { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .5rem; }
.peak-pricing > div { display: grid; gap: .25rem; min-width: 0; padding: .55rem .65rem; border: 1px solid #e7edf5; border-radius: .55rem; }
.peak-pricing > div:first-child { background: #fff8f0; border-color: #f5e4d1; }
.peak-pricing > div:last-child { background: #f2f8ff; border-color: #dce9fb; }
.peak-pricing span { color: #64748b; font-size: .65rem; }
.peak-pricing strong { color: #334155; font-size: .75rem; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
.upstream-linked { display: grid; gap: .6rem; margin-bottom: auto; }
.linked-heading { display: flex; justify-content: space-between; color: #64748b; font-size: .7rem; }
.linked-tags { display: flex; flex-wrap: wrap; align-items: flex-start; gap: .3rem; max-height: 6rem; overflow: auto; }
.linked-tags > span { max-width: 100%; padding: .2rem .4rem; color: #475569; font-size: .7rem; background: #f1f5f9; border-radius: 4px; overflow-wrap: anywhere; }
.linked-tags > small { color: #64748b; font-size: .7rem; }
.association { display: flex; gap: .4rem; margin-top: .4rem; }
.association select { min-width: 8rem; max-width: 15rem; height: 2rem; padding: 0 .45rem; color: #475569; background: white; border: 1px solid #dbe3ed; border-radius: .5rem; }
.upstream-card .association { margin-top: 0; }
.upstream-card .association select { flex: 1; min-width: 0; max-width: none; width: 0; }
.card-footer { padding-top: .8rem; border-top: 1px solid #edf1f6; gap: .4rem; }
.card-footer :deep(.el-button + .el-button) { margin-left: 0; }
.card-footer :deep(.el-button) { flex: 1; min-width: 0; padding: .4rem .5rem; font-size: .72rem; }
.model-loading { padding: 2rem; color: #64748b; text-align: center; }
.model-editor-form { display: grid; gap: 1rem; }
:deep(.provider-model-config-dialog.el-dialog) { display: flex; flex-direction: column; max-height: calc(100dvh - 2rem); margin: 1rem auto; }
:deep(.provider-model-config-dialog .el-dialog__body) { min-height: 0; overflow-y: auto; }
.dialog-intro { display: flex; gap: .8rem; align-items: center; margin-bottom: 1.1rem; padding: .9rem 1rem; background: #f5f8ff; border: 1px solid #e3ebff; border-radius: .8rem; }
.dialog-intro-icon { display: grid; width: 2.5rem; height: 2.5rem; flex: 0 0 auto; place-items: center; color: #2563eb; background: #e8efff; border-radius: .7rem; }
.dialog-intro strong { color: #172033; font-size: .9rem; overflow-wrap: anywhere; }
.dialog-intro p { margin: .2rem 0 0; color: #64748b; font-size: .78rem; line-height: 1.45; }
.editor-section { display: grid; gap: .9rem; padding: 1rem; background: #fff; border: 1px solid #e5eaf1; border-radius: .85rem; }
.editor-section-heading { display: flex; gap: .7rem; align-items: center; }
.editor-section-heading > span { display: grid; width: 2rem; height: 2rem; flex: 0 0 auto; place-items: center; color: #2563eb; font-size: .7rem; font-weight: 750; background: #eff4ff; border-radius: .6rem; }
.editor-section-heading h3 { margin: 0; color: #172033; font-size: .9rem; }
.editor-section-heading p { margin: .2rem 0 0; color: #64748b; font-size: .72rem; }
.editor-section-heading > select { margin-left: auto; }
.preset-panel { display: grid; gap: .65rem; padding: .85rem; background: linear-gradient(135deg, #f6f9ff, #fbfdff); border: 1px solid #dfe8fa; border-radius: .7rem; }
.preset-panel > div:first-child { display: grid; gap: .25rem; }
.preset-kicker { color: #3569e8; font-size: .62rem; font-weight: 750; letter-spacing: .08em; }
.preset-panel strong { color: #263449; font-size: .8rem; }
.preset-panel p { margin: 0; color: #64748b; font-size: .7rem; line-height: 1.45; }
.preset-controls { display: flex; flex-wrap: wrap; gap: .4rem; align-items: center; }
.preset-controls select { flex: 1 1 14rem; min-width: 0; height: 2rem; padding: 0 .5rem; color: #334155; background: white; border: 1px solid #d6deea; border-radius: .5rem; }
.preset-panel > a { width: fit-content; color: #1d4ed8; font-size: .7rem; text-decoration: none; }
.rate-period { display: grid; gap: .65rem; }
.rate-period + .rate-period { padding-top: .75rem; border-top: 1px solid #edf1f6; }
.rate-period-heading { display: flex; justify-content: space-between; align-items: center; gap: .5rem; }
.rate-period-heading strong { color: #334155; font-size: .78rem; }
.rate-period-heading span { color: #64748b; font-size: .68rem; }
.rate-period.peak .rate-period-heading strong { color: #b45309; }
.rate-period.off-peak .rate-period-heading strong { color: #1d4ed8; }
.multiplier-row { display: flex; justify-content: space-between; gap: .8rem; align-items: center; padding: .75rem; background: #f8fafc; border: 1px solid #e7edf5; border-radius: .6rem; }
.multiplier-row strong { color: #334155; font-size: .78rem; }
.multiplier-row p { margin: .2rem 0 0; color: #64748b; font-size: .68rem; }
.multiplier-row :deep(.el-input) { width: 8rem; }
.basic-grid, .price-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .8rem; }
.basic-grid > label, .price-grid > label, .model-editor-form > label { display: grid; min-width: 0; gap: .4rem; color: #334155; font-size: .76rem; font-weight: 650; }
.basic-grid > label:last-child { grid-column: 1 / -1; }
.basic-grid select, .editor-section-heading select { min-height: 2.25rem; padding: 0 .65rem; color: #334155; background: white; border: 1px solid #d6deea; border-radius: .55rem; }
.basic-grid :deep(.el-input-number) { width: 100%; }
.type-picker { min-width: 0; margin: 0; padding: .75rem; border: 1px solid #e5eaf1; border-radius: .7rem; }
.type-picker legend { padding: 0 .25rem; color: #334155; font-size: .76rem; font-weight: 700; }
.type-picker legend small { margin-left: .3rem; color: #64748b; font-weight: 400; }
.type-options { display: flex; flex-wrap: wrap; gap: .5rem; }
.type-options button { display: inline-flex; gap: .45rem; align-items: center; min-height: 2.2rem; padding: .35rem .7rem; color: #475569; font: inherit; font-size: .76rem; background: #f8fafc; border: 1px solid #dfe6ef; border-radius: .6rem; cursor: pointer; transition: .15s ease; }
.type-options button:hover { color: #1d4ed8; border-color: #9db8ff; }
.type-options button[aria-pressed="true"] { color: #1d4ed8; background: #eff5ff; border-color: #8fb0ff; box-shadow: inset 0 0 0 1px #d5e2ff; }
.type-check { display: grid; width: 1rem; height: 1rem; place-items: center; color: transparent; font-size: .65rem; background: white; border: 1px solid #cbd5e1; border-radius: .3rem; }
.type-options button[aria-pressed="true"] .type-check { color: white; background: #3569e8; border-color: #3569e8; }
.dialog-footer { display: flex; justify-content: flex-end; gap: .5rem; padding-top: .8rem; border-top: 1px solid #edf1f6; }
.dialog-error { padding: .65rem .8rem; color: #b42318; font-size: .8rem; background: #fff2f0; border: 1px solid #ffd5cf; border-radius: .55rem; }
[role=alert] { color: var(--el-color-danger); }
@media (max-width: 640px) {
  .toolbar { align-items: stretch; }
  .toolbar-search { max-width: none; }
  .toolbar-actions { justify-content: space-between; }
  .models-table { min-width: 860px; }
  .models-card-grid { grid-template-columns: minmax(0, 1fr); }
  .basic-grid, .price-grid, .peak-pricing { grid-template-columns: minmax(0, 1fr); }
  .basic-grid > label:last-child { grid-column: auto; }
  .model-meta-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .editor-section { padding: .8rem; }
  .model-detail-content { align-items: flex-start; flex-direction: column; }
}
</style>
