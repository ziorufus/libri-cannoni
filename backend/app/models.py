from datetime import date, datetime

from sqlalchemy import Boolean, Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, UTCDateTime, utcnow

# Valori ammessi per le condizioni del libro (NULL = non indicate: le prende Claude)
BOOK_CONDITIONS = ("ottime", "buone", "discrete")


class AccessEntry(Base):
    """Whitelist: un indirizzo e-mail esatto oppure un intero dominio."""

    __tablename__ = "access_entries"
    __table_args__ = (UniqueConstraint("kind", "value"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))  # "email" | "domain"
    value: Mapped[str] = mapped_column(String(320))  # minuscolo; dominio senza "@"
    role: Mapped[str] = mapped_column(String(10), default="user")  # "user" | "admin"
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class User(Base):
    """Account che hanno fatto almeno un login. Il ruolo si ricava dalla whitelist."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    last_provider: Mapped[str] = mapped_column(String(20), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class Book(Base):
    __tablename__ = "books"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Tipologia dell'articolo: una chiave di item_types.ITEM_TYPES (libro, cd, dvd, ...)
    kind: Mapped[str] = mapped_column(String(20), default="libro", server_default="libro", index=True)
    # Nome visualizzato ("Titolo - Autore"), ricavato dal JSON di Claude o scritto a mano
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    # Condizioni: uno di BOOK_CONDITIONS, oppure NULL ("usa valore di Claude")
    condition: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # True se le condizioni sono state scelte a mano (hanno la precedenza su Claude)
    condition_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Prezzo in euro (due decimali), impostato a mano; NULL = non deciso
    price: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_by: Mapped[str] = mapped_column(String(320), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    # Avanzamento nelle fasi (vedi app/phases.py)
    phase: Mapped[int] = mapped_column(Integer, default=0, index=True)
    # ready | running | waiting | failed | idle | blocked (manca un requisito) | paused
    status: Mapped[str] = mapped_column(String(10), default="ready", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="")
    # Fase per cui un admin ha forzato l'esecuzione nonostante la pausa globale
    force_phase: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Lock ("lease") per il processo in background: un solo worker alla volta
    lease_owner: Mapped[str | None] = mapped_column(String(100), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    # Risultati delle fasi
    claude_output: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Ricerca su Vinted per ISBN (JSON: query, riepilogo prezzi, annunci trovati)
    vinted_prices: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Bozza creata su Vinted (JSON: id, link di modifica, dati inviati)
    vinted_draft: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Vendita (fase "Venduto"): cifra incassata e data; price resta il prezzo dell'annuncio
    sold_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    sold_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # Venduto segnato a mano (es. fuori da Vinted): la sincronizzazione con Vinted non lo tocca
    sold_manual: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")

    photos: Mapped[list["Photo"]] = relationship(
        back_populates="book",
        order_by="Photo.position",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    runs: Mapped[list["PhaseRun"]] = relationship(
        back_populates="book",
        order_by="PhaseRun.id.desc()",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class Photo(Base):
    __tablename__ = "photos"
    __table_args__ = (UniqueConstraint("book_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)  # 1, 2, 3, ... (ordine di scatto)
    filename: Mapped[str] = mapped_column(String(100))
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)

    book: Mapped[Book] = relationship(back_populates="photos")


class PhaseRun(Base):
    """Storico di ogni tentativo eseguito dal processo in background."""

    __tablename__ = "phase_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    phase: Mapped[int] = mapped_column(Integer)
    attempt: Mapped[int] = mapped_column(Integer)
    worker: Mapped[str] = mapped_column(String(100), default="")
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    output: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")

    book: Mapped[Book] = relationship(back_populates="runs")


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class JobState(Base):
    """Ultimo esito di ogni job periodico (vedi jobs.py)."""

    __tablename__ = "job_states"

    name: Mapped[str] = mapped_column(String(50), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)  # NULL = da eseguire subito
    ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON specifico del job


class Donation(Base):
    """Versamento a Emergency, con la ricevuta del bonifico (immagine pubblica)."""

    __tablename__ = "donations"

    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[float] = mapped_column(Float)
    description: Mapped[str] = mapped_column(Text, default="")
    receipt_filename: Mapped[str] = mapped_column(String(100), default="")  # in BOOKS_DIR/.donations/
    created_by: Mapped[str] = mapped_column(String(320), default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    links: Mapped[list["DonationBook"]] = relationship(back_populates="donation", cascade="all, delete-orphan")


class DonationBook(Base):
    """Libri compresi in un versamento: ogni libro sta in un solo versamento."""

    __tablename__ = "donation_books"

    id: Mapped[int] = mapped_column(primary_key=True)
    donation_id: Mapped[int] = mapped_column(ForeignKey("donations.id", ondelete="CASCADE"), index=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), unique=True)

    donation: Mapped[Donation] = relationship(back_populates="links")
    book: Mapped["Book"] = relationship()


# --- Area riservata: carrello e ordini fuori da Vinted ------------------------------

class CartItem(Base):
    """Libro nel carrello di un utente (salvato sul server: si riprende da altri dispositivi).
    Non prenota nulla: la disponibilità si ricontrolla alla conferma dell'ordine."""

    __tablename__ = "cart_items"
    __table_args__ = (UniqueConstraint("user_id", "book_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    book_id: Mapped[int] = mapped_column(ForeignKey("books.id", ondelete="CASCADE"), index=True)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    book: Mapped[Book] = relationship()


# Stati di un ordine: aperto (in attesa che un admin contatti l'utente), pagato, annullato
ORDER_STATUSES = ("open", "paid", "cancelled")


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    paid_by: Mapped[str] = mapped_column(String(320), default="")
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    cancelled_by: Mapped[str] = mapped_column(String(320), default="")
    # Notifica e-mail agli amministratori: quando è partita, o l'ultimo errore
    notified_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    notify_error: Mapped[str] = mapped_column(Text, default="")

    user: Mapped[User] = relationship()
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", order_by="OrderItem.id", cascade="all, delete-orphan"
    )

    @property
    def active_items(self) -> list["OrderItem"]:
        return [i for i in self.items if i.status == "active"]


class OrderItem(Base):
    """Libro di un ordine. Rimuoverlo non cancella la riga (status "removed"): l'utente
    vede tutta la storia del suo ordine."""

    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    # NULL se il libro è stato eliminato (resta il titolo copiato al momento dell'ordine)
    book_id: Mapped[int | None] = mapped_column(ForeignKey("books.id", ondelete="SET NULL"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(Text, default="")
    # Prezzo dell'area riservata al momento dell'ordine; correggibile dagli admin finché è aperto
    price: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(10), default="active")  # "active" | "removed"
    removed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    removed_by: Mapped[str] = mapped_column(String(320), default="")

    order: Mapped[Order] = relationship(back_populates="items")
    book: Mapped[Book | None] = relationship()
