"""Tipologie di articoli (libro, CD, DVD, ...): colonna books.kind e impostazioni per tipologia.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-13

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Impostazioni diventate "per tipologia": i valori attuali valgono per i libri
# (le altre tipologie ricevono i valori predefiniti all'avvio)
TYPE_SETTINGS = (
    "claude_prompt",
    "vinted_search_categories",
    "vinted_search_limit",
    "vinted_check_prompt",
    "vinted_description_template",
)
# Tipologie introdotte con questa revisione (oltre a "libro")
OTHER_KINDS = ("cd", "vinile", "dvd", "bluray", "vhs")


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('books', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sa.String(length=20), server_default='libro', nullable=False))
        batch_op.create_index(batch_op.f('ix_books_kind'), ['kind'], unique=False)

    for key in TYPE_SETTINGS:
        op.execute(
            sa.text("UPDATE settings SET key = :new WHERE key = :old").bindparams(new=f"libro_{key}", old=key)
        )


def downgrade() -> None:
    """Downgrade schema."""
    for key in TYPE_SETTINGS:
        op.execute(
            sa.text("UPDATE settings SET key = :old WHERE key = :new").bindparams(new=f"libro_{key}", old=key)
        )
        for kind in OTHER_KINDS:
            op.execute(sa.text("DELETE FROM settings WHERE key = :key").bindparams(key=f"{kind}_{key}"))

    with op.batch_alter_table('books', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_books_kind'))
        batch_op.drop_column('kind')
