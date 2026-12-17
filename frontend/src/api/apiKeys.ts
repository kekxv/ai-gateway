import { apiClient } from './client'
import type {
  ApiKeyCreate,
  ApiKeyCreatedResponse,
  ApiKeyResponse,
  ApiKeyUpdate,
  SelfApiKeyCreate,
  SelfApiKeyUpdate,
} from './types'

function signalConfig(signal?: AbortSignal): { signal: AbortSignal } | undefined {
  return signal === undefined ? undefined : { signal }
}

export async function listApiKeys(
  userId?: number,
  signal?: AbortSignal,
): Promise<ApiKeyResponse[]> {
  const config = {
    ...signalConfig(signal),
    params: userId === undefined ? undefined : { user_id: userId },
  }
  const { data } = await apiClient.get<ApiKeyResponse[]>('/admin/api-keys', config)
  return data
}

export async function createApiKey(
  payload: ApiKeyCreate,
  signal?: AbortSignal,
): Promise<ApiKeyCreatedResponse> {
  const { data } = await apiClient.post<ApiKeyCreatedResponse>(
    '/admin/api-keys',
    payload,
    signalConfig(signal),
  )
  return data
}

export async function updateApiKey(
  apiKeyId: number,
  payload: ApiKeyUpdate,
  signal?: AbortSignal,
): Promise<ApiKeyResponse> {
  const { data } = await apiClient.patch<ApiKeyResponse>(
    `/admin/api-keys/${String(apiKeyId)}`,
    payload,
    signalConfig(signal),
  )
  return data
}

export async function deleteApiKey(apiKeyId: number, signal?: AbortSignal): Promise<void> {
  await apiClient.delete(`/admin/api-keys/${String(apiKeyId)}`, signalConfig(signal))
}

export async function rotateApiKey(
  apiKeyId: number,
  signal?: AbortSignal,
): Promise<ApiKeyCreatedResponse> {
  const { data } = await apiClient.post<ApiKeyCreatedResponse>(
    `/admin/api-keys/${String(apiKeyId)}/rotate`,
    undefined,
    signalConfig(signal),
  )
  return data
}

export async function listOwnApiKeys(signal?: AbortSignal): Promise<ApiKeyResponse[]> {
  const { data } = await apiClient.get<ApiKeyResponse[]>('/user/api-keys', signalConfig(signal))
  return data
}

export async function createOwnApiKey(
  payload: SelfApiKeyCreate,
  signal?: AbortSignal,
): Promise<ApiKeyCreatedResponse> {
  const { data } = await apiClient.post<ApiKeyCreatedResponse>(
    '/user/api-keys',
    payload,
    signalConfig(signal),
  )
  return data
}

const MODEL_TEST_KEY_STORAGE_PREFIX = 'gateway.model-test-key.'

interface StoredModelTestKey {
  id: number
  key: string
}

export async function getOrCreateModelTestApiKey(
  userId: number,
  signal?: AbortSignal,
): Promise<StoredModelTestKey> {
  const storageKey = `${MODEL_TEST_KEY_STORAGE_PREFIX}${String(userId)}`
  const stored = localStorage.getItem(storageKey)
  if (stored !== null) {
    try {
      const parsed: unknown = JSON.parse(stored)
      if (typeof parsed === 'object' && parsed !== null) {
        const candidate = parsed as Record<string, unknown>
        if (typeof candidate.id === 'number' && typeof candidate.key === 'string' && candidate.key !== '') {
          return { id: candidate.id, key: candidate.key }
        }
      }
    } catch {
      // Discard malformed session data and make a fresh test key.
    }
    localStorage.removeItem(storageKey)
  }

  const created = await createOwnApiKey({ name: '模型测试' }, signal)
  const result = { id: created.id, key: created.key }
  localStorage.setItem(storageKey, JSON.stringify(result))
  return result
}

export function forgetModelTestApiKey(userId: number): void {
  localStorage.removeItem(`${MODEL_TEST_KEY_STORAGE_PREFIX}${String(userId)}`)
}

export async function updateOwnApiKey(
  apiKeyId: number,
  payload: SelfApiKeyUpdate,
  signal?: AbortSignal,
): Promise<ApiKeyResponse> {
  const { data } = await apiClient.patch<ApiKeyResponse>(
    `/user/api-keys/${String(apiKeyId)}`,
    payload,
    signalConfig(signal),
  )
  return data
}

export async function deleteOwnApiKey(apiKeyId: number, signal?: AbortSignal): Promise<void> {
  await apiClient.delete(`/user/api-keys/${String(apiKeyId)}`, signalConfig(signal))
}

export async function rotateOwnApiKey(
  apiKeyId: number,
  signal?: AbortSignal,
): Promise<ApiKeyCreatedResponse> {
  const { data } = await apiClient.post<ApiKeyCreatedResponse>(
    `/user/api-keys/${String(apiKeyId)}/rotate`,
    undefined,
    signalConfig(signal),
  )
  return data
}
