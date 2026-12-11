"""Ordini dell'area riservata: gestione da parte degli amministratori."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db, utcnow
from ..mailer import MailError, send_order_notification
from ..models import ORDER_STATUSES, Order, OrderItem
from ..orders import OrderError, order_out, orders_lock, pay_order, remove_items
from ..security import CurrentUser, require_admin

router = APIRouter(prefix="/api/admin/orders", tags=["orders"])


def _load(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(404, "Ordine non trovato")
    return order


def _detail(db: Session, order_id: int) -> dict:
    db.expire_all()
    return order_out(_load(db, order_id), admin=True)


@router.get("")
def list_orders(status: str | None = None, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    q = select(Order).order_by(Order.id.desc())
    if status:
        if status not in ORDER_STATUSES:
            raise HTTPException(400, "Stato non valido")
        q = q.where(Order.status == status)
    counts = dict(db.execute(select(Order.status, func.count()).group_by(Order.status)).all())
    return {"orders": [order_out(o, admin=True) for o in db.scalars(q)], "counts": counts}


@router.get("/count")
def count_open(db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    """Ordini aperti (contatore nel menu dell'amministrazione)."""
    return {"open": db.scalar(select(func.count()).select_from(Order).where(Order.status == "open"))}


@router.get("/{order_id}")
def get_order(order_id: int, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    return order_out(_load(db, order_id), admin=True)


class ItemPatch(BaseModel):
    price: float = Field(ge=0, le=100000)


def _active_item(order: Order, item_id: int) -> OrderItem:
    item = next((i for i in order.items if i.id == item_id), None)
    if item is None:
        raise HTTPException(404, "Articolo non trovato nell'ordine")
    if item.status != "active":
        raise HTTPException(400, "L'articolo è già stato tolto dall'ordine")
    return item


async def _run(db: Session, order_id: int, action) -> dict:
    """Esegue un'azione sull'ordine sotto il lock degli ordini e restituisce il dettaglio."""
    async with orders_lock():
        db.expire_all()
        order = _load(db, order_id)
        try:
            await action(order)
        except OrderError as exc:
            db.rollback()
            raise HTTPException(exc.status, str(exc)) from exc
    return _detail(db, order_id)


@router.patch("/{order_id}/items/{item_id}")
async def update_item(
    order_id: int, item_id: int, body: ItemPatch, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)
):
    """Corregge il prezzo di un articolo (solo ordini aperti): sarà l'incasso del libro."""

    async def action(order: Order) -> None:
        if order.status != "open":
            raise OrderError("Il prezzo si corregge solo negli ordini aperti")
        _active_item(order, item_id).price = round(body.price, 2)
        db.commit()

    return await _run(db, order_id, action)


@router.delete("/{order_id}/items/{item_id}")
async def remove_item(order_id: int, item_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    """Toglie un articolo: il libro torna in vendita su Vinted e sul sito. Se era
    l'ultimo, l'ordine passa ad annullato."""

    async def action(order: Order) -> None:
        await remove_items(db, order, [_active_item(order, item_id)], cu.email)

    return await _run(db, order_id, action)


@router.delete("/{order_id}")
async def cancel_order(order_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    """Annulla l'ordine: tutti i libri tornano in vendita su Vinted e sul sito."""

    async def action(order: Order) -> None:
        await remove_items(db, order, order.active_items, cu.email)

    return await _run(db, order_id, action)


class MarkPaid(BaseModel):
    # Donazione effettivamente ricevuta: i prezzi degli articoli si ricalcolano in proporzione
    total: float | None = Field(default=None, ge=0, le=1000000)


@router.post("/{order_id}/mark-paid")
async def mark_paid(
    order_id: int, body: MarkPaid | None = None, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)
):
    """Ordine pagato: annunci eliminati da Vinted, libri nella fase Pagato con il prezzo dell'ordine
    (o con la quota della donazione indicata, ripartita in proporzione ai prezzi)."""

    async def action(order: Order) -> None:
        await pay_order(db, order, cu.email, body.total if body else None)

    return await _run(db, order_id, action)


@router.post("/{order_id}/notify")
async def notify(order_id: int, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    """Reinvia agli amministratori l'e-mail del nuovo ordine."""
    order = _load(db, order_id)
    try:
        await asyncio.to_thread(send_order_notification, db, order)
    except MailError as exc:
        order.notify_error = str(exc)
        db.commit()
        raise HTTPException(502, str(exc)) from exc
    order.notified_at = utcnow()
    order.notify_error = ""
    db.commit()
    return _detail(db, order_id)
