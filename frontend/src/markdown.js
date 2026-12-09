// Markdown scritto dagli amministratori (es. il regolamento dell'area riservata),
// ripulito da script e attributi pericolosi prima di finire in v-html.
import DOMPurify from 'dompurify'
import { marked } from 'marked'

export function markdown(text) {
  return DOMPurify.sanitize(marked.parse(text || ''))
}
