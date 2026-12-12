<script setup>
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../../api'
import { loadMeta } from '../../meta'

// Ordini aperti dell'area riservata (contatore nel menu), riletto a ogni cambio di pagina
const openOrders = ref(0)
const route = useRoute()
async function loadOrders() {
  try {
    openOrders.value = (await api('/api/admin/orders/count')).open
  } catch {
    /* contatore facoltativo */
  }
}
watch(() => route.fullPath, loadOrders)
onMounted(() => {
  loadMeta().catch(() => {})
  loadOrders()
})
</script>

<template>
  <div class="container py-3 py-md-4">
    <ul class="nav nav-pills mb-3 mb-md-4 flex-nowrap overflow-auto no-scrollbar">
      <li class="nav-item">
        <RouterLink class="nav-link text-nowrap" :to="{ name: 'books' }" active-class="active">
          <i class="bi bi-box-seam me-1"></i>Articoli
        </RouterLink>
      </li>
      <li class="nav-item">
        <RouterLink class="nav-link text-nowrap" :to="{ name: 'orders' }" active-class="active">
          <i class="bi bi-cart-check me-1"></i>Ordini
          <span v-if="openOrders" class="badge rounded-pill text-bg-warning ms-1">{{ openOrders }}</span>
        </RouterLink>
      </li>
      <li class="nav-item">
        <RouterLink class="nav-link text-nowrap" :to="{ name: 'donations' }" active-class="active">
          <i class="bi bi-heart me-1"></i>Versamenti
        </RouterLink>
      </li>
      <li class="nav-item">
        <RouterLink class="nav-link text-nowrap" :to="{ name: 'access' }" active-class="active">
          <i class="bi bi-people me-1"></i>Accessi
        </RouterLink>
      </li>
      <li class="nav-item">
        <RouterLink class="nav-link text-nowrap" :to="{ name: 'vinted' }" active-class="active">
          <i class="bi bi-key me-1"></i>Vinted
        </RouterLink>
      </li>
      <li class="nav-item">
        <RouterLink class="nav-link text-nowrap" :to="{ name: 'jobs' }" active-class="active">
          <i class="bi bi-clock-history me-1"></i>Job
        </RouterLink>
      </li>
      <li class="nav-item">
        <RouterLink class="nav-link text-nowrap" :to="{ name: 'settings' }" active-class="active">
          <i class="bi bi-gear me-1"></i>Impostazioni
        </RouterLink>
      </li>
    </ul>
    <RouterView />
  </div>
</template>
