"""Impostazioni modificabili dagli amministratori, salvate nella tabella `settings`."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from .item_types import ITEM_TYPES, type_key
from .models import Setting
from .jobs import JOBS
from .phases import ACTIVE_PHASES, PHASES, min_gap_key, pause_key

DEFAULT_DESCRIPTION_TEMPLATE = """\
{descrizione}

Titolo: {titolo}
Autore: {autore}
Editore: {editore}
Collana: {collana}
Anno: {anno}
Lingua: {lingua}
Condizioni: {condizioni}"""

DEFAULT_CLAUDE_PROMPT = """\
Nella cartella corrente ci sono le fotografie di un libro usato che verrà ceduto \
in cambio di un'offerta per Emergency. Le fotografie, nell'ordine in cui sono state \
scattate, sono: {foto}

Esamina tutte le fotografie (copertina, retro, costa, frontespizio, colophon, \
eventuali difetti) e ricava tutte le informazioni possibili sul libro.

Note aggiuntive fornite da chi ha fotografato il libro:
{note}

Rispondi SOLO con un oggetto JSON, senza altro testo, con queste chiavi:
- "titolo": titolo (e sottotitolo)
- "autore": autore/i
- "curatore", "traduttore"
- "editore", "collana", "anno", "edizione"
- "isbn": se visibile
- "lingua": lingua del testo, una parola in minuscolo (es. "italiano", "inglese")
- "formato", "legatura", "pagine"
- "categoria": esattamente una di queste: "narrativa", "saggistica", "ragazzi", \
"bambini", "neonati e bimbi piccoli", "fumetti", "libri di testo", \
"libri da colorare, rompicapo e attività", "riviste"
- "stato": stato di conservazione, con i difetti visibili
- "condizioni": esattamente una di queste parole: "ottime", "buone", "discrete"
- "condizioni_vinted": esattamente uno di questi valori: "nuovo con cartellino", \
"nuovo senza cartellino", "ottime", "buone", "discrete"
- "prezzo": prezzo di vendita dell'usato in euro, numero intero
- "descrizione": breve descrizione del contenuto, adatta a un annuncio

Se un'informazione non è ricavabile usa null invece di inventarla. \
Scrivi i testi in italiano."""

DEFAULT_VINTED_CHECK_PROMPT = """\
Ho cercato su Vinted, tramite l'ISBN, un libro usato per stimarne il prezzo. \
A volte la ricerca restituisce anche annunci di libri diversi da quello cercato.

Libro cercato: {titoloautore}
ISBN: {isbn}

Annunci trovati:
{elenco}

Per ogni annuncio valuta, dal titolo, se riguarda lo stesso libro (la stessa \
opera dello stesso autore). Scarta gli annunci di altri libri, di raccolte o \
lotti di più libri e quelli che non permettono di capire di che libro si tratta.

Rispondi SOLO con un oggetto JSON, senza altro testo, con queste chiavi:
- "compatibili": elenco dei numeri (colonna "n.") degli annunci che riguardano \
il libro cercato; elenco vuoto se nessuno lo riguarda
- "motivo": breve spiegazione in italiano"""

# --- Musica e video: stesso formato JSON dei libri ("autore" = artista o regista,
# "editore" = etichetta o casa di distribuzione), così le etichette JSON valgono per tutti

_MUSIC_PROMPT = """\
Nella cartella corrente ci sono le fotografie di {articolo} usato che verrà ceduto \
in cambio di un'offerta per Emergency. Le fotografie, nell'ordine in cui sono state \
scattate, sono: {foto}

Esamina tutte le fotografie (copertina, retro, costa, disco, libretto o busta \
interna, eventuali difetti) e ricava tutte le informazioni possibili.

Note aggiuntive fornite da chi ha fotografato l'articolo:
{note}

Rispondi SOLO con un oggetto JSON, senza altro testo, con queste chiavi:
- "titolo": titolo dell'album (o del singolo)
- "autore": artista o gruppo (per le compilation: "Artisti vari")
- "editore": etichetta discografica
- "anno": anno di pubblicazione di questa edizione
- "codice": numero di catalogo o codice a barre, se visibile
- "formato": es. album, singolo, doppio album, box{formato}
- "genere": genere musicale
- "tracce": elenco dei titoli dei brani, se leggibile
- "stato": stato di conservazione di supporto, copertina e libretto, con i difetti visibili
- "condizioni": esattamente una di queste parole: "ottime", "buone", "discrete"
- "condizioni_vinted": esattamente uno di questi valori: "nuovo con cartellino", \
"nuovo senza cartellino", "ottime", "buone", "discrete"
- "prezzo": prezzo di vendita dell'usato in euro, numero intero
- "descrizione": breve descrizione, adatta a un annuncio

Se un'informazione non è ricavabile usa null invece di inventarla. \
Scrivi i testi in italiano."""

_VIDEO_PROMPT = """\
Nella cartella corrente ci sono le fotografie di {articolo} usato che verrà ceduto \
in cambio di un'offerta per Emergency. Le fotografie, nell'ordine in cui sono state \
scattate, sono: {foto}

Esamina tutte le fotografie (copertina, retro, costa, disco o cassetta, interno \
della custodia, eventuali difetti) e ricava tutte le informazioni possibili.

Note aggiuntive fornite da chi ha fotografato l'articolo:
{note}

Rispondi SOLO con un oggetto JSON, senza altro testo, con queste chiavi:
- "titolo": titolo del film (o della serie, con la stagione)
- "autore": regista (o regista e interpreti principali, se il regista non è indicato)
- "editore": casa di distribuzione dell'edizione
- "anno": anno di uscita del film
- "codice": codice a barre, se visibile
- "lingua": lingue dell'audio, separate da virgole (es. "italiano, inglese")
- "sottotitoli": lingue dei sottotitoli
- "edizione": es. edizione speciale, numero di dischi, contenuti extra
- "durata": in minuti
- "stato": stato di conservazione di supporto e custodia, con i difetti visibili
- "condizioni": esattamente una di queste parole: "ottime", "buone", "discrete"
- "condizioni_vinted": esattamente uno di questi valori: "nuovo con cartellino", \
"nuovo senza cartellino", "ottime", "buone", "discrete"
- "prezzo": prezzo di vendita dell'usato in euro, numero intero
- "descrizione": breve descrizione della trama, adatta a un annuncio

Se un'informazione non è ricavabile usa null invece di inventarla. \
Scrivi i testi in italiano."""

_MUSIC_DESCRIPTION = """\
{descrizione}

Artista: {autore}
Titolo: {titolo}
Etichetta: {editore}
Anno: {anno}
Condizioni: {condizioni}"""

_VIDEO_DESCRIPTION = """\
{descrizione}

Titolo: {titolo}
Regia: {autore}
Distribuzione: {editore}
Anno: {anno}
Lingua: {lingua}
Condizioni: {condizioni}"""

_MEDIA_CHECK_PROMPT = """\
Ho cercato su Vinted, per titolo e autore, un articolo usato per stimarne il \
prezzo. La ricerca restituisce spesso anche annunci di articoli diversi da quello \
cercato.

Tipologia: {tipo}
Articolo cercato: {titoloautore}
Testo cercato: {ricerca}

Annunci trovati:
{elenco}

Per ogni annuncio valuta, dal titolo, se riguarda lo stesso articolo (la stessa \
opera dello stesso artista o regista, nello stesso formato). Scarta gli annunci di \
altre opere, di raccolte o lotti di più articoli, di altri formati e quelli che non \
permettono di capire di che articolo si tratta.

Rispondi SOLO con un oggetto JSON, senza altro testo, con queste chiavi:
- "compatibili": elenco dei numeri (colonna "n.") degli annunci che riguardano \
l'articolo cercato; elenco vuoto se nessuno lo riguarda
- "motivo": breve spiegazione in italiano"""


def _music(articolo: str, formato: str = "") -> str:
    return _MUSIC_PROMPT.replace("{articolo}", articolo).replace("{formato}", formato)


def _video(articolo: str) -> str:
    return _VIDEO_PROMPT.replace("{articolo}", articolo)


# Valori predefiniti delle impostazioni per tipologia (vedi TYPE_SETTINGS)
TYPE_DEFAULTS: dict[str, dict[str, Any]] = {
    "libro": {
        "claude_prompt": DEFAULT_CLAUDE_PROMPT,
        "vinted_search_categories": "libri",
        "vinted_search_limit": 10,
        "vinted_check_prompt": DEFAULT_VINTED_CHECK_PROMPT,
        "vinted_description_template": DEFAULT_DESCRIPTION_TEMPLATE,
    },
    "cd": {
        "claude_prompt": _music("un CD musicale"),
        "vinted_search_categories": "3039",
        "vinted_search_limit": 20,
        "vinted_check_prompt": _MEDIA_CHECK_PROMPT,
        "vinted_description_template": _MUSIC_DESCRIPTION,
    },
    "vinile": {
        "claude_prompt": _music("un disco in vinile", "; indica anche giri (33 o 45) e dimensione (LP, EP, 7\")"),
        "vinted_search_categories": "3041",
        "vinted_search_limit": 20,
        "vinted_check_prompt": _MEDIA_CHECK_PROMPT,
        "vinted_description_template": _MUSIC_DESCRIPTION,
    },
    "dvd": {
        "claude_prompt": _video("un DVD"),
        "vinted_search_categories": "3045",
        "vinted_search_limit": 20,
        "vinted_check_prompt": _MEDIA_CHECK_PROMPT,
        "vinted_description_template": _VIDEO_DESCRIPTION,
    },
    "bluray": {
        "claude_prompt": _video("un Blu-ray (eventualmente 4K)"),
        "vinted_search_categories": "3044, 3042",
        "vinted_search_limit": 20,
        "vinted_check_prompt": _MEDIA_CHECK_PROMPT,
        "vinted_description_template": _VIDEO_DESCRIPTION,
    },
    "vhs": {
        "claude_prompt": _video("una videocassetta VHS"),
        "vinted_search_categories": "3048",
        "vinted_search_limit": 20,
        "vinted_check_prompt": _MEDIA_CHECK_PROMPT,
        "vinted_description_template": _VIDEO_DESCRIPTION,
    },
}


DEFAULT_AREA_RULES = """\
**Come funziona**

1. Sfoglia gli articoli disponibili e aggiungi al **carrello** quelli che ti interessano \
(al massimo {max_articoli} per ordine). Il carrello resta salvato: puoi riprenderlo \
anche da un altro dispositivo.
2. I prezzi sono riservati agli utenti di quest'area: sono **la metà** di quelli \
pubblicati su Vinted, arrotondati all'euro.
3. Quando sei pronto, **conferma l'ordine**. Prima di confermare ricontrolliamo che gli \
articoli siano ancora disponibili: quelli venduti nel frattempo vengono tolti e te lo \
segnaliamo.
4. **L'ordine confermato non si può annullare.** Gli articoli vengono tolti dalla vendita \
e riservati per te.
5. Uno di noi ti **contatterà via e-mail** per accordarvi su pagamento e consegna. \
L'intero ricavato va a [Emergency](https://www.emergency.it).

Puoi fare tutti gli ordini che vuoi e seguirne lo stato nella pagina *I miei ordini*."""


@dataclass(frozen=True)
class SettingDef:
    key: str
    label: str
    type: str  # "int" | "str" | "text" | "bool"
    default: Any
    help: str = ""
    min: int | None = None
    max: int | None = None
    group: str = "Generale"


DEFINITIONS: list[SettingDef] = [
    SettingDef(
        "photo_max_side",
        "Lato massimo delle foto (pixel)",
        "int",
        2048,
        "Le foto con il lato lungo più grande vengono ridimensionate (prima dell'invio dal "
        "telefono e comunque dal server). Vale per gli articoli inseriti da qui in avanti.",
        min=640,
        max=12000,
        group="Fotografie",
    ),
    SettingDef(
        "worker_interval_seconds",
        "Intervallo di controllo (secondi)",
        "int",
        30,
        "Ogni quanti secondi il processo in background cerca articoli da far avanzare.",
        min=5,
        max=3600,
        group="Processo in background",
    ),
    SettingDef(
        "phase_max_attempts",
        "Numero massimo di tentativi",
        "int",
        3,
        "Dopo questo numero di tentativi falliti l'articolo si ferma nello stato \"fallito\".",
        min=1,
        max=100,
        group="Processo in background",
    ),
    SettingDef(
        "phase_retry_delay_minutes",
        "Attesa prima di ritentare (minuti)",
        "int",
        10,
        "Dopo un tentativo fallito, quanto aspettare prima di riprovare.",
        min=0,
        max=24 * 60,
        group="Processo in background",
    ),
    SettingDef(
        "claude_timeout_seconds",
        "Timeout chiamata a Claude (secondi)",
        "int",
        600,
        "Oltre questo tempo la chiamata a `claude -p` viene interrotta e conta come fallita.",
        min=30,
        max=3600,
        group="Fase 1 · Claude",
    ),
    SettingDef(
        "claude_extra_args",
        "Argomenti aggiuntivi per `claude -p`",
        "str",
        "--allowedTools Read",
        "Passati dopo `claude -p`. `--allowedTools Read` permette a Claude di leggere le foto.",
        group="Fase 1 · Claude",
    ),
    SettingDef(
        "json_title_key",
        "Etichetta JSON del titolo",
        "str",
        "titolo",
        "Chiave del JSON di Claude che contiene il titolo. Ammessi percorsi (es. dati.titolo).",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_author_key",
        "Etichetta JSON dell'autore",
        "str",
        "autore",
        "Chiave del JSON di Claude che contiene l'autore (se è un elenco, gli autori vengono "
        "separati da virgole). Il nome dell'articolo diventa \"Titolo - Autore\" (accorciato se supera "
        "la lunghezza massima del titolo).",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_condition_key",
        "Etichetta JSON delle condizioni",
        "str",
        "condizioni",
        "Chiave del JSON di Claude con le condizioni dell'articolo. Viene usata solo se all'inserimento "
        "è stato scelto \"Usa valore di Claude\", e solo se il valore è esattamente "
        "\"ottime\", \"buone\" o \"discrete\" (maiuscole/minuscole non contano).",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_isbn_key",
        "Etichetta JSON dell'ISBN",
        "str",
        "isbn",
        "Chiave del JSON di Claude con l'ISBN, usato per cercare il libro su Vinted. Trattini e "
        "spazi vengono tolti; se manca o non è un ISBN valido la ricerca viene saltata.",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_price_key",
        "Etichetta JSON del prezzo",
        "str",
        "prezzo",
        "Prezzo proposto da Claude: usato solo se non c'è niente da cercare su Vinted (libri senza "
        "ISBN, altri articoli senza titolo; vedi Fase 2).",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_category_key",
        "Etichetta JSON della categoria",
        "str",
        "categoria",
        "Solo libri: categoria Vinted della bozza, un nome come narrativa, saggistica, fumetti… (o un "
        "id numerico). Se non è riconosciuta la fase 3 fallisce. Per le altre tipologie la categoria è fissa.",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_vinted_condition_key",
        "Etichetta JSON delle condizioni per Vinted",
        "str",
        "condizioni_vinted",
        "Usata per la bozza quando le condizioni non sono state scelte a mano (es. ottime, nuovo senza cartellino). Se non è riconosciuta la fase 3 fallisce.",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_condition_text_key",
        "Etichetta JSON del testo delle condizioni",
        "str",
        "condizioni",
        "Segnaposto {condizioni} della descrizione dell'annuncio: testo libero sullo stato "
        "dell'articolo, letto dal JSON di Claude al momento della bozza. Se manca si usano le condizioni "
        "dell'articolo (ottime, buone, discrete).",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_language_key",
        "Etichetta JSON della lingua",
        "str",
        "lingua",
        "Solo libri: lingua per Vinted (es. italiano, inglese). Se manca o non è riconosciuta la fase 3 "
        "fallisce. Per le altre tipologie è solo il segnaposto {lingua}.",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_publisher_key",
        "Etichetta JSON dell'editore",
        "str",
        "editore",
        "Segnaposto {editore}.",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_year_key",
        "Etichetta JSON dell'anno",
        "str",
        "anno",
        "Segnaposto {anno}.",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_series_key",
        "Etichetta JSON della collana",
        "str",
        "collana",
        "Segnaposto {collana}.",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "json_description_key",
        "Etichetta JSON della descrizione",
        "str",
        "descrizione",
        "Segnaposto {descrizione}.",
        group="Dati dal JSON di Claude",
    ),
    SettingDef(
        "vinted_search_conditions",
        "Condizioni degli annunci",
        "str",
        "ottime, buone",
        "Condizioni degli annunci da considerare, separate da virgole (come per "
        "`vinted search --condition`). Vuoto = tutte.",
        group="Fase 2 · Prezzi Vinted",
    ),
    SettingDef(
        "vinted_check_enabled",
        "Controllo degli annunci con Claude",
        "bool",
        True,
        "Se la ricerca trova annunci, Claude indica quali riguardano davvero l'articolo: la mediana "
        "si calcola solo su quelli e, se nessuno è compatibile, il prezzo resta da inserire a mano. "
        "Usa gli stessi argomenti e lo stesso timeout della fase 1.",
        group="Fase 2 · Prezzi Vinted",
    ),
    SettingDef(
        "price_min_euro",
        "Prezzo minimo (euro)",
        "int",
        3,
        "Al termine della fase 2, se il prezzo è vuoto, viene calcolato: mediana degli annunci Vinted compatibili "
        "se c'era qualcosa da cercare (ISBN, o titolo e autore), altrimenti prezzo di Claude; arrotondato all'euro e mai sotto questo minimo. "
        "Un prezzo inserito a mano non viene mai modificato.",
        min=0,
        max=10000,
        group="Fase 2 · Prezzi Vinted",
    ),
    SettingDef(
        "title_max_length",
        "Lunghezza massima del titolo",
        "int",
        100,
        "Limite di Vinted per il titolo dell'annuncio (il nome dell'articolo). Il nome \"Titolo - Autore\" "
        "ricavato dal JSON di Claude, se è troppo lungo, diventa solo \"Titolo\" (troncato su una parola "
        "intera, senza puntini, se serve ancora); il "
        "segnaposto {titolo} della descrizione resta completo. Un nome più lungo inserito a mano fa "
        "fallire la fase 3.",
        min=20,
        max=1000,
        group="Fase 3 · Bozza Vinted",
    ),
    SettingDef(
        "publish_check_interval_minutes",
        "Intervallo dei controlli (minuti)",
        "int",
        2,
        "Dopo la richiesta di pubblicazione (fase 4), ogni quanti minuti si chiede a Vinted "
        "se l'annuncio è stato approvato. Il primo controllo avviene dopo questo intervallo.",
        min=1,
        max=60,
        group="Fase 5 · Approvazione Vinted",
    ),
    SettingDef(
        "publish_check_max_attempts",
        "Numero massimo di controlli",
        "int",
        20,
        "Se dopo questi controlli l'annuncio è ancora in approvazione (o Vinted risponde con "
        "errori) l'articolo va in \"Fallito\": \"Riprova\" ricomincia i controlli, senza "
        "ripubblicare.",
        min=1,
        max=1000,
        group="Fase 5 · Approvazione Vinted",
    ),
]

# Impostazioni che cambiano con la tipologia dell'articolo: una voce per ogni
# tipologia, con chiave type_key(tipologia, nome) (es. cd_claude_prompt).
TYPE_SETTINGS: list[SettingDef] = [
    SettingDef(
        "claude_prompt",
        "Prompt per Claude (fase 1)",
        "text",
        None,
        "Segnaposto disponibili: {foto} (elenco dei file in ordine) e {note} (note dell'articolo). "
        "Usa per tutte le tipologie le stesse chiavi del JSON (vedi \"Dati dal JSON di Claude\").",
    ),
    SettingDef(
        "vinted_search_categories",
        "Categorie della ricerca dei prezzi (fase 2)",
        "str",
        None,
        "Categorie Vinted in cui cercare, separate da virgole (nomi o id numerici, "
        "come per `vinted search --category`).",
    ),
    SettingDef(
        "vinted_search_limit",
        "Numero massimo di annunci (fase 2)",
        "int",
        None,
        "Quanti annunci salvare al massimo per ogni articolo.",
        min=1,
        max=96,
    ),
    SettingDef(
        "vinted_check_prompt",
        "Prompt per il controllo degli annunci (fase 2)",
        "text",
        None,
        "Segnaposto: {titoloautore} (\"Titolo - Autore\", o solo il titolo), {ricerca} (testo "
        "cercato su Vinted: l'ISBN per i libri, titolo e autore per le altre tipologie), {isbn}, "
        "{tipo} (nome della tipologia) ed {elenco} (tabella degli annunci numerati). La risposta "
        "deve essere un JSON con la chiave \"compatibili\" (numeri degli annunci) e, facoltativa, "
        "\"motivo\".",
    ),
    SettingDef(
        "vinted_description_template",
        "Descrizione dell'annuncio (fase 3)",
        "text",
        None,
        "Segnaposto: {titolo} {autore} {editore} {anno} {collana} {lingua} {categoria} "
        "{descrizione} {condizioni} (testo delle condizioni). Le righe in cui tutti i "
        "segnaposto sono vuoti vengono tolte.",
    ),
]

for _t in ITEM_TYPES.values():
    DEFINITIONS += [
        SettingDef(
            type_key(_t.key, d.key),
            d.label,
            d.type,
            TYPE_DEFAULTS[_t.key][d.key],
            d.help,
            min=d.min,
            max=d.max,
            group=f"Tipologia · {_t.label}",
        )
        for d in TYPE_SETTINGS
    ]

# Attesa minima tra due esecuzioni consecutive della stessa fase (una voce per
# ogni fase automatica, generata dal registro delle fasi).
DEFINITIONS += [
    SettingDef(
        min_gap_key(n),
        f"Fase {n} · {PHASES[n].label}: attesa minima (secondi)",
        "int",
        PHASES[n].min_gap_default,
        "Tempo minimo tra la fine di un'esecuzione di questa fase (riuscita o fallita) e "
        "l'inizio della successiva. Nel frattempo possono girare le altre fasi. 0 = nessuna attesa.",
        min=0,
        max=24 * 3600,
        group="Attese tra esecuzioni",
    )
    for n in ACTIVE_PHASES
]

# Pausa di una fase automatica: i libri che la raggiungono restano "In pausa"
# finché non la si toglie (o finché non si forza il singolo libro).
DEFINITIONS += [
    SettingDef(
        pause_key(n),
        f"Fase {n} · {PHASES[n].label}: in pausa",
        "bool",
        PHASES[n].paused_default,
        "Gli articoli che arrivano a questa fase si fermano. Togliendo la pausa ripartono tutti "
        "(uno alla volta, rispettando l'attesa minima); un singolo articolo si può forzare dalla "
        "sua scheda.",
        group="Fasi in pausa",
    )
    for n in ACTIVE_PHASES
]

# Job periodici: attivazione e intervallo, generati dal registro dei job
for _job in JOBS.values():
    DEFINITIONS += [
        SettingDef(_job.enabled_key, f"{_job.label}: attivo", "bool", True, _job.description, group="Job periodici"),
        SettingDef(
            _job.interval_key,
            f"{_job.label}: ogni quanti minuti",
            "int",
            _job.interval_default,
            min=1,
            max=1440,
            group="Job periodici",
        ),
    ]
DEFINITIONS += [
    SettingDef(
        "job_vinted_session_retry_minutes",
        "Sessione Vinted: ricontrollo se non valida (minuti)",
        "int",
        5,
        "Finché la sessione non è valida si ricontrolla più spesso, così le fasi Vinted "
        "ripartono presto (anche un errore di rete momentaneo le mette in pausa).",
        min=1,
        max=1440,
        group="Job periodici",
    ),
    SettingDef(
        "vinted_min_interval_seconds",
        "Vinted: attesa minima tra le chiamate agli ordini (secondi)",
        "int",
        5,
        "Quando legge gli ordini (conversazioni con gli acquirenti) il job del guardaroba, e "
        "\"Aggiorna\" nella scheda dell'articolo, aspettano almeno questo tempo tra una chiamata a "
        "Vinted e l'altra, per non farsi bloccare. 0 = nessuna attesa.",
        min=0,
        max=120,
        group="Job periodici",
    ),
    SettingDef(
        "claude_pause_session_percent",
        "Claude: pausa oltre questa % della sessione",
        "int",
        80,
        "Basta una soglia superata (sessione o settimana) per mettere in pausa l'analisi.",
        min=1,
        max=100,
        group="Job periodici",
    ),
    SettingDef(
        "claude_resume_session_percent",
        "Claude: ripresa sotto questa % della sessione",
        "int",
        70,
        "Margine per ripartire: deve essere minore della soglia di pausa.",
        min=0,
        max=100,
        group="Job periodici",
    ),
    SettingDef(
        "claude_pause_week_percent",
        "Claude: pausa oltre questa % della settimana",
        "int",
        80,
        "Uso settimanale di tutti i modelli.",
        min=1,
        max=100,
        group="Job periodici",
    ),
    SettingDef(
        "claude_resume_week_percent",
        "Claude: ripresa sotto questa % della settimana",
        "int",
        70,
        "Margine per ripartire: deve essere minore della soglia di pausa.",
        min=0,
        max=100,
        group="Job periodici",
    ),
    SettingDef(
        "area_rules",
        "Regolamento",
        "text",
        DEFAULT_AREA_RULES,
        "Testo in Markdown mostrato in cima all'area riservata. Segnaposto disponibile: "
        "{max_articoli} (numero massimo di articoli per ordine).",
        group="Area riservata",
    ),
    SettingDef(
        "area_page_size",
        "Articoli per pagina",
        "int",
        24,
        "Quanti articoli mostra il catalogo dell'area riservata in ogni pagina.",
        min=6,
        max=120,
        group="Area riservata",
    ),
    SettingDef(
        "area_max_items",
        "Articoli massimi per ordine",
        "int",
        10,
        "Vale anche per il carrello. Gli ordini già confermati non cambiano.",
        min=1,
        max=50,
        group="Area riservata",
    ),
    SettingDef(
        "admin_page_size",
        "Articoli per pagina",
        "int",
        50,
        "Quanti articoli mostra l'elenco della sezione di amministrazione in ogni pagina.",
        min=10,
        max=500,
        group="Amministrazione",
    ),
]


BY_KEY = {d.key: d for d in DEFINITIONS}

_TRUE = {"true", "1", "on", "yes", "si", "sì"}
_FALSE = {"false", "0", "off", "no", ""}


def _parse(d: SettingDef, raw: Any) -> Any:
    if d.type == "bool":
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in _TRUE:
            return True
        if text in _FALSE:
            return False
        raise ValueError(f"{d.label}: valore non valido")
    if d.type == "int":
        value = int(raw)
        if d.min is not None and value < d.min:
            raise ValueError(f"{d.label}: il valore minimo è {d.min}")
        if d.max is not None and value > d.max:
            raise ValueError(f"{d.label}: il valore massimo è {d.max}")
        return value
    return str(raw)


def _store(value: Any) -> str:
    return ("true" if value else "false") if isinstance(value, bool) else str(value)


def paused_phases(settings: dict[str, Any]) -> list[int]:
    """Fasi in pausa: manuali (impostazioni) più quelle automatiche dei job
    (`settings["auto_pauses"]`, aggiunto da worker.load_settings)."""
    auto = settings.get("auto_pauses") or {}
    return [n for n in ACTIVE_PHASES if settings.get(pause_key(n)) or n in auto]


def seed_defaults(db: Session) -> None:
    existing = {s.key for s in db.query(Setting.key)}
    for d in DEFINITIONS:
        if d.key not in existing:
            db.add(Setting(key=d.key, value=_store(d.default)))
    db.commit()


def get_setting(db: Session, key: str) -> Any:
    d = BY_KEY[key]
    row = db.get(Setting, key)
    if row is None:
        return d.default
    try:
        return _parse(d, row.value)
    except ValueError:
        return d.default


def all_settings(db: Session) -> list[dict]:
    return [
        {
            "key": d.key,
            "label": d.label,
            "type": d.type,
            "help": d.help,
            "min": d.min,
            "max": d.max,
            "group": d.group,
            "default": d.default,
            "value": get_setting(db, d.key),
        }
        for d in DEFINITIONS
    ]


def update_settings(db: Session, values: dict[str, Any]) -> None:
    parsed = {}
    for key, raw in values.items():
        if key not in BY_KEY:
            raise ValueError(f"Impostazione sconosciuta: {key}")
        try:
            parsed[key] = _parse(BY_KEY[key], raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(str(exc) or f"Valore non valido per {key}") from exc
    for key, value in parsed.items():
        row = db.get(Setting, key)
        if row is None:
            db.add(Setting(key=key, value=_store(value)))
        else:
            row.value = _store(value)
    db.commit()
