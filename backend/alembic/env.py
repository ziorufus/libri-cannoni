"""Ambiente di Alembic: usa il motore e i modelli dell'applicazione."""

from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401  (registra le tabelle in Base.metadata)
from app.db import Base, engine

config = context.config

# Da riga di comando configura il logging da alembic.ini; dal backend (app/migrations.py)
# no, per non sovrascrivere quello di uvicorn.
if config.config_file_name is not None and not config.attributes.get("skip_logging"):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=str(engine.url),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _run(connection)
        return
    with engine.connect() as connection:
        _run(connection)


def _run(connection) -> None:
    # render_as_batch: su SQLite le modifiche alle tabelle esistenti (ALTER) si
    # fanno ricreando la tabella; Alembic lo fa da solo in modalità "batch".
    context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
