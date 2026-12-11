<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, RouterLink } from 'vue-router'
import { ElButton, ElInput, ElInputNumber, ElLoading, ElMessage, ElTable, ElTableColumn } from 'element-plus'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-input.css'
import 'element-plus/theme-chalk/el-input-number.css'
import 'element-plus/theme-chalk/el-table.css'
import 'element-plus/theme-chalk/el-loading.css'
import { createProviderModel, createPublicModelForProviderModel, getProvider, listProviderModels, updateProviderModel } from '@/api/providers'
import { createModelRoute, listModels, listModelRoutes } from '@/api/models'
import { ApiError } from '@/api/client'
import type { ProviderModel, ProviderModelCreate } from '@/api/types'
import PageHeader from '@/components/common/PageHeader.vue'

const vLoading = ElLoading.directive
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
      <ElInput v-model="search" placeholder="搜索上游模型" aria-label="搜索上游模型" />
      <ElButton type="primary" data-test="create-provider-model" :disabled="saving" @click="edit(null)">添加模型</ElButton>
      <ElButton :loading="loading" :disabled="saving" @click="load">刷新</ElButton>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <ElTable v-loading="loading" :data="filtered" empty-text="暂无供应商模型，请添加或从供应商列表同步">
      <ElTableColumn prop="upstream_name" label="上游模型" min-width="200" />
      <ElTableColumn prop="display_name" label="内部名称" min-width="150" />
      <ElTableColumn label="计价单位"><template #default="{ row }">{{ row.pricing_unit === 'points' ? '积分' : '价格' }}</template></ElTableColumn>
      <ElTableColumn label="输入 / 百万 Token" min-width="160"><template #default="{ row }">{{ row.input_price_per_million ?? '未配置' }}</template></ElTableColumn>
      <ElTableColumn label="输出 / 百万 Token" min-width="160"><template #default="{ row }">{{ row.output_price_per_million ?? '未配置' }}</template></ElTableColumn>
      <ElTableColumn label="关联对外模型" min-width="250"><template #default="{ row }">
        <span :data-test="`linked-public-models-${row.id}`">{{ linkedModels(row.id).join('、') || '未关联' }}</span>
        <div class="association"><select v-model.number="selectedPublicModels[row.id]" aria-label="选择对外模型"><option :value="null">选择对外模型</option><option v-for="model in publicModels" :key="model.id" :value="model.id">{{ model.display_name }}</option></select><ElButton size="small" :disabled="selectedPublicModels[row.id] == null || associating !== null" :loading="associating === row.id" @click="associate(row.id)">关联</ElButton></div>
      </template></ElTableColumn>
      <ElTableColumn label="操作"><template #default="{ row }"><ElButton :data-test="`edit-provider-model-${row.id}`" :disabled="saving" @click="editRow(row as ProviderModel)">快速配置</ElButton><ElButton :data-test="`create-public-model-${row.id}`" :disabled="saving || publicCreating !== null" @click="openPublicCreate(row as ProviderModel)">创建公共模型并关联</ElButton></template></ElTableColumn>
    </ElTable>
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
.toolbar { display: flex; gap: .75rem; }
.toolbar .el-input { max-width: 24rem; }
.editor { padding: 1.5rem; background: var(--gateway-surface, white); border: 1px solid var(--gateway-border); border-radius: 1rem; }
.editor label { display: grid; gap: .4rem; margin: .7rem 0; }
.price-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; }
.basic-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; }
.association { display: flex; gap: .4rem; margin-top: .4rem; }
[role=alert] { color: var(--el-color-danger); }
</style>
