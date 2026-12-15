"""Gestione libri (solo amministratori) e distribuzione delle foto."""

import asyncio
import json
from datetime import date, datetime, time, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from ..claude_json import book_condition, book_isbn, book_name
from ..db import escape_like, get_db, utcnow
from ..jobs import INBOX_BOOTSTRAP, load_data
from ..item_types import DEFAULT_KIND, ITEM_TYPES, item_type
from ..models import BOOK_CONDITIONS, Book, Donation, DonationBook, JobState, PhaseRun, Photo
from ..orders import active_order_id, active_orders_by_book, paid_orders_by_book
from ..listing_sync import (
    OrderSale,
    _eur as eur,
    apply_listing,
    item_id,
    move_to_listing_phase,
    mark_paid,
    needs_order,
    needs_sale_price,
    remember_sale,
    set_sold_price_source,
    stored_sale,
)
from ..phases import (
    DONATABLE_PHASES,
    LISTING_PHASE_NUMBERS,
    LISTING_PHASES,
    MANUAL_ONLY_PHASES,
    PAID_PHASE,
    PHASES,
    PUBLISH_PHASE,
    SOLD_PHASE,
    initial_status,
    pause_key,
    suggested_price,
    unmet_requirements,
)
from ..security import CurrentUser, require_admin
from ..settings_store import get_setting, paused_phases
from ..vinted_draft import delete_draft
from ..vinted_listing import delete_listing, find_listing, sales_since, set_hidden, transaction_sales
from ..vinted_item_page import VintedItemPage, fetch_image, fetch_item
from ..vinted_search import VintedOpError
from ..worker import apply_pauses, load_settings
from ..storage import (
    InvalidPhoto,
    book_dir,
    check_signature,
    delete_book_files,
    save_photos,
    signed_photo_url,
    thumb_path,
)

router = APIRouter(prefix="/api/admin", tags=["books"])
photos_router = APIRouter(prefix="/api/photos", tags=["photos"])

MAX_PHOTOS = 40
MAX_PHOTO_BYTES = 30 * 1024 * 1024


# --- serializzazione -----------------------------------------------------------

def _photo_out(p: Photo) -> dict:
    return {
        "id": p.id,
        "position": p.position,
        "filename": p.filename,
        "width": p.width,
        "height": p.height,
        "size_bytes": p.size_bytes,
        "thumb_url": signed_photo_url(p.id, "thumb"),
        "full_url": signed_photo_url(p.id, "full"),
    }


def _book_summary(b: Book, order_id: int | None = None, paid_order_id: int | None = None) -> dict:
    phase = PHASES.get(b.phase)
    return {
        "id": b.id,
        "kind": item_type(b.kind).key,
        "kind_label": item_type(b.kind).label,
        "description": b.description,
        "condition": b.condition,
        "condition_manual": bool(b.condition_manual),
        "price": b.price,
        "sold_price": b.sold_price,
        "sold_at": b.sold_at,
        "sold_manual": bool(b.sold_manual),
        "notes": b.notes,
        "created_by": b.created_by,
        "created_at": b.created_at,
        "updated_at": b.updated_at,
        "phase": b.phase,
        "phase_label": phase.label if phase else f"Fase {b.phase}",
        "status": b.status,
        "attempts": b.attempts,
        "next_attempt_at": b.next_attempt_at,
        "last_error": b.last_error,
        "photo_count": len(b.photos),
        "cover_url": signed_photo_url(b.photos[0].id, "thumb") if b.photos else None,
        "has_claude_output": bool(b.claude_output),
        # Ordine aperto dell'area riservata in cui si trova il libro
        "order_id": order_id,
        # Ordine pagato dell'area riservata con cui è stato venduto (fuori da Vinted)
        "paid_order_id": paid_order_id,
    }


def _json_column(value: str | None) -> dict | None:
    try:
        return json.loads(value) if value else None
    except ValueError:
        return None


def _blocks(b: Book, settings: dict) -> tuple[list[dict], bool]:
    """Motivi per cui il libro non può eseguire la fase attuale (calcolati ora),
    e se si può forzare la pausa: solo se la pausa è l'unico blocco, perché i
    requisiti (es. il prezzo) non si possono superare."""
    phase = PHASES.get(b.phase)
    if phase is None or phase.handler is None or b.status in ("running", "failed"):
        return [], False
    blocks = [{"kind": "requirement", "message": m} for m in unmet_requirements(b, settings)]
    manual = bool(settings.get(pause_key(b.phase)))
    auto = (settings.get("auto_pauses") or {}).get(b.phase)
    paused = manual or bool(auto)
    forced = b.force_phase == b.phase
    if paused and not forced:
        if manual:
            blocks.append({"kind": "pause", "message": f"La fase {b.phase} ({phase.label}) è in pausa per tutti gli articoli."})
        if auto:
            blocks.append({"kind": "pause", "message": f"Pausa automatica: {auto}"})
    return blocks, paused and not forced and not any(b["kind"] == "requirement" for b in blocks)


def _donation_of(db: Session, book_id: int) -> dict | None:
    d = db.scalar(select(Donation).join(DonationBook).where(DonationBook.book_id == book_id))
    return None if d is None else {"id": d.id, "date": d.date.isoformat(), "amount": d.amount}


def _book_detail(b: Book, db: Session) -> dict:
    settings = load_settings(db)
    blocks, can_force = _blocks(b, settings)
    return {
        **_book_summary(b, active_order_id(db, b.id), paid_orders_by_book(db, [b.id]).get(b.id)),
        "blocks": blocks,
        "can_force": can_force,
        "suggested_price": suggested_price(b, settings),
        "forced": b.force_phase is not None and b.force_phase == b.phase,
        "folder": str(book_dir(b.id)),
        "claude_output": b.claude_output,
        "isbn": book_isbn(b.claude_output, get_setting(db, "json_isbn_key")) if item_type(b.kind).book else None,
        "vinted_prices": _json_column(b.vinted_prices),
        "vinted_draft": _json_column(b.vinted_draft),
        "donation": _donation_of(db, b.id),
        "photos": [_photo_out(p) for p in b.photos],
        "runs": [
            {
                "id": r.id,
                "phase": r.phase,
                "attempt": r.attempt,
                "worker": r.worker,
                "started_at": r.started_at,
                "finished_at": r.finished_at,
                "success": r.success,
                "output": r.output,
                "error": r.error,
            }
            for r in b.runs
        ],
    }


def _load(db: Session, book_id: int) -> Book:
    book = db.get(Book, book_id, options=[selectinload(Book.photos), selectinload(Book.runs)])
    if book is None:
        raise HTTPException(404, "Articolo non trovato")
    return book


# --- metadati ----------------------------------------------------------------------

@router.get("/meta")
def meta(db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    return {
        "photo_max_side": get_setting(db, "photo_max_side"),
        "conditions": list(BOOK_CONDITIONS),
        "item_types": [{"key": t.key, "label": t.label} for t in ITEM_TYPES.values()],
        "phases": [
            {"number": p.number, "label": p.label, "description": p.description, "automatic": p.handler is not None}
            for p in PHASES.values()
        ],
        "statuses": {
            "ready": "In coda",
            "running": "In corso",
            "waiting": "In attesa di nuovo tentativo",
            "failed": "Fallito",
            "idle": "Fermo",
            "blocked": "Bloccato",
            "paused": "In pausa",
        },
    }


# --- CRUD libri -------------------------------------------------------------------

@router.get("/last-kind")
def last_kind(db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    """Tipologia dell'ultimo articolo inserito dall'utente (predefinita per il prossimo)."""
    kind = db.scalar(select(Book.kind).where(Book.created_by == cu.email).order_by(Book.id.desc()).limit(1))
    return {"kind": kind if kind in ITEM_TYPES else DEFAULT_KIND}


def _list_filters(phase: int | None, status: str | None, kind: str | None, q: str) -> list:
    """Condizioni dei filtri dell'elenco. Nella ricerca ogni parola deve comparire nel nome o
    nelle note; una parola numerica (anche "#123") trova pure l'articolo con quell'ID."""
    where = []
    if phase is not None:
        where.append(Book.phase == phase)
    if kind:
        where.append(Book.kind == kind)
    if status:
        where.append(Book.status == status)
    for word in q.split()[:10]:
        pattern = f"%{escape_like(word)}%"
        cond = or_(Book.description.ilike(pattern, escape="\\"), Book.notes.ilike(pattern, escape="\\"))
        if word.lstrip("#").isdigit():
            cond = or_(cond, Book.id == int(word.lstrip("#")))
        where.append(cond)
    return where


@router.get("/books")
def list_books(
    phase: int | None = None,
    status: str | None = None,
    kind: str | None = None,
    q: str = "",
    page: int = Query(1, ge=1),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    """Una pagina dell'elenco, i più recenti prima. `counts` (per stato) vale su tutti gli
    articoli; `total` e `paid_count` (articoli pagati, da versare) sui filtri indicati."""
    where = _list_filters(phase, status, kind, q)
    total = db.scalar(select(func.count()).select_from(Book).where(*where))
    size = get_setting(db, "admin_page_size")
    pages = max(1, -(-total // size))
    page = min(page, pages)
    books = db.scalars(
        select(Book).where(*where).options(selectinload(Book.photos))
        .order_by(Book.id.desc()).offset((page - 1) * size).limit(size)
    ).all()
    paid_count = db.scalar(select(func.count()).select_from(Book).where(*where, Book.phase == PAID_PHASE))
    counts = dict(db.execute(select(Book.status, func.count()).group_by(Book.status)).all())
    ids = [b.id for b in books]
    orders = active_orders_by_book(db, ids)
    paid_orders = paid_orders_by_book(db, ids)
    return {
        "books": [_book_summary(b, orders.get(b.id), paid_orders.get(b.id)) for b in books],
        "counts": counts,
        "total": total,
        "paid_count": paid_count,
        "page": page,
        "pages": pages,
        "page_size": size,
    }


@router.get("/books/paid")
def list_paid_books(
    phase: int | None = None,
    status: str | None = None,
    kind: str | None = None,
    q: str = "",
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    """Tutti gli articoli pagati che rispondono ai filtri dell'elenco, su ogni pagina: per
    selezionarli in blocco per un nuovo versamento."""
    where = _list_filters(phase, status, kind, q)
    books = db.execute(
        select(Book.id, Book.description, Book.sold_price, Book.phase)
        .where(*where, Book.phase == PAID_PHASE).order_by(Book.id.desc())
    ).all()
    return {"books": [dict(b._mapping) for b in books]}


@router.post("/books", status_code=201)
async def create_book(
    request: Request,
    photos: Annotated[list[UploadFile], File()],
    notes: Annotated[str, Form()] = "",
    # "" = usa il valore di Claude
    condition: Annotated[str, Form()] = "",
    kind: Annotated[str, Form()] = DEFAULT_KIND,
    db: Session = Depends(get_db),
    cu: CurrentUser = Depends(require_admin),
):
    if not photos:
        raise HTTPException(400, "Serve almeno una fotografia")
    condition = _check_condition(condition)
    kind = _check_kind(kind)
    if len(photos) > MAX_PHOTOS:
        raise HTTPException(400, f"Al massimo {MAX_PHOTOS} fotografie per articolo")

    # L'ordine dei file nel multipart è l'ordine di scatto
    images = []
    for i, f in enumerate(photos, start=1):
        data = await f.read()
        if len(data) > MAX_PHOTO_BYTES:
            raise HTTPException(400, f"La foto n. {i} è troppo grande")
        images.append(data)

    book = Book(
        kind=kind,
        notes=notes.strip(),
        condition=condition,
        condition_manual=condition is not None,
        created_by=cu.email,
        phase=0,
        status="ready",
    )
    db.add(book)
    db.flush()  # assegna l'ID
    try:
        saved = save_photos(book.id, images, get_setting(db, "photo_max_side"))
    except InvalidPhoto as exc:
        db.rollback()
        delete_book_files(book.id)
        raise HTTPException(400, str(exc)) from exc
    except Exception:
        db.rollback()
        delete_book_files(book.id)
        raise
    for s in saved:
        db.add(Photo(book_id=book.id, **s.__dict__))
    db.commit()

    request.app.state.worker.wake()
    return _book_detail(_load(db, book.id), db)


@router.get("/books/{book_id}")
def get_book(book_id: int, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    return _book_detail(_load(db, book_id), db)


def _check_condition(value: str | None) -> str | None:
    """'' o None -> None (usa Claude); altrimenti deve essere un valore ammesso."""
    value = (value or "").strip().lower()
    if not value:
        return None
    if value not in BOOK_CONDITIONS:
        raise HTTPException(400, f"Condizioni non valide: usa {', '.join(BOOK_CONDITIONS)}")
    return value


def _check_kind(value: str | None) -> str:
    value = (value or "").strip().lower()
    if value not in ITEM_TYPES:
        raise HTTPException(400, f"Tipologia non valida: usa {', '.join(ITEM_TYPES)}")
    return value


ANALYSIS_PHASE = 1  # fase dell'analisi con Claude


def _change_kind(book: Book, kind: str) -> None:
    """Cambia la tipologia. L'analisi di Claude e la ricerca dei prezzi dipendono dalla
    tipologia: se sono già state fatte, l'articolo torna alla fase 1 (come "Sposta a
    fase"). Dopo la bozza su Vinted non si può più cambiare. Gli articoli importati da
    un altro account Vinted (bozza "external", già venduti) cambiano solo tipologia."""
    if kind == item_type(book.kind).key:
        return
    draft = _json_column(book.vinted_draft)
    if draft and not draft.get("external"):
        raise HTTPException(400, "La bozza su Vinted è già stata creata: eliminala prima di cambiare tipologia")
    if book.status == "running":
        raise HTTPException(409, "L'articolo è in lavorazione: riprova tra poco")
    book.kind = kind
    if draft:
        return  # importato già venduto: nessuna fase da rifare
    if book.phase > ANALYSIS_PHASE or (book.phase == ANALYSIS_PHASE and book.status != "ready"):
        book.phase = ANALYSIS_PHASE
        book.status = initial_status(ANALYSIS_PHASE)
        book.attempts = 0
        book.next_attempt_at = None
        book.last_error = ""
        book.force_phase = None
        book.vinted_prices = None


class BookUpdate(BaseModel):
    kind: str | None = None
    description: str | None = None
    # "" = nessun valore (verrà preso da Claude alla prossima esecuzione della fase 1)
    condition: str | None = None
    notes: str | None = None
    claude_output: str | None = None
    # In euro. Conta solo se presente nella richiesta: null svuota il campo
    price: float | None = Field(default=None, ge=0, le=100000)
    # Cifra incassata (solo libri venduti); null svuota il campo
    sold_price: float | None = Field(default=None, ge=0, le=100000)


def _name_from_output(db: Session, output: str | None) -> str | None:
    return book_name(
        output,
        get_setting(db, "json_title_key"),
        get_setting(db, "json_author_key"),
        get_setting(db, "title_max_length"),
    )


def _fill_condition_from_output(db: Session, book: Book) -> None:
    if not book.condition:
        book.condition = book_condition(book.claude_output, get_setting(db, "json_condition_key"))


@router.patch("/books/{book_id}")
def update_book(
    book_id: int,
    body: BookUpdate,
    request: Request,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    book = _load(db, book_id)
    if body.kind is not None:
        _change_kind(book, _check_kind(body.kind))
    if body.notes is not None:
        book.notes = body.notes.strip()
    if body.claude_output is not None:
        book.claude_output = body.claude_output
        # Output corretto a mano: se ora contiene titolo/autore, aggiorna il nome
        if body.description is None and (name := _name_from_output(db, book.claude_output)):
            book.description = name
    if body.description is not None:
        book.description = body.description.strip() or None
    if "price" in body.model_fields_set:
        book.price = None if body.price is None else round(body.price, 2)
    if "sold_price" in body.model_fields_set:
        if book.phase not in DONATABLE_PHASES:
            raise HTTPException(400, "Il prezzo di vendita si imposta solo per gli articoli venduti o pagati (non versati)")
        book.sold_price = None if body.sold_price is None else round(body.sold_price, 2)
        set_sold_price_source(book, "manual")  # non più sovrascritto dall'ordine Vinted
    if body.condition is not None:
        book.condition = _check_condition(body.condition)
        book.condition_manual = book.condition is not None
    elif body.claude_output is not None:
        _fill_condition_from_output(db, book)
    _unblock(db, book, request)
    return _book_detail(_load(db, book_id), db)


def _unblock(db: Session, book: Book, request: Request) -> None:
    """Dopo una modifica un libro bloccato torna in coda: il processo ricontrolla
    i requisiti (es. il prezzo appena inserito) e, se ci sono, lo fa ripartire."""
    if book.status == "blocked":
        book.status = "ready"
        book.last_error = ""
    db.commit()
    apply_pauses(db)
    request.app.state.worker.wake()


@router.post("/books/{book_id}/name-from-output")
def name_from_output(book_id: int, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    """Ricalcola il nome dal JSON di Claude (es. dopo aver cambiato le etichette)."""
    book = _load(db, book_id)
    name = _name_from_output(db, book.claude_output)
    if not name:
        raise HTTPException(400, "L'output di Claude non è un JSON valido o non contiene il titolo")
    book.description = name
    db.commit()
    return _book_detail(_load(db, book_id), db)


@router.post("/books/{book_id}/condition-from-output")
def condition_from_output(book_id: int, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    """Reimposta le condizioni dal JSON di Claude. È un'azione esplicita dell'admin:
    sostituisce anche un valore già presente (a differenza della fase 1 automatica)."""
    book = _load(db, book_id)
    condition = book_condition(book.claude_output, get_setting(db, "json_condition_key"))
    if not condition:
        raise HTTPException(
            400,
            "Il JSON di Claude non contiene condizioni valide (servono esattamente "
            f"{', '.join(BOOK_CONDITIONS)} nella chiave \"{get_setting(db, 'json_condition_key')}\")",
        )
    book.condition = condition
    book.condition_manual = False
    db.commit()
    return _book_detail(_load(db, book_id), db)


@router.delete("/books/{book_id}", status_code=204)
def delete_book(book_id: int, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    book = _load(db, book_id)
    if db.scalar(select(DonationBook.donation_id).where(DonationBook.book_id == book_id)):
        raise HTTPException(400, "L'articolo fa parte di un versamento: elimina prima il versamento")
    _check_not_ordered(db, book)
    db.delete(book)
    db.commit()
    delete_book_files(book_id)


@router.post("/books/{book_id}/retry")
def retry_book(
    book_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    """Riparte da zero con i tentativi della fase corrente."""
    book = _load(db, book_id)
    if book.status == "running":
        raise HTTPException(409, "L'articolo è in lavorazione")
    book.status = initial_status(book.phase)
    book.attempts = 0
    book.next_attempt_at = None
    db.commit()
    apply_pauses(db)
    request.app.state.worker.wake()
    return _book_detail(_load(db, book_id), db)


@router.post("/books/{book_id}/force")
def force_phase(
    book_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    """Esegue la fase attuale di questo libro anche se la fase è in pausa.
    Non supera i requisiti (es. il prezzo): quelli vanno soddisfatti comunque."""
    book = _load(db, book_id)
    settings = load_settings(db)
    if book.phase not in paused_phases(settings):
        raise HTTPException(400, "Questa fase non è in pausa")
    if reasons := unmet_requirements(book, settings):
        raise HTTPException(400, "Non si può forzare: " + " ".join(reasons))
    book.force_phase = book.phase
    if book.status in ("paused", "idle"):
        book.status = "ready"
    db.commit()
    apply_pauses(db)
    request.app.state.worker.wake()
    return _book_detail(_load(db, book_id), db)


DRAFT_PHASE = 3  # fase che crea la bozza su Vinted


@router.post("/books/{book_id}/delete-draft")
def delete_vinted_draft(book_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    """Elimina la bozza da Vinted e dal libro, e riporta il libro alla fase della
    bozza, fermo: si rilancia a mano ("Esegui la fase" o "Esegui comunque")."""
    book = _load(db, book_id)
    draft = _json_column(book.vinted_draft)
    if not draft:
        raise HTTPException(400, "L'articolo non ha una bozza su Vinted")
    if book.status == "running":
        raise HTTPException(409, "L'articolo è in lavorazione")
    if book.phase > PUBLISH_PHASE:
        raise HTTPException(400, "L'annuncio è in approvazione o già pubblicato su Vinted: non è più una bozza")
    started = utcnow()
    try:
        # Prima Vinted: se fallisce il libro resta com'era
        message = delete_draft(draft["draft_id"])
    except VintedOpError as exc:
        raise HTTPException(502, str(exc)) from exc
    db.add(
        PhaseRun(
            book_id=book.id,
            phase=DRAFT_PHASE,
            attempt=0,
            worker=f"eliminazione manuale ({cu.email})",
            started_at=started,
            finished_at=utcnow(),
            success=True,
            output=message,
        )
    )
    book.vinted_draft = None
    book.phase = DRAFT_PHASE
    book.status = "idle"
    book.attempts = 0
    book.next_attempt_at = None
    book.last_error = ""
    book.force_phase = None
    book.lease_owner = None
    book.lease_until = None
    db.commit()
    db.expire_all()  # ricarica anche lo storico con la nuova riga
    return _book_detail(_load(db, book_id), db)


# --- annuncio pubblicato: azioni su Vinted e aggiornamento dal guardaroba ----------

def _check_not_ordered(db: Session, book: Book) -> None:
    """I libri in un ordine aperto dell'area riservata restano nascosti su Vinted:
    si rimettono in vendita (o si modificano su Vinted) solo togliendoli dall'ordine."""
    if (order_id := active_order_id(db, book.id)) is not None:
        raise HTTPException(
            400, f"L'articolo è nell'ordine n. {order_id} dell'area riservata: prima va tolto dall'ordine"
        )


def _listed_book(db: Session, book_id: int, allowed: set[int]) -> tuple[Book, int]:
    book = _load(db, book_id)
    _check_not_ordered(db, book)
    if book.phase not in allowed:
        labels = ", ".join(PHASES[n].label for n in sorted(allowed))
        raise HTTPException(400, f"Azione possibile solo nelle fasi: {labels}")
    if book.status == "running":
        raise HTTPException(409, "L'articolo è in lavorazione")
    iid = item_id(book)
    if iid is None:
        raise HTTPException(400, "L'articolo non ha un annuncio su Vinted")
    return book, iid


def _manual_run(db: Session, book: Book, cu: CurrentUser, output: str) -> None:
    db.add(
        PhaseRun(
            book_id=book.id,
            phase=book.phase,
            attempt=0,
            worker=f"azione manuale ({cu.email})",
            started_at=utcnow(),
            finished_at=utcnow(),
            success=True,
            output=output,
        )
    )


async def _read_order(db: Session, book: Book, iid: int, known: OrderSale | None) -> OrderSale | None:
    """Ordine Vinted dell'annuncio: se la transazione è già nota la rilegge (una
    chiamata), altrimenti legge le conversazioni aggiornate dopo l'ultimo giro del
    job (senza spostarne il segnaposto: le rileggerà anche il job)."""
    gap = get_setting(db, "vinted_min_interval_seconds")
    if known is not None and known.transaction_id:
        found = await asyncio.to_thread(transaction_sales, known.transaction_id, {iid}, gap)
    else:
        since = load_data(db.get(JobState, "vinted_wardrobe")).get("inbox_since")
        if since is None and book.sold_at is not None:
            start = book.sold_at.replace(tzinfo=book.sold_at.tzinfo or timezone.utc) - INBOX_BOOTSTRAP
            since = start.isoformat(timespec="seconds")
        found, _, _ = await asyncio.to_thread(sales_since, since, {iid}, gap, 20)
    sale = found.get(iid)
    return remember_sale(book, sale) if sale is not None else known


@router.post("/books/{book_id}/vinted-refresh")
async def vinted_refresh(book_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    """Legge l'annuncio dal guardaroba di Vinted e allinea fase e prezzo del libro."""
    book, iid = _listed_book(db, book_id, set(LISTING_PHASE_NUMBERS))
    if book.sold_manual:
        raise HTTPException(400, "Articolo segnato come venduto a mano: non si aggiorna da Vinted")
    try:
        listing = await asyncio.to_thread(find_listing, iid)
    except VintedOpError as exc:
        raise HTTPException(502, str(exc)) from exc
    if listing is None:
        message = f"Annuncio {iid} non trovato nel guardaroba di Vinted (cancellato?): nessuna modifica"
    else:
        # Venduto: l'importo effettivo (offerte comprese) e la conferma della
        # ricezione (fase Pagato) sono nell'ordine, non nell'annuncio
        sale, note = stored_sale(book), ""
        if needs_order(book, listing):
            try:
                sale = await _read_order(db, book, iid, sale)
            except VintedOpError as exc:
                note = f" (ordine Vinted non letto: {exc})"
            if sale is None and not note:
                note = (
                    " (ordine non trovato: prezzo di vendita provvisorio, lo cerca il job del guardaroba)"
                    if needs_sale_price(book, listing)
                    else " (ordine non trovato: pagamento non verificato, lo cerca il job del guardaroba)"
                )
            elif sale is not None and not sale.completed:
                note = " (in attesa che l'acquirente confermi la ricezione)"
        changes = apply_listing(db, book, listing, f"Aggiorna ({cu.email})", sale)
        message = ("Aggiornato: " + ", ".join(changes) if changes else "Già allineato a Vinted") + note
        db.commit()
        db.expire_all()
    return {**_book_detail(_load(db, book_id), db), "message": message}


async def _hide(db: Session, book_id: int, cu: CurrentUser, hidden: bool) -> dict:
    src, dst = ("live", "hidden") if hidden else ("hidden", "live")
    book, iid = _listed_book(db, book_id, {LISTING_PHASES[src]})
    try:
        await asyncio.to_thread(set_hidden, iid, hidden)  # prima Vinted: se fallisce il libro resta com'era
    except VintedOpError as exc:
        raise HTTPException(502, str(exc)) from exc
    move_to_listing_phase(book, LISTING_PHASES[dst])
    _manual_run(db, book, cu, f"Annuncio {iid} {'nascosto' if hidden else 'di nuovo visibile'} su Vinted")
    db.commit()
    db.expire_all()
    return _book_detail(_load(db, book_id), db)


@router.post("/books/{book_id}/vinted-hide")
async def vinted_hide(book_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    return await _hide(db, book_id, cu, True)


@router.post("/books/{book_id}/vinted-unhide")
async def vinted_unhide(book_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    return await _hide(db, book_id, cu, False)


LISTING_ACTIONS = {"none": "annuncio non modificato", "hide": "annuncio nascosto", "delete": "annuncio eliminato"}


class SoldIn(BaseModel):
    sold_price: float | None = Field(default=None, ge=0, le=100000)
    # Cosa fare dell'annuncio su Vinted (es. libro venduto fuori da Vinted)
    listing_action: Literal["none", "hide", "delete"] = "delete"


@router.post("/books/{book_id}/mark-sold")
async def mark_sold(book_id: int, body: SoldIn, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    """Segna il libro come venduto con la cifra incassata e, a scelta, nasconde o
    elimina l'annuncio su Vinted. Prima Vinted: se fallisce il libro resta com'era.
    Il venduto segnato a mano non viene più toccato dalla sincronizzazione con Vinted."""
    allowed = {LISTING_PHASES[s] for s in ("live", "hidden", "reserved")}
    book, iid = _listed_book(db, book_id, allowed)
    action = body.listing_action
    vinted_note = ""
    try:
        if action == "hide" and book.phase != LISTING_PHASES["hidden"]:
            await asyncio.to_thread(set_hidden, iid, True)
        elif action == "delete":
            vinted_note = await asyncio.to_thread(delete_listing, iid)
    except VintedOpError as exc:
        raise HTTPException(502, str(exc)) from exc
    book.sold_price = round(body.sold_price, 2) if body.sold_price is not None else book.price
    book.sold_at = utcnow()
    book.sold_manual = True
    draft = _json_column(book.vinted_draft) or {}
    draft.update(listing_action=action, listing_action_at=utcnow().isoformat(timespec="seconds"))
    book.vinted_draft = json.dumps(draft, ensure_ascii=False)
    move_to_listing_phase(book, LISTING_PHASES["sold"])
    output = f"Segnato come venduto a {eur(book.sold_price)} · {LISTING_ACTIONS[action]}"
    if vinted_note and "già eliminato" in vinted_note:
        output += " (era già stato eliminato)"
    _manual_run(db, book, cu, output)
    db.commit()
    db.expire_all()
    return _book_detail(_load(db, book_id), db)


@router.post("/books/{book_id}/mark-paid")
def mark_book_paid(book_id: int, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    """Venduto segnato a mano: l'incasso è arrivato, il libro passa alla fase Pagato.
    (I venduti su Vinted ci passano da soli, quando l'acquirente conferma la ricezione.)"""
    book = _load(db, book_id)
    if book.phase != SOLD_PHASE:
        raise HTTPException(400, "Solo un articolo venduto può essere segnato come pagato")
    if not book.sold_manual:
        raise HTTPException(
            400, "Venduto su Vinted: diventa pagato da solo quando l'acquirente conferma la ricezione (prova Aggiorna)"
        )
    mark_paid(book)
    _manual_run(db, book, cu, f"Segnato come pagato ({eur(book.sold_price)} incassati)")
    db.commit()
    db.expire_all()
    return _book_detail(_load(db, book_id), db)


# --- libro venduto da un altro account Vinted: inserito direttamente come pagato ----

def _external_item(db: Session, item_id: int) -> Book | None:
    """Libro già collegato a questo annuncio Vinted (importato o pubblicato da qui)."""
    candidates = db.scalars(select(Book).where(Book.vinted_draft.like(f"%{item_id}%"))).all()
    for b in candidates:
        draft = _json_column(b.vinted_draft) or {}
        if str(draft.get("item_id")) == str(item_id) or str(draft.get("draft_id")) == str(item_id):
            return b
    return None


def _vinted_item_out(item: VintedItemPage, existing: Book | None) -> dict:
    return {
        "item_id": item.item_id,
        "url": item.url,
        "title": item.title,
        "description": item.description,
        "price": item.price,
        "currency": item.currency,
        "condition": item.condition,
        "is_closed": item.is_closed,
        "image_url": item.image_url,
        "existing_book_id": existing.id if existing else None,
    }


async def _read_vinted_item(url: str) -> VintedItemPage:
    try:
        return await asyncio.to_thread(fetch_item, url)
    except VintedOpError as exc:
        raise HTTPException(400 if exc.permanent else 502, str(exc)) from exc


class VintedItemIn(BaseModel):
    url: str = Field(min_length=1, max_length=2000)


@router.post("/books/vinted-import/preview")
async def vinted_import_preview(body: VintedItemIn, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    """Legge l'annuncio dalla pagina pubblica di Vinted, senza salvare nulla."""
    item = await _read_vinted_item(body.url)
    return _vinted_item_out(item, _external_item(db, item.item_id))


class VintedImportIn(VintedItemIn):
    sold_at: date
    sold_price: float = Field(ge=0, le=100000)


@router.post("/books/vinted-import", status_code=201)
async def vinted_import(body: VintedImportIn, db: Session = Depends(get_db), cu: CurrentUser = Depends(require_admin)):
    """Inserisce un libro venduto su un altro account Vinted, già nella fase Pagato:
    titolo, descrizione, condizioni e una foto dalla pagina dell'annuncio, data e
    cifra incassata scritte a mano. Non si sincronizza con Vinted (venduto a mano,
    senza bozza collegata a questo account)."""
    item = await _read_vinted_item(body.url)
    if (existing := _external_item(db, item.item_id)) is not None:
        raise HTTPException(409, f"L'annuncio {item.item_id} è già collegato all'articolo n. {existing.id}")
    if not item.image_url:
        raise HTTPException(400, "Nella pagina Vinted non c'è nessuna foto dell'annuncio")
    try:
        image = await asyncio.to_thread(fetch_image, item.image_url)
    except VintedOpError as exc:
        raise HTTPException(400 if exc.permanent else 502, str(exc)) from exc

    condition = item.condition.strip().lower()
    condition = condition if condition in BOOK_CONDITIONS else None
    sold_at = datetime.combine(body.sold_at, time(12, 0), tzinfo=timezone.utc)
    now = utcnow().isoformat(timespec="seconds")
    book = Book(
        description=item.title,
        notes=f"Venduto da un altro account Vinted: {item.url}" + (f"\n\n{item.description}" if item.description else ""),
        condition=condition,
        condition_manual=condition is not None,
        price=item.price,
        sold_price=round(body.sold_price, 2),
        sold_at=sold_at,
        sold_manual=True,
        created_by=cu.email,
        vinted_draft=json.dumps(
            {
                # Niente draft_id: nessuna azione su Vinted (l'annuncio è di un altro account)
                "external": True,
                "item_id": item.item_id,
                "item_url": item.url,
                "seller_id": item.seller_id,
                "price": item.price,
                "currency": item.currency,
                "is_closed": item.is_closed,
                "imported_at": now,
                "sold_price_source": "manual",
                "listing_action": "none",
            },
            ensure_ascii=False,
        ),
    )
    mark_paid(book, sold_at.isoformat(timespec="seconds"))  # fase Pagato, ferma
    db.add(book)
    db.flush()  # assegna l'ID
    try:
        saved = save_photos(book.id, [image], get_setting(db, "photo_max_side"))
    except InvalidPhoto as exc:
        db.rollback()
        delete_book_files(book.id)
        raise HTTPException(400, f"Foto di Vinted non valida: {exc}") from exc
    except Exception:
        db.rollback()
        delete_book_files(book.id)
        raise
    for s in saved:
        db.add(Photo(book_id=book.id, **s.__dict__))
    closed = {True: "", False: " · attenzione: su Vinted l'annuncio non risulta chiuso", None: ""}[item.is_closed]
    _manual_run(
        db,
        book,
        cu,
        f"Inserito come venduto da un altro account Vinted ({item.url}): {eur(book.sold_price)} incassati "
        f"il {body.sold_at.strftime('%d/%m/%Y')}{closed}",
    )
    db.commit()
    db.expire_all()
    return _book_detail(_load(db, book.id), db)


class PhaseReset(BaseModel):
    phase: int


@router.post("/books/{book_id}/phase")
def set_phase(
    book_id: int,
    body: PhaseReset,
    request: Request,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    """Riporta (o sposta) manualmente un libro a una fase."""
    if body.phase not in PHASES:
        raise HTTPException(400, "Fase inesistente")
    book = _load(db, book_id)
    if book.phase in MANUAL_ONLY_PHASES or body.phase in MANUAL_ONLY_PHASES:
        raise HTTPException(
            400,
            "Le fasi Pubblicato, Nascosto, Riservato, Venduto e Pagato si cambiano solo con le azioni "
            "sull'annuncio (Nascondi, Mostra di nuovo, Segna come venduto, Segna come pagato, Aggiorna) "
            "o dagli ordini Vinted; la fase Versato dalla pagina Versamenti",
        )
    book.phase = body.phase
    book.status = initial_status(body.phase)
    book.attempts = 0
    book.next_attempt_at = None
    book.last_error = ""
    book.force_phase = None
    # Un eventuale worker in corso su questo libro scarterà il suo risultato
    book.lease_owner = None
    book.lease_until = None
    db.commit()
    apply_pauses(db)
    request.app.state.worker.wake()
    return _book_detail(_load(db, book_id), db)


# --- foto (URL firmati, senza header Authorization) ---------------------------

@photos_router.get("/{photo_id}/{size}")
def get_photo(
    photo_id: int,
    size: str,
    exp: Annotated[int, Query()],
    sig: Annotated[str, Query()],
    db: Session = Depends(get_db),
):
    if size not in ("thumb", "full") or not check_signature(photo_id, size, exp, sig):
        raise HTTPException(403, "Link non valido o scaduto")
    photo = db.get(Photo, photo_id)
    if photo is None:
        raise HTTPException(404)
    path = thumb_path(photo.book_id, photo.filename) if size == "thumb" else book_dir(photo.book_id) / photo.filename
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "private, max-age=3600"})

