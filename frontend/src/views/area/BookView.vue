<script setup>
import { ref, watch } from 'vue'
import { api } from '../../api'
import { eur } from '../../area'
import BaseModal from '../../components/BaseModal.vue'
import CartButton from './CartButton.vue'

const props = defineProps({ id: { type: Number, required: true } })

const book = ref(null)
const error = ref('')
const current = ref(0)
const zoom = ref(false)

async function load() {
  error.value = ''
  book.value = null
  current.value = 0
  try {
    book.value = await api(`/api/area/books/${props.id}`)
  } catch (e) {
    error.value = e.status === 404 ? 'Questo libro non è più disponibile.' : e.message
  }
}
watch(() => props.id, load, { immediate: true })
</script>

<template>
  <div>
    <RouterLink :to="{ name: 'area' }" class="small d-inline-block mb-3">
      <i class="bi bi-arrow-left me-1"></i>Torna al catalogo
    </RouterLink>

    <div v-if="error" class="alert alert-warning">{{ error }}</div>
    <div v-else-if="!book" class="text-center py-5"><div class="spinner-border text-secondary" role="status"></div></div>

    <div v-else class="row g-4">
      <!-- Foto -->
      <div class="col-md-6">
        <div v-if="book.photos.length">
          <button type="button" class="btn p-0 border-0 w-100" title="Ingrandisci" @click="zoom = true">
            <img :src="book.photos[current].full_url" class="main-photo rounded shadow-sm" :alt="book.title" />
          </button>
          <div v-if="book.photos.length > 1" class="d-flex flex-wrap gap-2 mt-2">
            <button
              v-for="(p, i) in book.photos"
              :key="p.id"
              type="button"
              class="btn p-0 border-0 thumb-btn"
              :class="{ active: i === current }"
              :aria-label="`Foto ${i + 1}`"
              @click="current = i"
            >
              <img :src="p.thumb_url" class="thumb" loading="lazy" alt="" />
            </button>
          </div>
        </div>
        <div v-else class="main-photo rounded d-flex align-items-center justify-content-center text-secondary">
          <i class="bi bi-book display-1"></i>
        </div>
      </div>

      <!-- Dati -->
      <div class="col-md-6">
        <h2 class="h4 font-serif">{{ book.title }}</h2>
        <div v-if="book.condition" class="text-secondary mb-2">
          Condizioni: <span class="text-capitalize">{{ book.condition }}</span>
        </div>
        <div class="d-flex align-items-center gap-3 mb-4">
          <span class="fs-3 fw-semibold">{{ eur(book.price) }}</span>
          <CartButton v-model:in-cart="book.in_cart" :book-id="book.id" />
        </div>
        <div v-if="book.description" class="pre-wrap">{{ book.description }}</div>
      </div>
    </div>

    <BaseModal v-if="zoom && book" :title="book.title" size="xl" body-class="p-0 text-center" @close="zoom = false">
      <img :src="book.photos[current].full_url" class="img-fluid" :alt="book.title" />
      <template v-if="book.photos.length > 1" #footer>
        <button class="btn btn-outline-secondary" :disabled="current === 0" @click="current--">
          <i class="bi bi-chevron-left"></i>
        </button>
        <span class="small text-secondary">{{ current + 1 }} / {{ book.photos.length }}</span>
        <button class="btn btn-outline-secondary" :disabled="current === book.photos.length - 1" @click="current++">
          <i class="bi bi-chevron-right"></i>
        </button>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
.main-photo {
  width: 100%;
  max-height: 70vh;
  object-fit: contain;
  background: #e9e4dc;
  aspect-ratio: 3 / 4;
}
.thumb-btn {
  opacity: 0.6;
  border-radius: 0.375rem;
  outline-offset: 2px;
}
.thumb-btn.active {
  opacity: 1;
  outline: 2px solid var(--bs-primary);
}
</style>
