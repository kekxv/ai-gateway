<script setup lang="ts">
import { computed } from 'vue'
import { Delete, Edit, Link, PriceTag, Refresh, SwitchButton, Wallet, Connection } from '@element-plus/icons-vue'
import { ElButton, ElIcon, ElTag } from 'element-plus'
import type { BalanceQueryType, Protocol, ProviderResponse } from '@/api/types'
import StatusTag from '@/components/common/StatusTag.vue'
import { formatBalanceAmount } from '@/utils/format'

const props = defineProps<{
  provider: ProviderResponse
  loading?: boolean
  nonDeletable?: boolean
}>()

const emit = defineEmits<{
  edit: [provider: ProviderResponse]
  delete: [provider: ProviderResponse]
  sync: [provider: ProviderResponse]
  balance: [provider: ProviderResponse]
  prices: [provider: ProviderResponse]
  models: [provider: ProviderResponse]
  toggle: [provider: ProviderResponse]
}>()

const protocolLabels: Readonly<Record<Protocol, string>> = {
  openai: 'OpenAI',
  claude: 'Claude',
  gemini: 'Gemini',
  systemone: 'System One / Jev',
}

const balanceTypeLabels: Readonly<Record<BalanceQueryType, string>> = {
  new_api: 'new-api / one-api',
  sub2api: 'sub2api',
  deepseek: 'DeepSeek',
  openrouter: 'OpenRouter',
  custom: '自定义接口',
}

const balance = computed(() => props.provider.balance ?? null)
const balanceConfigured = computed(() => balance.value?.query_type != null)
const balanceTypeLabel = computed(() =>
  balance.value?.query_type == null ? '未配置' : balanceTypeLabels[balance.value.query_type],
)
const balanceAmount = computed(() =>
  formatBalanceAmount(balance.value?.amount ?? null, balance.value?.currency ?? null),
)
const balanceError = computed(() => balance.value?.error ?? null)

const providerHomeUrl = computed(() => {
  try {
    const homepageUrl = props.provider.homepage_url
    if (homepageUrl === undefined || homepageUrl === null || homepageUrl === '') return null
    const url = new URL(homepageUrl)
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null
    url.username = ''
    url.password = ''
    return url.toString().replace(/\/$/, '')
  } catch {
    return null
  }
})

function formatSyncTime(value: string | null): string {
  if (value === null) return '从未同步'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '时间未知'
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

function formatInterval(seconds: number): string {
  if (seconds % 3600 === 0) return `${String(seconds / 3600)} 小时`
  if (seconds % 60 === 0) return `${String(seconds / 60)} 分钟`
  return `${String(seconds)} 秒`
}

function formatMultiplier(value: number | string): string {
  const num = typeof value === 'string' ? parseFloat(value) : value
  if (Number.isNaN(num)) return '0.00'
  return num.toFixed(2)
}
</script>

<template>
  <div class="provider-card" :class="{ 'is-disabled': !provider.enabled }">
    <div class="card-header">
      <div class="provider-info">
        <h3 class="provider-name">{{ provider.name }}</h3>
        <StatusTag class="provider-status-tag" :status="provider.enabled ? 'enabled' : 'disabled'" />
        <a
          v-if="providerHomeUrl !== null"
          class="provider-home-link"
          :href="providerHomeUrl"
          target="_blank"
          rel="noopener noreferrer"
          :data-test="`provider-home-${String(provider.id)}`"
          :title="`打开 ${provider.name} 首页`"
        >
          <ElIcon :size="18"><Link /></ElIcon>
        </a>
      </div>
    </div>
    <div class="card-actions">
      <ElButton size="small" :data-test="`provider-models-${String(provider.id)}`" @click="emit('models', provider)">
        <ElIcon><Connection /></ElIcon>
        模型
      </ElButton>
      <ElButton
        size="small"
        :type="provider.enabled ? 'warning' : 'success'"
        plain
        :data-test="`toggle-provider-${String(provider.id)}`"
        :disabled="loading"
        @click="emit('toggle', provider)"
      >
        <ElIcon><SwitchButton /></ElIcon>
        {{ provider.enabled ? '停用' : '启用' }}
      </ElButton>
      <ElButton
        size="small"
        type="primary"
        :data-test="`sync-provider-${String(provider.id)}`"
        :loading="loading"
        :disabled="loading"
        @click="emit('sync', provider)"
      >
        <ElIcon><Refresh /></ElIcon>
        同步
      </ElButton>
      <ElButton
        size="small"
        :data-test="`sync-balance-${String(provider.id)}`"
        :loading="loading"
        :disabled="loading || !balanceConfigured"
        :title="balanceConfigured ? undefined : '请先在编辑面板中配置或检测余额接口'"
        @click="emit('balance', provider)"
      >
        <ElIcon><Wallet /></ElIcon>
        查余额
      </ElButton>
      <ElButton
        size="small"
        :data-test="`sync-prices-${String(provider.id)}`"
        :loading="loading"
        :disabled="loading"
        title="读取 new-api / one-api 上游倍率，补齐未设置价格的模型"
        @click="emit('prices', provider)"
      >
        <ElIcon><PriceTag /></ElIcon>
        同步价格
      </ElButton>
      <ElButton
        size="small"
        :data-test="`edit-provider-${String(provider.id)}`"
        :disabled="loading"
        @click="emit('edit', provider)"
      >
        <ElIcon><Edit /></ElIcon>
        编辑
      </ElButton>
      <ElButton
        size="small"
        type="danger"
        :data-test="`delete-provider-${String(provider.id)}`"
        :disabled="loading || nonDeletable"
        :title="nonDeletable ? '该供应商已有请求历史，请改为停用' : undefined"
        @click="emit('delete', provider)"
      >
        <ElIcon><Delete /></ElIcon>
        删除
      </ElButton>
    </div>

    <div class="card-body">
      <div class="info-section">
        <div class="info-row">
          <span class="label">模型同步：</span>
          <StatusTag
            :status="provider.auto_load_models ? 'healthy' : 'disabled'"
            :label="provider.auto_load_models ? '自动同步' : '手动同步'"
          />
        </div>
        <div class="info-row">
          <span class="label">同步间隔：</span>
          <span class="value">{{ formatInterval(provider.model_sync_interval_seconds) }}</span>
        </div>
        <div class="info-row">
          <span class="label">上次同步：</span>
          <span class="value">{{ formatSyncTime(provider.last_model_sync_at) }}</span>
        </div>
        <div class="info-row" data-test="provider-proxy-summary">
          <span class="label">出站代理：</span>
          <span class="value">
            {{
              provider.proxy.mode === 'custom'
                ? `${provider.proxy.url ?? '已配置'}${provider.proxy.has_auth ? '（已鉴权）' : ''}`
                : provider.proxy.mode === 'direct'
                  ? '强制直连'
                  : '继承全局'
            }}
          </span>
        </div>
        <div class="info-row">
          <span class="label">成本倍率：</span>
          <ElTag type="info" size="small">{{ formatMultiplier(provider.cost_multiplier) }}x</ElTag>
        </div>
        <div class="info-row">
          <span class="label">公开倍率：</span>
          <ElTag type="warning" size="small">{{ formatMultiplier(provider.public_multiplier) }}x</ElTag>
        </div>
        <div class="info-row" data-test="provider-balance-amount">
          <span class="label">上游余额：</span>
          <span class="value">{{ balanceAmount }}</span>
        </div>
        <div class="info-row" data-test="provider-balance-config">
          <span class="label">余额接口：</span>
          <span class="value">{{ balanceTypeLabel }}</span>
        </div>
        <div class="info-row" data-test="provider-balance-sync">
          <span class="label">余额同步：</span>
          <span class="value">
            {{
              balance?.query_type == null
                ? '未启用'
                : balance.auto_sync
                  ? `自动 · ${formatInterval(balance.sync_interval_seconds)}`
                  : '手动'
            }}
          </span>
        </div>
        <div class="info-row" data-test="provider-balance-updated">
          <span class="label">余额更新：</span>
          <span class="value">{{ formatSyncTime(balance?.updated_at ?? null) }}</span>
        </div>
      </div>

      <p
        v-if="balanceError !== null"
        class="balance-error"
        data-test="provider-balance-error"
        role="status"
      >
        余额查询失败：{{ balanceError }}
      </p>

      <div v-if="provider.protocols.length > 0" class="protocols-section">
        <div class="section-title">协议配置</div>
        <div class="protocols-grid">
          <div
            v-for="protocol in provider.protocols"
            :key="protocol.id"
            class="protocol-item"
            :class="{ 'is-disabled': !protocol.enabled }"
          >
            <ElTag
              class="provider-protocol-tag"
              :type="protocol.enabled ? 'primary' : 'info'"
              effect="plain"
              size="small"
            >
              {{ protocolLabels[protocol.protocol] }}
            </ElTag>
            <div class="protocol-details">
              <div class="protocol-url">{{ protocol.base_url }}</div>
              <div v-if="protocol.websocket_url" class="protocol-ws">
                WS: {{ protocol.websocket_url }}
              </div>
            </div>
          </div>
        </div>
      </div>
      <div v-else class="empty-protocols">
        <span class="muted">未配置协议</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.provider-card {
  background: linear-gradient(135deg, #ffffff 0%, #f8fafc 100%);
  border: 1px solid var(--gateway-border);
  border-radius: 12px;
  padding: 1rem;
  transition: border-color 0.2s, box-shadow 0.2s;
  box-shadow: 0 1px 3px rgb(0 0 0 / 0.05);
}

.provider-card:hover {
  border-color: var(--gateway-brand);
  box-shadow: 0 6px 16px rgb(37 99 235 / 0.1), 0 2px 6px rgb(0 0 0 / 0.06);
}

.provider-card.is-disabled {
  background: #f8fafc;
  border-color: #dbe4ee;
}

.card-header {
  display: flex;
  align-items: flex-start;
  margin-bottom: 0.5rem;
}

.provider-info {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  flex: 1;
  min-width: 0;
}

.provider-card :deep(.el-tag--success) {
  --el-tag-text-color: #166534;
}

.provider-home-link {
  display: inline-flex;
  align-items: center;
  color: #94a7c3;
  transition: color 0.2s;
}

.provider-home-link:hover {
  color: var(--gateway-brand);
}

.provider-name {
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  color: var(--gateway-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  letter-spacing: -0.01em;
}

.card-actions {
  display: flex;
  gap: 0.375rem;
  flex-wrap: wrap;
  justify-content: flex-end;
  margin-bottom: 0.875rem;
}

.card-actions :deep(.el-button) {
  padding: 0.3125rem 0.5625rem;
  font-size: 0.75rem;
}

.card-body {
  display: flex;
  flex-direction: column;
  gap: 0.875rem;
}

.info-section {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0.5rem 0.75rem;
  padding: 0.75rem;
  background: #f8fafc;
  border-radius: 8px;
  border: 1px solid #e2e8f0;
}

.info-row {
  display: flex;
  align-items: center;
  gap: 0.375rem;
  min-width: 0;
}

.info-row .label {
  color: var(--gateway-muted);
  font-size: 0.75rem;
  font-weight: 500;
  white-space: nowrap;
}

.info-row .value {
  color: var(--gateway-text);
  font-size: 0.8125rem;
  font-weight: 600;
  min-width: 0;
  overflow-wrap: anywhere;
}

.protocols-section {
  border-top: 1px solid var(--gateway-border);
  padding-top: 0.875rem;
}

.balance-error {
  margin: 0;
  padding: 0.5rem 0.625rem;
  border-radius: 8px;
  border: 1px solid #fecaca;
  background: #fef2f2;
  color: #b91c1c;
  font-size: 0.75rem;
  overflow-wrap: anywhere;
}

.section-title {
  font-size: 0.8125rem;
  font-weight: 700;
  color: #475569;
  margin-bottom: 0.625rem;
  text-transform: uppercase;
  letter-spacing: 0.05em;
}

.protocols-grid {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
}

.protocol-item {
  display: flex;
  align-items: flex-start;
  gap: 0.625rem;
  padding: 0.625rem;
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  border-radius: 8px;
  border: 1px solid #e2e8f0;
  transition: all 0.2s;
}

.protocol-item :deep(.provider-protocol-tag.el-tag--primary) {
  --el-tag-text-color: #1d4ed8;
}

.protocol-item:hover {
  border-color: #cbd5e1;
  box-shadow: 0 2px 8px rgb(0 0 0 / 0.05);
}

.protocol-item.is-disabled {
  background: #f1f5f9;
  border-color: #cbd5e1;
}

.protocol-details {
  flex: 1;
  min-width: 0;
}

.protocol-url {
  font-family: 'SFMono-Regular', Consolas, monospace;
  font-size: 0.75rem;
  color: var(--gateway-text);
  word-break: break-all;
}

.protocol-ws {
  font-family: 'SFMono-Regular', Consolas, monospace;
  font-size: 0.6875rem;
  color: var(--gateway-muted);
  margin-top: 0.25rem;
  word-break: break-all;
}

.empty-protocols {
  padding: 1rem;
  text-align: center;
  background: #f8fafc;
  border-radius: 6px;
  border: 1px dashed var(--gateway-border);
}

.muted {
  color: var(--gateway-muted);
  font-size: 0.875rem;
}

@media (max-width: 640px) {
  .info-section {
    grid-template-columns: 1fr;
  }

  .card-header {
    flex-direction: column;
    align-items: stretch;
  }

  .card-actions {
    justify-content: flex-end;
  }
}
</style>
