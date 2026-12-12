<script setup lang="ts">
import { Grid, List } from '@element-plus/icons-vue'
import { ElIcon } from 'element-plus'

defineProps<{ modelValue: 'list' | 'card'; label: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: 'list' | 'card'] }>()
</script>

<template>
  <div class="view-style-toggle" role="group" :aria-label="`${label}显示方式`">
    <button
      type="button"
      :aria-pressed="modelValue === 'list'"
      :class="{ 'is-active': modelValue === 'list' }"
      @click="emit('update:modelValue', 'list')"
    >
      <ElIcon><List /></ElIcon><span>列表</span>
    </button>
    <button
      type="button"
      :aria-pressed="modelValue === 'card'"
      :class="{ 'is-active': modelValue === 'card' }"
      @click="emit('update:modelValue', 'card')"
    >
      <ElIcon><Grid /></ElIcon><span>卡片</span>
    </button>
  </div>
</template>

<style scoped>
.view-style-toggle {
  display: inline-flex;
  flex-shrink: 0;
  gap: 0.2rem;
  padding: 0.2rem;
  background: #f1f5f9;
  border: 1px solid #e2e8f0;
  border-radius: 0.65rem;
}

button {
  display: inline-flex;
  gap: 0.4rem;
  align-items: center;
  justify-content: center;
  min-height: 2rem;
  padding: 0.35rem 0.7rem;
  color: #64748b;
  font: inherit;
  font-size: 0.82rem;
  font-weight: 600;
  white-space: nowrap;
  background: transparent;
  border: 0;
  border-radius: 0.45rem;
  cursor: pointer;
  transition: color 0.15s, background 0.15s, box-shadow 0.15s;
}

button.is-active {
  color: #1d4ed8;
  background: white;
  box-shadow: 0 1px 3px rgb(15 23 42 / 0.12);
}

button:focus-visible {
  outline: 2px solid var(--gateway-brand);
  outline-offset: 2px;
}
</style>
