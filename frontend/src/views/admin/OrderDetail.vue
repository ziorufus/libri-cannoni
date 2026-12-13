<script setup>
import { computed, ref, watch } from 'vue'
import { api } from '../../api'
import { eur, ORDER_STATUS } from '../../area'
import BaseModal from '../../components/BaseModal.vue'
import { fmtDate } from '../../utils'

const props = defineProps({ id: { type: Number, required: true } })

const order = ref(null)
const error = ref('')
const message = ref('')
const busy = ref('') // testo dell'operazione in corso
const confirm = ref(null) // { title, text, action, label, cls }
const prices = ref({}) // id articolo -> testo del prezzo in modifica

const isOpen = computed(() => order.value?.status === 'open')
const active = computed(() => (order.value?.items || []).filter((i) => i.status === 'active'))
const priceText = (v) => String(v).replace('.', ',')
const parsePrice = (t) => {
  const v = String(t).trim().replace(/\s*€$/, '').replace(',', '.')
  return /^\d+(\.\d{1,2})?$/.test(v) ? Number(v) : NaN
}

// Articoli in ordine di ID del libro (quello mostrato come #id), per trovarli prima;
// gli articoli il cui libro è stato eliminato vanno in fondo
const byBookId = (a, b) => (a.book_id ?? Infinity) - (b.book_id ?? Infinity) || a.id - b.id

function setOrder(o) {
  o.items = [...o.items].sort(byBookId)
  order.value = o
  prices.value = Object.fromEntries(o.items.map((i) => [i.id, priceText(i.price)]))
}

async function load() {
  error.value = ''
  try {
    setOrder(await api(`/api/admin/orders/${props.id}`))
  } catch (e) {
    error.value = e.message
  }
}
watch(() => props.id, load, { immediate: true })

async function run(label, path, options, done = '') {
  busy.value = label
  error.value = ''
  message.value = ''
  try {
    setOrder(await api(path, options))
    message.value = done
  } catch (e) {
    error.value = e.message
    await load()
  } finally {
    busy.value = ''
    confirm.value = null
  }
}

function savePrice(item) {
  const value = parsePrice(prices.value[item.id])
  if (Number.isNaN(value)) {
    error.value = 'Prezzo non valido: scrivi un importo come 3 o 2,50'
    return
  }
  run('Salvo il prezzo…', `/api/admin/orders/${props.id}/items/${item.id}`, { method: 'PATCH', body: { price: value } })
}
const priceDirty = (item) => prices.value[item.id] !== priceText(item.price)

function askRemove(item) {
  const last = active.value.length === 1
  confirm.value = {
    title: "Togli dall'ordine",
    text: `«${item.title}» torna in vendita su Vinted e sul sito.${last ? " È l'ultimo articolo: l'ordine verrà annullato." : ''}`,
    label: "Togli dall'ordine",
    cls: 'btn-danger',
    action: () =>
      run('Rimetto in vendita su Vinted…', `/api/admin/orders/${props.id}/items/${item.id}`, { method: 'DELETE' }, 'Articolo tolto dall\'ordine.'),
  }
}
function askCancel() {
  confirm.value = {
    title: "Annulla l'ordine",
    text: `Tutti i ${active.value.length} articoli tornano in vendita su Vinted e sul sito. L'utente vedrà l'ordine come annullato (non riceve e-mail).`,
    label: "Annulla l'ordine",
    cls: 'btn-danger',
    action: () => run('Rimetto in vendita su Vinted…', `/api/admin/orders/${props.id}`, { method: 'DELETE' }, 'Ordine annullato.'),
  }
}
// Ripartisce il totale tra gli articoli in proporzione ai prezzi, al centesimo:
// stessa regola di split_total in backend/app/orders.py
function splitTotal(total, prices) {
  const target = Math.round(total * 100)
  let weights = prices.map((p) => Math.round(p * 100))
  if (weights.every((w) => w === 0)) weights = weights.map(() => 1)
  const w = weights.reduce((a, b) => a + b, 0)
  const cents = weights.map((x) => Math.floor((target * x) / w))
  const rest = target - cents.reduce((a, b) => a + b, 0)
  weights
    .map((x, i) => [(target * x) % w, i])
    .sort((a, b) => b[0] - a[0] || a[1] - b[1])
    .slice(0, rest)
    .forEach(([, i]) => (cents[i] += 1))
  return cents.map((c) => c / 100)
}

const payTotal = ref('') // donazione totale in modifica nella finestra "Segna come pagato"
const payValue = computed(() => parsePrice(payTotal.value))
const payPrices = computed(() =>
  Number.isNaN(payValue.value) ? null : splitTotal(payValue.value, active.value.map((i) => i.price)),
)

function askPaid() {
  payTotal.value = priceText(order.value.total)
  confirm.value = {
    title: 'Segna come pagato',
    pay: true,
    label: 'Segna come pagato',
    cls: 'btn-success',
    action: () =>
      run(
        'Elimino gli annunci da Vinted…',
        `/api/admin/orders/${props.id}/mark-paid`,
        { method: 'POST', body: { total: payValue.value } },
        'Ordine segnato come pagato.',
      ),
  }
}
function resend() {
  run('Invio la notifica…', `/api/admin/orders/${props.id}/notify`, { method: 'POST' }, 'Notifica inviata agli amministratori.')
}
</script>

<template>
  <div>
    <RouterLink :to="{ name: 'orders' }" class="small d-inline-block mb-3"><i class="bi bi-arrow-left me-1"></i>Tutti gli ordini</RouterLink>

    <div v-if="error" class="alert alert-danger pre-wrap">{{ error }}</div>
    <div v-if="message" class="alert alert-success">{{ message }}</div>
    <div v-if="!order && !error" class="text-center py-5"><div class="spinner-border text-secondary" role="status"></div></div>

    <template v-if="order">
      <div class="card border-0 shadow-sm mb-3">
        <div class="card-body">
          <div class="d-flex flex-wrap align-items-center gap-2 mb-2">
            <h1 class="h4 mb-0 me-auto">Ordine n. {{ order.id }}</h1>
            <span class="badge fs-6" :class="ORDER_STATUS[order.status]?.cls">
              <i class="bi me-1" :class="ORDER_STATUS[order.status]?.icon"></i>{{ ORDER_STATUS[order.status]?.label }}
            </span>
          </div>
          <div class="mb-1">
            <i class="bi bi-person me-1"></i>{{ order.user.name || '—' }} ·
            <a :href="`mailto:${order.user.email}?subject=${encodeURIComponent(`Il tuo ordine n. ${order.id}`)}`">{{ order.user.email }}</a>
          </div>
          <div class="small text-secondary">
            Confermato il {{ fmtDate(order.created_at) }}
            <template v-if="order.paid_at"> · pagato il {{ fmtDate(order.paid_at) }} ({{ order.paid_by }})</template>
            <template v-if="order.cancelled_at"> · annullato il {{ fmtDate(order.cancelled_at) }} ({{ order.cancelled_by }})</template>
          </div>
          <div class="small mt-1">
            <template v-if="order.notified_at">
              <i class="bi bi-envelope-check text-success me-1"></i>Notifica inviata agli amministratori il {{ fmtDate(order.notified_at) }}
            </template>
            <template v-else-if="order.notify_error">
              <i class="bi bi-envelope-exclamation text-danger me-1"></i>Notifica non inviata: {{ order.notify_error }}
            </template>
            <template v-else><i class="bi bi-envelope me-1"></i>Notifica in invio…</template>
            <button v-if="!order.notified_at" class="btn btn-link btn-sm p-0 ms-2 align-baseline" :disabled="!!busy" @click="resend">
              Reinvia
            </button>
          </div>
        </div>
      </div>

      <div class="list-group shadow-sm mb-3">
        <div
          v-for="i in order.items"
          :key="i.id"
          class="list-group-item d-flex flex-wrap flex-md-nowrap align-items-center gap-3"
          :class="{ 'bg-body-tertiary': i.status === 'removed' }"
        >
          <img v-if="i.cover_url" :src="i.cover_url" class="thumb" loading="lazy" alt="" />
          <div v-else class="thumb d-flex align-items-center justify-content-center text-secondary"><i class="bi bi-book"></i></div>
          <div class="flex-grow-1 text-break" style="min-width: 12rem">
            <RouterLink
              v-if="i.book_id"
              :to="{ name: 'book', params: { id: i.book_id } }"
              :class="{ 'text-decoration-line-through text-secondary': i.status === 'removed' }"
            >
              {{ i.title }}
            </RouterLink>
            <span v-else class="text-secondary">{{ i.title }} (articolo eliminato)</span>
            <div class="small text-secondary">
              <template v-if="i.book_phase !== null">Fase {{ i.book_phase }} · {{ i.book_phase_label }}</template>
              <template v-if="i.list_price !== null"> · prezzo Vinted {{ eur(i.list_price) }}</template>
              <template v-if="i.book_id"> · #{{ i.book_id }}</template>
              <template v-if="i.status === 'removed'"> · tolto il {{ fmtDate(i.removed_at) }} ({{ i.removed_by }})</template>
            </div>
          </div>
          <div v-if="isOpen && i.status === 'active'" class="d-flex gap-2 ms-auto">
            <div class="input-group input-group-sm" style="width: 9rem">
              <input
                v-model="prices[i.id]"
                class="form-control text-end"
                inputmode="decimal"
                aria-label="Prezzo"
                @keyup.enter="priceDirty(i) && savePrice(i)"
              />
              <span class="input-group-text">€</span>
              <button v-if="priceDirty(i)" class="btn btn-primary" :disabled="!!busy" title="Salva il prezzo" @click="savePrice(i)">
                <i class="bi bi-check-lg"></i>
              </button>
            </div>
            <button class="btn btn-sm btn-outline-danger text-nowrap" :disabled="!!busy" @click="askRemove(i)">
              <i class="bi bi-x-lg me-1"></i>Togli
            </button>
          </div>
          <strong v-else class="ms-auto text-nowrap" :class="{ 'text-secondary text-decoration-line-through fw-normal': i.status === 'removed' }">
            {{ eur(i.price) }}
          </strong>
        </div>
      </div>

      <div class="d-flex flex-wrap align-items-center gap-2">
        <div class="fs-5 me-auto">Totale <strong>{{ eur(order.total) }}</strong></div>
        <template v-if="isOpen">
          <button class="btn btn-outline-danger" :disabled="!!busy" @click="askCancel">
            <i class="bi bi-x-circle me-1"></i>Annulla l'ordine
          </button>
          <button class="btn btn-success" :disabled="!!busy" @click="askPaid">
            <i class="bi bi-cash-coin me-1"></i>Segna come pagato
          </button>
        </template>
      </div>
      <div v-if="busy" class="mt-3 text-secondary">
        <span class="spinner-border spinner-border-sm me-2" role="status"></span>{{ busy }}
      </div>
    </template>

    <BaseModal v-if="confirm" :title="confirm.title" @close="!busy && (confirm = null)">
      <template v-if="confirm.pay">
        <p>
          Gli annunci dei {{ active.length }} articoli vengono eliminati da Vinted e gli articoli passano alla fase Pagato.
          Poi si potranno includere in un versamento.
        </p>
        <label for="pay-total" class="form-label">Donazione totale ricevuta</label>
        <div class="input-group mb-1" style="max-width: 12rem">
          <input
            id="pay-total"
            v-model="payTotal"
            class="form-control text-end"
            :class="{ 'is-invalid': !payPrices }"
            inputmode="decimal"
            :disabled="!!busy"
            @keyup.enter="payPrices && !busy && confirm.action()"
          />
          <span class="input-group-text">€</span>
        </div>
        <div class="form-text mb-3">
          <template v-if="!payPrices"><span class="text-danger">Importo non valido: scrivi un importo come 30 o 27,50</span></template>
          <template v-else>Totale dell'ordine {{ eur(order.total) }}: gli importi degli articoli si ricalcolano in proporzione.</template>
        </div>
        <ul v-if="payPrices" class="list-unstyled small mb-0">
          <li v-for="(i, n) in active" :key="i.id" class="d-flex gap-2">
            <span class="text-truncate me-auto">{{ i.title }}</span>
            <span v-if="payPrices[n] !== i.price" class="text-secondary text-decoration-line-through text-nowrap">{{ eur(i.price) }}</span>
            <strong class="text-nowrap">{{ eur(payPrices[n]) }}</strong>
          </li>
        </ul>
      </template>
      <p v-else class="mb-0">{{ confirm.text }}</p>
      <div v-if="busy" class="mt-3 text-secondary">
        <span class="spinner-border spinner-border-sm me-2" role="status"></span>{{ busy }}
      </div>
      <template #footer>
        <button class="btn btn-outline-secondary" :disabled="!!busy" @click="confirm = null">Indietro</button>
        <button class="btn" :class="confirm.cls" :disabled="!!busy || (confirm.pay && !payPrices)" @click="confirm.action()">
          {{ confirm.label }}
        </button>
      </template>
    </BaseModal>
  </div>
</template>
