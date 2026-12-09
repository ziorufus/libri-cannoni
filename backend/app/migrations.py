"""Migrazioni del DB con Alembic, applicate all'avvio del backend.

Un DB creato prima di Alembic (tabelle presenti, nessuna tabella alembic_version)
viene "timbrato" con la revisione iniziale senza eseguirla; poi si applicano le
revisioni mancanti. Va chiamata sotto init_lock: con più worker uvicorn la esegue
uno solo, gli altri trovano il DB già aggiornato.
"""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from .db import engine

BASELINE = "0001"
BACKEND_DIR = Path(__file__).resolve().parent.parent

log = logging.getLogger(__name__)


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.attributes["skip_logging"] = True
    return cfg


def upgrade_db() -> None:
    cfg = alembic_config()
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        tables = set(inspect(connection).get_table_names())
        if "books" in tables and "alembic_version" not in tables:
            log.info("DB creato prima di Alembic: timbrato con la revisione %s", BASELINE)
            command.stamp(cfg, BASELINE)
        command.upgrade(cfg, "head")
