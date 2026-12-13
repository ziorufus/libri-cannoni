# Mettete dei libri nei vostri cannoni

Sistema per mettere online i libri da cedere in cambio di un'offerta per
[Emergency](https://www.emergency.it). Il nome si rifà a *Mettete dei fiori nei
vostri cannoni* (I Giganti, 1967).

```
backend/   Python · FastAPI · SQLAlchemy · SQLite (+ processo in background)
frontend/  Vue 3 · Vite · Bootstrap 5
```

## Docker

In alternativa all'installazione manuale descritta sotto, backend e frontend
girano in due container ([docker-compose.yml](docker-compose.yml)).

```bash
cp .env.example .env                  # porte, cartelle sull'host, VITE_API_URL
cp backend/.env.example backend/.env  # e compilalo
docker compose up -d --build
```

Nel `.env` della root vanno indicate tre cartelle dell'host, montate nel backend:

| Variabile | Nel container | Contenuto |
|---|---|---|
| `DB_DIR` | `/data` | `libri.db` e i file di lock (disco locale, non di rete) |
| `BOOKS_DIR` | `/books` | le foto dei libri |
| `CREDENTIALS_DIR` | `/credentials` | `vinted.env` (con `VINTED_DOMAIN=it`) e `claude.json`, riscritti dal backend quando rinnova i token |

Il backend gira con l'utente `UID`:`GID` del `.env` della root (sul server: `id -u`,
`id -g`), così i file che crea in queste cartelle sono di quell'utente e non di root.
Il frontend gira come utente `node`.

Il compose imposta da solo `DATABASE_URL`, `BOOKS_DIR`, `VINTED_ENV_FILE` e
`CLAUDE_JSON_FILE`: i valori nel `backend/.env` per queste variabili vengono ignorati.
Tutto il resto (credenziali, OAuth, SMTP, …) si legge dal `backend/.env`, dove
`FRONTEND_URL` e `BACKEND_URL` devono essere gli indirizzi pubblici reali.

L'immagine del backend comprende la CLI `claude` e
[vinted-lister](https://github.com/ziorufus/vinted-lister), clonato in
`/opt/vinted-lister` (versione scelta con `VINTED_LISTER_REF`, predefinita `main`).
I token Vinted si importano dalla pagina **Admin → Vinted**, oppure da terminale:

```bash
docker compose exec -T backend vinted auth import < req.txt
docker compose exec backend vinted whoami
```

`VITE_API_URL` viene inserito nel frontend al momento del build: se lo cambi,
rifai il build con `docker compose build frontend && docker compose up -d`.
Per aggiornare vinted-lister: `docker compose build --no-cache backend`.

## Backend

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # e compilalo
.venv/bin/uvicorn app.main:app --port 8000            # sviluppo
.venv/bin/uvicorn app.main:app --port 8000 --workers 4  # più worker: supportato
```

All'avvio vengono creati il DB, l'amministratore `ADMIN_EMAIL` e le impostazioni
predefinite. Variabili d'ambiente: vedi [backend/.env.example](backend/.env.example).

**Database e migrazioni.** Lo schema è gestito con [Alembic](https://alembic.sqlalchemy.org)
(`backend/alembic/versions/`). All'avvio il backend applica da solo le migrazioni
mancanti; un DB creato prima di Alembic viene riconosciuto e "timbrato" con la
revisione iniziale. Per cambiare lo schema: modificare `app/models.py`, poi

```bash
.venv/bin/alembic revision --autogenerate -m "descrizione"   # crea la migrazione: rileggila!
.venv/bin/alembic upgrade head                               # la applica (lo fa anche l'avvio)
.venv/bin/alembic check                                      # modelli e DB coincidono?
```

Su SQLite le modifiche alle tabelle esistenti si fanno in modalità "batch" (la
tabella viene ricreata): Alembic la usa da solo. Le migrazioni di dati vanno
scritte a mano nella revisione (`op.execute(...)`).

**Login.** Le credenziali OAuth si creano su Google Cloud Console e su Microsoft
Entra (App registrations, account "any organization + personal"). Gli URI di
redirect sono `$BACKEND_URL/api/auth/callback/google` e
`$BACKEND_URL/api/auth/callback/microsoft`. Un provider senza ID e secret non
compare nella pagina di login.

**Vinted.** La fase 2 usa il pacchetto
[vinted-lister](https://github.com/ziorufus/vinted-lister), installato nel
virtualenv del backend dal suo clone, che deve restare al suo posto
(`config/` e `data/` vengono letti da lì):

```bash
.venv/bin/pip install -e /percorso/vinted-lister
export VINTED_ENV_FILE=/percorso/vinted.env   # es. nel ~/.bashrc
.venv/bin/vinted auth import --file req.txt   # "Copy as cURL" di una richiesta vinted.it
.venv/bin/vinted whoami
```

Lo stesso percorso va in `VINTED_ENV_FILE` del `backend/.env`. Il file deve
contenere `VINTED_DOMAIN=it`; l'utente di uvicorn deve poter scrivere nel file e
nella sua cartella (i token vengono rinnovati in automatico). Se la sessione
scade, reimportare i token dalla pagina **Admin → Vinted** (incollando il "Copy as
cURL", equivale a `vinted auth import`) oppure da terminale, poi premere "Riprova"
sui libri falliti: non serve riavviare il backend.

**Uso di Claude.** L'analisi (`claude -p`) usa `CLAUDE_CODE_OAUTH_TOKEN`; per
leggere l'uso dell'abbonamento serve invece un token OAuth con scope `user:profile`,
in un file JSON indicato da `CLAUDE_JSON_FILE` nel `backend/.env`, nel formato delle
credenziali di Claude Code:

```json
{"claudeAiOauth":{"accessToken":"...","refreshToken":"...","expiresAt":1795045134809,"scopes":["user:profile","..."]}}
```

Il backend rinnova il token ogni 6 ore (job "Token Claude") e riscrive il file:
l'utente di uvicorn deve poter scrivere nel file e nella sua cartella.

**Foto.** Il libro 57 ha le sue foto originali in `$BOOKS_DIR/57/01.jpg, 02.jpg, …`
(in ordine di scatto). Le miniature stanno in `$BOOKS_DIR/.thumbs/57/`.

### Tipologie di articoli

Oltre ai libri si possono inserire CD, vinili, DVD, Blu-Ray e VHS. L'elenco è fisso in
[backend/app/item_types.py](backend/app/item_types.py) (con la categoria Vinted della bozza);
prompt di Claude, categorie della ricerca, numero di annunci, prompt di controllo e modello
della descrizione sono impostazioni, una per tipologia (gruppi "Tipologia · …"). Tutte le
tipologie usano le stesse chiavi del JSON di Claude: per musica e video "autore" è
l'artista o il regista, "editore" l'etichetta o la distribuzione. Solo i libri mandano a
Vinted ISBN e lingua; per gli altri la categoria della bozza è fissa. La tipologia si
sceglie all'inserimento (predefinita: l'ultima usata dallo stesso utente) e si cambia dalla
scheda finché non c'è la bozza su Vinted: se l'analisi è già stata fatta, l'articolo torna
alla fase 1.

### Fasi e processo in background

| Fase | Nome | Cosa fa il processo |
|---|---|---|
| 0 | Inserito | controlla che le foto ci siano |
| 1 | Analisi Claude | `claude -p` lanciato dentro `$BOOKS_DIR/<id>`, con il prompt della tipologia (e le note) su stdin; l'output va in `books.claude_output` |
| 2 | Prezzi Vinted | cerca su Vinted l'ISBN del JSON di Claude per i libri, "titolo autore" (e poi il solo titolo, se non trova nulla) per le altre tipologie, nelle categorie e con il numero massimo di annunci della tipologia e salva prezzi e annunci in `books.vinted_prices`; senza ISBN o senza risultati la fase si considera fatta. Se trova annunci, Claude (prompt nelle Impostazioni) indica quali riguardano davvero il libro: la mediana si calcola solo su quelli e, se nessuno è compatibile, il prezzo resta da inserire a mano. Se il prezzo è vuoto lo calcola: mediana degli annunci compatibili di Vinted (con ISBN) o prezzo di Claude (senza ISBN), arrotondato all'euro, mai sotto il minimo |
| 3 | Bozza Vinted | crea la bozza su Vinted (equivalente di `vinted draft ... --no-move`) e la salva in `books.vinted_draft`. Richiede il prezzo; **in pausa** per impostazione predefinita |
| 4 | Pubblicazione | chiede a Vinted di pubblicare la bozza (equivalente di `vinted publish ID`). **In pausa** per impostazione predefinita |
| 5 | Approvazione Vinted | ogni N minuti (impostazione, default 2) legge l'annuncio come `vinted item ID`: il 404 vuol dire "ancora in approvazione". Se Vinted lo pubblica si passa alla fase 6; se lo riporta in bozza il libro torna **fermo** alla fase 4 (dopo eventuali correzioni sul sito: "Esegui la fase"). Dopo il numero massimo di controlli (default 20) il libro va in "Fallito": "Riprova" ricomincia i controlli senza ripubblicare |
| 6 | Pubblicato | annuncio visibile. "Nascondi" esegue `vinted hide` e passa alla 7 |
| 7 | Nascosto | "Mostra di nuovo" esegue `vinted unhide` e torna alla 6 |
| 8 | Riservato | rilevato da "Aggiorna" o dal job del guardaroba |
| 9 | Venduto | da "Segna come venduto" (con la cifra incassata, `books.sold_price`) o rilevato da Vinted |
| 10 | Pagato | Vinted ha accreditato l'incasso: l'acquirente ha confermato la ricezione (transazione `is_completed` nella conversazione con l'acquirente, letta da "Aggiorna" o dal job del guardaroba, che legge solo le conversazioni aggiornate dall'ultimo giro). Per i venduti segnati a mano: "Segna come pagato" |
| 11 | Versato | il ricavato è in un versamento a Emergency (pagina **Admin → Versamenti**); eliminando il versamento torna alla 10 (se era pagato) o alla 9 |

Le fasi 6–11 non hanno elaborazioni automatiche e non si cambiano con "Sposta a fase":
si passa dalle azioni nella sezione "Annuncio su Vinted" della scheda. "Aggiorna" legge
l'annuncio dal **guardaroba** di Vinted (l'unica fonte che riporta nascosto, riservato e
venduto: per un venduto `vinted item` risponde 404) e allinea fase e prezzo. Il job
"Guardaroba Vinted" fa lo stesso per tutti i libri, una pagina (96 annunci) a ogni giro.

In caso di errore: attesa e nuovo tentativo; dopo N tentativi il libro va in
"fallito" (riprovabile dall'interfaccia). Gli errori nei dati (es. categoria non
riconosciuta) portano subito a "fallito": si corregge e si preme "Riprova".

Prima di eseguire una fase:
- **requisiti** (es. il prezzo per la fase 3): se mancano il libro è "Bloccato" e
  riparte da solo quando lo si modifica; non si può forzare;
- **pausa** (impostazione per ogni fase): i libri restano "In pausa" finché la
  pausa non viene tolta; un singolo libro si forza con "Esegui comunque".

Tutti i parametri e il prompt sono
nella sezione **Impostazioni**. Ogni tentativo è registrato in `phase_runs`.

Il processo gira dentro ogni worker uvicorn, ma lavora solo il "leader" (lock su
`data/.worker.lock`); in più ogni libro viene "preso" con un lease nel DB, quindi
più worker non lavorano mai sullo stesso libro.

Per aggiungere una fase: scrivere un handler in [backend/app/phases.py](backend/app/phases.py)
e registrarlo in `PHASES`.

### Versamenti a Emergency

Dall'elenco dei libri si selezionano i venduti o i pagati (fasi 9 e 10; "Seleziona i
pagati" li prende tutti) e si preme **Nuovo versamento**:
data, cifra (proposta: la somma degli incassi), descrizione facoltativa e ricevuta del
bonifico (immagine, salvata in `BOOKS_DIR/.donations/`). I libri passano alla fase 11.
Le tabelle `donations` e `donation_books` si creano da sole all'avvio.

La homepage pubblica mostra, senza login, i libri venduti o pagati in attesa di versamento
("Prossimo versamento") e i versamenti con ricevuta e libri compresi
(`GET /api/public/donations`). **La ricevuta è pubblica**: va caricata già oscurata
(IBAN, nomi, indirizzi).

### Area riservata e ordini

Gli utenti abilitati in **Admin → Accessi** (ruolo "utente"; anche gli admin) vedono in
`/area` il catalogo dei libri pubblicati (fase 6), con ricerca per titolo o autore. I prezzi
sono **la metà di quelli di Vinted, arrotondata all'euro successivo**. Il carrello è salvato
sul server (tabella `cart_items`) e non prenota nulla; al massimo 10 articoli per ordine.
Regolamento (Markdown), libri per pagina e articoli massimi sono in **Impostazioni → Area
riservata**.

Alla **conferma dell'ordine** il backend rilegge gli annunci dal guardaroba di Vinted (i libri
venduti o riservati nel frattempo vengono tolti, e l'utente lo vede), li nasconde su Vinted uno
alla volta (1 s di pausa) e porta i libri alla fase 7 (Nascosto). Se Vinted non risponde gli
annunci già nascosti vengono rimostrati, l'ordine non si crea e il carrello resta com'era.
Creato l'ordine, parte un'e-mail a tutti gli amministratori (vedi sotto). L'utente non può
annullare l'ordine; ne segue lo stato in **I miei ordini**.

Nella pagina **Admin → Ordini**:

| Azione | Cosa fa |
|---|---|
| Correggi prezzo | il prezzo dell'articolo, che diventerà l'incasso del libro |
| Togli | l'annuncio torna visibile su Vinted e il libro alla fase 6; l'articolo resta nell'ordine come "rimosso". Tolto l'ultimo, l'ordine è annullato |
| Annulla l'ordine | come "Togli" per tutti gli articoli |
| Segna come pagato | elimina gli annunci da Vinted e porta i libri alla fase 10 (Pagato) con il prezzo dell'ordine; poi entrano nei versamenti |

Finché un libro è in un ordine aperto non si può rimettere in vendita né eliminare dalla sua
scheda (badge "Ordine n. N"). Conferme e azioni sugli ordini girano una alla volta (lock su
file `.orders.lock` accanto al DB), anche con più worker.

**E-mail.** Le notifiche partono via SMTP (variabili `SMTP_*` e `MAIL_FROM` in
[backend/.env.example](backend/.env.example)) verso tutte le voci admin della whitelist di tipo
e-mail e gli utenti già entrati che risultano admin, con `Reply-To` dell'utente che ha
ordinato. Con **Gmail**: attivare la verifica in due passaggi sull'account, creare una
"password per le app" (myaccount.google.com → Sicurezza → Password per le app) e usare
`SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`, `SMTP_USER` = l'account, `SMTP_PASSWORD` = la
password per le app. `MAIL_FROM` deve essere l'account stesso o un alias aggiunto in Gmail →
Impostazioni → Account → "Invia messaggio come" (altrimenti Gmail lo sostituisce). Se l'invio
non riesce l'ordine resta valido: l'errore si vede nella pagina dell'ordine, con "Reinvia".

### Job periodici

Il leader esegue anche dei job periodici ([backend/app/jobs.py](backend/app/jobs.py)), in un
task separato dalle fasi. Ognuno si attiva/disattiva e ha il suo intervallo in
**Impostazioni → Job periodici**; esito e "Esegui ora" nella pagina **Admin → Job**
(lo stato è nella tabella `job_states`, creata all'avvio).

| Job | Default | Cosa fa |
|---|---|---|
| Sessione Vinted | ogni 50 min (5 min se non valida) | `vinted auth status`, che rinnova anche i token. Se la sessione non è valida mette in **pausa automatica** le fasi 2–5; ripartono da sole quando torna valida (anche subito dopo un import da Admin → Vinted) |
| Uso di Claude | ogni 5 min | `GET https://api.anthropic.com/api/oauth/usage` con il token di `CLAUDE_JSON_FILE` (rinnovato prima se scaduto): percentuali di sessione e settimana, mostrate nella barra in alto. Se una delle due supera la soglia (default 80%) mette in pausa automatica la fase 1; riparte quando entrambe sono sotto i margini (default 70%) |
| Token Claude | ogni 6 ore | rinnova il token OAuth di `CLAUDE_JSON_FILE` e riscrive il file |
| Guardaroba Vinted | ogni 15 min | legge una pagina del guardaroba a ogni giro (dopo l'ultima ricomincia dalla prima) e aggiorna stato e prezzo dei libri nelle fasi 6–9 |

Le pause automatiche si sommano a quelle manuali: una fase messa in pausa a mano
resta in pausa anche quando la condizione del job rientra.

## Frontend

```bash
cd frontend
npm install
cp .env.example .env        # VITE_API_URL=indirizzo del backend
npm run dev                 # sviluppo, http://localhost:5173
npm run build               # produzione → dist/
```

`dist/` è statico: va servito con fallback su `index.html` (routing in history mode),
es. nginx `try_files $uri /index.html;`.

**La fotocamera (`getUserMedia`) funziona solo in HTTPS o su `localhost`.** Per
provare dal telefono in rete locale serve HTTPS (es. un tunnel); in alternativa
c'è il pulsante "Da file".
