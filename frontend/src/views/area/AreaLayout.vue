<script setup>
import { onMounted } from 'vue'
import { area, loadAreaInfo } from '../../area'

onMounted(() => loadAreaInfo().catch(() => {}))
</script>

<template>
  <div class="container py-3 py-md-4">
    <div class="d-flex flex-wrap align-items-center gap-2 mb-3 mb-md-4">
      <h1 class="h3 font-serif mb-0 me-auto">Area riservata</h1>
      <ul class="nav nav-pills flex-nowrap overflow-auto no-scrollbar">
        <li class="nav-item">
          <RouterLink class="nav-link text-nowrap" :to="{ name: 'area' }" exact-active-class="active">
            <i class="bi bi-book me-1"></i>Catalogo
          </RouterLink>
        </li>
        <li class="nav-item">
          <RouterLink class="nav-link text-nowrap" :to="{ name: 'area-cart' }" active-class="active">
            <i class="bi bi-cart me-1"></i>Carrello
            <span v-if="area.cartCount" class="badge rounded-pill text-bg-danger ms-1">{{ area.cartCount }}</span>
          </RouterLink>
        </li>
        <li class="nav-item">
          <RouterLink class="nav-link text-nowrap" :to="{ name: 'area-orders' }" active-class="active">
            <i class="bi bi-receipt me-1"></i>I miei ordini
          </RouterLink>
        </li>
      </ul>
    </div>
    <RouterView />
    <div v-if="area.toast" class="area-toast alert shadow mb-0" :class="`alert-${area.toast.kind}`" role="alert">
      {{ area.toast.message }}
      <button type="button" class="btn-close ms-2" aria-label="Chiudi" @click="area.toast = null"></button>
    </div>
  </div>
</template>

<style scoped>
.area-toast {
  position: fixed;
  left: 50%;
  bottom: calc(1rem + env(safe-area-inset-bottom));
  transform: translateX(-50%);
  z-index: 1080;
  display: flex;
  align-items: center;
  max-width: calc(100vw - 2rem);
}
</style>
