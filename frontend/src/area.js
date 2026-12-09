// Stato condiviso dell'area riservata: regolamento, limite e contatore del carrello.
import { reactive } from 'vue'
import { api } from './api'

export const area = reactive({ loaded: false, rules: '', maxItems: 10, cartCount: 0, toast: null })

export async function loadAreaInfo() {
  const info = await api('/api/area/info')
  area.rules = info.rules
  area.maxItems = info.max_items
  area.cartCount = info.cart_count
  area.loaded = true
}

export function eur(value) {
  if (value === null || value === undefined) return '—'
  return new Intl.NumberFormat('it-IT', {
    style: 'currency',
    currency: 'EUR',
    minimumFractionDigits: Number.isInteger(value) ? 0 : 2,
  }).format(value)
}

export const ORDER_STATUS = {
  open: { label: 'In attesa di contatto', cls: 'text-bg-warning', icon: 'bi-hourglass-split' },
  paid: { label: 'Pagato', cls: 'text-bg-success', icon: 'bi-check2-circle' },
  cancelled: { label: 'Annullato', cls: 'text-bg-secondary', icon: 'bi-x-circle' },
}

// Avviso temporaneo (es. "carrello pieno"), mostrato da AreaLayout
let toastTimer = null
export function toast(message, kind = 'danger') {
  area.toast = { message, kind }
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (area.toast = null), 5000)
}
