"""Fase "Pagato" (10) inserita prima di "Versato", che passa da 10 a 11.

Era migrate_paid_phase in app/main.py. Idempotente: i libri versati sono quelli in
un versamento (un libro "Pagato" non lo è mai) e nello storico le esecuzioni del
versamento si riconoscono dal testo. Su un DB già migrato non cambia nulla.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09

"""
from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("UPDATE books SET phase = 11 WHERE phase = 10 AND id IN (SELECT book_id FROM donation_books)")
    op.execute("UPDATE phase_runs SET phase = 11 WHERE phase = 10 AND output LIKE 'Versato a Emergency%'")


def downgrade() -> None:
    pass  # migrazione di dati: non si torna indietro
