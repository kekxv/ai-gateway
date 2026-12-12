<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, RouterLink } from 'vue-router'
import { ElButton, ElEmpty, ElIcon, ElInput, ElInputNumber, ElMessage, ElTag } from 'element-plus'
import { Plus, Search, Setting } from '@element-plus/icons-vue'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-input.css'
import 'element-plus/theme-chalk/el-input-number.css'
import 'element-plus/theme-chalk/el-tag.css'
import 'element-plus/theme-chalk/el-empty.css'
import { createProviderModel, createPublicModelForProviderModel, getProvider, listProviderModels, updateProviderModel } from '@/api/providers'
import { createModelRoute, listModels, listModelRoutes } from '@/api/models'
import { ApiError } from '@/api/client'
import type { ProviderModel, ProviderModelCreate } from '@/api/types'
import PageHeader from '@/components/common/PageHeader.vue'
import ViewStyleToggle from '@/components/common/ViewStyleToggle.vue'
import { multiplyDecimals } from '@/utils/decimal'

const route = useRoute()
const providerId = computed(() => Number(route.params.providerId))
const name = ref('供应商')
const models = ref<ProviderModel[]>([])
const publicModels = ref<import('@/api/types').ModelResponse[]>([])
const routes = ref<import('@/api/types').ModelRouteResponse[]>([])
const selectedPublicModels = ref<Record<number, number | null>>({})
const associating = ref<number | null>(null)
const publicCreating = ref<number | null>(null)
const publicFormOpen = ref(false)
const publicTarget = ref<ProviderModel | null>(null)
const publicDraft = ref({ canonical_name: '', display_name: '', input_price_per_million: '0', output_price_per_million: '0', category: 'custom', model_type: 'text' as const })
const loading = ref(true)
const error = ref('')
const saving = ref(false)
const editing = ref<ProviderModel | null>(null)
const formOpen = ref(false)
const search = ref('')
const viewStyle = ref<'list' | 'card'>(localStorage.getItem('gateway.provider-models.view') === 'card' ? 'card' : 'list')
function saveViewStyle(value: 'list' | 'card'): void {
  viewStyle.value = value
  localStorage.setItem('gateway.provider-models.view', value)
}
let controller = new AbortController()
let generation = 0
let publicGeneration = 0
let publicController: AbortController | undefined
const priceFields = [
  ['input_price_per_million', '输入'], ['output_price_per_million', '输出'],
  ['cache_read_price_per_million', '缓存读取'], ['cache_write_price_per_million', '缓存写入'],
  ['cache_write_30m_price_per_million', '30 分钟缓存写入'],
  ['cache_write_12h_price_per_million', '12 小时缓存写入'],
] as const
function empty(): ProviderModelCreate {
  return { upstream_name: '', display_name: null, pricing_unit: 'money', model_types: null,
    pi_context_window: null, pi_max_tokens: null, pi_reasoning: null,
    input_price_per_million: null, output_price_per_million: null,
    cache_read_price_per_million: null, cache_write_price_per_million: null,
    cache_write_30m_price_per_million: null, cache_write_12h_price_per_million: null }
}
function displayPrice(value: string | null): string {
  return value == null ? '未配置' : multiplyDecimals(value).replace(/0+$/, '').replace(/\.$/, '')
}
function normalizeInternalPrice(value: string): string | null {
  const trimmed = value.trim()
  if (trimmed === '') return null
  if (!/^\d{1,12}(?:\.\d{1,8})?$/.test(trimmed)) return null
  return trimmed
}
const draft = ref<ProviderModelCreate>(empty())
const filtered = computed(() => models.value.filter(m =>
  [m.upstream_name, m.display_name ?? ''].some(v => v.toLowerCase().includes(search.value.toLowerCase()))))
async function load(): Promise<void> {
  if (saving.value) return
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
    models.value = rows
    selectedPublicModels.value = Object.fromEntries(rows.map(model => [model.id, selectedPublicModels.value[model.id] ?? null]))
    publicModels.value = publicRows
    routes.value = routeRows
  } catch (e) { if (!current.signal.aborted && requestGeneration === generation) error.value = e instanceof Error ? e.message : '加载失败' }
  finally { if (requestGeneration === generation) loading.value = false }
}
function edit(model: ProviderModel | null): void {
  editing.value = model
  draft.value = model === null ? empty() : { ...model }
  formOpen.value = true
  error.value = ''
}
async function save(): Promise<void> {
  if (saving.value) return
  error.value = ''
  const payload: ProviderModelCreate = Object.fromEntries(
    Object.keys(empty()).map(key => [key, draft.value[key as keyof ProviderModelCreate]]),
  ) as ProviderModelCreate
  payload.display_name = payload.display_name?.trim() || null
  payload.model_types = payload.model_types?.length ? payload.model_types : null
  for (const [key] of priceFields) {
    const value = payload[key]
    if (value === '' || value === null) payload[key] = null
    else {
      const normalized = normalizeInternalPrice(value)
      if (normalized === null) { error.value = '请填写非负价格或积分，最多 8 位小数'; return }
      payload[key] = normalized
    }
  }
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
        <tbody><tr v-for="row in filtered" :key="row.id">
          <th><div class="model-primary">{{ row.upstream_name }}</div><div class="model-secondary">{{ row.display_name || '未设置内部名称' }}</div></th>
          <td><ElTag size="small" :type="row.pricing_unit === 'points' ? 'warning' : 'info'">{{ row.pricing_unit === 'points' ? '积分' : '价格' }}</ElTag></td>
          <td class="numeric">{{ row.input_price_per_million ?? '未配置' }}</td><td class="numeric">{{ row.output_price_per_million ?? '未配置' }}</td>
          <td><div :data-test="`linked-public-models-${row.id}`" class="linked-list">{{ linkedModels(row.id).join('、') || '未关联公共模型' }}</div><div class="association"><select v-model.number="selectedPublicModels[row.id]" aria-label="选择对外模型"><option :value="null">选择已有模型</option><option v-for="model in publicModels" :key="model.id" :value="model.id">{{ model.display_name }}</option></select><ElButton size="small" :disabled="selectedPublicModels[row.id] == null || associating !== null" :loading="associating === row.id" @click="associate(row.id)">关联</ElButton></div></td>
          <td><div class="row-actions"><ElButton size="small" :data-test="`edit-provider-model-${row.id}`" :disabled="saving" @click="editRow(row)"><ElIcon><Setting /></ElIcon>配置</ElButton><ElButton size="small" type="primary" plain :data-test="`create-public-model-${row.id}`" :disabled="saving || publicCreating !== null" @click="openPublicCreate(row)">创建关联</ElButton></div></td>
        </tr></tbody>
      </table>
    </div>
    <div v-else class="models-card-grid">
      <article v-for="row in filtered" :key="row.id" class="upstream-card" :data-test="`provider-model-card-${row.id}`">
        <div class="upstream-card-head">
          <div class="upstream-identity"><h3>{{ row.display_name || row.upstream_name }}</h3><code>{{ row.upstream_name }}</code></div>
          <ElTag size="small" :type="row.pricing_unit === 'points' ? 'warning' : 'primary'" effect="light">{{ row.pricing_unit === 'points' ? '积分' : '货币' }}</ElTag>
        </div>
        <div class="model-capabilities"><span v-if="row.pi_context_window">{{ new Intl.NumberFormat('zh-CN').format(row.pi_context_window) }} 上下文</span><span v-if="row.pi_reasoning">支持推理</span><span v-if="!row.pi_context_window && !row.pi_reasoning">标准上游模型</span></div>
        <section class="upstream-pricing" aria-label="供应商模型内部费率">
          <div class="price-caption">内部费率 <span>每百万 Token</span></div>
          <div class="upstream-price-grid"><div><span>输入</span><strong>{{ displayPrice(row.input_price_per_million) }}</strong></div><div><span>输出</span><strong>{{ displayPrice(row.output_price_per_million) }}</strong></div></div>
          <div class="cache-prices"><span>缓存读取 <b>{{ displayPrice(row.cache_read_price_per_million) }}</b></span><span>缓存写入 <b>{{ displayPrice(row.cache_write_price_per_million) }}</b></span></div>
        </section>
        <div class="upstream-linked">
          <div class="linked-heading"><span>关联公共模型</span><span>{{ linkedModels(row.id).length }} 个</span></div>
          <div :data-test="`linked-public-models-${row.id}`" class="linked-tags"><span v-for="(linked, index) in linkedModels(row.id)" :key="index" :title="linked">{{ linked }}</span><small v-if="!linkedModels(row.id).length">暂无关联，可选择已有模型</small></div>
          <div class="association"><select v-model.number="selectedPublicModels[row.id]" aria-label="选择对外模型"><option :value="null">选择已有公共模型</option><option v-for="model in publicModels" :key="model.id" :value="model.id">{{ model.display_name }}</option></select><ElButton size="small" :disabled="selectedPublicModels[row.id] == null || associating !== null" :loading="associating === row.id" @click="associate(row.id)">关联</ElButton></div>
        </div>
        <div class="row-actions card-footer"><ElButton size="small" :data-test="`edit-provider-model-${row.id}`" :disabled="saving" @click="editRow(row)"><ElIcon><Setting /></ElIcon>快速配置</ElButton><ElButton size="small" type="primary" plain :data-test="`create-public-model-${row.id}`" :disabled="saving || publicCreating !== null" @click="openPublicCreate(row)">创建公共模型并关联</ElButton></div>
      </article>
    </div>
    <section v-if="formOpen" class="editor" aria-label="内部模型配置">
      <h2>{{ editing === null ? '添加供应商模型' : '内部模型配置' }}</h2>
      <form @submit.prevent="save">
        <label>上游模型名称<ElInput v-model="draft.upstream_name" :disabled="editing !== null || saving" data-test="internal-upstream-name" /></label>
        <label>内部展示名称<ElInput v-model="draft.display_name" :disabled="saving" /></label>
        <label>模型类型<select v-model="draft.model_types" multiple :disabled="saving" data-test="internal-model-types"><option value="text">文本</option><option value="image">图像</option><option value="text_to_image">文生图</option><option value="audio">音频</option><option value="video">视频</option><option value="embedding">向量</option></select></label>
        <div class="basic-grid"><label>上下文窗口<ElInputNumber v-model="draft.pi_context_window" :min="1" :disabled="saving" /></label><label>最大输出 Token<ElInputNumber v-model="draft.pi_max_tokens" :min="1" :disabled="saving" /></label><label>推理能力<select v-model="draft.pi_reasoning" :disabled="saving"><option :value="null">未指定</option><option :value="true">支持</option><option :value="false">不支持</option></select></label></div>
        <label>计价单位<select v-model="draft.pricing_unit" :disabled="saving" data-test="internal-pricing-unit"><option value="money">价格</option><option value="points">积分</option></select></label>
        <p>以下均按每百万 Token 配置，留空表示未配置，0 表示免费。</p>
        <div class="price-grid"><label v-for="[key, title] in priceFields" :key="key">{{ title }}<ElInput v-model="draft[key]" :data-test="`internal-${key}`" :disabled="saving" inputmode="decimal" /></label></div>
        <ElButton native-type="submit" type="primary" :loading="saving" data-test="save-internal-model">保存</ElButton>
        <ElButton :disabled="saving" @click="formOpen = false">取消</ElButton>
      </form>
    </section>
    <section v-if="publicFormOpen" class="editor" aria-label="创建公共模型">
      <h2>创建公共模型并关联</h2>
      <form @submit.prevent="createPublic">
        <label>公共规范名称<ElInput v-model="publicDraft.canonical_name" :disabled="publicCreating !== null" maxlength="255" data-test="public-canonical-name" /></label>
        <label>公共显示名称<ElInput v-model="publicDraft.display_name" :disabled="publicCreating !== null" maxlength="255" data-test="public-display-name" /></label>
        <label>公共输入价格 / 百万 Token<ElInput v-model="publicDraft.input_price_per_million" :disabled="publicCreating !== null" data-test="public-input-price" inputmode="decimal" /></label>
        <label>公共输出价格 / 百万 Token<ElInput v-model="publicDraft.output_price_per_million" :disabled="publicCreating !== null" data-test="public-output-price" inputmode="decimal" /></label>
        <label>分类<ElInput v-model="publicDraft.category" :disabled="publicCreating !== null" maxlength="64" data-test="public-category" /></label>
        <ElButton native-type="submit" type="primary" :loading="publicCreating !== null" data-test="save-public-model">创建并关联</ElButton>
        <ElButton :disabled="publicCreating !== null" @click="publicFormOpen = false">取消</ElButton>
      </form>
    </section>
  </div>
</template>

<style scoped>
.provider-models { display: grid; gap: 1.25rem; }
.toolbar { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: .75rem; padding: 1rem; background: var(--gateway-surface, white); border: 1px solid var(--gateway-border); border-radius: 1rem; }
.toolbar-search { flex: 1 1 18rem; max-width: 32rem; }
.toolbar-actions, .row-actions { display: flex; gap: .5rem; align-items: center; flex-wrap: wrap; }
.view-switch { display: inline-flex; gap: .2rem; padding: .2rem; background: #f1f5f9; border: 1px solid #e2e8f0; border-radius: .65rem; }
.view-switch button { display: inline-flex; gap: .35rem; align-items: center; padding: .4rem .65rem; color: #64748b; font: inherit; font-size: .82rem; background: transparent; border: 0; border-radius: .45rem; cursor: pointer; }
.view-switch button.active { color: #1d4ed8; background: white; box-shadow: 0 1px 3px #0f172a1f; }
.models-table-wrap { overflow: auto; background: white; border: 1px solid var(--gateway-border); border-radius: 1rem; }
.models-table { width: 100%; border-collapse: collapse; text-align: left; }
.models-table th, .models-table td { padding: .85rem 1rem; border-bottom: 1px solid #e8edf4; }
.models-table thead th { color: #64748b; font-size: .77rem; font-weight: 700; background: #f8fafc; white-space: nowrap; }
.models-table tbody tr:last-child th, .models-table tbody tr:last-child td { border-bottom: 0; }
.models-table tbody tr:hover { background: #f8fbff; }
.models-table tbody th { min-width: 13rem; font-weight: 600; }
.model-primary { color: #172033; font: 600 .9rem ui-monospace, SFMono-Regular, Menlo, monospace; }
.model-secondary { margin-top: .25rem; color: #94a3b8; font-size: .77rem; font-weight: 400; }
.numeric { color: #172033; font: 600 .85rem ui-monospace, SFMono-Regular, Menlo, monospace; font-variant-numeric: tabular-nums; white-space: nowrap; }
.linked-list { max-width: 20rem; color: #52627a; font-size: .82rem; line-height: 1.5; }
.models-card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 310px), 1fr)); gap: 1rem; align-items: stretch; }
.upstream-card { display: flex; flex-direction: column; gap: .8rem; min-width: 0; padding: 1rem; background: white; border: 1px solid #e2e8f0; border-radius: .85rem; box-shadow: 0 3px 12px #0f172a04; }
.upstream-card-head { display: flex; justify-content: space-between; gap: .6rem; align-items: flex-start; }
.upstream-identity { min-width: 0; }
.upstream-card h3 { margin: 0; color: #172033; font-size: .95rem; line-height: 1.5; overflow-wrap: anywhere; }
.upstream-card code { display: block; margin-top: .25rem; color: #64748b; font-size: .7rem; overflow-wrap: anywhere; }
.upstream-card-head > .el-tag { flex-shrink: 0; }
.model-capabilities { display: flex; flex-wrap: wrap; gap: .4rem; color: #64748b; font-size: .65rem; }
.model-capabilities span { padding: .2rem .4rem; background: #f1f5f9; border-radius: 4px; }
.upstream-pricing { overflow: hidden; background: #f8fafc; border: 1px solid #e8edf4; border-radius: .65rem; }
.price-caption { display: flex; justify-content: space-between; padding: .5rem .7rem 0; color: #475569; font-size: .7rem; }
.price-caption > span { color: #64748b; font-size: .65rem; }
.upstream-price-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: .6rem; padding: .65rem .7rem; }
.upstream-price-grid > div { display: grid; gap: .3rem; min-width: 0; }
.upstream-price-grid span { color: #64748b; font-size: .7rem; }
.upstream-price-grid strong { color: #172033; font: 600 1.2rem ui-monospace, SFMono-Regular, Menlo, monospace; overflow-wrap: anywhere; }
.cache-prices { display: flex; flex-wrap: wrap; gap: .35rem 1rem; padding: .5rem .7rem; color: #64748b; font-size: .65rem; border-top: 1px solid #e8edf4; }
.cache-prices b { margin-left: .2rem; color: #475569; font-weight: 500; }
.upstream-linked { display: grid; gap: .6rem; margin-bottom: auto; }
.linked-heading { display: flex; justify-content: space-between; color: #64748b; font-size: .7rem; }
.linked-tags { display: flex; flex-wrap: wrap; align-items: flex-start; gap: .3rem; max-height: 6rem; overflow: auto; }
.linked-tags > span { max-width: 100%; padding: .2rem .4rem; color: #475569; font-size: .7rem; background: #f1f5f9; border-radius: 4px; overflow-wrap: anywhere; }
.linked-tags > small { color: #94a3b8; font-size: .7rem; }
.upstream-card .association { margin-top: 0; }
.upstream-card .association select { flex: 1; min-width: 0; max-width: none; width: 0; }
.card-footer { padding-top: .8rem; border-top: 1px solid #edf1f6; gap: .4rem; }
.card-footer :deep(.el-button + .el-button) { margin-left: 0; }
.card-footer :deep(.el-button) { flex: 1; min-width: 0; padding: .4rem .5rem; font-size: .72rem; }
.model-loading { padding: 2rem; color: #64748b; text-align: center; }
.editor { padding: 1.5rem; background: var(--gateway-surface, white); border: 1px solid var(--gateway-border); border-radius: 1rem; }
.editor label { display: grid; gap: .4rem; margin: .7rem 0; }
.price-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; }
.basic-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; }
.association { display: flex; gap: .4rem; margin-top: .4rem; }
.association select { min-width: 8rem; max-width: 15rem; height: 2rem; padding: 0 .45rem; color: #475569; background: white; border: 1px solid #dbe3ed; border-radius: .5rem; }
[role=alert] { color: var(--el-color-danger); }
</style>
