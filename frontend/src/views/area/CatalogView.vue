<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../../api'
import { area, eur } from '../../area'
import { markdown } from '../../markdown'
import CartButton from './CartButton.vue'
import PaginationNav from '../../components/PaginationNav.vue'

const route = useRoute()
const router = useRouter()

const RULES_KEY = 'lc_area_rules_closed'
const rulesOpen = ref(localStorage.getItem(RULES_KEY) !== '1')
function toggleRules() {
  rulesOpen.value = !rulesOpen.value
  localStorage.setItem(RULES_KEY, rulesOpen.value ? '0' : '1')
}
const rulesHtml = computed(() => markdown(area.rules))

const data = ref(null)
const loading = ref(false)
const error = ref('')
const query = ref(route.query.q || '')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const params = new URLSearchParams({ q: route.query.q || '', page: route.query.page || '1' })
    data.value = await api(`/api/area/books?${params}`)
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}
watch(() => [route.query.q, route.query.page], load, { immediate: true })

function search() {
  router.push({ query: query.value.trim() ? { q: query.value.trim() } : {} })
}
function clearSearch() {
  query.value = ''
  search()
}
function goPage(page) {
  router.push({ query: { ...route.query, page: page > 1 ? page : undefined } })
}
</script>

<template>
  <div>
    <!-- Regolamento -->
    <div v-if="area.rules" class="card border-0 shadow-sm mb-4">
      <button
        class="card-header bg-transparent border-0 d-flex align-items-center fw-semibold text-start btn"
        type="button"
        :aria-expanded="rulesOpen"
        @click="toggleRules"
      >
        <i class="bi bi-info-circle me-2"></i>Come funziona
        <i class="bi ms-auto" :class="rulesOpen ? 'bi-chevron-up' : 'bi-chevron-down'"></i>
      </button>
      <div v-if="rulesOpen" class="card-body pt-0 rules" v-html="rulesHtml"></div>
    </div>

    <!-- Ricerca -->
    <form class="input-group mb-3" role="search" @submit.prevent="search">
      <span class="input-group-text"><i class="bi bi-search"></i></span>
      <input
        v-model="query"
        type="search"
        class="form-control"
        placeholder="Cerca per titolo o autore"
        aria-label="Cerca per titolo o autore"
      />
      <button v-if="route.query.q" class="btn btn-outline-secondary" type="button" @click="clearSearch">Tutti</button>
      <button class="btn btn-primary" type="submit">Cerca</button>
    </form>

    <div v-if="error" class="alert alert-danger">{{ error }}</div>

    <template v-if="data">
      <p class="small text-secondary mb-3">
        <template v-if="route.query.q">{{ data.total }} articoli trovati per «{{ route.query.q }}»</template>
        <template v-else>{{ data.total }} articoli disponibili</template>
        <span v-if="loading" class="spinner-border spinner-border-sm ms-2" role="status"></span>
      </p>

      <div v-if="data.books.length" class="row row-cols-2 row-cols-sm-3 row-cols-md-4 row-cols-lg-5 row-cols-xl-6 g-3">
        <div v-for="b in data.books" :key="b.id" class="col">
          <div class="card h-100 border-0 shadow-sm book-card">
            <RouterLink :to="{ name: 'area-book', params: { id: b.id } }" class="text-reset text-decoration-none">
              <img v-if="b.cover_url" :src="b.cover_url" class="card-img-top cover" loading="lazy" alt="" />
              <div v-else class="card-img-top cover d-flex align-items-center justify-content-center text-secondary">
                <i class="bi bi-book fs-1"></i>
              </div>
              <div class="card-body pb-2">
                <div class="small fw-semibold title">{{ b.title }}</div>
              </div>
            </RouterLink>
            <div class="card-footer bg-transparent border-0 pt-0 d-flex align-items-center gap-2">
              <span class="fw-semibold me-auto">{{ eur(b.price) }}</span>
              <CartButton v-model:in-cart="b.in_cart" :book-id="b.id" compact />
            </div>
          </div>
        </div>
      </div>
      <p v-else-if="!loading" class="text-secondary">Nessun articolo trovato.</p>

      <PaginationNav :page="data.page" :pages="data.pages" class="mt-4" @go="goPage" />
    </template>
    <div v-else-if="loading" class="text-center py-5"><div class="spinner-border text-secondary" role="status"></div></div>
  </div>
</template>

<style scoped>
.cover {
  aspect-ratio: 3 / 4;
  object-fit: cover;
  background: #e9e4dc;
}
.title {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.book-card:hover {
  box-shadow: 0 0.5rem 1rem rgba(0, 0, 0, 0.12) !important;
}
.rules :deep(p:last-child),
.rules :deep(ol:last-child),
.rules :deep(ul:last-child) {
  margin-bottom: 0;
}
</style>
