"""Regolamento dell'area riservata: "articoli" invece di "libri", se non è stato personalizzato.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-13

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Testo predefinito precedente e nuovo: si sostituisce solo un valore rimasto
# identico al predefinito (un regolamento modificato dalle Impostazioni non si tocca)
OLD_RULES = "**Come funziona**\n\n1. Sfoglia i libri disponibili e aggiungi al **carrello** quelli che ti interessano (al massimo {max_articoli} per ordine). Il carrello resta salvato: puoi riprenderlo anche da un altro dispositivo.\n2. I prezzi sono riservati agli utenti di quest'area: sono **la metà** di quelli pubblicati su Vinted, arrotondati all'euro.\n3. Quando sei pronto, **conferma l'ordine**. Prima di confermare ricontrolliamo che i libri siano ancora disponibili: quelli venduti nel frattempo vengono tolti e te lo segnaliamo.\n4. **L'ordine confermato non si può annullare.** I libri vengono tolti dalla vendita e riservati per te.\n5. Uno di noi ti **contatterà via e-mail** per accordarvi su pagamento e consegna. L'intero ricavato va a [Emergency](https://www.emergency.it).\n\nPuoi fare tutti gli ordini che vuoi e seguirne lo stato nella pagina *I miei ordini*."

NEW_RULES = "**Come funziona**\n\n1. Sfoglia gli articoli disponibili e aggiungi al **carrello** quelli che ti interessano (al massimo {max_articoli} per ordine). Il carrello resta salvato: puoi riprenderlo anche da un altro dispositivo.\n2. I prezzi sono riservati agli utenti di quest'area: sono **la metà** di quelli pubblicati su Vinted, arrotondati all'euro.\n3. Quando sei pronto, **conferma l'ordine**. Prima di confermare ricontrolliamo che gli articoli siano ancora disponibili: quelli venduti nel frattempo vengono tolti e te lo segnaliamo.\n4. **L'ordine confermato non si può annullare.** Gli articoli vengono tolti dalla vendita e riservati per te.\n5. Uno di noi ti **contatterà via e-mail** per accordarvi su pagamento e consegna. L'intero ricavato va a [Emergency](https://www.emergency.it).\n\nPuoi fare tutti gli ordini che vuoi e seguirne lo stato nella pagina *I miei ordini*."


def _swap(before: str, after: str) -> None:
    op.execute(
        sa.text("UPDATE settings SET value = :after WHERE key = 'area_rules' AND value = :before").bindparams(
            before=before, after=after
        )
    )


def upgrade() -> None:
    """Upgrade schema."""
    _swap(OLD_RULES, NEW_RULES)


def downgrade() -> None:
    """Downgrade schema."""
    _swap(NEW_RULES, OLD_RULES)
