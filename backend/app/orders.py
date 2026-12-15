"""Area riservata: prezzi, disponibilità dei libri, ordini attivi e lock degli ordini.

Un libro ordinato viene nascosto su Vinted e passa alla fase Nascosto (7) finché
l'ordine è aperto. Il job del guardaroba legge l'annuncio nascosto e lo lascia lì;
le azioni manuali che lo rimetterebbero in vendita sono bloccate (vedi
routers/books.py): si sblocca solo togliendolo dall'ordine.
"""

import asyncio
import fcntl
import json
import logging
import math
from collections.abc import Iterable
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, selectinload

from .db import lock_path, utcnow
from .listing_sync import apply_listing, item_id, mark_paid, move_to_listing_phase, set_sold_price_source
from .models import Book, CartItem, Order, OrderItem, PhaseRun, User
from .phases import LISTING_PHASES, PHASES
from .settings_store import get_setting
from .storage import signed_photo_url
from .vinted_listing import delete_listing, find_listings, set_hidden
from .vinted_search import VintedOpError

log = logging.getLogger(__name__)

# Attesa tra due chiamate a Vinted nelle operazioni su più libri
VINTED_PAUSE_SECONDS = 1.0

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


def paid_orders_by_book(db: Session, book_ids: Iterable[int] | None = None) -> dict[int, int]:
    """Libro -> ordine pagato con cui è stato venduto fuori da Vinted."""
    q = select(OrderItem.book_id, OrderItem.order_id).join(Order).where(
        OrderItem.status == "active", Order.status == "paid"
    )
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


# --- operazioni sugli ordini (da chiamare dentro orders_lock) -------------------------

class OrderError(Exception):
    """Operazione non riuscita: il messaggio è per l'utente; status è il codice HTTP."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def book_title(book: Book) -> str:
    if book.description:
        return book.description
    try:
        title = json.loads(book.vinted_draft or "{}").get("title")
    except ValueError:
        title = None
    return title or f"Articolo n. {book.id}"


def log_run(db: Session, book: Book, worker: str, output: str, success: bool = True, error: str = "") -> None:
    """Voce nello storico del libro (stessa forma delle azioni manuali)."""
    now = utcnow()
    db.add(
        PhaseRun(
            book_id=book.id, phase=book.phase, attempt=0, worker=worker,
            started_at=now, finished_at=now, success=success, output=output, error=error,
        )
    )


async def _vinted(fn, *args) -> Any:
    return await asyncio.to_thread(fn, *args)


async def confirm_order(db: Session, user: User) -> tuple[Order | None, list[dict[str, Any]]]:
    """Trasforma il carrello dell'utente in un ordine.

    1. toglie dal carrello i libri non più disponibili secondo il DB;
    2. rilegge gli altri dal guardaroba di Vinted (venduti o riservati nel frattempo:
       tolti, e il libro si allinea a Vinted);
    3. nasconde gli annunci rimasti su Vinted, uno alla volta. Se Vinted fallisce,
       rimostra quelli già nascosti e non crea l'ordine: il carrello resta com'era;
    4. crea l'ordine, porta i libri alla fase Nascosto e svuota il carrello.

    Restituisce l'ordine (None se nessun libro era ancora disponibile) e i libri tolti."""
    worker = f"area riservata ({user.email})"
    cart = db.scalars(
        select(CartItem).where(CartItem.user_id == user.id).options(selectinload(CartItem.book)).order_by(CartItem.id)
    ).all()
    if not cart:
        raise OrderError("Il carrello è vuoto")
    max_items = get_setting(db, "area_max_items")
    if len(cart) > max_items:
        raise OrderError(f"Un ordine può contenere al massimo {max_items} articoli: togline qualcuno dal carrello")

    removed: list[dict[str, Any]] = []
    gone: list[CartItem] = []
    ordered = active_orders_by_book(db, [c.book_id for c in cart])
    candidates: list[tuple[CartItem, Book, int]] = []
    for c in cart:
        reason = unavailable_reason(c.book, c.book_id in ordered)
        if reason:
            removed.append({"book_id": c.book_id, "title": book_title(c.book), "reason": reason})
            gone.append(c)
        else:
            candidates.append((c, c.book, item_id(c.book)))

    # Stato attuale su Vinted (il job del guardaroba può essere indietro di qualche minuto)
    if candidates:
        try:
            listings = await _vinted(find_listings, {iid for _, _, iid in candidates}, VINTED_PAUSE_SECONDS)
        except VintedOpError as exc:
            raise OrderError(
                f"Non è stato possibile verificare la disponibilità degli articoli su Vinted ({exc}). "
                "L'ordine non è stato creato e il carrello è rimasto com'era: riprova più tardi.",
                502,
            ) from exc
        still: list[tuple[CartItem, Book, int]] = []
        for c, book, iid in candidates:
            listing = listings.get(iid)
            state = listing.get("state") if listing else None
            if state == "live":
                still.append((c, book, iid))
                continue
            if listing is not None:
                apply_listing(db, book, listing, f"verifica per l'area riservata ({user.email})")
            reason = {"reserved": "riservato su Vinted", "sold": "venduto", "hidden": "non più in vendita"}.get(
                state, "non più in vendita"
            )
            removed.append({"book_id": book.id, "title": book_title(book), "reason": reason})
            gone.append(c)
        candidates = still

    if not candidates:
        for c in gone:
            db.delete(c)
        db.commit()
        return None, removed

    # Nasconde gli annunci su Vinted; se uno fallisce, rimostra gli altri e si ferma
    hidden: list[tuple[Book, int]] = []
    for n, (_, book, iid) in enumerate(candidates):
        if n:
            await asyncio.sleep(VINTED_PAUSE_SECONDS)
        try:
            await _vinted(set_hidden, iid, True)
        except VintedOpError as exc:
            await _restore_hidden(db, hidden, worker)
            db.commit()  # solo allineamenti a Vinted e storico: il carrello resta com'era
            raise OrderError(
                f"Vinted non ha permesso di riservare «{book_title(book)}» ({exc}). "
                "L'ordine non è stato creato e il carrello è rimasto com'era: riprova più tardi.",
                502,
            ) from exc
        hidden.append((book, iid))

    order = Order(user_id=user.id, status="open")
    db.add(order)
    for _, book, _ in candidates:
        order.items.append(OrderItem(book_id=book.id, title=book_title(book), price=area_price(book.price)))
    db.flush()  # assegna l'ID dell'ordine
    for c, book, iid in candidates:
        move_to_listing_phase(book, ORDERED_PHASE)
        log_run(db, book, worker, f"Annuncio {iid} nascosto su Vinted: ordine n. {order.id} dell'area riservata")
        db.delete(c)
    for c in gone:
        db.delete(c)
    db.commit()
    return order, removed


async def _restore_hidden(db: Session, hidden: list[tuple[Book, int]], worker: str) -> None:
    """Ordine non creato: rimostra su Vinted gli annunci già nascosti. Se non ci riesce
    lo scrive nello storico del libro (il job del guardaroba lo porterà a Nascosto e
    un admin potrà usare "Mostra di nuovo")."""
    for book, iid in hidden:
        await asyncio.sleep(VINTED_PAUSE_SECONDS)
        try:
            await _vinted(set_hidden, iid, False)
        except VintedOpError as exc:
            log.warning("Annuncio %s rimasto nascosto dopo un ordine non riuscito: %s", iid, exc)
            log_run(
                db, book, worker, "", success=False,
                error=f"Ordine non creato: l'annuncio {iid} è rimasto nascosto su Vinted ({exc}). "
                "Va rimostrato a mano.",
            )


def _close_if_empty(order: Order, by: str) -> None:
    if order.status == "open" and not order.active_items:
        order.status = "cancelled"
        order.cancelled_at = utcnow()
        order.cancelled_by = by


async def remove_items(db: Session, order: Order, items: list[OrderItem], by: str) -> None:
    """Toglie articoli da un ordine aperto: l'annuncio torna visibile su Vinted e il
    libro alla fase Pubblicato. Un articolo alla volta, con commit: se Vinted fallisce,
    quelli già fatti restano tolti e si può riprovare. Se non resta nulla l'ordine
    passa ad annullato."""
    if order.status != "open":
        raise OrderError("L'ordine non è più aperto")
    worker = f"ordine n. {order.id} ({by})"
    for n, it in enumerate(i for i in items if i.status == "active"):
        book = it.book
        if book is not None and book.phase == ORDERED_PHASE and (iid := item_id(book)) is not None:
            if n:
                await asyncio.sleep(VINTED_PAUSE_SECONDS)
            try:
                await _vinted(set_hidden, iid, False)
            except VintedOpError as exc:
                _close_if_empty(order, by)
                db.commit()
                raise OrderError(f"Vinted non ha permesso di rimettere in vendita «{it.title}»: {exc}", 502) from exc
            move_to_listing_phase(book, LIVE_PHASE)
            log_run(db, book, worker, f"Tolto dall'ordine n. {order.id}: annuncio {iid} di nuovo visibile su Vinted")
        elif book is not None:
            log_run(db, book, worker, f"Tolto dall'ordine n. {order.id} (annuncio non modificato: fase {phase_label(book.phase)})")
        it.status = "removed"
        it.removed_at = utcnow()
        it.removed_by = by
        _close_if_empty(order, by)
        db.commit()


def split_total(total: float, prices: list[float]) -> list[float]:
    """Ripartisce `total` tra gli articoli in proporzione ai prezzi, al centesimo: i
    centesimi che avanzano vanno agli articoli con la parte frazionaria più grande (a
    parità, al primo). Se i prezzi sono tutti zero, in parti uguali. La stessa regola è
    in OrderDetail.vue (anteprima)."""
    target = round(total * 100)
    weights = [round(p * 100) for p in prices]
    if sum(weights) == 0:
        weights = [1] * len(prices)
    w = sum(weights)
    cents = [target * x // w for x in weights]
    rest = target - sum(cents)
    for i in sorted(range(len(weights)), key=lambda i: (-(target * weights[i] % w), i))[:rest]:
        cents[i] += 1
    return [c / 100 for c in cents]


async def pay_order(db: Session, order: Order, by: str, total: float | None = None) -> None:
    """Ordine pagato: elimina gli annunci da Vinted, poi porta i libri alla fase Pagato
    con il prezzo dell'ordine (venduti a mano: non si sincronizzano più con Vinted).
    Con `total` (donazione effettiva) i prezzi degli articoli vengono ricalcolati in
    proporzione. Se Vinted fallisce non cambia nulla sul sito; riprovando, gli annunci
    già eliminati non danno errore."""
    if order.status != "open":
        raise OrderError("L'ordine non è più aperto")
    items = order.active_items
    if not items:
        raise OrderError("L'ordine non ha articoli")
    new_prices = split_total(total, [it.price for it in items]) if total is not None else None
    worker = f"ordine n. {order.id} ({by})"
    notes: dict[int, str] = {}
    for n, it in enumerate(items):
        book = it.book
        if book is None or (iid := item_id(book)) is None:
            continue
        if n:
            await asyncio.sleep(VINTED_PAUSE_SECONDS)
        try:
            notes[it.id] = await _vinted(delete_listing, iid)
        except VintedOpError as exc:
            raise OrderError(f"Vinted non ha permesso di eliminare l'annuncio di «{it.title}»: {exc}", 502) from exc
    now = utcnow()
    if new_prices is not None:
        for it, price in zip(items, new_prices):
            it.price = price
    for it in items:
        book = it.book
        if book is None:
            continue
        book.sold_price = it.price
        book.sold_at = now
        book.sold_manual = True
        draft = json.loads(book.vinted_draft or "{}")
        draft.update(listing_action="delete", listing_action_at=now.isoformat(timespec="seconds"))
        book.vinted_draft = json.dumps(draft, ensure_ascii=False)
        set_sold_price_source(book, "manual")
        mark_paid(book, now.isoformat(timespec="seconds"))
        note = notes.get(it.id, "")
        log_run(
            db, book, worker,
            f"Pagato con l'ordine n. {order.id} dell'area riservata: {it.price:g} € · {note or 'annuncio non modificato'}",
        )
    order.status = "paid"
    order.paid_at = now
    order.paid_by = by
    db.commit()


# --- serializzazione -----------------------------------------------------------------

def _cover(book: Book | None) -> str | None:
    return signed_photo_url(book.photos[0].id, "thumb") if book is not None and book.photos else None


def order_out(order: Order, admin: bool = False) -> dict[str, Any]:
    active = order.active_items
    items = []
    for it in order.items:
        item = {
            "id": it.id,
            "book_id": it.book_id,
            "title": it.title,
            "price": it.price,
            "status": it.status,
            "removed_at": it.removed_at,
            "cover_url": _cover(it.book),
        }
        if admin:
            item["removed_by"] = it.removed_by
            item["book_phase"] = it.book.phase if it.book is not None else None
            item["book_phase_label"] = phase_label(it.book.phase) if it.book is not None else None
            item["list_price"] = it.book.price if it.book is not None else None
        items.append(item)
    out = {
        "id": order.id,
        "status": order.status,
        "created_at": order.created_at,
        "paid_at": order.paid_at,
        "cancelled_at": order.cancelled_at,
        "total": round(sum(i.price for i in active), 2),
        "item_count": len(active),
        "items": items,
    }
    if admin:
        out.update(
            user={"id": order.user.id, "email": order.user.email, "name": order.user.name},
            paid_by=order.paid_by,
            cancelled_by=order.cancelled_by,
            notified_at=order.notified_at,
            notify_error=order.notify_error,
        )
    return out
