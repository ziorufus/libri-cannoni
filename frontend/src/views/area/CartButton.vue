<script setup>
import { ref } from 'vue'
import { api } from '../../api'
import { area, toast } from '../../area'

const props = defineProps({
  bookId: { type: Number, required: true },
  compact: { type: Boolean, default: false },
})
const inCart = defineModel('inCart', { type: Boolean, default: false })
const busy = ref(false)

async function toggle() {
  busy.value = true
  try {
    const cart = inCart.value
      ? await api(`/api/area/cart/${props.bookId}`, { method: 'DELETE' })
      : await api('/api/area/cart', { method: 'POST', body: { book_id: props.bookId } })
    area.cartCount = cart.items.length
    inCart.value = cart.items.some((i) => i.id === props.bookId)
  } catch (e) {
    toast(e.message)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <button
    class="btn btn-sm text-nowrap"
    :class="inCart ? 'btn-success' : 'btn-outline-primary'"
    :disabled="busy"
    :title="inCart ? 'Togli dal carrello' : 'Aggiungi al carrello'"
    :aria-label="inCart ? 'Togli dal carrello' : 'Aggiungi al carrello'"
    @click="toggle"
  >
    <span v-if="busy" class="spinner-border spinner-border-sm" role="status"></span>
    <i v-else class="bi" :class="inCart ? 'bi-cart-check-fill' : 'bi-cart-plus'"></i>
    <template v-if="!compact">
      <span class="ms-1">{{ inCart ? 'Nel carrello' : 'Aggiungi al carrello' }}</span>
    </template>
  </button>
</template>
