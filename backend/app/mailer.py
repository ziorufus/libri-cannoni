"""Invio di e-mail via SMTP e notifiche agli amministratori."""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import resolve_role
from .config import config
from .db import SessionLocal, utcnow
from .models import AccessEntry, Order, User

log = logging.getLogger(__name__)


class MailError(Exception):
    pass


def mail_configured() -> bool:
    return bool(config.smtp_host and config.mail_from)


def send_mail(to: list[str], subject: str, body: str, reply_to: str | None = None) -> None:
    if not mail_configured():
        raise MailError("E-mail non configurate (SMTP_HOST e MAIL_FROM nel .env del backend)")
    if not to:
        raise MailError("Nessun destinatario")
    msg = EmailMessage()
    msg["From"] = formataddr((config.mail_from_name, config.mail_from))
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=config.mail_from.rsplit("@", 1)[-1])
    if reply_to:
        msg["Reply-To"] = reply_to
    msg.set_content(body)
    context = ssl.create_default_context()
    try:
        if config.smtp_port == 465:
            server = smtplib.SMTP_SSL(config.smtp_host, config.smtp_port, timeout=30, context=context)
        else:
            server = smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=30)
        with server:
            if config.smtp_port != 465:
                server.starttls(context=context)
            if config.smtp_user:
                server.login(config.smtp_user, config.smtp_password)
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(f"Invio non riuscito: {exc}") from exc


def admin_recipients(db: Session) -> list[str]:
    """Tutti gli amministratori raggiungibili: le voci admin della whitelist che sono
    e-mail, più gli utenti già entrati che risultano admin (es. abilitati per dominio)."""
    emails = set(
        db.scalars(select(AccessEntry.value).where(AccessEntry.kind == "email", AccessEntry.role == "admin"))
    )
    for user in db.scalars(select(User)):
        if user.email not in emails and resolve_role(db, user.email) == "admin":
            emails.add(user.email)
    return sorted(emails)


def _eur(value: float) -> str:
    return f"{value:.0f} €" if value == int(value) else f"{value:.2f} €".replace(".", ",")


def send_order_notification(db: Session, order: Order) -> None:
    """E-mail agli amministratori per un nuovo ordine; solleva MailError se non parte."""
    user = order.user
    items = order.active_items
    total = sum(i.price for i in items)
    who = f"{user.name} <{user.email}>" if user.name else user.email
    lines = [
        f"{who} ha confermato l'ordine n. {order.id} nell'area riservata "
        f"({len(items)} {'articolo' if len(items) == 1 else 'articoli'}, totale {_eur(total)}).",
        "",
        *[f"- {i.title} — {_eur(i.price)}" for i in items],
        "",
        "Gli articoli sono stati nascosti su Vinted. Gestisci l'ordine qui:",
        f"{config.frontend_origin}/admin/ordini/{order.id}",
        "",
        f"Per contattare {user.name or user.email} basta rispondere a questa e-mail.",
    ]
    send_mail(
        admin_recipients(db),
        f"Nuovo ordine n. {order.id} nell'area riservata",
        "\n".join(lines),
        reply_to=user.email,
    )


def notify_new_order(order_id: int) -> None:
    """Da eseguire in background dopo la creazione dell'ordine: l'esito (o l'errore)
    resta nell'ordine, e dalla pagina dell'ordine si può reinviare."""
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        if order is None:
            return
        try:
            send_order_notification(db, order)
        except MailError as exc:
            log.warning("Notifica dell'ordine %s non inviata: %s", order_id, exc)
            order.notify_error = str(exc)
        else:
            order.notified_at = utcnow()
            order.notify_error = ""
        db.commit()
