<script setup>
// Inserimento di un articolo (libro, CD, DVD, ...): si scattano N foto con getUserMedia(), se ne vedono
// le miniature (nell'ordine di scatto), si eliminano quelle venute male e si
// conferma. Le foto inviate al backend sono quelle ad alta risoluzione.
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { api, uploadForm } from '../../api'
import BaseModal from '../../components/BaseModal.vue'
import { loadMeta, meta } from '../../meta'
import { fmtBytes } from '../../utils'

const router = useRouter()

const video = ref(null)
const stream = ref(null)
const starting = ref(false)
const cameraError = ref('')
const devices = ref([])
const deviceId = ref('')
const resolution = ref('')
const flash = ref(false)
const capturing = ref(false)
let imageCapture = null
let warmUp = null // Promise dello scatto a vuoto iniziale (vedi warmUpImageCapture)
const warmingUp = ref(false)

const photos = ref([]) // { key, blob, thumb, width, height }
const notes = ref('')
const condition = ref('') // '' = usa il valore di Claude
const kind = ref('libro') // tipologia: predefinita l'ultima inserita dall'utente (vedi onMounted)
const preview = ref(null) // { index, url }
const strip = ref(null)

const uploading = ref(false)
const progress = ref(0)
const submitError = ref('')
let submitted = false

const totalSize = computed(() => photos.value.reduce((s, p) => s + p.blob.size, 0))

// --- fotocamera --------------------------------------------------------------

// Su iPhone (WebKit) la memoria dei <canvas> non viene liberata subito dal
// garbage collector e si accumula a livello di app (non basta ricaricare la
// pagina): ogni canvas a piena risoluzione occupa decine di MB. Azzerarne le
// dimensioni libera subito la memoria.
function releaseCanvas(c) {
  c.width = 0
  c.height = 0
}

// Codifica il canvas in JPEG e lo libera subito dopo
async function canvasToJpeg(c, quality) {
  try {
    return await new Promise((resolve) => c.toBlob(resolve, 'image/jpeg', quality))
  } finally {
    releaseCanvas(c)
  }
}

function stopCamera() {
  stream.value?.getTracks().forEach((t) => t.stop())
  if (video.value) video.value.srcObject = null
  stream.value = null
  imageCapture = null
  warmUp = null
  warmingUp.value = false
}

// Il primo takePhoto() di uno stream (visto su iPhone/WebKit) riconfigura la pipeline
// della fotocamera: l'anteprima si blocca e riparte (sembra un primo scatto) e
// solo dopo arriva la foto vera. Si fa quindi uno scatto "a vuoto" subito dopo
// l'accensione, così il primo scatto dell'utente è immediato.
async function warmUpImageCapture(ic) {
  warmingUp.value = true
  try {
    await ic.takePhoto()
  } catch {
    // takePhoto() non supportato: si userà sempre il fotogramma video
    if (imageCapture === ic) imageCapture = null
  } finally {
    if (imageCapture === ic || !imageCapture) warmingUp.value = false
  }
}

async function startCamera() {
  stopCamera()
  cameraError.value = ''
  if (!navigator.mediaDevices?.getUserMedia) {
    cameraError.value = window.isSecureContext
      ? 'Questo browser non permette di usare la fotocamera.'
      : 'La fotocamera funziona solo in HTTPS (o su localhost). Puoi comunque caricare le foto da file.'
    return
  }
  starting.value = true
  const constraints = {
    audio: false,
    video: {
      width: { ideal: 4096 },
      height: { ideal: 3072 },
      ...(deviceId.value ? { deviceId: { exact: deviceId.value } } : { facingMode: { ideal: 'environment' } }),
    },
  }
  try {
    const s = await navigator.mediaDevices.getUserMedia(constraints)
    stream.value = s
    await nextTick()
    video.value.srcObject = s
    await video.value.play().catch(() => {})
    const track = s.getVideoTracks()[0]
    const settings = track.getSettings()
    resolution.value = settings.width ? `${settings.width}×${settings.height}` : ''
    if (!deviceId.value) deviceId.value = settings.deviceId || ''
    imageCapture = 'ImageCapture' in window ? new window.ImageCapture(track) : null
    if (imageCapture) warmUp = warmUpImageCapture(imageCapture)
    // Le etichette dei dispositivi sono disponibili solo dopo il permesso
    const all = await navigator.mediaDevices.enumerateDevices()
    devices.value = all.filter((d) => d.kind === 'videoinput')
  } catch (e) {
    const msg = {
      NotAllowedError: 'Permesso di usare la fotocamera negato. Abilitalo nelle impostazioni del browser.',
      NotFoundError: 'Nessuna fotocamera trovata.',
      NotReadableError: 'La fotocamera è usata da un’altra applicazione.',
      OverconstrainedError: 'La fotocamera scelta non è disponibile.',
    }[e.name]
    cameraError.value = msg || `Impossibile avviare la fotocamera (${e.message || e.name}).`
  } finally {
    starting.value = false
  }
}

async function grabFrame() {
  // 1) ImageCapture.takePhoto(): risoluzione piena del sensore (Chrome/Android)
  if (imageCapture) {
    try {
      const blob = await imageCapture.takePhoto()
      if (blob?.size) return blob
    } catch {
      /* non supportato da questo dispositivo: si usa il fotogramma video */
    }
  }
  // 2) Fotogramma del video alla massima risoluzione dello stream
  const v = video.value
  const canvas = document.createElement('canvas')
  canvas.width = v.videoWidth
  canvas.height = v.videoHeight
  canvas.getContext('2d').drawImage(v, 0, 0)
  return canvasToJpeg(canvas, 0.92)
}

// Decodifica una volta sola: ridimensiona al lato massimo (impostazione
// "photo_max_side"), converte in JPEG i formati pesanti (es. PNG) e crea la
// miniatura. Le foto già JPEG ed entro il limite restano intatte.
async function processPhoto(blob) {
  let bmp
  try {
    bmp = await createImageBitmap(blob)
  } catch {
    // Formato non decodificabile dal browser: lo manda così com'è, decide il server
    return { blob, thumb: URL.createObjectURL(blob), width: 0, height: 0 }
  }
  try {
    const maxSide = meta.photo_max_side || Infinity
    const scale = Math.min(1, maxSide / Math.max(bmp.width, bmp.height))
    let out = blob
    let width = bmp.width
    let height = bmp.height
    if (scale < 1 || blob.type !== 'image/jpeg') {
      width = Math.round(bmp.width * scale)
      height = Math.round(bmp.height * scale)
      const canvas = document.createElement('canvas')
      canvas.width = width
      canvas.height = height
      const ctx = canvas.getContext('2d')
      ctx.imageSmoothingQuality = 'high'
      ctx.drawImage(bmp, 0, 0, width, height)
      out = (await canvasToJpeg(canvas, 0.9)) || blob
    }
    const ts = Math.min(1, 240 / Math.max(width, height))
    const tc = document.createElement('canvas')
    tc.width = Math.round(bmp.width * ts * scale)
    tc.height = Math.round(bmp.height * ts * scale)
    tc.getContext('2d').drawImage(bmp, 0, 0, tc.width, tc.height)
    const thumb = tc.toDataURL('image/jpeg', 0.75)
    releaseCanvas(tc)
    return { blob: out, thumb, width, height }
  } finally {
    bmp.close()
  }
}

let keySeq = 0
async function addPhoto(blob) {
  photos.value.push({ key: ++keySeq, ...(await processPhoto(blob)) })
  await nextTick()
  strip.value?.scrollTo({ left: strip.value.scrollWidth, behavior: 'smooth' })
}

async function capture() {
  if (!stream.value || capturing.value || warmingUp.value) return
  capturing.value = true
  await warmUp
  flash.value = true
  setTimeout(() => (flash.value = false), 150)
  navigator.vibrate?.(30)
  try {
    const blob = await grabFrame()
    if (blob) await addPhoto(blob)
  } finally {
    capturing.value = false
  }
}

async function onFiles(e) {
  for (const file of e.target.files) {
    if (file.type.startsWith('image/')) await addPhoto(file)
  }
  e.target.value = ''
}

// --- anteprima ed eliminazione -------------------------------------------------

function openPreview(index) {
  preview.value = { index, url: URL.createObjectURL(photos.value[index].blob) }
}
function closePreview() {
  if (preview.value) URL.revokeObjectURL(preview.value.url)
  preview.value = null
}
function deletePreviewed() {
  const [removed] = photos.value.splice(preview.value.index, 1)
  if (removed.thumb.startsWith('blob:')) URL.revokeObjectURL(removed.thumb)
  closePreview()
}

// --- invio ------------------------------------------------------------------------

async function submit() {
  if (!photos.value.length || uploading.value) return
  submitError.value = ''
  uploading.value = true
  progress.value = 0
  const form = new FormData()
  form.append('notes', notes.value)
  form.append('condition', condition.value)
  form.append('kind', kind.value)
  photos.value.forEach((p, i) => {
    const ext = p.blob.type === 'image/png' ? 'png' : 'jpg'
    form.append('photos', p.blob, `foto-${String(i + 1).padStart(2, '0')}.${ext}`)
  })
  try {
    await uploadForm('/api/admin/books', form, (p) => (progress.value = p))
    submitted = true
    stopCamera()
    router.push({ name: 'books' })
  } catch (e) {
    submitError.value = e.message
  } finally {
    uploading.value = false
  }
}

// --- ciclo di vita ------------------------------------------------------------------

const hasUnsaved = () => photos.value.length > 0 && !submitted
const beforeUnload = (e) => {
  if (hasUnsaved()) e.preventDefault()
}

onMounted(() => {
  loadMeta().catch(() => {})
  api('/api/admin/last-kind')
    .then((r) => (kind.value = r.kind))
    .catch(() => {})
  startCamera()
  window.addEventListener('beforeunload', beforeUnload)
})
onBeforeUnmount(() => {
  stopCamera()
  closePreview()
  photos.value.forEach((p) => p.thumb.startsWith('blob:') && URL.revokeObjectURL(p.thumb))
  photos.value = []
  window.removeEventListener('beforeunload', beforeUnload)
})
onBeforeRouteLeave(() => {
  if (hasUnsaved() && !confirm('Le foto scattate non sono state salvate. Uscire comunque?')) return false
})
</script>

<template>
  <div class="mx-auto" style="max-width: 44rem">
    <div class="d-flex align-items-center gap-2 mb-3">
      <RouterLink :to="{ name: 'books' }" class="btn btn-sm btn-light"><i class="bi bi-arrow-left"></i></RouterLink>
      <h1 class="h4 mb-0">Nuovo articolo</h1>
    </div>

    <!-- Fotocamera -->
    <div class="camera rounded-3 overflow-hidden bg-dark position-relative mb-2 mx-auto" :class="{ 'camera-live': stream }">
      <video v-show="stream" ref="video" autoplay playsinline muted class="d-block"></video>
      <div v-if="flash" class="camera-flash"></div>
      <div v-if="!stream" class="text-center text-white-50 p-5">
        <div v-if="starting" class="spinner-border mb-2"></div>
        <template v-else>
          <i class="bi bi-camera-video-off display-5 d-block mb-2"></i>
          <p class="small mb-3">{{ cameraError || 'Fotocamera spenta' }}</p>
          <button class="btn btn-outline-light btn-sm" @click="startCamera">
            <template v-if="cameraError">Riprova</template>
            <template v-else><i class="bi bi-camera-video me-1"></i>Accendi fotocamera</template>
          </button>
        </template>
      </div>
      <span v-if="stream && resolution" class="badge text-bg-dark position-absolute top-0 start-0 m-2 opacity-75">
        {{ resolution }}
      </span>
      <span class="badge text-bg-light position-absolute top-0 end-0 m-2 fs-6">
        <i class="bi bi-images me-1"></i>{{ photos.length }}
      </span>
      <button
        v-if="stream"
        type="button"
        class="btn btn-sm btn-dark opacity-75 position-absolute bottom-0 end-0 m-2"
        title="Spegni la fotocamera (la scrittura delle note diventa più fluida)"
        @click="stopCamera"
      >
        <i class="bi bi-camera-video-off me-1"></i>Spegni
      </button>
    </div>

    <div class="d-flex align-items-center justify-content-between gap-2 mb-3">
      <select
        v-if="devices.length > 1"
        v-model="deviceId"
        class="form-select form-select-sm w-auto"
        style="max-width: 40%"
        aria-label="Fotocamera"
        @change="startCamera"
      >
        <option v-for="(d, i) in devices" :key="d.deviceId" :value="d.deviceId">
          {{ d.label || `Fotocamera ${i + 1}` }}
        </option>
      </select>
      <span v-else style="width: 40%"></span>

      <button
        class="btn btn-primary shutter"
        :disabled="!stream || capturing || warmingUp"
        aria-label="Scatta foto"
        @click="capture"
      >
        <span v-if="warmingUp" class="spinner-border spinner-border-sm"></span>
        <i v-else class="bi bi-camera-fill"></i>
      </button>

      <label class="btn btn-sm btn-light text-nowrap" style="width: 40%; max-width: 10rem">
        <i class="bi bi-upload me-1"></i>Da file
        <input type="file" accept="image/*" multiple class="d-none" @change="onFiles" />
      </label>
    </div>

    <!-- Miniature in ordine di scatto -->
    <div v-if="photos.length" ref="strip" class="d-flex gap-2 overflow-auto pb-2 mb-1">
      <button
        v-for="(p, i) in photos"
        :key="p.key"
        type="button"
        class="btn p-0 border-0 position-relative flex-shrink-0"
        :title="`Foto ${i + 1}: tocca per vedere o eliminare`"
        @click="openPreview(i)"
      >
        <img :src="p.thumb" class="thumb shadow-sm" style="width: 72px; height: 72px" alt="" />
        <span class="badge rounded-pill text-bg-dark position-absolute bottom-0 start-0 m-1" style="top: auto">{{ i + 1 }}</span>
      </button>
    </div>
    <p v-if="photos.length" class="small text-secondary mb-3">
      {{ photos.length }} foto · {{ fmtBytes(totalSize) }} · tocca una miniatura per vederla o eliminarla
    </p>

    <div class="mb-3">
      <div class="form-label fw-semibold">Condizioni</div>
      <div role="radiogroup" aria-label="Condizioni">
        <div class="btn-group w-100 mb-2">
          <template v-for="opt in meta.conditions || []" :key="opt">
            <input :id="`cond-${opt}`" v-model="condition" type="radio" class="btn-check" name="condition" :value="opt" />
            <label class="btn btn-outline-primary text-capitalize" :for="`cond-${opt}`">{{ opt }}</label>
          </template>
        </div>
        <input id="cond-claude" v-model="condition" type="radio" class="btn-check" name="condition" value="" />
        <label class="btn btn-outline-primary w-100" for="cond-claude">
          <i class="bi bi-stars me-1"></i>Usa valore di Claude
        </label>
      </div>
    </div>

    <div class="mb-3">
      <label for="notes" class="form-label fw-semibold">Note</label>
      <textarea
        id="notes"
        v-model="notes"
        class="form-control"
        @focus="stopCamera"
        rows="3"
        placeholder="Informazioni che non si vedono dalle foto (es. difetti, dedica, provenienza…)"
      ></textarea>
    </div>

    <div class="mb-3">
      <label for="kind" class="form-label fw-semibold">Tipologia</label>
      <select id="kind" v-model="kind" class="form-select">
        <option v-for="t in meta.item_types || []" :key="t.key" :value="t.key">{{ t.label }}</option>
      </select>
    </div>

    <div v-if="submitError" class="alert alert-danger small">{{ submitError }}</div>
    <div v-if="uploading" class="progress mb-2" role="progressbar" style="height: 0.5rem">
      <div class="progress-bar bg-danger" :style="{ width: `${Math.round(progress * 100)}%` }"></div>
    </div>
    <div class="d-grid mb-5">
      <button class="btn btn-primary btn-lg" :disabled="!photos.length || uploading" @click="submit">
        <span v-if="uploading" class="spinner-border spinner-border-sm me-2"></span>
        <i v-else class="bi bi-check2-circle me-2"></i>
        {{ uploading ? `Invio… ${Math.round(progress * 100)}%` : `Inserisci articolo (${photos.length} foto)` }}
      </button>
    </div>

    <BaseModal v-if="preview" :title="`Foto ${preview.index + 1} di ${photos.length}`" size="lg" @close="closePreview">
      <img :src="preview.url" class="img-fluid rounded mx-auto d-block" style="max-height: 65vh" alt="" />
      <p v-if="photos[preview.index]?.width" class="small text-secondary text-center mt-2 mb-0">
        {{ photos[preview.index].width }}×{{ photos[preview.index].height }} ·
        {{ fmtBytes(photos[preview.index].blob.size) }}
      </p>
      <template #footer>
        <button class="btn btn-light" @click="closePreview">Tieni</button>
        <button class="btn btn-danger" @click="deletePreviewed"><i class="bi bi-trash me-1"></i>Elimina foto</button>
      </template>
    </BaseModal>
  </div>
</template>

<style scoped>
/* Il riquadro si adatta al video (niente bande nere) e non supera il 48% dell'altezza
   dello schermo, così su telefoni piccoli il pulsante di scatto resta visibile. */
.camera-live {
  width: fit-content;
  max-width: 100%;
}
.camera video {
  max-width: 100%;
  max-height: 48vh;
  width: auto;
  height: auto;
  background: #000;
}
.camera-flash {
  position: absolute;
  inset: 0;
  background: #fff;
  opacity: 0.7;
  pointer-events: none;
}
.shutter {
  width: 4.5rem;
  height: 4.5rem;
  border-radius: 50%;
  font-size: 1.75rem;
  border: 4px solid #fff;
  box-shadow: 0 0 0 2px var(--lc-red);
  flex-shrink: 0;
}
</style>
