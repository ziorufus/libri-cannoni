<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../../api'
import { eur, ORDER_STATUS } from '../../area'
import { fmtDate } from '../../utils'

const route = useRoute()
const router = useRouter()
const data = ref(null)
const error = ref('')
const loading = ref(false)

const FILTERS = [
  { value: 'open', label: 'Aperti' },
  { value: 'paid', label: 'Pagati' },
  { value: 'cancelled', label: 'Annullati' },
  { value: '', label: 'Tutti' },
]
const status = ref(route.query.stato ?? 'open')

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await api(`/api/admin/orders${status.value ? `?status=${status.value}` : ''}`)
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
watch(
  status,
  (s) => {
    router.replace({ query: s === 'open' ? {} : { stato: s } })
    load()
  },
  { immediate: true },
)
const count = (s) => (s ? data.value?.counts?.[s] || 0 : Object.values(data.value?.counts || {}).reduce((a, b) => a + b, 0))
</script>

<template>
  <div>
    <div class="d-flex flex-wrap align-items-center gap-2 mb-3">
      <h1 class="h4 mb-0 me-auto">Ordini dell'area riservata</h1>
      <div class="btn-group btn-group-sm" role="group" aria-label="Filtro per stato">
        <button
          v-for="f in FILTERS"
          :key="f.value"
          type="button"
          class="btn"
          :class="status === f.value ? 'btn-primary' : 'btn-outline-primary'"
          @click="status = f.value"
        >
          {{ f.label }} <span v-if="data" class="opacity-75">{{ count(f.value) }}</span>
        </button>
      </div>
    </div>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>
    <div v-if="!data && loading" class="text-center py-5"><div class="spinner-border text-secondary" role="status"></div></div>

    <div v-else-if="data?.orders.length" class="list-group shadow-sm">
      <RouterLink
        v-for="o in data.orders"
        :key="o.id"
        :to="{ name: 'order', params: { id: o.id } }"
        class="list-group-item list-group-item-action d-flex flex-wrap align-items-center gap-2 gap-md-3"
      >
        <span class="fw-semibold">n. {{ o.id }}</span>
        <span class="small text-secondary">{{ fmtDate(o.created_at) }}</span>
        <span class="text-break">{{ o.user.name || o.user.email }}</span>
        <span class="small text-secondary d-none d-md-inline">{{ o.user.name ? o.user.email : '' }}</span>
        <span class="ms-auto small">{{ o.item_count }} {{ o.item_count === 1 ? 'articolo' : 'articoli' }}</span>
        <strong class="text-nowrap">{{ eur(o.total) }}</strong>
        <i
          v-if="o.status === 'open' && o.notify_error"
          class="bi bi-envelope-exclamation text-danger"
          :title="`Notifica non inviata: ${o.notify_error}`"
        ></i>
        <span class="badge" :class="ORDER_STATUS[o.status]?.cls">{{ ORDER_STATUS[o.status]?.label }}</span>
      </RouterLink>
    </div>
    <p v-else-if="data" class="text-secondary">Nessun ordine.</p>
  </div>
</template>
