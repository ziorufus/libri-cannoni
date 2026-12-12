"""Tipologie di articoli (libro, CD, DVD, ...).

L'elenco è fisso nel codice: ogni tipologia dice come cercare i prezzi su Vinted e
come creare la bozza. Prompt, categorie della ricerca e modello della descrizione
sono invece impostazioni, una per tipologia (vedi settings_store.TYPE_SETTINGS).

Tutte le tipologie usano lo stesso formato del JSON di Claude (stesse chiavi):
per musica e video i prompt chiedono di mettere l'artista o il regista in "autore"
e l'etichetta o la casa di distribuzione in "editore".
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ItemType:
    key: str
    label: str
    # Libri: si cerca su Vinted per ISBN e la bozza riceve ISBN e lingua
    # (attributo language_book). Altrimenti si cerca per titolo e autore.
    book: bool = False
    # Categoria Vinted della bozza (id). None = dal JSON di Claude (libri:
    # narrativa, saggistica, ...)
    draft_catalog_id: int | None = None


ITEM_TYPES: dict[str, ItemType] = {
    t.key: t
    for t in [
        ItemType("libro", "Libro", book=True),
        ItemType("cd", "CD", draft_catalog_id=3039),  # Libri e media > Musica > CD
        ItemType("vinile", "Vinile", draft_catalog_id=3041),  # Musica > Dischi in vinile
        ItemType("dvd", "DVD", draft_catalog_id=3045),  # Libri e media > Video > DVD
        ItemType("bluray", "Blu-Ray", draft_catalog_id=3044),  # Video > Blu-ray
        ItemType("vhs", "VHS", draft_catalog_id=3048),  # Video > VHS
    ]
}

DEFAULT_KIND = "libro"


def item_type(kind: str | None) -> ItemType:
    """Tipologia di un articolo; un valore sconosciuto vale come libro."""
    return ITEM_TYPES.get(kind or DEFAULT_KIND) or ITEM_TYPES[DEFAULT_KIND]


def type_key(kind: str, name: str) -> str:
    """Chiave dell'impostazione `name` per una tipologia (es. cd_claude_prompt)."""
    return f"{kind}_{name}"


def type_setting(settings: dict[str, Any], kind: str | None, name: str) -> Any:
    return settings[type_key(item_type(kind).key, name)]
