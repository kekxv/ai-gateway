<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { ElButton, ElDialog, ElInput } from 'element-plus'
import { forgetModelTestApiKey, getOrCreateModelTestApiKey } from '@/api/apiKeys'
import 'element-plus/theme-chalk/el-button.css'
import 'element-plus/theme-chalk/el-dialog.css'
import 'element-plus/theme-chalk/el-input.css'

const props = defineProps<{
  modelValue: boolean
  modelName: string
  modelId?: number | null
  userId: number
  title?: string
}>()

const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const message = ref('你好，请用一句话介绍自己。')
const loading = ref(false)
const result = ref<{ success: boolean; message: string } | null>(null)
let controller: AbortController | null = null
onBeforeUnmount(() => controller?.abort())

watch(() => props.modelValue, open => {
  if (open) result.value = null
  else {
    controller?.abort()
    loading.value = false
  }
})

function close(): void {
  if (!loading.value) emit('update:modelValue', false)
}

function stop(): void {
  controller?.abort()
}

function errorMessage(value: unknown): string | undefined {
  if (typeof value !== 'object' || value === null) return undefined
  const body = value as Record<string, unknown>
  if (typeof body.detail === 'string') return body.detail
  if (typeof body.detail === 'object' && body.detail !== null && typeof (body.detail as Record<string, unknown>).message === 'string') {
    return (body.detail as Record<string, unknown>).message as string
  }
  if (typeof body.error === 'object' && body.error !== null && typeof (body.error as Record<string, unknown>).message === 'string') {
    return (body.error as Record<string, unknown>).message as string
  }
  return undefined
}

async function test(): Promise<void> {
  const text = message.value.trim()
  if (!text) { result.value = { success: false, message: '请输入测试消息' }; return }
  if (props.modelId === null) { result.value = { success: false, message: '该供应商模型尚未关联公共模型，暂时无法通过网关测试' }; return }

  controller?.abort()
  controller = new AbortController()
  const activeController = controller
  loading.value = true
  result.value = null
  let output = ''
  try {
    const testKey = await getOrCreateModelTestApiKey(props.userId, activeController.signal)

    const response = await fetch('/v1/responses', {
      method: 'POST',
      headers: { Authorization: `Bearer ${testKey.key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model: props.modelName,
        input: text,
        max_output_tokens: 200,
        stream: true,
      }),
      signal: controller.signal,
    })
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null)
      if (response.status === 401 || response.status === 403) forgetModelTestApiKey(props.userId)
      result.value = { success: false, message: `请求失败：${errorMessage(body) ?? `HTTP ${String(response.status)}`}` }
      return
    }
    const reader = response.body?.getReader()
    if (!reader) { result.value = { success: false, message: '响应不支持流式读取' }; return }
    const decoder = new TextDecoder()
    let buffer = ''
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() ?? ''
      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed.startsWith('data: ') || trimmed === 'data: [DONE]') continue
        try {
          const body: unknown = JSON.parse(trimmed.slice(6))
          if (typeof body !== 'object' || body === null) continue
          const event = body as Record<string, unknown>
          let content: unknown
          if (event.type === 'response.output_text.delta') content = event.delta
          else {
            const choice = event.choices
            if (Array.isArray(choice) && typeof choice[0] === 'object' && choice[0] !== null) {
              const item = choice[0] as Record<string, unknown>
              const delta = item.delta
              const messageBody = item.message
              content = typeof delta === 'object' && delta !== null
                ? (delta as Record<string, unknown>).content
                : typeof messageBody === 'object' && messageBody !== null
                  ? (messageBody as Record<string, unknown>).content
                  : undefined
            }
          }
          if (typeof content === 'string') { output += content; result.value = { success: true, message: output } }
        } catch { /* ignore incomplete SSE frames */ }
      }
    }
    if (!output) result.value = { success: false, message: '未收到响应内容' }
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') return
    result.value = { success: false, message: error instanceof Error ? error.message : '创建测试密钥或发送请求失败' }
  } finally {
    loading.value = false
    if (controller === activeController) controller = null
  }
}
</script>

<template>
  <ElDialog
    :model-value="modelValue"
    :title="title ?? `测试模型：${modelName}`"
    width="min(92vw, 36rem)"
    :close-on-click-modal="!loading"
    :close-on-press-escape="!loading"
    :show-close="!loading"
    destroy-on-close
    data-test="model-test-dialog"
    @update:model-value="value => emit('update:modelValue', value)"
  >
    <div class="model-test-form">
      <p class="model-test-hint">当前账号首次测试时会创建一个通用“模型测试”Key，之后重复使用。所有模型测试请求都会关联到这个 Key，可在接口密钥管理中停用。</p>
      <ElInput v-model="message" type="textarea" :rows="3" maxlength="500" show-word-limit placeholder="输入测试消息" data-test="model-test-message" />
      <div v-if="result" class="model-test-result" :class="result.success ? 'success' : 'error'" data-test="model-test-result">
        <strong>{{ result.success ? '✓ 成功' : '✗ 失败' }}</strong>
        <pre>{{ result.message }}</pre>
      </div>
    </div>
    <template #footer>
      <ElButton :disabled="loading" @click="close">关闭</ElButton>
      <ElButton v-if="!loading" type="primary" data-test="model-test-submit" @click="test">发送测试消息</ElButton>
      <ElButton v-else type="danger" @click="stop">停止</ElButton>
    </template>
  </ElDialog>
</template>

<style scoped>
.model-test-form { display: grid; gap: 1rem; }
.model-test-hint { margin: 0; color: var(--el-text-color-secondary); font-size: .875rem; }
.model-test-result { padding: .75rem; border-radius: .35rem; white-space: pre-wrap; }
.model-test-result.success { color: var(--el-color-success); background: var(--el-color-success-light-9); }
.model-test-result.error { color: var(--el-color-danger); background: var(--el-color-danger-light-9); }
.model-test-result pre { margin: .5rem 0 0; white-space: pre-wrap; word-break: break-word; font: inherit; color: inherit; }
</style>
