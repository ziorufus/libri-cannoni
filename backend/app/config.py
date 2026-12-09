"""Configurazione da variabili d'ambiente (o file .env nella cartella backend)."""

from functools import cached_property
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Obbligatorie
    admin_email: str
    books_dir: Path
    secret_key: str

    # Database (SQLite)
    database_url: str = "sqlite:///./data/libri.db"

    # Indirizzi pubblici di frontend e backend (servono per redirect OAuth e CORS)
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:8000"

    # Claude Code
    claude_code_oauth_token: str = ""
    claude_bin: str = "claude"
    # File JSON con il token OAuth dell'abbonamento ({"claudeAiOauth": {...}}),
    # usato per leggere l'uso e rinnovato dal job "Token Claude"
    claude_json_file: str = ""

    # Vinted (pacchetto vinted-lister): file con i token di sessione, scritto da
    # `vinted auth import` e aggiornato a ogni refresh. Vuoto = $VINTED_ENV_FILE
    # dell'ambiente, altrimenti il .env nella cartella del clone di vinted-lister.
    vinted_env_file: str = ""

    # Login con servizi terzi
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    microsoft_tenant: str = "common"

    # E-mail (notifiche agli amministratori). SMTP_HOST vuoto = nessuna e-mail.
    # Porta 587: STARTTLS; porta 465: SSL. Con Gmail: smtp.gmail.com, 587, e una
    # "password per le app" dell'account SMTP_USER.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    # Mittente dei messaggi (con Gmail: l'account stesso o un alias "Invia messaggio come")
    mail_from: str = ""
    mail_from_name: str = "Mettete dei libri nei vostri cannoni"

    # Durata del token di sessione
    jwt_expire_hours: int = 24 * 7

    @cached_property
    def thumbs_dir(self) -> Path:
        # Le miniature stanno fuori dalle cartelle dei libri, così ogni
        # cartella <BOOKS_DIR>/<id> contiene solo le fotografie originali.
        return self.books_dir / ".thumbs"

    @property
    def frontend_origin(self) -> str:
        return self.frontend_url.rstrip("/")


config = Config()
