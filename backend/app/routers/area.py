"""Area riservata: catalogo dei libri in vendita, carrello e ordini (utenti abilitati e admin)."""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..mailer import notify_new_order
from ..models import Book, CartItem, Order
from ..orders import (
    OrderError,
    active_orders_by_book,
    area_price,
    available_filter,
    book_title,
    confirm_order,
    order_out,
    orders_lock,
    unavailable_reason,
)
from ..phases import listing_description
from ..security import CurrentUser, require_user
from ..settings_store import get_setting
from ..storage import signed_photo_url
from ..worker import load_settings

router = APIRouter(prefix="/api/area", tags=["area"])


def _card(b: Book, in_cart: bool = False) -> dict:
    return {
        "id": b.id,
        "title": book_title(b),
        "condition": b.condition,
        "price": area_price(b.price),
        "cover_url": signed_photo_url(b.photos[0].id, "thumb") if b.photos else None,
        "in_cart": in_cart,
    }


def _cart_ids(db: Session, cu: CurrentUser) -> set[int]:
    return set(db.scalars(select(CartItem.book_id).where(CartItem.user_id == cu.user.id)))


@router.get("/info")
def info(db: Session = Depends(get_db), cu: CurrentUser = Depends(require_user)):
    max_items = get_setting(db, "area_max_items")
    return {
        "rules": get_setting(db, "area_rules").replace("{max_articoli}", str(max_items)),
        "max_items": max_items,
        "cart_count": len(_cart_ids(db, cu)),
    }


# --- catalogo ---------------------------------------------------------------------

def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("/books")
def list_books(
    q: str = "",
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    cu: CurrentUser = Depends(require_user),
):
    """Libri ordinabili, i più recenti prima. La ricerca vale sul nome ("Titolo - Autore"):
    ogni parola cercata deve comparire."""
    where = list(available_filter())
    for word in q.split()[:10]:
        where.append(Book.description.ilike(f"%{_escape_like(word)}%", escape="\\"))
    total = db.scalar(select(func.count()).select_from(Book).where(*where))
    size = get_setting(db, "area_page_size")
    pages = max(1, -(-total // size))
    page = min(page, pages)
    books = db.scalars(
        select(Book).where(*where).options(selectinload(Book.photos))
        .order_by(Book.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    cart = _cart_ids(db, cu)
    return {
        "books": [_card(b, b.id in cart) for b in books],
        "total": total,
        "page": page,
        "pages": pages,
        "page_size": size,
    }


def _available_book(db: Session, book_id: int) -> Book:
    book = db.get(Book, book_id, options=[selectinload(Book.photos)])
    if book is None or unavailable_reason(book, book_id in active_orders_by_book(db, [book_id])):
        raise HTTPException(404, "Libro non disponibile")
    return book


@router.get("/books/{book_id}")
def get_book(book_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_user)):
    book = _available_book(db, book_id)
    return {
        **_card(book, book_id in _cart_ids(db, cu)),
        "description": listing_description(book.claude_output, book.condition, load_settings(db)),
        "photos": [
            {"id": p.id, "thumb_url": signed_photo_url(p.id, "thumb"), "full_url": signed_photo_url(p.id, "full")}
            for p in book.photos
        ],
    }


# --- carrello ---------------------------------------------------------------------

def _cart_out(db: Session, cu: CurrentUser) -> dict:
    items = db.scalars(
        select(CartItem).where(CartItem.user_id == cu.user.id)
        .options(selectinload(CartItem.book).selectinload(Book.photos)).order_by(CartItem.id)
    ).all()
    ordered = active_orders_by_book(db, [c.book_id for c in items])
    out = []
    for c in items:
        reason = unavailable_reason(c.book, c.book_id in ordered)
        out.append({**_card(c.book, True), "added_at": c.added_at, "unavailable": reason})
    return {
        "items": out,
        "total": sum(i["price"] or 0 for i in out if not i["unavailable"]),
        "max_items": get_setting(db, "area_max_items"),
    }


class CartIn(BaseModel):
    book_id: int


@router.get("/cart")
def get_cart(db: Session = Depends(get_db), cu: CurrentUser = Depends(require_user)):
    return _cart_out(db, cu)


@router.post("/cart")
def add_to_cart(body: CartIn, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_user)):
    cart = _cart_ids(db, cu)
    if body.book_id not in cart:
        _available_book(db, body.book_id)
        max_items = get_setting(db, "area_max_items")
        if len(cart) >= max_items:
            raise HTTPException(409, f"Il carrello è pieno: un ordine può contenere al massimo {max_items} articoli")
        db.add(CartItem(user_id=cu.user.id, book_id=body.book_id))
        db.commit()
    return _cart_out(db, cu)


@router.delete("/cart/{book_id}")
def remove_from_cart(book_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_user)):
    item = db.scalar(select(CartItem).where(CartItem.user_id == cu.user.id, CartItem.book_id == book_id))
    if item is not None:
        db.delete(item)
        db.commit()
    return _cart_out(db, cu)


# --- ordini -----------------------------------------------------------------------

def _user_orders(db: Session, cu: CurrentUser) -> list[Order]:
    return db.scalars(
        select(Order).where(Order.user_id == cu.user.id).order_by(Order.id.desc())
    ).all()


@router.get("/orders")
def list_orders(db: Session = Depends(get_db), cu: CurrentUser = Depends(require_user)):
    return [order_out(o) for o in _user_orders(db, cu)]


@router.post("/orders")
async def create_order(
    background: BackgroundTasks, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_user)
):
    """Conferma il carrello come ordine (può richiedere qualche secondo: legge e
    modifica gli annunci su Vinted). Se Vinted non risponde l'ordine non si crea
    e il carrello resta com'era."""
    async with orders_lock():
        db.expire_all()  # un'altra richiesta può aver cambiato i libri mentre si aspettava il lock
        try:
            order, removed = await confirm_order(db, cu.user)
        except OrderError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
    if order is not None:
        background.add_task(notify_new_order, order.id)
    return {"order": order_out(order) if order is not None else None, "removed": removed}
