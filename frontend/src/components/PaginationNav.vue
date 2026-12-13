<script setup>
import { computed } from 'vue'

const props = defineProps({
  page: { type: Number, required: true },
  pages: { type: Number, required: true },
})
const emit = defineEmits(['go'])

// Numeri di pagina da mostrare: prima, ultima e vicine alla corrente
const pageList = computed(() => {
  const { page, pages } = props
  const set = new Set([1, pages, page - 1, page, page + 1].filter((p) => p >= 1 && p <= pages))
  const sorted = [...set].sort((a, b) => a - b)
  const out = []
  sorted.forEach((p, i) => {
    if (i && p - sorted[i - 1] > 1) out.push(null)
    out.push(p)
  })
  return out
})
</script>

<template>
  <nav v-if="pages > 1" aria-label="Pagine">
    <ul class="pagination justify-content-center flex-wrap">
      <li class="page-item" :class="{ disabled: page <= 1 }">
        <button class="page-link" aria-label="Precedente" @click="emit('go', page - 1)">&laquo;</button>
      </li>
      <li v-for="(p, i) in pageList" :key="i" class="page-item" :class="{ active: p === page, disabled: p === null }">
        <span v-if="p === null" class="page-link">…</span>
        <button v-else class="page-link" @click="emit('go', p)">{{ p }}</button>
      </li>
      <li class="page-item" :class="{ disabled: page >= pages }">
        <button class="page-link" aria-label="Successiva" @click="emit('go', page + 1)">&raquo;</button>
      </li>
    </ul>
  </nav>
</template>
