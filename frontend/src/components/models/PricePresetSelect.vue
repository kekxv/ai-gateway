<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { groupProviderModelPricePresets } from '@/data/provider-model-price-presets'

const props = defineProps<{ modelValue: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const preferenceKey = 'gateway.price-presets.hide-deprecated'
const hideDeprecated = ref(localStorage.getItem(preferenceKey) === 'true')
const groups = computed(() => groupProviderModelPricePresets(hideDeprecated.value, props.modelValue))
watch(hideDeprecated, value => { localStorage.setItem(preferenceKey, String(value)) })

function select(event: Event): void {
  emit('update:modelValue', (event.target as HTMLSelectElement).value)
}
</script>

<template>
  <div class="price-preset-select">
    <select :value="modelValue" aria-label="选择价格预设" @change="select">
      <option value="">选择价格预设…</option>
      <optgroup v-for="group in groups" :key="group.label" :label="group.label">
        <option v-for="item in group.presets" :key="item.id" :value="item.id">{{ item.model }}</option>
      </optgroup>
    </select>
    <label class="hide-deprecated"><input v-model="hideDeprecated" type="checkbox">隐藏过时模型</label>
  </div>
</template>

<style scoped>
.price-preset-select { display: flex; flex: 1 1 18rem; flex-wrap: wrap; align-items: center; gap: .5rem; min-width: 0; }
select { flex: 1 1 12rem; min-width: 0; max-width: 100%; height: 2rem; padding: 0 .5rem; border: 1px solid #d6deea; border-radius: .5rem; background: white; color: var(--gateway-text); }
.hide-deprecated { display: inline-flex; align-items: center; gap: .35rem; color: var(--gateway-muted); font-size: .8rem; white-space: nowrap; }
input { accent-color: #2563eb; }
</style>
