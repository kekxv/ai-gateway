import { apiClient } from './client'
import type {
  ModelSyncResult,
  ProviderBalanceBatchResult,
  ProviderBalanceDetectionResult,
  ProviderBalanceSyncResult,
  ProviderCreate,
  ProviderModelPriceSyncResult,
  ProviderModel,
  ProviderModelCreate,
  ProviderModelUpdate,
  ProviderModelPublicCreate,
  ModelResponse,
  ProviderResponse,
  ProviderUpdate,
  ProviderUpstreamPricingPreview,
} from './types'

export async function listProviderModels(
  providerId: number,
  signal?: AbortSignal,
): Promise<ProviderModel[]> {
  const { data } = await apiClient.get<ProviderModel[]>(
    `/admin/providers/${String(providerId)}/models`,
    signal === undefined ? undefined : { signal },
  )
  return data
}

export async function createProviderModel(
  providerId: number,
  payload: ProviderModelCreate,
): Promise<ProviderModel> {
  const { data } = await apiClient.post<ProviderModel>(
    `/admin/providers/${String(providerId)}/models`, payload,
  )
  return data
}

export async function updateProviderModel(
  modelId: number,
  payload: ProviderModelUpdate,
): Promise<ProviderModel> {
  const { data } = await apiClient.patch<ProviderModel>(
    `/admin/provider-models/${String(modelId)}`, payload,
  )
  return data
}

export async function createPublicModelForProviderModel(
  providerModelId: number,
  payload: ProviderModelPublicCreate,
  signal?: AbortSignal,
): Promise<ModelResponse> {
  const { data } = await apiClient.post<ModelResponse>(
    `/admin/provider-models/${String(providerModelId)}/public-model`, payload,
    signal === undefined ? undefined : { signal },
  )
  return data
}

export async function listProviders(signal?: AbortSignal): Promise<ProviderResponse[]> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.get<ProviderResponse[]>('/admin/providers', config)
  return data
}

export async function getProvider(
  providerId: number,
  signal?: AbortSignal,
): Promise<ProviderResponse> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.get<ProviderResponse>(
    `/admin/providers/${String(providerId)}`,
    config,
  )
  return data
}

export async function createProvider(
  payload: ProviderCreate,
  signal?: AbortSignal,
): Promise<ProviderResponse> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.post<ProviderResponse>('/admin/providers', payload, config)
  return data
}

export async function updateProvider(
  providerId: number,
  payload: ProviderUpdate,
  signal?: AbortSignal,
): Promise<ProviderResponse> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.patch<ProviderResponse>(
    `/admin/providers/${String(providerId)}`,
    payload,
    config,
  )
  return data
}

export async function deleteProvider(providerId: number, signal?: AbortSignal): Promise<void> {
  const config = signal === undefined ? undefined : { signal }
  await apiClient.delete(`/admin/providers/${String(providerId)}`, config)
}

export async function discoverProviderModels(
  providerId: number,
  signal?: AbortSignal,
): Promise<Record<string, string[]>> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.get<Record<string, string[]>>(
    `/admin/providers/${String(providerId)}/discover-models`,
    config,
  )
  return data
}

export async function syncProviderModels(
  providerId: number,
  models?: string[] | null,
  signal?: AbortSignal,
): Promise<ModelSyncResult> {
  const config = signal === undefined ? undefined : { signal }
  const payload = models !== undefined && models !== null ? { models } : undefined
  const { data } = await apiClient.post<ModelSyncResult>(
    `/admin/providers/${String(providerId)}/sync-models`,
    payload,
    config,
  )
  return data
}

export async function syncProviderBalance(
  providerId: number,
  signal?: AbortSignal,
): Promise<ProviderBalanceSyncResult> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.post<ProviderBalanceSyncResult>(
    `/admin/providers/${String(providerId)}/balance/sync`,
    undefined,
    config,
  )
  return data
}

export async function syncAllProviderBalances(
  signal?: AbortSignal,
): Promise<ProviderBalanceBatchResult> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.post<ProviderBalanceBatchResult>(
    '/admin/providers/balance/sync',
    undefined,
    config,
  )
  return data
}

export async function getProviderUpstreamPricing(
  providerId: number,
  signal?: AbortSignal,
): Promise<ProviderUpstreamPricingPreview> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.get<ProviderUpstreamPricingPreview>(
    `/admin/providers/${String(providerId)}/upstream-pricing`,
    config,
  )
  return data
}

export async function syncProviderModelPrices(
  providerId: number,
  group: string | null,
  signal?: AbortSignal,
): Promise<ProviderModelPriceSyncResult> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.post<ProviderModelPriceSyncResult>(
    `/admin/providers/${String(providerId)}/sync-model-prices`,
    { group },
    config,
  )
  return data
}

export async function detectProviderBalance(
  providerId: number,
  signal?: AbortSignal,
): Promise<ProviderBalanceDetectionResult> {
  const config = signal === undefined ? undefined : { signal }
  const { data } = await apiClient.post<ProviderBalanceDetectionResult>(
    `/admin/providers/${String(providerId)}/balance/detect`,
    undefined,
    config,
  )
  return data
}
