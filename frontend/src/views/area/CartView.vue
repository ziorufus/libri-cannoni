<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../../api'
import { area, eur } from '../../area'
import BaseModal from '../../components/BaseModal.vue'

const router = useRouter()
const cart = ref(null)
const error = ref('')
const busy = ref(false)
const confirmOpen = ref(false)
const placing = ref(false)
const result = ref(null) // esito di una conferma senza ordine (tutti i libri tolti)

const available = computed(() => (cart.value?.items || []).filter((i) => !i.unavailable))
const unavailable = computed(() => (cart.value?.items || []).filter((i) => i.unavailable))

function setCart(c) {
  cart.value = c
  area.cartCount = c.items.length
}

async function load() {
  error.value = ''
  try {
    setCart(await api('/api/area/cart'))
  } catch (e) {
    error.value = e.message
  }
}
onMounted(load)

async function remove(id) {
  busy.value = true
  try {
    setCart(await api(`/api/area/cart/${id}`, { method: 'DELETE' }))
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

async function placeOrder() {
  placing.value = true
  error.value = ''
  try {
    const res = await api('/api/area/orders', { method: 'POST' })
    confirmOpen.value = false
    if (res.order) {
      area.cartCount = 0
      // I libri tolti alla conferma li mostra la pagina degli ordini
      sessionStorage.setItem('lc_order_removed', JSON.stringify(res.removed))
      router.push({ name: 'area-orders', query: { nuovo: res.order.id } })
      return
    }
    result.value = res.removed
    await load()
  } catch (e) {
    confirmOpen.value = false
    error.value = e.message
    await load()
  } finally {
    placing.value = false
  }
}
</script>

<template>
  <div>
    <div v-if="error" class="alert alert-danger">{{ error }}</div>
    <div v-if="result" class="alert alert-warning">
      <div class="fw-semibold mb-1">L'ordine non è stato creato: nessuno dei libri è ancora disponibile.</div>
      <ul class="mb-0">
        <li v-for="r in result" :key="r.book_id">{{ r.title }} — {{ r.reason }}</li>
      </ul>
    </div>

    <div v-if="!cart" class="text-center py-5"><div class="spinner-border text-secondary" role="status"></div></div>

    <template v-else-if="cart.items.length">
      <div class="list-group shadow-sm mb-3">
        <div
          v-for="i in cart.items"
          :key="i.id"
          class="list-group-item d-flex align-items-center gap-3"
          :class="{ 'bg-body-tertiary': i.unavailable }"
        >
          <img v-if="i.cover_url" :src="i.cover_url" class="thumb" loading="lazy" alt="" />
          <div v-else class="thumb d-flex align-items-center justify-content-center text-secondary"><i class="bi bi-book"></i></div>
          <div class="flex-grow-1 min-w-0">
            <RouterLink
              v-if="!i.unavailable"
              :to="{ name: 'area-book', params: { id: i.id } }"
              class="fw-semibold text-reset text-break"
            >
              {{ i.title }}
            </RouterLink>
            <span v-else class="fw-semibold text-secondary text-decoration-line-through text-break">{{ i.title }}</span>
            <div v-if="i.unavailable" class="small text-danger">Non più disponibile: {{ i.unavailable }}</div>
            <div v-else-if="i.condition" class="small text-secondary text-capitalize">{{ i.condition }}</div>
          </div>
          <span class="fw-semibold text-nowrap" :class="{ 'text-secondary': i.unavailable }">{{ eur(i.price) }}</span>
          <button class="btn btn-sm btn-outline-danger" :disabled="busy || placing" title="Togli dal carrello" aria-label="Togli dal carrello" @click="remove(i.id)">
            <i class="bi bi-trash"></i>
          </button>
        </div>
      </div>

      <div class="d-flex flex-wrap align-items-center gap-3">
        <div class="me-auto">
          <div class="fs-5">Totale <strong>{{ eur(cart.total) }}</strong></div>
          <div class="small text-secondary">
            {{ available.length }} {{ available.length === 1 ? 'libro' : 'libri' }} su un massimo di {{ cart.max_items }} per ordine
            <template v-if="unavailable.length"> · i libri non più disponibili non verranno ordinati</template>
          </div>
        </div>
        <button class="btn btn-primary btn-lg" :disabled="!available.length || busy" @click="confirmOpen = true">
          <i class="bi bi-bag-check me-1"></i>Conferma l'ordine
        </button>
      </div>
    </template>

    <div v-else class="text-center text-secondary py-5">
      <i class="bi bi-cart display-4 d-block mb-2"></i>
      Il carrello è vuoto. <RouterLink :to="{ name: 'area' }">Sfoglia il catalogo</RouterLink>
    </div>

    <BaseModal v-if="confirmOpen" title="Confermi l'ordine?" @close="!placing && (confirmOpen = false)">
      <template v-if="!placing">
        <p>
          Stai ordinando {{ available.length }} {{ available.length === 1 ? 'libro' : 'libri' }} per un totale di
          <strong>{{ eur(cart.total) }}</strong>.
        </p>
        <p class="mb-0">
          <strong>L'ordine confermato non si può annullare.</strong> I libri verranno tolti dalla vendita e uno di noi ti
          contatterà via e-mail per il pagamento e la consegna.
        </p>
      </template>
      <div v-else class="text-center py-3">
        <div class="spinner-border text-primary mb-3" role="status"></div>
        <div>Sto riservando i libri su Vinted…</div>
        <div class="small text-secondary">Può richiedere qualche secondo: non chiudere la pagina.</div>
      </div>
      <template #footer>
        <button class="btn btn-outline-secondary" :disabled="placing" @click="confirmOpen = false">Annulla</button>
        <button class="btn btn-primary" :disabled="placing" @click="placeOrder">
          <span v-if="placing" class="spinner-border spinner-border-sm me-1" role="status"></span>
          Conferma l'ordine
        </button>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.min-w-0 {
  min-width: 0;
}
</style>
