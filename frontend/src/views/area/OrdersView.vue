<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../api'
import { eur, ORDER_STATUS } from '../../area'
import { fmtDate } from '../../utils'

const route = useRoute()
const orders = ref(null)
const error = ref('')
const newOrder = Number(route.query.nuovo) || null
let removed = []
try {
  removed = JSON.parse(sessionStorage.getItem('lc_order_removed') || '[]')
} catch {
  removed = []
}
sessionStorage.removeItem('lc_order_removed')

onMounted(async () => {
  try {
    orders.value = await api('/api/area/orders')
  } catch (e) {
    error.value = e.message
  }
})
</script>

<template>
  <div>
    <div v-if="newOrder" class="alert alert-success">
      <div class="fw-semibold"><i class="bi bi-check2-circle me-1"></i>Ordine n. {{ newOrder }} confermato.</div>
      Gli articoli sono stati tolti dalla vendita: uno di noi ti contatterà via e-mail per il pagamento e la consegna.
      <template v-if="removed.length">
        <div class="mt-2 fw-semibold">Alcuni articoli non erano più disponibili e non sono stati ordinati:</div>
        <ul class="mb-0">
          <li v-for="r in removed" :key="r.book_id">{{ r.title }} — {{ r.reason }}</li>
        </ul>
      </template>
    </div>
    <div v-if="error" class="alert alert-danger">{{ error }}</div>

    <div v-if="!orders && !error" class="text-center py-5"><div class="spinner-border text-secondary" role="status"></div></div>

    <div v-else-if="orders?.length" class="d-flex flex-column gap-3">
      <div v-for="o in orders" :key="o.id" class="card border-0 shadow-sm" :class="{ 'border-start border-success border-3': o.id === newOrder }">
        <div class="card-header bg-transparent d-flex flex-wrap align-items-center gap-2">
          <span class="fw-semibold">Ordine n. {{ o.id }}</span>
          <span class="small text-secondary">del {{ fmtDate(o.created_at) }}</span>
          <span class="badge ms-auto" :class="ORDER_STATUS[o.status]?.cls">
            <i class="bi me-1" :class="ORDER_STATUS[o.status]?.icon"></i>{{ ORDER_STATUS[o.status]?.label || o.status }}
          </span>
        </div>
        <ul class="list-group list-group-flush">
          <li v-for="i in o.items" :key="i.id" class="list-group-item d-flex align-items-center gap-3">
            <img v-if="i.cover_url" :src="i.cover_url" class="thumb" loading="lazy" alt="" />
            <div v-else class="thumb d-flex align-items-center justify-content-center text-secondary"><i class="bi bi-book"></i></div>
            <div class="flex-grow-1 text-break">
              <span :class="{ 'text-decoration-line-through text-secondary': i.status === 'removed' }">{{ i.title }}</span>
              <div v-if="i.status === 'removed'" class="small text-secondary">Rimosso dall'ordine il {{ fmtDate(i.removed_at) }}</div>
            </div>
            <span class="text-nowrap" :class="i.status === 'removed' ? 'text-secondary text-decoration-line-through' : 'fw-semibold'">
              {{ eur(i.price) }}
            </span>
          </li>
        </ul>
        <div class="card-footer bg-transparent d-flex flex-wrap gap-2 small">
          <span class="text-secondary me-auto">
            <template v-if="o.status === 'open'">Ti contatteremo via e-mail per il pagamento e la consegna.</template>
            <template v-else-if="o.status === 'paid'">Pagato il {{ fmtDate(o.paid_at) }}. Grazie!</template>
            <template v-else>Annullato il {{ fmtDate(o.cancelled_at) }}.</template>
          </span>
          <span v-if="o.status !== 'cancelled'">Totale <strong>{{ eur(o.total) }}</strong></span>
        </div>
      </div>
    </div>

    <div v-else-if="orders" class="text-center text-secondary py-5">
      <i class="bi bi-receipt display-4 d-block mb-2"></i>
      Non hai ancora fatto ordini. <RouterLink :to="{ name: 'area' }">Sfoglia il catalogo</RouterLink>
    </div>
  </div>
</template>
