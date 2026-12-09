"""Area riservata: prezzi, disponibilità dei libri, ordini attivi e lock degli ordini.

Un libro ordinato viene nascosto su Vinted e passa alla fase Nascosto (7) finché
l'ordine è aperto. Il job del guardaroba legge l'annuncio nascosto e lo lascia lì;
le azioni manuali che lo rimetterebbero in vendita sono bloccate (vedi
routers/books.py): si sblocca solo togliendolo dall'ordine.
"""

import asyncio
import fcntl
import math
from collections.abc import Iterable
from contextlib import asynccontextmanager

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from .db import lock_path
from .listing_sync import item_id
from .models import Book, Order, OrderItem
from .phases import LISTING_PHASES, PHASES

LIVE_PHASE = LISTING_PHASES["live"]
ORDERED_PHASE = LISTING_PHASES["hidden"]


def area_price(price: float | None) -> int | None:
    """Prezzo dell'area riservata: metà del prezzo Vinted, arrotondata all'euro successivo."""
    if price is None:
        return None
    return math.ceil(round(price / 2, 2))  # round: evita 3.0000000001 -> 4


# --- ordini attivi -----------------------------------------------------------------

def _active_item_where():
    return (OrderItem.status == "active", Order.status == "open")


def active_orders_by_book(db: Session, book_ids: Iterable[int] | None = None) -> dict[int, int]:
    """Libro -> ordine aperto in cui è attivo (al più uno per libro)."""
    q = select(OrderItem.book_id, OrderItem.order_id).join(Order).where(*_active_item_where())
    if book_ids is not None:
        q = q.where(OrderItem.book_id.in_(list(book_ids)))
    return {book_id: order_id for book_id, order_id in db.execute(q).all() if book_id is not None}


def active_order_id(db: Session, book_id: int) -> int | None:
    return active_orders_by_book(db, [book_id]).get(book_id)


def in_active_order():
    """Condizione SQL: il libro è in un ordine aperto."""
    return exists(
        select(OrderItem.id).join(Order).where(OrderItem.book_id == Book.id, *_active_item_where())
    )


# --- disponibilità ---------------------------------------------------------------------

def available_filter():
    """Condizioni SQL dei libri ordinabili (catalogo dell'area riservata)."""
    return (
        Book.phase == LIVE_PHASE,
        Book.price.is_not(None),
        Book.sold_manual.is_not(True),
        Book.vinted_draft.is_not(None),
        ~in_active_order(),
    )


def unavailable_reason(book: Book, ordered: bool) -> str | None:
    """Perché il libro non si può ordinare (None = ordinabile). `ordered`: è già in un ordine aperto."""
    if ordered:
        return "già ordinato"
    if book.phase != LIVE_PHASE:
        label = {
            LISTING_PHASES["hidden"]: "non più in vendita",
            LISTING_PHASES["reserved"]: "riservato su Vinted",
        }.get(book.phase)
        if label is None:
            label = "venduto" if book.phase > LIVE_PHASE else "non ancora in vendita"
        return label
    if book.sold_manual:
        return "venduto"
    if book.price is None or item_id(book) is None:
        return "non in vendita"
    return None


def phase_label(phase: int) -> str:
    p = PHASES.get(phase)
    return p.label if p else f"Fase {phase}"


# --- lock degli ordini ------------------------------------------------------------------
# Conferma degli ordini e azioni degli admin sugli ordini girano una alla volta, anche
# con più worker uvicorn: due utenti non possono ordinare lo stesso libro insieme.
# Il lock su file si prende in un thread (flock è bloccante) e, dentro lo stesso
# processo, dopo un asyncio.Lock: flock non esclude due richieste dello stesso processo
# in modo affidabile, e senza il lock asyncio un thread resterebbe fermo in attesa.

_process_lock = asyncio.Lock()


@asynccontextmanager
async def orders_lock():
    async with _process_lock:
        fh = open(lock_path(".orders.lock"), "w")
        try:
            await asyncio.to_thread(fcntl.flock, fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)
        finally:
            fh.close()
