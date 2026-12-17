<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Plus, Search } from '@element-plus/icons-vue'
import {
  ElButton,
  ElEmpty,
  ElIcon,
  ElInput,
  ElMessage,
  ElMessageBox,
  ElResult,
  ElSkeleton,
  ElSkeletonItem,
} from 'element-plus'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-empty.css'
import 'element-plus/theme-chalk/el-input.css'
import 'element-plus/theme-chalk/el-message-box.css'
import 'element-plus/theme-chalk/el-message.css'
import 'element-plus/theme-chalk/el-overlay.css'
import 'element-plus/theme-chalk/el-result.css'
import 'element-plus/theme-chalk/el-skeleton.css'
import 'element-plus/theme-chalk/el-skeleton-item.css'

import { ApiError } from '@/api/client'
import {
  createModel,
  createModelRoute,
  deleteModel,
  deleteModelRoute,
  listAvailableModels,
  listModelRoutes,
  listModels,
  recoverModelRoute,
  updateModel,
  updateModelRoute,
} from '@/api/models'
import { listProviderModels, listProviders } from '@/api/providers'
import type {
  ModelCreate,
  ModelResponse,
  ModelRouteCreate,
  ModelRouteResponse,
  ModelRouteUpdate,
  ModelUpdate,
  ProviderResponse,
  ProviderModel,
} from '@/api/types'
import PageHeader from '@/components/common/PageHeader.vue'
import ResourceStatusGroup from '@/components/common/ResourceStatusGroup.vue'
import ViewStyleToggle from '@/components/common/ViewStyleToggle.vue'
import ModelFormDrawer from '@/components/models/ModelFormDrawer.vue'
import RouteFormDrawer from '@/components/models/RouteFormDrawer.vue'
import ModelCard from '@/components/models/ModelCard.vue'
import ModelTestDialog from '@/components/common/ModelTestDialog.vue'
import { isDeprecatedModelName } from '@/data/provider-model-price-presets'
import { useAuthStore } from '@/stores/auth'

type ModelOperation = 'edit' | 'delete' | 'disable' | 'toggle'
type RouteOperation = 'edit' | 'delete' | 'disable' | 'recover'
type ModelStatusFilter = 'all' | 'enabled' | 'disabled'

interface RouteOperationState {
  modelId: number
  operation: RouteOperation
}

const models = ref<ModelResponse[]>([])
const auth = useAuthStore()
const providers = ref<ProviderResponse[]>([])
const allRoutes = ref<ModelRouteResponse[]>([])
const searchText = ref('')
const modelStatusFilter = ref<ModelStatusFilter>('all')
const modelViewStyle = ref<'list' | 'card'>(localStorage.getItem('gateway.models.view') === 'card' ? 'card' : 'list')
const categoryFilter = ref('all')
const hideDeprecatedModels = ref(localStorage.getItem('gateway.models.hide-deprecated') === 'true')
watch(hideDeprecatedModels, value => { localStorage.setItem('gateway.models.hide-deprecated', String(value)) })
const priceComparisonUrl = `${import.meta.env.BASE_URL}model-price-comparison`
function saveModelViewStyle(value: 'list' | 'card'): void {
  localStorage.setItem('gateway.models.view', value)
}
const loading = ref(true)
const catalogReady = ref(false)
const loadError = ref('')
const routesLoading = ref(true)
const modelDrawerOpen = ref(false)
const routeDrawerOpen = ref(false)
const editingModel = ref<ModelResponse | null>(null)
const editingRoute = ref<ModelRouteResponse | null>(null)
const routeDrawerModelId = ref<number | null>(null)
const testDialogOpen = ref(false)
const testModelName = ref('')
const testModelId = ref<number | null>(null)
const modelSubmitting = ref(false)
const routeSubmitting = ref(false)
const providerModels = ref<ProviderModel[]>([])
const modelOperations = ref(new Map<number, ModelOperation>())
const routeOperations = ref(new Map<number, RouteOperationState>())
const expandedRouteModelIds = ref(new Set<number>())
const nonDeletableModelIds = ref(new Set<number>())
const deletedModelIds = new Set<number>()
const deletedRouteIds = new Set<number>()
const operationControllers = new Set<AbortController>()
let loadController: AbortController | undefined
let modelSaveController: AbortController | undefined
let routeSaveController: AbortController | undefined
let mounted = true
let loadGeneration = 0
let stateRevision = 0
let modelDrawerSession = 0
let routeDrawerSession = 0
let activeModelSaveToken: symbol | undefined
let activeRouteSaveToken: symbol | undefined

const controlsLocked = computed(
  () =>
    modelDrawerOpen.value ||
    routeDrawerOpen.value ||
    modelOperations.value.size > 0 ||
    routeOperations.value.size > 0,
)

const filteredModels = computed(() => {
  let result = models.value
  const query = searchText.value.trim().toLocaleLowerCase('zh-CN')
  if (query !== '') {
    result = result.filter((model) =>
      [model.display_name, model.canonical_name].some(
        (value) => value.toLocaleLowerCase('zh-CN').includes(query),
      ),
    )
  }
  if (categoryFilter.value !== 'all') result = result.filter((model) => (model.category ?? 'custom') === categoryFilter.value)
  if (hideDeprecatedModels.value) result = result.filter((model) => !isDeprecatedModelName(model.canonical_name))
  return [...result].sort(
    (left, right) =>
      left.display_name.localeCompare(right.display_name, 'zh-CN') ||
      left.canonical_name.localeCompare(right.canonical_name, 'zh-CN'),
  )
})

const enabledModels = computed(() => filteredModels.value.filter((model) => model.enabled))
const disabledModels = computed(() => filteredModels.value.filter((model) => !model.enabled))
const visibleModels = computed(() => {
  if (modelStatusFilter.value === 'enabled') return enabledModels.value
  if (modelStatusFilter.value === 'disabled') return disabledModels.value
  return filteredModels.value
})

const routesByModel = computed(() => {
  const map = new Map<number, ModelRouteResponse[]>()
  for (const route of allRoutes.value) {
    const routes = map.get(route.model_id) ?? []
    routes.push(route)
    map.set(route.model_id, routes)
  }
  return map
})


function routeIsUsable(route: ModelRouteResponse): boolean {
  const provider = providers.value.find((item) => item.id === route.provider_id)
  return (
    route.enabled &&
    provider?.enabled === true &&
    provider.protocols.some((protocol) => protocol.enabled)
  )
}

const availableModels = computed(() =>
  enabledModels.value.filter((model) =>
    (routesByModel.value.get(model.id) ?? []).some(
      (route) => routeIsUsable(route) && route.runtime_state === 'closed',
    ),
  ),
)

const noUsableRouteModels = computed(() =>
  enabledModels.value.filter(
    (model) => !(routesByModel.value.get(model.id) ?? []).some(routeIsUsable),
  ),
)

const unhealthyRouteModels = computed(() =>
  enabledModels.value.filter((model) => {
    const routes = routesByModel.value.get(model.id) ?? []
    return (
      routes.some(routeIsUsable) &&
      !routes.some((route) => routeIsUsable(route) && route.runtime_state === 'closed')
    )
  }),
)

function errorText(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback
}

function operationController(): AbortController {
  const controller = new AbortController()
  operationControllers.add(controller)
  return controller
}

function beginModelOperation(modelId: number, operation: ModelOperation): boolean {
  if (modelOperations.value.has(modelId)) return false
  const next = new Map(modelOperations.value)
  next.set(modelId, operation)
  modelOperations.value = next
  return true
}

function finishModelOperation(modelId: number, operation: ModelOperation): void {
  if (modelOperations.value.get(modelId) !== operation) return
  const next = new Map(modelOperations.value)
  next.delete(modelId)
  modelOperations.value = next
}

function beginRouteOperation(
  routeId: number,
  modelId: number,
  operation: RouteOperation,
): boolean {
  if (routeOperations.value.has(routeId)) return false
  const next = new Map(routeOperations.value)
  next.set(routeId, { modelId, operation })
  routeOperations.value = next
  return true
}

function finishRouteOperation(routeId: number, modelId: number, operation: RouteOperation): void {
  const current = routeOperations.value.get(routeId)
  if (current?.modelId !== modelId || current.operation !== operation) return
  const next = new Map(routeOperations.value)
  next.delete(routeId)
  routeOperations.value = next
}

function setRoutesExpanded(modelId: number, expanded: boolean): void {
  const next = new Set(expandedRouteModelIds.value)
  if (expanded) next.add(modelId)
  else next.delete(modelId)
  expandedRouteModelIds.value = next
}

function isCurrentModelOperation(
  controller: AbortController,
  modelId: number,
  operation: ModelOperation,
): boolean {
  return mounted && !controller.signal.aborted && modelOperations.value.get(modelId) === operation
}

function isCurrentRouteOperation(
  controller: AbortController,
  routeId: number,
  modelId: number,
  operation: RouteOperation,
): boolean {
  const current = routeOperations.value.get(routeId)
  return (
    mounted &&
    !controller.signal.aborted &&
    current?.modelId === modelId &&
    current.operation === operation
  )
}

async function load(): Promise<void> {
  loadController?.abort()
  const controller = new AbortController()
  loadController = controller
  const generation = ++loadGeneration
  const startingRevision = stateRevision
  loading.value = models.value.length === 0
  routesLoading.value = true
  try {
    if (!auth.isAdmin) {
      const loadedModels = await listAvailableModels(controller.signal)
      if (!mounted || controller.signal.aborted || generation !== loadGeneration) return
      models.value = loadedModels
      providers.value = []
      allRoutes.value = []
      providerModels.value = []
      catalogReady.value = true
      loadError.value = ''
      return
    }
    const [loadedModels, loadedProviders, loadedRoutes] = await Promise.all([
      listModels(controller.signal),
      listProviders(controller.signal),
      listModelRoutes({}, controller.signal),
    ])
    if (!mounted || controller.signal.aborted || generation !== loadGeneration) return
    providers.value = loadedProviders
    providerModels.value = (await Promise.all(loadedProviders.map(provider =>
      listProviderModels(provider.id, controller.signal),
    ))).flat()
    if (startingRevision !== stateRevision) return
    models.value = loadedModels.filter((model) => !deletedModelIds.has(model.id))
    allRoutes.value = loadedRoutes.filter(
      (route) => !deletedRouteIds.has(route.id) && !deletedModelIds.has(route.model_id),
    )
    catalogReady.value = true
    loadError.value = ''
  } catch (error: unknown) {
    if (
      !mounted ||
      controller.signal.aborted ||
      generation !== loadGeneration ||
      startingRevision !== stateRevision
    ) {
      return
    }
    loadError.value = errorText(error, '模型列表加载失败')
  } finally {
    if (mounted && generation === loadGeneration) {
      loading.value = false
      routesLoading.value = false
    }
  }
}

function replaceModel(updated: ModelResponse): void {
  stateRevision += 1
  deletedModelIds.delete(updated.id)
  const index = models.value.findIndex((model) => model.id === updated.id)
  if (index === -1) models.value.push(updated)
  else models.value.splice(index, 1, updated)
}

function replaceRoute(updated: ModelRouteResponse): void {
  stateRevision += 1
  deletedRouteIds.delete(updated.id)
  const allIndex = allRoutes.value.findIndex((route) => route.id === updated.id)
  if (allIndex === -1) allRoutes.value.push(updated)
  else allRoutes.value.splice(allIndex, 1, updated)
}

function openCreateModel(): void {
  if (
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value
  ) return
  modelDrawerSession += 1
  editingModel.value = null
  modelDrawerOpen.value = true
}

function openEditModel(model: ModelResponse): void {
  if (
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value ||
    !beginModelOperation(model.id, 'edit')
  ) {
    return
  }
  modelDrawerSession += 1
  editingModel.value = model
  modelDrawerOpen.value = true
}

function openModelTest(model: ModelResponse): void {
  if (!model.enabled || controlsLocked.value) return
  testModelName.value = model.canonical_name
  testModelId.value = model.id
  testDialogOpen.value = true
}

function setModelDrawerOpen(open: boolean): void {
  if (open || modelSubmitting.value) return
  const modelId = editingModel.value?.id
  modelDrawerSession += 1
  modelDrawerOpen.value = false
  editingModel.value = null
  if (modelId !== undefined) finishModelOperation(modelId, 'edit')
}

function isCurrentModelSave(
  controller: AbortController,
  token: symbol,
  session: number,
  modelId: number | undefined,
): boolean {
  return (
    mounted &&
    !controller.signal.aborted &&
    activeModelSaveToken === token &&
    modelDrawerOpen.value &&
    modelDrawerSession === session &&
    editingModel.value?.id === modelId
  )
}

async function saveModel(payload: ModelCreate | ModelUpdate): Promise<void> {
  if (modelSubmitting.value || !modelDrawerOpen.value) return
  const modelId = editingModel.value?.id
  const isCreate = modelId === undefined
  const session = modelDrawerSession
  const token = Symbol('model-save')
  const controller = new AbortController()
  modelSaveController?.abort()
  modelSaveController = controller
  activeModelSaveToken = token
  modelSubmitting.value = true
  try {
    const updated = isCreate
      ? await createModel(payload as ModelCreate, controller.signal)
      : await updateModel(modelId, payload, controller.signal)
    if (!isCurrentModelSave(controller, token, session, modelId)) return
    if (!isCreate && updated.id !== modelId) return
    replaceModel(updated)
    activeModelSaveToken = undefined
    modelSaveController = undefined
    modelSubmitting.value = false
    modelDrawerSession += 1
    modelDrawerOpen.value = false
    editingModel.value = null
    if (modelId !== undefined) finishModelOperation(modelId, 'edit')
    ElMessage.success(isCreate ? '模型已创建' : '模型设置已保存')
  } catch (error: unknown) {
    if (
      mounted &&
      !controller.signal.aborted &&
      activeModelSaveToken === token &&
      modelDrawerSession === session
    ) {
      ElMessage.error(errorText(error, '模型保存失败'))
    }
  } finally {
    if (activeModelSaveToken === token) {
      activeModelSaveToken = undefined
      modelSaveController = undefined
      if (mounted) modelSubmitting.value = false
    }
  }
}

function openCreateRouteForModel(modelId: number): void {
  const model = models.value.find((m) => m.id === modelId)
  if (
    !catalogReady.value ||
    loading.value ||
    model === undefined ||
    controlsLocked.value
  ) {
    return
  }
  routeDrawerSession += 1
  editingRoute.value = null
  routeDrawerModelId.value = modelId
  routeDrawerOpen.value = true
}

function openEditRoute(route: ModelRouteResponse): void {
  if (
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value ||
    !beginRouteOperation(route.id, route.model_id, 'edit')
  ) {
    return
  }
  routeDrawerSession += 1
  editingRoute.value = route
  routeDrawerModelId.value = route.model_id
  routeDrawerOpen.value = true
}

function setRouteDrawerOpen(open: boolean): void {
  if (open || routeSubmitting.value) return
  const routeId = editingRoute.value?.id
  routeDrawerSession += 1
  routeDrawerOpen.value = false
  editingRoute.value = null
  const modelId = routeDrawerModelId.value
  routeDrawerModelId.value = null
  if (routeId !== undefined && modelId !== null) finishRouteOperation(routeId, modelId, 'edit')
}

function isCurrentRouteSave(
  controller: AbortController,
  token: symbol,
  session: number,
  routeId: number | undefined,
  modelId: number,
): boolean {
  return (
    mounted &&
    !controller.signal.aborted &&
    activeRouteSaveToken === token &&
    routeDrawerOpen.value &&
    routeDrawerSession === session &&
    routeDrawerModelId.value === modelId &&
    editingRoute.value?.id === routeId
  )
}

async function saveRoute(payload: ModelRouteCreate | ModelRouteUpdate): Promise<void> {
  const modelId = routeDrawerModelId.value
  if (
    routeSubmitting.value ||
    !routeDrawerOpen.value ||
    modelId === null ||
    modelOperations.value.has(modelId)
  ) return
  const routeId = editingRoute.value?.id
  const isCreate = routeId === undefined
  if (
    (isCreate && (payload as ModelRouteCreate).model_id !== modelId) ||
    (!isCreate && editingRoute.value?.model_id !== modelId)
  ) return
  const session = routeDrawerSession
  const token = Symbol('route-save')
  const controller = new AbortController()
  routeSaveController?.abort()
  routeSaveController = controller
  activeRouteSaveToken = token
  routeSubmitting.value = true
  try {
    const updated = isCreate
      ? await createModelRoute(payload as ModelRouteCreate, controller.signal)
      : await updateModelRoute(routeId, payload, controller.signal)
    if (!isCurrentRouteSave(controller, token, session, routeId, modelId)) return
    if (updated.model_id !== modelId || (!isCreate && updated.id !== routeId)) return
    replaceRoute(updated)
    activeRouteSaveToken = undefined
    routeSaveController = undefined
    routeSubmitting.value = false
    routeDrawerSession += 1
    routeDrawerOpen.value = false
    editingRoute.value = null
    routeDrawerModelId.value = null
    if (routeId !== undefined) finishRouteOperation(routeId, modelId, 'edit')
    ElMessage.success(isCreate ? '模型路由已创建' : '模型路由已保存')
  } catch (error: unknown) {
    if (
      mounted &&
      !controller.signal.aborted &&
      activeRouteSaveToken === token &&
      routeDrawerSession === session
    ) {
      ElMessage.error(errorText(error, '模型路由保存失败'))
    }
  } finally {
    if (activeRouteSaveToken === token) {
      activeRouteSaveToken = undefined
      routeSaveController = undefined
      if (mounted) routeSubmitting.value = false
    }
  }
}

async function removeModel(model: ModelResponse): Promise<void> {
  if (
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value ||
    nonDeletableModelIds.value.has(model.id) ||
    !beginModelOperation(model.id, 'delete')
  ) return
  const controller = operationController()
  let disableConfirmed = false
  try {
    await ElMessageBox.confirm(
      `确定删除模型“${model.display_name}”吗？关联且无历史记录的路由也会被删除。`,
      '删除模型',
      { confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    operationControllers.delete(controller)
    if (isCurrentModelOperation(controller, model.id, 'delete')) {
      finishModelOperation(model.id, 'delete')
    }
    return
  }
  if (!isCurrentModelOperation(controller, model.id, 'delete')) {
    operationControllers.delete(controller)
    return
  }

  try {
    await deleteModel(model.id, controller.signal)
    if (!isCurrentModelOperation(controller, model.id, 'delete')) return
    stateRevision += 1
    deletedModelIds.add(model.id)
    models.value = models.value.filter((item) => item.id !== model.id)
    allRoutes.value = allRoutes.value.filter((route) => route.model_id !== model.id)
    ElMessage.success(`模型“${model.display_name}”已删除`)
  } catch (error: unknown) {
    if (!isCurrentModelOperation(controller, model.id, 'delete')) return
    if (error instanceof ApiError && error.code === 'model_has_history') {
      nonDeletableModelIds.value = new Set(nonDeletableModelIds.value).add(model.id)
      try {
        await ElMessageBox.confirm(
          `模型“${model.display_name}”已有请求历史，无法删除。是否改为停用？`,
          '模型已有请求历史',
          { confirmButtonText: '改为停用', cancelButtonText: '取消', type: 'warning' },
        )
        disableConfirmed = true
      } catch {
        // The user dismissed the confirmation.
      }
    } else {
      ElMessage.error(errorText(error, '模型删除失败'))
    }
  } finally {
    operationControllers.delete(controller)
    if (isCurrentModelOperation(controller, model.id, 'delete')) {
      finishModelOperation(model.id, 'delete')
    }
  }
  if (disableConfirmed && mounted && !controller.signal.aborted) {
    await disableModel(model.id)
  }
}

async function disableModel(modelId: number): Promise<void> {
  if (
    !mounted ||
    !models.value.some((model) => model.id === modelId) ||
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value ||
    !beginModelOperation(modelId, 'disable')
  ) return
  const controller = operationController()
  try {
    const updated = await updateModel(modelId, { enabled: false }, controller.signal)
    if (updated.id !== modelId || !isCurrentModelOperation(controller, modelId, 'disable')) return
    replaceModel(updated)
    ElMessage.success(`模型“${updated.display_name}”已停用`)
  } catch (error: unknown) {
    if (isCurrentModelOperation(controller, modelId, 'disable')) {
      ElMessage.error(errorText(error, '模型停用失败'))
    }
  } finally {
    operationControllers.delete(controller)
    if (isCurrentModelOperation(controller, modelId, 'disable')) {
      finishModelOperation(modelId, 'disable')
    }
  }
}

async function toggleModel(model: ModelResponse): Promise<void> {
  if (
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value ||
    !beginModelOperation(model.id, 'toggle')
  ) return
  const controller = operationController()
  try {
    const updated = await updateModel(model.id, { enabled: !model.enabled }, controller.signal)
    if (updated.id !== model.id || !isCurrentModelOperation(controller, model.id, 'toggle')) return
    replaceModel(updated)
    ElMessage.success(`模型“${updated.display_name}”已${updated.enabled ? '启用' : '停用'}`)
  } catch (error: unknown) {
    if (isCurrentModelOperation(controller, model.id, 'toggle')) {
      ElMessage.error(errorText(error, '模型状态更新失败'))
    }
  } finally {
    operationControllers.delete(controller)
    if (isCurrentModelOperation(controller, model.id, 'toggle')) {
      finishModelOperation(model.id, 'toggle')
    }
  }
}

async function removeRoute(route: ModelRouteResponse): Promise<void> {
  const modelId = route.model_id
  if (
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value ||
    !beginRouteOperation(route.id, modelId, 'delete')
  ) return
  const controller = operationController()
  try {
    await ElMessageBox.confirm(
      `确定删除路由“${route.upstream_model}”吗？此操作无法撤销。`,
      '删除模型路由',
      { confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'warning' },
    )
  } catch {
    operationControllers.delete(controller)
    if (isCurrentRouteOperation(controller, route.id, modelId, 'delete')) {
      finishRouteOperation(route.id, modelId, 'delete')
    }
    return
  }
  if (!isCurrentRouteOperation(controller, route.id, modelId, 'delete')) {
    operationControllers.delete(controller)
    return
  }

  try {
    await deleteModelRoute(route.id, controller.signal)
    if (!isCurrentRouteOperation(controller, route.id, modelId, 'delete')) return
    stateRevision += 1
    deletedRouteIds.add(route.id)
    allRoutes.value = allRoutes.value.filter((item) => item.id !== route.id)
    ElMessage.success(`路由“${route.upstream_model}”已删除`)
  } catch (error: unknown) {
    if (!isCurrentRouteOperation(controller, route.id, modelId, 'delete')) return
    ElMessage.error(errorText(error, '模型路由删除失败'))
  } finally {
    operationControllers.delete(controller)
    if (isCurrentRouteOperation(controller, route.id, modelId, 'delete')) {
      finishRouteOperation(route.id, modelId, 'delete')
    }
  }
}

async function disableRoute(routeId: number, modelId: number): Promise<void> {
  if (
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value ||
    !allRoutes.value.some((route) => route.id === routeId && route.model_id === modelId) ||
    !beginRouteOperation(routeId, modelId, 'disable')
  ) return
  const controller = operationController()
  try {
    const updated = await updateModelRoute(routeId, { enabled: false }, controller.signal)
    if (
      updated.id !== routeId ||
      updated.model_id !== modelId ||
      !isCurrentRouteOperation(controller, routeId, modelId, 'disable')
    ) return
    replaceRoute(updated)
    ElMessage.success(`路由“${updated.upstream_model}”已停用`)
  } catch (error: unknown) {
    if (isCurrentRouteOperation(controller, routeId, modelId, 'disable')) {
      ElMessage.error(errorText(error, '模型路由停用失败'))
    }
  } finally {
    operationControllers.delete(controller)
    if (isCurrentRouteOperation(controller, routeId, modelId, 'disable')) {
      finishRouteOperation(routeId, modelId, 'disable')
    }
  }
}

async function recoverRoute(routeId: number, modelId: number): Promise<void> {
  if (
    !catalogReady.value ||
    loading.value ||
    controlsLocked.value ||
    !allRoutes.value.some((route) => route.id === routeId && route.model_id === modelId) ||
    !beginRouteOperation(routeId, modelId, 'recover')
  ) return
  const controller = operationController()
  try {
    const updated = await recoverModelRoute(routeId, controller.signal)
    if (
      updated.id !== routeId ||
      updated.model_id !== modelId ||
      !isCurrentRouteOperation(controller, routeId, modelId, 'recover')
    ) return
    replaceRoute(updated)
    ElMessage.success(`路由“${updated.upstream_model}”已恢复`)
  } catch (error: unknown) {
    if (isCurrentRouteOperation(controller, routeId, modelId, 'recover')) {
      ElMessage.error(errorText(error, '模型路由恢复失败'))
    }
  } finally {
    operationControllers.delete(controller)
    if (isCurrentRouteOperation(controller, routeId, modelId, 'recover')) {
      finishRouteOperation(routeId, modelId, 'recover')
    }
  }
}

onMounted(() => {
  void load()
})

onBeforeUnmount(() => {
  mounted = false
  loadGeneration += 1
  modelDrawerSession += 1
  routeDrawerSession += 1
  loadController?.abort()
  modelSaveController?.abort()
  routeSaveController?.abort()
  for (const controller of operationControllers) controller.abort()
  operationControllers.clear()
})
</script>

<template>
  <div class="route-page">
    <PageHeader
      :title="auth.isAdmin ? '模型管理' : '可用模型'"
      :description="auth.isAdmin ? '管理对外模型名称、用户价格与供应商路由。' : '浏览当前可调用的模型与计费价格。'"
    >
      <template v-if="auth.isAdmin" #actions>
        <ElButton
          data-test="create-model"
          type="primary"
          :disabled="!catalogReady || loading || controlsLocked"
          @click="openCreateModel"
        >
          <ElIcon><Plus /></ElIcon>
          新建模型
        </ElButton>
        <a v-if="auth.isAdmin" class="comparison-link" :href="priceComparisonUrl">价格对比</a>
      </template>
    </PageHeader>

    <section class="model-panel page-card" aria-labelledby="model-list-heading">
      <div class="panel-toolbar">
        <div>
          <h2 id="model-list-heading">模型列表</h2>
          <p>共 {{ models.length }} 个模型</p>
        </div>
        <div class="toolbar-filters">
          <ViewStyleToggle v-if="auth.isAdmin" v-model="modelViewStyle" label="模型" @update:model-value="saveModelViewStyle" />
          <select v-if="auth.isAdmin" v-model="categoryFilter" data-test="model-category-filter" aria-label="按模型分类筛选">
            <option value="all">全部分类</option>
            <option v-for="category in [...new Set(models.map(model => model.category ?? 'custom'))].sort()" :key="category" :value="category">{{ category }}</option>
          </select>
          <label v-if="auth.isAdmin" class="deprecated-model-filter"><input v-model="hideDeprecatedModels" type="checkbox" data-test="hide-deprecated-models">隐藏过时模型</label>
          <ElInput
            v-model="searchText"
            data-test="model-search"
            class="model-search"
            clearable
            placeholder="搜索显示名称或规范名称"
            aria-label="搜索模型"
          >
            <template #prefix><ElIcon><Search /></ElIcon></template>
          </ElInput>
        </div>
      </div>

      <div
        v-if="auth.isAdmin"
        class="model-status-tabs"
        data-test="model-status-tabs"
        role="group"
        aria-label="按模型状态筛选"
      >
        <button
          type="button"
          :aria-pressed="modelStatusFilter === 'all'"
          :class="{ 'is-active': modelStatusFilter === 'all' }"
          @click="modelStatusFilter = 'all'"
        >
          全部模型 <span>{{ filteredModels.length }}</span>
        </button>
        <button
          type="button"
          :aria-pressed="modelStatusFilter === 'enabled'"
          :class="{ 'is-active': modelStatusFilter === 'enabled' }"
          @click="modelStatusFilter = 'enabled'"
        >
          已启用 <span>{{ enabledModels.length }}</span>
        </button>
        <button
          type="button"
          :aria-pressed="modelStatusFilter === 'disabled'"
          :class="{ 'is-active': modelStatusFilter === 'disabled' }"
          @click="modelStatusFilter = 'disabled'"
        >
          已停用 <span>{{ disabledModels.length }}</span>
        </button>
      </div>

      <div v-if="loading" class="loading-grid" aria-label="正在加载模型">
        <ElSkeleton v-for="index in 3" :key="index" animated>
          <template #template><ElSkeletonItem variant="rect" class="card-skeleton" /></template>
        </ElSkeleton>
      </div>

      <ElResult v-else-if="loadError" icon="error" title="模型列表加载失败" :sub-title="loadError">
        <template #extra><ElButton type="primary" @click="load">重新加载</ElButton></template>
      </ElResult>

      <div v-else-if="visibleModels.length > 0" class="resource-groups">
        <ResourceStatusGroup
          v-if="auth.isAdmin && modelStatusFilter !== 'disabled' && availableModels.length > 0"
          data-test="available-model-group"
          status="enabled"
          title="可用"
          :count="availableModels.length"
        >
          <div class="models-grid" :class="`is-${modelViewStyle}`">
            <ModelCard
              v-for="model in availableModels"
              :key="model.id"
              :data-test="`model-card-${String(model.id)}`"
              :model="model"
              :compact="modelViewStyle === 'list'"
              :routes="routesByModel.get(model.id) ?? []"
              :providers="providers"
              :loading="controlsLocked"
              :routes-loading="routesLoading"
              :route-expansion="{ expanded: expandedRouteModelIds.has(model.id) }"
              :non-deletable="nonDeletableModelIds.has(model.id)"
              :readonly="!auth.isAdmin"
              @edit="openEditModel"
              @delete="removeModel"
              @disable="disableModel"
              @toggle="toggleModel"
              @test="openModelTest"
              @edit-route="openEditRoute"
              @delete-route="removeRoute"
              @disable-route="disableRoute"
              @recover-route="recoverRoute"
              @update:routes-expanded="setRoutesExpanded(model.id, $event)"
              @create-route="openCreateRouteForModel(model.id)"
            />
          </div>
        </ResourceStatusGroup>
        <ResourceStatusGroup
          v-if="auth.isAdmin && modelStatusFilter !== 'disabled' && noUsableRouteModels.length > 0"
          data-test="no-usable-route-model-group"
          status="warning"
          title="无可用路由"
          :count="noUsableRouteModels.length"
        >
          <div class="models-grid" :class="`is-${modelViewStyle}`">
            <ModelCard
              v-for="model in noUsableRouteModels"
              :key="model.id"
              :data-test="`model-card-${String(model.id)}`"
              :model="model"
              :compact="modelViewStyle === 'list'"
              :routes="routesByModel.get(model.id) ?? []"
              :providers="providers"
              :loading="controlsLocked"
              :routes-loading="routesLoading"
              :route-expansion="{ expanded: expandedRouteModelIds.has(model.id) }"
              :non-deletable="nonDeletableModelIds.has(model.id)"
              :readonly="!auth.isAdmin"
              @edit="openEditModel"
              @delete="removeModel"
              @disable="disableModel"
              @toggle="toggleModel"
              @test="openModelTest"
              @edit-route="openEditRoute"
              @delete-route="removeRoute"
              @disable-route="disableRoute"
              @recover-route="recoverRoute"
              @update:routes-expanded="setRoutesExpanded(model.id, $event)"
              @create-route="openCreateRouteForModel(model.id)"
            />
          </div>
        </ResourceStatusGroup>
        <ResourceStatusGroup
          v-if="auth.isAdmin && modelStatusFilter !== 'disabled' && unhealthyRouteModels.length > 0"
          data-test="unhealthy-route-model-group"
          status="danger"
          title="无健康路由"
          :count="unhealthyRouteModels.length"
        >
          <div class="models-grid" :class="`is-${modelViewStyle}`">
            <ModelCard
              v-for="model in unhealthyRouteModels"
              :key="model.id"
              :data-test="`model-card-${String(model.id)}`"
              :model="model"
              :compact="modelViewStyle === 'list'"
              :routes="routesByModel.get(model.id) ?? []"
              :providers="providers"
              :loading="controlsLocked"
              :routes-loading="routesLoading"
              :route-expansion="{ expanded: expandedRouteModelIds.has(model.id) }"
              :non-deletable="nonDeletableModelIds.has(model.id)"
              :readonly="!auth.isAdmin"
              @edit="openEditModel"
              @delete="removeModel"
              @disable="disableModel"
              @toggle="toggleModel"
              @test="openModelTest"
              @edit-route="openEditRoute"
              @delete-route="removeRoute"
              @disable-route="disableRoute"
              @recover-route="recoverRoute"
              @update:routes-expanded="setRoutesExpanded(model.id, $event)"
              @create-route="openCreateRouteForModel(model.id)"
            />
          </div>
        </ResourceStatusGroup>
        <ResourceStatusGroup
          v-if="auth.isAdmin && modelStatusFilter !== 'enabled' && disabledModels.length > 0"
          data-test="disabled-model-group"
          status="disabled"
          title="已停用"
          :count="disabledModels.length"
        >
          <div class="models-grid" :class="`is-${modelViewStyle}`">
            <ModelCard
              v-for="model in disabledModels"
              :key="model.id"
              :data-test="`model-card-${String(model.id)}`"
              :model="model"
              :compact="modelViewStyle === 'list'"
              :routes="routesByModel.get(model.id) ?? []"
              :providers="providers"
              :loading="controlsLocked"
              :routes-loading="routesLoading"
              :route-expansion="{ expanded: expandedRouteModelIds.has(model.id) }"
              :non-deletable="nonDeletableModelIds.has(model.id)"
              :readonly="!auth.isAdmin"
              @edit="openEditModel"
              @delete="removeModel"
              @disable="disableModel"
              @toggle="toggleModel"
              @test="openModelTest"
              @edit-route="openEditRoute"
              @delete-route="removeRoute"
              @disable-route="disableRoute"
              @recover-route="recoverRoute"
              @update:routes-expanded="setRoutesExpanded(model.id, $event)"
              @create-route="openCreateRouteForModel(model.id)"
            />
          </div>
        </ResourceStatusGroup>
        <div v-if="!auth.isAdmin" class="models-grid is-card">
          <ModelCard
            v-for="model in enabledModels"
            :key="model.id"
            :data-test="`model-card-${String(model.id)}`"
            :model="model"
            :routes="[]"
            :providers="[]"
            readonly
          />
        </div>
      </div>

      <ElEmpty
        v-else
        :description="searchText.trim() === '' && categoryFilter === 'all' ? '暂无模型' : '没有匹配的模型'"
      />
    </section>

    <ModelFormDrawer
      v-if="auth.isAdmin"
      :model-value="modelDrawerOpen"
      :model="editingModel"
      :submitting="modelSubmitting"
      @update:model-value="setModelDrawerOpen"
      @submit="saveModel"
    />
    <RouteFormDrawer
      v-if="auth.isAdmin"
      :model-value="routeDrawerOpen"
      :model="models.find((m) => m.id === routeDrawerModelId) ?? null"
      :route="editingRoute"
      :providers="providers"
      :provider-models="providerModels"
      :submitting="routeSubmitting"
      @update:model-value="setRouteDrawerOpen"
      @submit="saveRoute"
    />
    <ModelTestDialog
      v-if="auth.isAdmin"
      v-model="testDialogOpen"
      :model-name="testModelName"
      :model-id="testModelId"
      :user-id="auth.user?.id ?? 0"
    />
  </div>
</template>

<style scoped>
.model-panel {
  overflow: hidden;
}

.panel-toolbar {
  display: flex;
  gap: 1rem;
  align-items: center;
  justify-content: space-between;
  padding: 1rem 1.25rem;
  border-bottom: 1px solid var(--gateway-border);
}

.model-status-tabs {
  display: flex;
  gap: 1.75rem;
  padding: 0 1.25rem;
  border-bottom: 1px solid var(--gateway-border);
}

.model-status-tabs button {
  position: relative;
  display: inline-flex;
  gap: 0.45rem;
  align-items: center;
  padding: 0.9rem 0 0.8rem;
  color: var(--gateway-muted);
  font: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  background: transparent;
  border: 0;
  cursor: pointer;
}

.model-status-tabs button::after {
  position: absolute;
  right: 0;
  bottom: -1px;
  left: 0;
  height: 2px;
  background: transparent;
  border-radius: 999px 999px 0 0;
  content: '';
}

.model-status-tabs button:hover,
.model-status-tabs button.is-active {
  color: var(--gateway-brand);
}

.model-status-tabs button.is-active::after {
  background: var(--gateway-brand);
}

.model-status-tabs span {
  min-width: 1.45rem;
  padding: 0.1rem 0.38rem;
  color: #64748b;
  font-size: 0.75rem;
  text-align: center;
  background: #f1f5f9;
  border-radius: 999px;
}

.panel-toolbar h2,
.panel-toolbar p {
  margin: 0;
}

.panel-toolbar h2 {
  font-size: 1.1rem;
}

.panel-toolbar p,
.muted {
  margin-top: 0.25rem;
  color: var(--gateway-muted);
  font-size: 0.875rem;
}

.toolbar-filters {
  display: flex;
  gap: 1rem;
  align-items: center;
  flex-wrap: wrap;
}

.deprecated-model-filter { display: inline-flex; align-items: center; gap: .35rem; color: var(--gateway-muted); font-size: .8rem; white-space: nowrap; }
.deprecated-model-filter input { accent-color: #2563eb; }

.model-search {
  width: min(100%, 25rem);
}

.loading-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 340px), 1fr));
  gap: 0.75rem;
  padding: 1rem;
}

.card-skeleton {
  height: 220px;
}

.resource-groups {
  display: grid;
  gap: 0.75rem;
  padding: 1rem;
}

.models-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 1rem;
  align-items: start;
}

.models-grid.is-list { grid-template-columns: minmax(0, 1fr); gap: .4rem; }
.models-grid.is-list :deep(.model-card) {
  display: grid;
  grid-template-columns: minmax(15rem, 1.25fr) minmax(0, 2fr) auto;
  gap: .2rem 1rem;
  align-items: center;
  padding: .65rem .85rem;
  border-radius: .65rem;
  background: white;
  box-shadow: none;
}
.models-grid.is-list :deep(.card-header) { grid-column: 1; grid-row: 1; margin: 0; }
.models-grid.is-list :deep(.model-name) { font-size: .88rem; }
.models-grid.is-list :deep(.card-actions) { grid-column: 3; grid-row: 1 / span 2; margin: 0; gap: .3rem; }
.models-grid.is-list :deep(.card-actions .el-button + .el-button) { margin-left: 0; }
.models-grid.is-list :deep(.card-body) { display: contents; }
.models-grid.is-list :deep(.canonical-info) { grid-column: 1; grid-row: 2; min-width: 0; }
.models-grid.is-list :deep(.copyable-code) { max-width: 100%; padding: .1rem .3rem; background: #f1f5f9; }
.models-grid.is-list :deep(.copyable-code code) { overflow: hidden; text-overflow: ellipsis; font-size: .7rem; }
.models-grid.is-list :deep(.model-types) { grid-column: 2; grid-row: 2; gap: .35rem; }
.models-grid.is-list :deep(.compact-price-summary) { grid-column: 2; grid-row: 1; }
.models-grid.is-list :deep(.model-fee-panel) { grid-column: 1 / -1; grid-row: 4; margin-top: .5rem; }
.models-grid.is-list :deep(.basic-info) { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.models-grid.is-list :deep(.routes-section) { grid-column: 1 / -1; grid-row: 3; display: flex; flex-wrap: wrap; gap: .4rem 1rem; align-items: center; margin: .25rem 0 0; padding: .4rem 0 0; background: transparent; }
.models-grid.is-list :deep(.routes-header) { display: contents; }
.models-grid.is-list :deep(.routes-toggle) { gap: .5rem; }
.models-grid.is-list :deep(.routes-toggle .section-title) { font-size: .7rem; }
.models-grid.is-list :deep(.routes-header > .el-button) { order: 2; margin-left: auto; }
.models-grid.is-list :deep(.routes-collapsed) { flex: 1; min-width: 0; padding: 0; }
.models-grid.is-list :deep(.collapsed-routes) { flex-wrap: nowrap; gap: .3rem; overflow: hidden; }
.models-grid.is-list :deep(.collapsed-route-tag) { min-width: 0; }
.models-grid.is-list :deep(.collapsed-route-tag .el-tag) { display: block; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.models-grid.is-list :deep(.routes-grid) { flex-basis: 100%; }
.models-grid.is-list :deep(.routes-empty),
.models-grid.is-list :deep(.routes-loading) { padding: 0; background: transparent; border: 0; }
.models-grid.is-list :deep(.empty-text) { font-size: .72rem; }

@media (max-width: 1050px) {
  .models-grid.is-list :deep(.model-card) { grid-template-columns: minmax(0, 1fr) auto; }
  .models-grid.is-list :deep(.card-actions) { grid-column: 2; grid-row: 1 / span 2; }
  .models-grid.is-list :deep(.compact-price-summary) { grid-column: 1 / -1; grid-row: 3; flex-wrap: wrap; gap: .65rem; }
  .models-grid.is-list :deep(.model-types) { grid-column: 1 / -1; grid-row: 4; }
  .models-grid.is-list :deep(.routes-section) { grid-row: 5; }
  .models-grid.is-list :deep(.model-fee-panel) { grid-row: 6; }
}
@media (max-width: 540px) {
  .models-grid.is-list :deep(.model-card) { grid-template-columns: minmax(0, 1fr); }
  .models-grid.is-list :deep(.card-actions) { grid-column: 1; grid-row: 5; justify-content: flex-start; }
  .models-grid.is-list :deep(.routes-section) { grid-row: 6; }
  .models-grid.is-list :deep(.model-fee-panel) { grid-row: 7; }
  .models-grid.is-list :deep(.routes-toggle) { flex-wrap: wrap; }
  .models-grid.is-list :deep(.routes-grid) { grid-template-columns: minmax(0, 1fr); }
  .models-grid.is-list :deep(.collapsed-routes) { flex-wrap: wrap; }
}

code,
.decimal-value {
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  white-space: nowrap;
}

.tag-list,
.row-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem;
  align-items: center;
}

.row-actions {
  flex-wrap: nowrap;
}

.row-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

.actions-column {
  width: 12rem;
}

@media (max-width: 1180px) {
  .models-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .panel-toolbar {
    align-items: stretch;
    flex-direction: column;
  }

  .toolbar-filters {
    flex-direction: column;
  }

  .model-search {
    width: 100%;
  }

  .model-status-tabs {
    gap: 1rem;
    overflow-x: auto;
  }

  .model-status-tabs button {
    flex: 0 0 auto;
  }

  .loading-grid,
  .models-grid {
    grid-template-columns: 1fr;
  }

  .resource-groups {
    padding: 0.75rem;
  }
}
</style>
