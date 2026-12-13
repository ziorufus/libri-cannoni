<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, uploadForm } from '../../api'
import { booksQuery } from '../../booksQuery'
import BaseModal from '../../components/BaseModal.vue'
import PaginationNav from '../../components/PaginationNav.vue'
import StatusBadges from '../../components/StatusBadges.vue'
import { meta, statusLabel } from '../../meta'
import { fmtRelative, STATUS_STYLE } from '../../utils'

const route = useRoute()
const router = useRouter()

// Filtri e pagina stanno nell'URL (?status=&phase=&kind=&q=&page=): tornando dal dettaglio
// di un articolo si ritrova la stessa pagina
const statusFilter = computed(() => route.query.status || '')
const phaseFilter = computed(() => (route.query.phase !== undefined ? Number(route.query.phase) : ''))
const kindFilter = computed(() => route.query.kind || '')
const searchFilter = computed(() => route.query.q || '')
const hasFilters = computed(() => !!(statusFilter.value || phaseFilter.value !== '' || kindFilter.value || searchFilter.value))
const search = ref(searchFilter.value)

const books = ref([])
const counts = ref({})
const total = ref(0) // articoli con i filtri attuali
const paidCount = ref(0) // articoli pagati con i filtri attuali, su tutte le pagine
const page = ref(1)
const pages = ref(1)
const loading = ref(true)
const error = ref('')
let timer = null

function setQuery(changes) {
  // Cambiare un filtro riporta alla prima pagina
  const query = { ...route.query, page: undefined, ...changes }
  for (const k of Object.keys(query)) if (query[k] === '' || query[k] === null) delete query[k]
  router.push({ query })
}
const setPhase = (e) => setQuery({ phase: e.target.value })
const setKind = (e) => setQuery({ kind: e.target.value })
const setStatus = (s) => setQuery({ status: statusFilter.value === s ? '' : s })
const doSearch = () => setQuery({ q: search.value.trim() })
function clearSearch() {
  search.value = ''
  doSearch()
}
const goPage = (p) => router.push({ query: { ...route.query, page: p > 1 ? p : undefined } })

// --- selezione dei libri venduti o pagati per un nuovo versamento ---------------------
// La selezione resta cambiando pagina o filtri: per ogni articolo selezionato si tengono
// i dati che servono alla barra e al modale del versamento.
const SOLD = 9
const PAID = 10
const donatable = (b) => b.phase === SOLD || b.phase === PAID
const pick = (b) => ({ id: b.id, description: b.description, sold_price: b.sold_price, phase: b.phase })
const selected = ref(new Map()) // id -> { id, description, sold_price, phase }
const isSelected = (id) => selected.value.has(id)
function toggle(b) {
  if (isSelected(b.id)) selected.value.delete(b.id)
  else selected.value.set(b.id, pick(b))
}
const clearSelection = () => selected.value.clear()
const selectedBooks = computed(() => [...selected.value.values()])
const selectedUnpaid = computed(() => selectedBooks.value.filter((b) => b.phase === SOLD).length)
const selectedTotal = computed(() => selectedBooks.value.reduce((t, b) => t + (b.sold_price || 0), 0))
const eur = (v) => (v ?? 0).toLocaleString('it-IT', { style: 'currency', currency: 'EUR' })

// Tutti i pagati con i filtri attuali, anche quelli nelle altre pagine
const selectingPaid = ref(false)
async function selectPaid() {
  selectingPaid.value = true
  try {
    const data = await api(`/api/admin/books/paid?${filterParams()}`)
    selected.value = new Map(data.books.map((b) => [b.id, pick(b)]))
  } catch (e) {
    error.value = e.message
  } finally {
    selectingPaid.value = false
  }
}

const donationModal = ref(false)
const form = ref({ date: '', amount: '', description: '', file: null, preview: '' })
const saving = ref(false)
const progress = ref(0)
const formError = ref('')
const parseAmount = (t) => {
  const v = t.trim().replace(/\s*€$/, '').replace(',', '.')
  return /^\d+(\.\d{1,2})?$/.test(v) ? Number(v) : NaN
}

function openDonation() {
  const today = new Date()
  const local = new Date(today.getTime() - today.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
  form.value = { date: local, amount: selectedTotal.value.toFixed(2).replace('.', ','), description: '', file: null, preview: '' }
  formError.value = ''
  donationModal.value = true
}
function closeDonation() {
  if (form.value.preview) URL.revokeObjectURL(form.value.preview)
  donationModal.value = false
}
function onReceipt(e) {
  const file = e.target.files[0] || null
  if (form.value.preview) URL.revokeObjectURL(form.value.preview)
  form.value.file = file
  form.value.preview = file ? URL.createObjectURL(file) : ''
}
async function saveDonation() {
  const amount = parseAmount(form.value.amount)
  if (Number.isNaN(amount)) return (formError.value = 'Cifra non valida: scrivi un importo come 12,50')
  if (!form.value.date) return (formError.value = 'Indica la data del versamento')
  if (!form.value.file) return (formError.value = 'Allega la ricevuta del bonifico')
  const fd = new FormData()
  fd.append('date', form.value.date)
  fd.append('amount', String(amount))
  fd.append('description', form.value.description)
  selected.value.forEach((_, id) => fd.append('book_ids', String(id)))
  fd.append('receipt', form.value.file)
  saving.value = true
  formError.value = ''
  try {
    await uploadForm('/api/admin/donations', fd, (p) => (progress.value = p))
    clearSelection()
    closeDonation()
    router.push({ name: 'donations' })
  } catch (e) {
    formError.value = e.message
  } finally {
    saving.value = false
    progress.value = 0
  }
}

// --- libro venduto da un altro account Vinted: inserito direttamente come pagato ----
const importModal = ref(false)
const importForm = ref({ url: '', date: '', amount: '' })
const importPreview = ref(null)
const importBusy = ref('') // '' | 'read' | 'save'
const importError = ref('')
const todayLocal = () => {
  const d = new Date()
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}

function openImport() {
  importForm.value = { url: '', date: todayLocal(), amount: '' }
  importPreview.value = null
  importError.value = ''
  importModal.value = true
}
async function readImport() {
  if (!importForm.value.url || importBusy.value) return
  importBusy.value = 'read'
  importError.value = ''
  try {
    importPreview.value = await api('/api/admin/books/vinted-import/preview', {
      method: 'POST',
      body: { url: importForm.value.url },
    })
  } catch (e) {
    importPreview.value = null
    importError.value = e.message
  } finally {
    importBusy.value = ''
  }
}
async function saveImport() {
  const amount = parseAmount(importForm.value.amount)
  if (!importForm.value.url) return (importError.value = "Incolla il link all'annuncio Vinted")
  if (!importForm.value.date) return (importError.value = 'Indica la data di vendita')
  if (Number.isNaN(amount)) return (importError.value = 'Cifra non valida: scrivi un importo come 6,50')
  importBusy.value = 'save'
  importError.value = ''
  try {
    const book = await api('/api/admin/books/vinted-import', {
      method: 'POST',
      body: { url: importForm.value.url, sold_at: importForm.value.date, sold_price: amount },
    })
    importModal.value = false
    router.push({ name: 'book', params: { id: book.id } })
  } catch (e) {
    importError.value = e.message
  } finally {
    importBusy.value = ''
  }
}

// Totale di tutti gli articoli, nel titolo
const grandTotal = computed(() => Object.values(counts.value).reduce((a, b) => a + b, 0))

function filterParams() {
  const params = new URLSearchParams()
  if (statusFilter.value) params.set('status', statusFilter.value)
  if (phaseFilter.value !== '') params.set('phase', phaseFilter.value)
  if (kindFilter.value) params.set('kind', kindFilter.value)
  if (searchFilter.value) params.set('q', searchFilter.value)
  return params
}

let lastRequest = 0
async function load() {
  const params = filterParams()
  params.set('page', route.query.page || '1')
  const request = ++lastRequest
  try {
    const data = await api(`/api/admin/books?${params}`)
    if (request !== lastRequest) return // nel frattempo sono cambiati filtri o pagina
    books.value = data.books
    counts.value = data.counts
    total.value = data.total
    paidCount.value = data.paid_count
    page.value = data.page
    pages.value = data.pages
    // Articoli selezionati visibili in questa pagina: si aggiornano i dati, e si tolgono
    // dalla selezione quelli non più venduti o pagati
    for (const b of data.books) {
      if (!isSelected(b.id)) continue
      if (donatable(b)) selected.value.set(b.id, pick(b))
      else selected.value.delete(b.id)
    }
    error.value = ''
  } catch (e) {
    if (request === lastRequest) error.value = e.message
  } finally {
    if (request === lastRequest) loading.value = false
  }
}

watch(
  () => route.query,
  (query) => {
    if (route.name !== 'books') return
    booksQuery.value = { ...query }
    search.value = searchFilter.value
    load()
  },
  { immediate: true },
)

// Monitoraggio: la pagina corrente si aggiorna da sola mentre è visibile
const tick = () => document.visibilityState === 'visible' && load()
onMounted(() => {
  timer = setInterval(tick, 10000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div>
    <div class="d-flex align-items-center justify-content-between mb-3">
      <h1 class="h4 mb-0">Articoli <span class="text-secondary fw-normal fs-6">({{ grandTotal }})</span></h1>
      <div class="d-flex gap-2">
        <button class="btn btn-outline-primary" title="Inserisci articolo venduto su Vinted" @click="openImport">
          <i class="bi bi-bag-check"></i><span class="d-none d-md-inline ms-1">Inserisci articolo venduto su Vinted</span>
        </button>
        <RouterLink :to="{ name: 'book-new' }" class="btn btn-primary d-none d-md-inline-block">
          <i class="bi bi-camera me-1"></i>Nuovo articolo
        </RouterLink>
      </div>
    </div>

    <BaseModal v-if="importModal" title="Articolo venduto su Vinted" @close="importModal = false">
      <p class="small text-secondary">
        Per gli articoli venduti da un altro account Vinted: titolo, descrizione e una foto si leggono dalla pagina
        dell'annuncio; l'articolo entra direttamente nella fase <strong>Pagato</strong>.
      </p>
      <label class="form-label small mb-1" for="imp-url">Link all'annuncio Vinted</label>
      <div class="input-group mb-2">
        <input
          id="imp-url"
          v-model.trim="importForm.url"
          class="form-control"
          type="url"
          placeholder="https://www.vinted.it/items/…"
          @change="importPreview = null"
          @keyup.enter="readImport"
        />
        <button class="btn btn-outline-secondary" :disabled="importBusy || !importForm.url" @click="readImport">
          <span v-if="importBusy === 'read'" class="spinner-border spinner-border-sm me-1"></span>Leggi annuncio
        </button>
      </div>
      <div v-if="importPreview" class="d-flex gap-3 align-items-start border rounded p-2 mb-3">
        <img
          v-if="importPreview.image_url"
          :src="importPreview.image_url"
          alt=""
          referrerpolicy="no-referrer"
          style="width: 72px; height: 96px; object-fit: cover"
          class="rounded flex-shrink-0"
        />
        <div class="small">
          <div class="fw-semibold">{{ importPreview.title }}</div>
          <div class="text-secondary">
            Prezzo dell'annuncio {{ importPreview.price != null ? eur(importPreview.price) : '—' }}
            <template v-if="importPreview.condition"> · {{ importPreview.condition }}</template>
          </div>
          <div v-if="importPreview.is_closed === false" class="text-warning-emphasis">
            <i class="bi bi-exclamation-triangle me-1"></i>Su Vinted l'annuncio non risulta venduto
          </div>
          <div v-if="importPreview.existing_book_id" class="text-danger">
            <i class="bi bi-exclamation-octagon me-1"></i>Già collegato
            <RouterLink :to="{ name: 'book', params: { id: importPreview.existing_book_id } }">all'articolo n. {{ importPreview.existing_book_id }}</RouterLink>
          </div>
        </div>
      </div>
      <div class="row g-2">
        <div class="col-6">
          <label class="form-label small mb-1" for="imp-date">Data di vendita</label>
          <input id="imp-date" v-model="importForm.date" class="form-control" type="date" />
        </div>
        <div class="col-6">
          <label class="form-label small mb-1" for="imp-price">Cifra incassata</label>
          <div class="input-group">
            <input id="imp-price" v-model="importForm.amount" class="form-control" inputmode="decimal" placeholder="es. 6,50" />
            <span class="input-group-text">€</span>
          </div>
        </div>
      </div>
      <div v-if="importError" class="alert alert-danger py-2 small mt-3 mb-0">{{ importError }}</div>
      <template #footer>
        <button class="btn btn-light" @click="importModal = false">Annulla</button>
        <button class="btn btn-primary" :disabled="!!importBusy || !!importPreview?.existing_book_id" @click="saveImport">
          <span v-if="importBusy === 'save'" class="spinner-border spinner-border-sm me-1"></span>Inserisci come pagato
        </button>
      </template>
    </BaseModal>

    <div class="d-flex flex-wrap gap-2 mb-3 align-items-center">
      <button
        v-for="(n, s) in counts"
        :key="s"
        class="btn btn-sm rounded-pill"
        :class="statusFilter === s ? STATUS_STYLE[s]?.cls : 'btn-light border'"
        @click="setStatus(s)"
      >
        {{ statusLabel(s) }} <span class="opacity-75">{{ n }}</span>
      </button>
      <button
        v-if="paidCount"
        class="btn btn-sm btn-outline-dark rounded-pill ms-auto"
        title="Seleziona tutti gli articoli pagati con questi filtri, anche nelle altre pagine (incasso già accreditato), per un nuovo versamento"
        :disabled="selectingPaid"
        @click="selectPaid"
      >
        <span v-if="selectingPaid" class="spinner-border spinner-border-sm me-1"></span>
        <i v-else class="bi bi-check2-square me-1"></i>Seleziona i pagati ({{ paidCount }})
      </button>
      <select
        :value="phaseFilter"
        class="form-select form-select-sm w-auto"
        :class="{ 'ms-auto': !paidCount }"
        @change="setPhase"
      >
        <option value="">Tutte le fasi</option>
        <option v-for="p in meta.phases" :key="p.number" :value="p.number">{{ p.number }} · {{ p.label }}</option>
      </select>
      <select :value="kindFilter" class="form-select form-select-sm w-auto" @change="setKind">
        <option value="">Tutte le tipologie</option>
        <option v-for="t in meta.item_types || []" :key="t.key" :value="t.key">{{ t.label }}</option>
      </select>
    </div>

    <form class="input-group input-group-sm mb-3" role="search" @submit.prevent="doSearch">
      <span class="input-group-text"><i class="bi bi-search"></i></span>
      <input
        v-model="search"
        type="search"
        class="form-control"
        placeholder="Cerca per nome, note o numero (#123)"
        aria-label="Cerca per nome, note o numero"
      />
      <button v-if="searchFilter" class="btn btn-outline-secondary" type="button" @click="clearSearch">Tutti</button>
      <button class="btn btn-primary" type="submit">Cerca</button>
    </form>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>
    <p v-if="!loading && hasFilters && books.length" class="small text-secondary mb-2">
      {{ total }} {{ total === 1 ? 'articolo' : 'articoli' }} con questi filtri
    </p>
    <div v-if="loading" class="text-center py-5"><div class="spinner-border text-secondary"></div></div>
    <div v-else-if="!books.length" class="text-center text-secondary py-5">
      <i class="bi bi-inbox display-5 d-block mb-2"></i>
      Nessun articolo{{ hasFilters ? ' con questi filtri' : '' }}.
    </div>

    <div v-else class="list-group shadow-sm mb-3">
      <RouterLink
        v-for="b in books"
        :key="b.id"
        :to="{ name: 'book', params: { id: b.id } }"
        class="list-group-item list-group-item-action d-flex gap-3 align-items-center py-2"
        :class="{ 'list-group-item-warning': isSelected(b.id) }"
      >
        <span
          v-if="donatable(b)"
          class="select-box"
          role="checkbox"
          :aria-checked="isSelected(b.id)"
          :title="isSelected(b.id) ? 'Togli dal versamento' : 'Aggiungi a un nuovo versamento'"
          @click.stop.prevent="toggle(b)"
        >
          <input class="form-check-input m-0 pe-none" type="checkbox" :checked="isSelected(b.id)" tabindex="-1" />
        </span>
        <span v-else class="select-box invisible" aria-hidden="true">
          <!-- Segnaposto invisibile: tiene allineate le miniature di tutti i libri -->
          <input class="form-check-input m-0" type="checkbox" disabled tabindex="-1" />
        </span>
        <img v-if="b.cover_url" :src="b.cover_url" class="thumb" loading="lazy" alt="" />
        <div v-else class="thumb d-flex align-items-center justify-content-center text-secondary">
          <i class="bi bi-image"></i>
        </div>
        <div class="flex-grow-1 min-w-0" style="min-width: 0">
          <div class="d-flex justify-content-between gap-2">
            <span class="text-break">
              <strong v-if="b.description">{{ b.description }}</strong>
              <span class="text-secondary small" :class="{ 'fw-bold text-body fs-6': !b.description }">
                #{{ b.id }}
              </span>
            </span>
            <small class="text-secondary text-nowrap">{{ fmtRelative(b.created_at) }}</small>
          </div>
          <div class="small text-truncate text-secondary">
            {{ b.notes || 'Nessuna nota' }} · {{ b.photo_count }} foto<template v-if="b.created_by">
              · <i class="bi bi-person"></i> {{ b.created_by }}</template>
          </div>
          <div class="d-flex flex-wrap gap-1 align-items-center mt-1">
            <StatusBadges :book="b" />
            <span v-if="b.kind !== 'libro'" class="badge rounded-pill text-bg-info fw-normal">{{ b.kind_label }}</span>
            <span v-if="b.condition" class="badge rounded-pill text-bg-light border text-capitalize fw-normal">
              {{ b.condition }}
            </span>
            <span v-if="b.price !== null && b.phase < SOLD" class="badge rounded-pill text-bg-light border fw-normal">
              {{ b.price.toLocaleString('it-IT', { style: 'currency', currency: 'EUR' }) }}
            </span>
            <span v-if="b.sold_price !== null" class="badge rounded-pill text-bg-dark fw-normal" title="Incassato">
              <i class="bi bi-bag-check me-1"></i>{{ b.sold_price.toLocaleString('it-IT', { style: 'currency', currency: 'EUR' }) }}
            </span>
          </div>
          <div v-if="b.status === 'waiting' && b.next_attempt_at" class="small text-secondary">
            Nuovo tentativo {{ fmtRelative(b.next_attempt_at) }}
          </div>
        </div>
      </RouterLink>
    </div>

    <PaginationNav v-if="!loading" :page="page" :pages="pages" class="mb-5" @go="goPage" />

    <!-- Barra della selezione: nuovo versamento -->
    <div v-if="selected.size" class="selection-bar shadow-lg">
      <div class="container d-flex flex-wrap align-items-center gap-2 py-2">
        <span class="fw-semibold">{{ selected.size }} {{ selected.size === 1 ? 'articolo' : 'articoli' }}</span>
        <span class="text-white-50">· incassato {{ eur(selectedTotal) }}</span>
        <button class="btn btn-sm btn-outline-light ms-auto" @click="clearSelection">Annulla</button>
        <button class="btn btn-sm btn-light" @click="openDonation">
          <i class="bi bi-heart me-1"></i>Nuovo versamento
        </button>
      </div>
    </div>

    <BaseModal v-if="donationModal" title="Nuovo versamento" @close="closeDonation">
      <p class="small text-secondary">
        {{ selectedBooks.length }} articoli venduti, per un incasso di {{ eur(selectedTotal) }}<template v-if="selectedUnpaid">
          (di cui {{ selectedUnpaid }} non ancora pagati)</template>: dopo il versamento passano alla fase "Versato". Il versamento e la ricevuta saranno visibili sulla pagina pubblica.
      </p>
      <div class="row g-2 mb-2">
        <div class="col-6">
          <label class="form-label small fw-semibold" for="don-date">Data</label>
          <input id="don-date" v-model="form.date" type="date" class="form-control" />
        </div>
        <div class="col-6">
          <label class="form-label small fw-semibold" for="don-amount">Cifra versata</label>
          <div class="input-group">
            <input id="don-amount" v-model="form.amount" class="form-control" inputmode="decimal" />
            <span class="input-group-text">€</span>
          </div>
        </div>
      </div>
      <label class="form-label small fw-semibold" for="don-desc">Descrizione <span class="fw-normal text-secondary">(facoltativa)</span></label>
      <textarea id="don-desc" v-model="form.description" class="form-control mb-2" rows="2"></textarea>
      <label class="form-label small fw-semibold" for="don-receipt">Ricevuta del bonifico (immagine)</label>
      <input id="don-receipt" type="file" accept="image/*" class="form-control" @change="onReceipt" />
      <div class="form-text">Sarà pubblica: oscura prima IBAN, nomi o indirizzi che non vuoi mostrare.</div>
      <img v-if="form.preview" :src="form.preview" class="img-fluid rounded border mt-2" style="max-height: 12rem" alt="" />
      <details class="small mt-3">
        <summary class="text-secondary">Articoli compresi</summary>
        <ul class="mb-0 mt-1 ps-3">
          <li v-for="b in selectedBooks" :key="b.id">{{ b.description || `#${b.id}` }} · {{ eur(b.sold_price) }}</li>
        </ul>
      </details>
      <div v-if="formError" class="alert alert-danger small py-2 mt-3 mb-0">{{ formError }}</div>
      <template #footer>
        <button class="btn btn-light" @click="closeDonation">Annulla</button>
        <button class="btn btn-primary" :disabled="saving" @click="saveDonation">
          <span v-if="saving" class="spinner-border spinner-border-sm me-1"></span>
          {{ saving ? `Invio… ${Math.round(progress * 100)}%` : 'Conferma versamento' }}
        </button>
      </template>
    </BaseModal>

    <div v-if="selected.size" style="height: 4rem"></div>
    <RouterLink
      v-if="!selected.size"
      :to="{ name: 'book-new' }"
      class="btn btn-primary fab d-md-none"
      aria-label="Nuovo articolo"
    >
      <i class="bi bi-camera"></i>
    </RouterLink>
  </div>
</template>

<style scoped>
.select-box {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 2rem;
  height: 2rem;
  margin: -0.25rem -0.5rem -0.25rem -0.25rem;
  cursor: pointer;
  flex-shrink: 0;
}
.select-box .form-check-input {
  width: 1.25rem;
  height: 1.25rem;
}
.selection-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 1030;
  background: #212529;
  color: #fff;
}
</style>
