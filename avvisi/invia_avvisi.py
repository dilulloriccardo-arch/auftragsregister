#!/usr/bin/env python3
"""Avvisi bandi: dopo ogni pubblicazione del sito manda a ogni iscritto i nuovi bandi che corrispondono
al suo cantone e settore. Iscrizione, conferma (double opt-in) e disiscrizione sono di Brevo; qui si legge
la lista iscritti (API), si inviano le e-mail (API transazionale) e si cancellano i dati di chi se ne va.

Quando gira: chiamato da aggiorna.py subito dopo una pubblicazione verificata, piu' un giro di riserva via
launchd (ch.auftragsregister.avvisi, 12:30). Sceglie i bandi da dati/gare_pubblicate.json, la copia che aggiorna.py
scrive quando le pagine sono davvero su GitHub, e prima di inviare aspetta che GitHub Pages le serva: un link
in una e-mail non punta mai a una pagina che non esiste ancora. Due giri lo stesso giorno sono innocui: ogni
iscritto riceve al massimo UNA e-mail al giorno (giorno svizzero, 21.10.2026); i bandi trovati dopo la sua e-mail
del giorno (pagine arrivate tardi, nightly rilanciato) restano non segnati e partono con l'e-mail di domani.

Prerequisiti (una volta, dall'utente): account Brevo gratuito; attributi contatto KANTON / BRANCHE / SPRACHE;
lista "Avvisi bandi" (id 3) con double opt-in; API key in ~/.brevo_api_key (contacts + transactional).

Stato: avvisi/stato.json (MAI nel repo pubblico: contiene indirizzi; .gitignore copre avvisi/stato.json*) =
per contatto {"floor", "last", "sent": {id pubblicazione | "P:"+id progetto: data}, "gone", "mailed": giorno
svizzero dell'ultima e-mail di avviso, assente negli stati di prima del 21.10.2026}. Un bando e' nuovo
se ne' la pubblicazione ne' il progetto sono gia' stati inviati a quel contatto, e' pubblicato da non piu' di
LOOKBACK_DAYS rispetto al dato piu' recente, non e' scaduto, ha la sua pagina sul sito e corrisponde ai
filtri. Giorni saltati, nightly falliti, bandi indicizzati in ritardo e invii falliti non fanno perdere nulla,
e nulla parte due volte (una rettifica di simap con un nuovo id pubblicazione non viene riannunciata).

Con RETTIFICHE_ATTIVE si confrontano a parte i termini dei progetti già annunciati. "watch" conserva
la situazione per progetto, "before" in msgs permette di annullare le sole rettifiche respinte.
"open" contiene solo i progetti annunciati con la nuova regola, con pubblicazione e scadenza note.
Per questi progetti la data in sent è la base dei 45 giorni leggibile anche dal mittente precedente.

Disiscrizioni: chi usa il link {{ unsubscribe }} finisce nella lista dei bloccati di Brevo. Qui lo si toglie
dalla lista 3 e se ne svuotano le scelte, ma il contatto e il blocco RESTANO: Brevo sconsiglia di cancellare i
contatti bloccati (la cancellazione fa perdere il blocco) e sbloccare chi si e' disiscritto esplicitamente e'
illecito. Nessuno sblocco automatico, mai. Rimbalzi e blocchi amministrativi: nessun invio, niente altro.
Per cambiare cantoni o settori basta iscriversi di nuovo dal sito e confermare: Brevo sostituisce le scelte del
contatto, che resta in lista (provato il 3.12.2026). Disiscriversi prima, come diceva l'e-mail fino a quel giorno,
lo faceva finire bloccato e trattenuto.

E-mail respinte (3.12.2026): un bando si segna come inviato quando Brevo accetta l'e-mail, ma il server
dell'iscritto puo' rifiutarla dopo (il 25-26.11.2026 due avvisi respinti per un IP di Brevo in lista nera SpamCop:
quei bandi non sono mai arrivati). Ora si ricordano le e-mail di ogni iscritto ancora senza esito (id e bandi); dal
giorno dopo si guardano i loro eventi e, se una e' stata respinta senza consegna, i suoi bandi tornano non segnati
e ripartono con l'e-mail seguente. Consegnata, o nessuna notizia per 3 giorni: dimenticata.

Allarme al proprietario (3.12.2026): i problemi di un giro (dati non pubblicati oggi, nightly con errori, pagine
non servite, invii falliti, iscritti trattenuti, errori imprevisti) partono anche per e-mail all'indirizzo in
~/.avvisi_proprietario (fuori dal repo pubblico), al massimo una volta al giorno per problema. Prima finivano solo
in avvisi.log: a novembre gli avvisi sono rimasti fermi 8 giorni feriali e nessuno lo sapeva.

Storia: fino al 24.09.2026 lo stato era "la data di oggi" e il giro fisso delle 08:50 partiva di solito prima
che il nightly (08:20 -> fra le 09:00 e le 12:00) scrivesse i bandi del giorno; il giorno dopo il filtro "piu'
nuovo di ieri" scartava proprio quelli, quindi quasi nessun bando sarebbe mai arrivato. Trovato prima del primo
iscritto vero.
"""
from __future__ import annotations
import datetime, fcntl, json, os, pathlib, re, sys, time, urllib.error, urllib.parse, urllib.request
import hashlib, http.client, subprocess
import html as _html

ROOT = pathlib.Path(__file__).resolve().parent.parent
# i cantoni di un bando: lo stesso modulo che usa il sito per le sue liste (kantone.py, nella radice)
sys.path.insert(0, str(ROOT))
from kantone import cantons_of  # noqa: E402
from lingue import RICORDA_DAL  # noqa: E402
# il modello dell'e-mail (v3, design A2 "Brass", 20.10.2026), accanto a questo file; legge lingue e kantone
from avvisi import mail_v3, rettifiche  # noqa: E402

# L'interruttore riguarda solo le rettifiche dei bandi già inviati.
RETTIFICHE_ATTIVE = True
KEYFILE = pathlib.Path.home() / ".brevo_api_key"
STATE = ROOT / "avvisi" / "stato.json"
LOG = ROOT / "avvisi" / "avvisi.log"
LOCK = ROOT / "avvisi" / "avvisi.lock"
DATA = ROOT / "dati" / "gare_pubblicate.json"   # scritto da aggiorna.py solo dopo una pubblicazione verificata
DOCS = ROOT / "docs"
SITE = "https://auftragsregister.ch"
SENDER = {"name": "auftragsregister.ch", "email": "abo@auftragsregister.ch"}
MAX_PER_MAIL = 40    # UNA e-mail al giorno per iscritto, mai piu' (21.10.2026): al massimo 40 bandi in schede, i piu'
                     # urgenti; gli altri contati ("+ 23 weitere ...") col pulsante verso la lista del sito. ~81 KB
LOOKBACK_DAYS = 14   # un bando pubblicato fino a 14 giorni prima del dato piu' recente conta ancora come nuovo
KEEP_SENT_DAYS = 45  # minimo dalla pubblicazione, unica regola per gli invii precedenti
DEADLINE_GRACE_DAYS = 2  # i dati simap arrivano il giorno successivo
LIVE_WAIT_S = 480    # attesa massima perche' GitHub Pages serva le pagine appena pubblicate
LAST_LOOK_S = 60     # e per l'ultima occhiata a quelle non ancora viste
SEEN_LIVE = set()    # pagine già viste online in questo giro
LOCK_WAIT_S = 900    # se un altro giro sta inviando, aspettarlo invece di saltare il giorno
GONE_GRACE_DAYS = 7 # chi sparisce dalla lista senza blocco (intoppo di Brevo?) viene purgato dopo 7 giorni
HOLD_DAYS = 7       # un disiscritto modificato dopo il blocco (forse reiscritto) resta in attesa 7 giorni dalla modifica
RESUB_MARGIN_MIN = 10  # una modifica fino a 10 minuti dopo il blocco e' la disiscrizione stessa
LEAVE = {"unsubscribedViaEmail", "unsubscribedViaMA", "unsubscribedViaApi", "contactFlaggedAsSpam", "adminBlocked"}
OWNER_FILE = pathlib.Path.home() / ".avvisi_proprietario"   # una riga: l'indirizzo del proprietario, FUORI dal repo
ALARM = ROOT / "avvisi" / "allarme.json"   # problema -> giorno dell'ultimo allarme (niente indirizzi interi; gitignored)
NIGHTLY_LOG = ROOT / "aggiorna.log"
OK_FILE = ROOT / "dati" / "ultimo_ok.txt"  # scritto dal nightly solo a giornata riuscita
ALARM_HOUR = 12      # dalle 12 (giro di riserva delle 12:30) "oggi il sito non e' aggiornato" e' un allarme
QUIET = {"bloccato": 365, "tenuto": 7, "respinta": 7, "uscita": 7}   # giorni fra due allarmi uguali (altrimenti 1)
BOUNCED = {"softBounces", "hardBounces", "blocked", "invalid", "error"}   # eventi Brevo di un'e-mail non arrivata
MSG_KEEP_DAYS = 3    # senza notizie di consegna ne' di rifiuto, un'e-mail si dimentica dopo 3 giorni
MSG_MAX = 10         # e-mail in attesa di esito ricordate per iscritto (le piu' recenti)
EVENTS_DOWN = [False]  # gli eventi Brevo non rispondono: in questo giro non si riprova (22 attese da 60 s = invio perso)
EVENTS_PAUSE = 0.6    # secondi fra due letture degli eventi
EVENTS_LIMIT = 100    # una pagina piena può omettere l'avviso cercato
EVENTS_WAIT_S = 65    # oltre 5 letture al minuto Brevo risponde 429 e dice quanto aspettare: mai più di così
OUTCOMES = [None]     # messageId -> eventi degli ultimi giorni: una lettura per giro, non una per e-mail
OUTCOMES_LIMIT = 2500  # il massimo di una pagina
OUTCOMES_PAGES = 4
OUTCOMES_DAYS = 30
WAITING = [None]      # giorno della più vecchia e-mail ancora in attesa: la lettura parte da lì
SOFT = {}             # iscritto -> sue e-mail respinte per ora negli ultimi giorni
TALLY = {}            # che fine hanno fatto le e-mail in attesa, per il registro
EVENT_GRACE = 3600    # attesa minima prima di escludere un invio
EVENT_SKEW = 120      # scarto ammesso fra i due orologi, in secondi
DOUBT_DAYS = 2        # dopo due giorni di incertezza avvisare il proprietario
PROBLEMS: list = []  # (chiave, titolo, dettaglio) raccolti nel giro; notify_owner() li manda al proprietario
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PID = re.compile(r"^[A-Za-z0-9-]{1,80}$")
_H1 = re.compile(r'<h1 class="rec"[^>]*>(.*?)</h1>', re.S)   # il titolo di una pagina bando (genera.rec_h1)
_PUBLISHED = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2} (pubblicato: |nessun cambiamento)")  # non "NON pubblicato"


def mask(email: str) -> str:
    """Le righe di log sopravvivono a ogni disiscrizione: niente indirizzi interi."""
    local, _, dom = (email or "").partition("@")
    if not dom:
        return "***"
    name, _, tld = dom.rpartition(".")
    return f"{local[:1]}***@{name[:1]}***.{tld}" if name else f"{local[:1]}***@***"


def say(msg: str, echo: bool = True) -> None:
    """Nel log; e su stdout, la cui ultima riga aggiorna.py copia in aggiorna.log (echo=False: solo nel log)."""
    line = f"[{datetime.datetime.now():%Y-%m-%d %H:%M}] {msg}"
    if echo:
        print(line)
    with LOG.open("a") as f:
        f.write(line + "\n")


def problem(key: str, title: str, detail: str = "") -> None:
    """Un problema da far sapere al proprietario, non solo al log. Chiavi con ":" (un contatto) tornano ogni 7
    giorni, le altre ogni giorno finche' il problema resta."""
    if all(k != key for k, _t, _d in PROBLEMS):
        PROBLEMS.append((key, title, detail))


def ckey(prefix: str, email: str) -> str:
    """La chiave di allarme di un contatto: un'impronta breve, non mask() (m***@g***.com e' mezza lista)."""
    return prefix + ":" + hashlib.sha256(email.encode("utf-8", "replace")).hexdigest()[:10]


def nightly_running() -> bool:
    """aggiorna.py (il giro notturno o il recupero) sta girando, e non e' lui ad aver lanciato questo invio? Allora i
    dati non aggiornati non sono (ancora) un problema: il 29.11.2026 e' partito alle 10:04 e ha pubblicato alle 12:55.
    Come ~/bin/catchup_jobs.sh: pgrep sul percorso. Nel dubbio: no."""
    try:
        r = subprocess.run(["/usr/bin/pgrep", "-f", "auftragsregister/aggiorna.py"], capture_output=True,
                           text=True, timeout=10)
    except Exception:
        return False
    pids = {int(x) for x in r.stdout.split() if x.isdigit()}
    return bool(pids - {os.getppid(), os.getpid()})


def ora_ch() -> datetime.datetime:
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Europe/Zurich"))
    except Exception:          # il Mac e' a Zurigo
        return datetime.datetime.now()


def check_nightly(today: str) -> None:
    """I segnali del nightly di oggi: righe ATTENZIONE / ERRORE / NON pubblicato in aggiorna.log dopo l'ultima
    pubblicazione riuscita di oggi (un intoppo gia' recuperato dal giro di recupero non conta) e, dalle 12, una
    giornata non chiusa (ultimo_ok.txt non e' di oggi: download Apify fallito o nightly non finito)."""
    bad = []
    try:
        for l in NIGHTLY_LOG.read_text(errors="replace").splitlines():
            if not l.startswith(today):
                continue
            if _PUBLISHED.match(l):       # "AAAA-MM-GG HH:MM pubblicato: ..." / "... nessun cambiamento ..."
                bad = []
            elif "avvisi" in l:            # l'esito di questo programma: lo segnala lui stesso ("errore")
                continue
            elif "ATTENZIONE" in l or "ERRORE" in l or "NON pubblicato" in l:
                bad.append(l.strip())
    except OSError:
        pass
    if bad:
        problem("nightly", "il giro notturno di oggi ha dato errori",
                "Da aggiorna.log:\n" + "\n".join(l[:240] for l in bad[-4:]))
    if ora_ch().hour >= ALARM_HOUR and not nightly_running():
        try:
            ok = OK_FILE.read_text(errors="replace").strip()[:10]
        except OSError:
            ok = "mai"
        if ok != today:
            problem("incompleto", "il giro notturno di oggi non è finito",
                    f"dati/ultimo_ok.txt dice «{ok}»: un download da Apify non è riuscito, oppure il giro notturno non "
                    "è arrivato in fondo. Le cause stanno in ~/auftragsregister/launchd.log e aggiorna.log.")


def notify_owner() -> None:
    """L'allarme al proprietario (3.12.2026): UNA e-mail per giro, solo con i problemi nuovi (lo stesso problema al
    massimo una volta al giorno, quello di un contatto ogni 7 giorni). Senza ~/.avvisi_proprietario resta tutto
    nel log come prima. Non ferma mai gli avvisi: ogni errore qui finisce nel log e basta."""
    if not PROBLEMS:
        return
    try:
        owner = OWNER_FILE.read_text().strip() if OWNER_FILE.exists() else ""
        if "@" not in owner or not KEYFILE.exists():
            return
        today = oggi_ch()
        with ALARM.with_suffix(".lock").open("w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            try:
                memo = json.loads(ALARM.read_text()) if ALARM.exists() else {}
            except (ValueError, OSError):
                memo = {}
            memo = memo if isinstance(memo, dict) else {}
            fresh = []
            for key, title, detail in PROBLEMS:
                last = str(memo.get(key) or "")
                if _DAY.match(last) and day(last, QUIET.get(key.split(":")[0], 1) if ":" in key else 1) > today:
                    continue
                fresh.append((key, title, detail))
            if not fresh:
                return
            subject = f"Allarme avvisi bandi: {fresh[0][1]}" + (f" (+{len(fresh) - 1})" if len(fresh) > 1 else "")
            items = [(f"{i}. {t[:1].upper()}{t[1:]}.", d) for i, (_k, t, d) in enumerate(fresh, 1)]
            foot = ("Log: ~/auftragsregister/launchd.log, aggiorna.log e avvisi/avvisi.log. "
                    "Lo stesso problema ti arriva al massimo una volta al giorno.")
            text = "Avvisi bandi di auftragsregister.ch: qualcosa non va.\n\n" + "\n\n".join(
                t + ("\n" + d if d else "") for t, d in items) + "\n\n" + foot
            body = ('<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;'
                    'line-height:1.5;color:#1b1b1b;max-width:560px">'
                    "<p><b>Avvisi bandi di auftragsregister.ch: qualcosa non va.</b></p>"
                    + "".join(f"<p><b>{_html.escape(t)}</b>"
                              + (f"<br>{_html.escape(d).replace(chr(10), '<br>')}" if d else "") + "</p>"
                              for t, d in items)
                    + f'<p style="color:#777;font-size:13px">{_html.escape(foot)}</p></div>')
            api("POST", "/smtp/email", {"sender": {"name": "Allarme avvisi", "email": SENDER["email"]},
                                        "to": [{"email": owner, "contactPixelTrackingConsent": False}],
                                        "subject": subject, "textContent": text, "htmlContent": body})
            for key, _t, _d in fresh:
                memo[key] = today
            memo = {k: v for k, v in memo.items() if isinstance(v, str) and _DAY.match(v) and day(v, 366) > today}
            tmp = ALARM.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(memo, indent=1, sort_keys=True))
            os.replace(tmp, ALARM)
        say("allarme inviato al proprietario: " + ", ".join(k.split(":")[0] for k, _t, _d in fresh), echo=False)
    except Exception as e:
        say(f"ATTENZIONE allarme al proprietario non inviato: {type(e).__name__}", echo=False)


def api(method: str, path: str, body=None, timeout: int = 60):
    key = KEYFILE.read_text().strip()
    req = urllib.request.Request("https://api.brevo.com/v3" + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"api-key": key, "Content-Type": "application/json", "Accept": "application/json", "User-Agent": "auftragsregister-avvisi/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode() or "{}")

LIST_ID = 3   # lista Brevo "Avvisi bandi" (solo chi ha confermato il double opt-in ci entra)


def contacts() -> list:
    """Tutti i contatti della lista avvisi, compresi quelli in blacklist (li smista main())."""
    out, offset = [], 0
    while True:
        d = api("GET", f"/contacts/lists/{LIST_ID}/contacts?limit=500&offset={offset}")
        page = d.get("contacts", []) or []
        out += page
        if len(page) < 500:
            return out
        offset += 500


_EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


def blocked() -> dict:
    """email -> (blockedAt, motivo) degli indirizzi che Brevo blocca per le e-mail transazionali.

    Il link {{ unsubscribe }} dei nostri avvisi finisce QUI (motivo unsubscribedViaEmail): di norma non
    toglie il contatto dalla lista 3 e non imposta emailBlacklisted, quindi senza questo controllo il
    mittente teneva i dati di chi se n'era andato e continuava a provare a scrivergli. Qui finiscono anche
    rimbalzi definitivi e segnalazioni di spam.
    """
    out, offset = {}, 0
    snd = urllib.parse.quote(SENDER["email"], safe="")
    while True:
        d = api("GET", f"/smtp/blockedContacts?limit=100&offset={offset}&senders={snd}")
        page = d.get("contacts", []) or []
        for c in page:
            e = (c.get("email") or "").strip().lower()
            if not e or (c.get("senderEmail") or SENDER["email"]).lower() != SENDER["email"]:
                continue
            row = (str(c.get("blockedAt") or ""), str((c.get("reason") or {}).get("code") or ""))
            old = out.get(e)
            if old is None or (when(row[0]) or _EPOCH) > (when(old[0]) or _EPOCH):
                out[e] = row
        if len(page) < 100:
            return out
        offset += 100


def when(ts):
    """Un timestamp di Brevo come datetime con fuso, oppure None."""
    t = str(ts or "").strip().replace("Z", "+00:00")
    if not t:
        return None
    t = re.sub(r"\.(\d+)", lambda m: "." + (m.group(1) + "000000")[:6], t)  # 3.9 vuole 6 cifre
    try:
        d = datetime.datetime.fromisoformat(t)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)


def leave(email: str) -> bool:
    """Chi se n'e' andato: fuori dalla lista 3 e scelte svuotate. Il contatto e il blocco restano a Brevo,
    che serve proprio a garantire che non riceva piu' nulla (cancellarlo farebbe perdere il blocco)."""
    try:
        api("PUT", "/contacts/" + urllib.parse.quote(email, safe=""),
            {"unlinkListIds": [LIST_ID], "attributes": {"KANTON": "", "BRANCHE": "", "SPRACHE": ""}})
        return True
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return True
        say(f"ATTENZIONE uscita dalla lista di {mask(email)} fallita: HTTP {e.code}")
    except (urllib.error.URLError, OSError) as e:
        say(f"ATTENZIONE uscita dalla lista di {mask(email)} fallita: {type(e).__name__}")
    problem(ckey("uscita", email), f"non sono riuscito a togliere {mask(email)} dalla lista",
            "Si è disiscritto ma è ancora nella lista 3 di Brevo. Ci riprovo al prossimo giro.")
    return False


WILDCARD = {"ALLE", "ALL", "TOUS", "TUTTI", "*", ""}


def _picks(raw, trim: int = 0) -> set:
    """Chosen values, upper case, with the wildcard recognised BEFORE any trimming.

    The sector list used to be built as x.strip()[:2], which turned the wildcard "ALLE"
    into "AL": the test for "ALLE" could then never be true, so every contact who left
    the sectors unchosen — the default on the form — matched nothing and would have got
    no e-mail, ever. Found 22.09.2026, before anyone but the test address had signed up.
    """
    out = set()
    for part in str(raw or "ALLE").split(","):
        v = part.strip().upper()
        if not v:
            continue
        out.add(v if v in WILDCARD else (v[:trim] if trim else v))
    return out or {"ALLE"}


def matches(kantone_scelti: set, branche_scelte: set, tender: dict) -> bool:
    """Pura: il bando corrisponde alle scelte? Cantone: uno qualsiasi dei cantoni sotto cui il sito elenca il
    bando (kantone.cantons_of: indirizzo dell'ordine + cantoni dei lotti, altrimenti la sede del committente),
    cosi' l'e-mail e le liste del sito usano lo stesso insieme (passo 3a, 14.10.2026: un bando con i lotti in
    GE, NE, VD e VS arrivava solo a chi aveva scelto VD, il cantone della sede). Settori: divisione CPV e, per i lavori, anche 45."""
    ok_k = bool(kantone_scelti & WILDCARD) or bool(set(cantons_of(tender)[0]) & kantone_scelti)
    ok_b = bool(branche_scelte & WILDCARD) or str(tender.get("cpvCode") or "")[:2] in branche_scelte
    ok_b = ok_b or ("45" in branche_scelte and tender.get("orderType") == "construction")
    return ok_k and ok_b


def wants(contact: dict, tender: dict) -> bool:
    a = contact.get("attributes", {}) or {}
    return matches(_picks(a.get("KANTON")), _picks(a.get("BRANCHE"), trim=2), tender)

def lang_of(contact: dict) -> str:
    l = str((contact.get("attributes", {}) or {}).get("SPRACHE") or "de").lower()[:2]
    return l if l in ("de", "fr", "it", "en") else "de"


def order(rows: list) -> list:
    """Ordine interno a ogni gruppo: prima i piu' urgenti, cioe' la Eingabefrist piu' vicina (giorno, poi ora;
    senza scadenza in fondo), a parita' di scadenza i piu' nuovi. Le schede sono le prime MAX_PER_MAIL."""
    def frist(t):
        raw = str(t.get("offerDeadline") or "").strip()
        d = mail_v3.iso_day(raw)        # anche 15.12.2026, che come stringa finiva prima di ogni data ISO
        return (d or "9999-12-31", raw[11:16] if d and raw[10:11] == "T" else "")
    return sorted(sorted(rows, key=pub_day, reverse=True), key=frist)


def page_title(t: dict, lang: str):
    """Il titolo che la pagina del bando mostra in questa lingua (3.12.2026): genera.de_lang prende la traduzione di
    simap quando e' sana (non incollata su piu' lotti, non tagliata, non un modello vuoto), altrimenti il testo
    pubblicato. L'e-mail usava sempre il testo pubblicato: dal 24.11 al 2.12 62 bandi su 237 mandati agli iscritti
    francofoni avevano il titolo francese sul sito e tedesco nell'e-mail. Nessuna pagina o nessun titolo: None."""
    pid = str(t.get("projectId") or "")
    if not _PID.match(pid):
        return None
    try:
        m = _H1.search((DOCS / lang / "auftrag" / pid / "index.html").read_text(errors="replace"))
    except OSError:
        return None
    if not m:
        return None
    text = _html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).replace("\u00ad", "")
    text = re.sub(r"\s+", " ", text).strip()
    return text or None


def localized(rows: list, lang: str) -> list:
    """Copie dei bandi col titolo della pagina del sito in quella lingua (le righe originali non si toccano)."""
    out = []
    for t in rows:
        title = page_title(t, lang)
        out.append({**t, "title": title} if title and title != t.get("title") else t)
    return out


def message(email: str, contact: dict, lang: str, rows: list, since: str, today: str, *,
            window_start=None) -> dict:
    """L'UNICA e-mail del giorno per un iscritto, pronta per Brevo: modello v3 (mail_v3.py), i primi MAX_PER_MAIL
    bandi per gruppo e urgenza come schede, gli altri contati in una riga col pulsante verso la lista del sito.
    Mai divisa: se 40 schede portassero l'HTML oltre i 100 KB (titoli lunghissimi) ne mostra meno e conta il
    resto.
    Pura: non invia nulla, non tocca lo stato."""
    return prepare(email, contact, lang, rows, since, today, window_start=window_start)[0]


def prepare(email, contact, lang, rows, since, today, cutoff=None, *, window_start=None):
    """La busta, i nuovi (compreso il +N) e le sole rettifiche effettivamente mostrate."""
    news, changes = [], []
    for t in rows:
        if isinstance(t.get("_change"), rettifiche.Change):
            changes.append(t)
        else:
            news.append(t)
    changes.sort(key=rettifiche.priority)
    rows = mail_v3.grouped(order(news), mail_v3.iso_day(since if cutoff is None else cutoff))
    rows = localized(rows[:MAX_PER_MAIL], lang) + rows[MAX_PER_MAIL:]   # le schede: titolo come sul sito
    changes = localized(changes[:MAX_PER_MAIL], lang)
    args = (lang, rows, since, contact, today)
    n = mail_v3.fit(*args, cap=MAX_PER_MAIL, changes=changes, cutoff=cutoff, window_start=window_start)
    changes = changes[:n]
    subject, body = mail_v3.render(*args, cap=n, changes=changes, cutoff=cutoff, window_start=window_start)
    if changes and not mail_v3.fits(body):
        raise ValueError("rettifica oltre il limite dell'e-mail")
    payload = {"sender": SENDER, "to": [{"email": email, "contactPixelTrackingConsent": False}],
               "subject": subject, "htmlContent": body,
               "textContent": mail_v3.render_text(*args, cap=n, changes=changes, cutoff=cutoff, window_start=window_start)}
    return payload, news, changes


def pub_day(t) -> str:
    d = str((t or {}).get("publicationDate") or "")[:10]
    return d if _DAY.match(d) else ""


def keys_of(t: dict) -> list:
    """Le identita' di un bando: la pubblicazione e il progetto (una rettifica ha un nuovo id pubblicazione)."""
    ks = []
    if t.get("publicationId"):
        ks.append(str(t["publicationId"]))
    if t.get("projectId"):
        ks.append("P:" + str(t["projectId"]))
    return ks


def expired(t: dict, today: str) -> bool:
    raw = str(t.get("offerDeadline") or "").strip()
    d = raw[:10]
    if not _DAY.match(d):
        m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})", raw)   # 15.12.2026
        if not m:
            return False          # scadenza illeggibile: meglio annunciarlo che perderlo
        d = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}"
    return d < today


def has_page(pid, lang: str) -> bool:
    pid = str(pid or "")
    return bool(_PID.match(pid)) and (DOCS / lang / "auftrag" / pid / "index.html").exists()


def day(iso: str, delta: int = 0) -> str:
    return (datetime.date.fromisoformat(iso) + datetime.timedelta(days=delta)).isoformat()


def oggi_ch() -> str:
    """Il giorno di "una e-mail al giorno": la data in Svizzera, anche se il Mac fosse su un altro fuso."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Europe/Zurich")).date().isoformat()
    except Exception:          # niente banca dati dei fusi: la data locale (il Mac e' a Zurigo)
        return datetime.date.today().isoformat()


def contact_state(raw, hw: str) -> dict:
    """Lo stato di un contatto, anche dal vecchio formato (una data) o da una voce rovinata. "mailed" (il giorno
    svizzero dell'ultima e-mail) manca negli stati di prima del 21.10.2026 o e' rovinato: None, nessuna e-mail oggi."""
    try:
        if isinstance(raw, dict) and raw.get("floor"):
            floor = str(raw["floor"])[:10]; day(floor)
            sent = raw.get("sent") if isinstance(raw.get("sent"), dict) else {}
            sent = {str(k): str(v)[:10] for k, v in sent.items() if _DAY.match(str(v)[:10])}
            last = str(raw.get("last"))[:10] if raw.get("last") else None
            mailed = str(raw.get("mailed") or "")[:10]
            msgs = [m for m in raw.get("msgs") if valid_msg(m)] if isinstance(raw.get("msgs"), list) else []
            st = {"floor": floor, "last": last if last and _DAY.match(last) else None,
                  "sent": sent, "gone": raw.get("gone"), "mailed": mailed if _DAY.match(mailed) else None,
                  "msgs": msgs[-MSG_MAX:]}
            if isinstance(raw.get("open"), dict):
                st["open"] = {k: v for k, v in raw["open"].items()
                              if k in sent and k.startswith("P:") and isinstance(v, dict)
                              and isinstance(v.get("number"), str)
                              and isinstance(v.get("day"), str) and len(v["day"]) == 10
                              and rettifiche.deadline(v["day"]) == v["day"]
                              and isinstance(v.get("due"), str) and len(v["due"]) in (0, 10)
                              and rettifiche.deadline(v["due"]) == v["due"]}
            if "watch" in raw:
                st["watch"] = raw["watch"]
                rettifiche.prune(st)
            for field in ("pending", "retry"):
                if isinstance(raw.get(field), dict) and raw[field]:
                    st[field] = raw[field]
            return st
        if isinstance(raw, str) and _DAY.match(raw[:10]):
            d = day(raw[:10], -1)   # il vecchio formato salvava "oggi" su dati di ieri
            return {"floor": d, "last": d, "sent": {}, "gone": None, "mailed": None, "msgs": []}
    except (ValueError, TypeError):
        pass
    return {"floor": hw, "last": None, "sent": {}, "gone": None, "mailed": None, "msgs": []}   # nuovo: dal giorno piu' recente


def valid_msg(m) -> bool:
    """Un'e-mail in attesa di esito ben formata: {"id", "day" (data vera), "keys" (lista)}."""
    if not isinstance(m, dict) or not m.get("id") or not isinstance(m.get("keys"), list):
        return False
    d = str(m.get("day") or "")
    if not _DAY.fullmatch(d):
        return False
    try:
        datetime.date.fromisoformat(d)
    except ValueError:
        return False
    return True


def events(empty=None, **filters):
    """None se Brevo non risponde o gli eventi sono illeggibili. Senza eventi Brevo risponde {}: chi lo accetta passa
    empty=[], per gli altri resta illeggibile (reconcile rispedirebbe un'e-mail già partita)."""
    if EVENTS_DOWN[0]:
        return None
    try:
        query = urllib.parse.urlencode({"limit": EVENTS_LIMIT, **filters})
        for last in (False, False, True):
            time.sleep(EVENTS_PAUSE)  # Brevo: 2 richieste al secondo
            try:
                rows = api("GET", "/smtp/statistics/events?" + query, timeout=20).get("events", empty)
                break
            except urllib.error.HTTPError as e:
                wait = str(e.headers.get("x-sib-ratelimit-reset") or "")
                if last or e.code != 429 or not wait.isdigit() or int(wait) > EVENTS_WAIT_S:
                    raise
                time.sleep(int(wait) + 1)
        if not isinstance(rows, list) or not all(isinstance(e, dict) and e.get("event") for e in rows):
            raise ValueError("eventi illeggibili")
        return rows
    except Exception as e:
        EVENTS_DOWN[0] = True
        say(f"ATTENZIONE eventi Brevo non leggibili ({type(e).__name__}): controllo al prossimo giro")
        return None


def outcomes(oggi: str):
    """Che fine hanno fatto le e-mail degli ultimi giorni, di tutti: messageId -> eventi. Una lettura sola per giro:
    chiedendo una e-mail alla volta, dopo la quinta Brevo non rispondeva più e nessun rifiuto veniva mai visto.
    None se Brevo non risponde o se non si leggono tutte."""
    if OUTCOMES[0] is None:
        seen, soft = {}, {}
        first = min(WAITING[0] or oggi, day(oggi, -MSG_KEEP_DAYS - 1))
        for page in range(OUTCOMES_PAGES):
            rows = events([], startDate=max(first, day(oggi, -OUTCOMES_DAYS)), endDate=oggi, limit=OUTCOMES_LIMIT,
                          offset=page * OUTCOMES_LIMIT)
            if rows is None:
                return None
            for e in rows:
                mid = str(e.get("messageId"))
                seen.setdefault(mid, set()).add(str(e["event"]))
                if e["event"] == "softBounces":
                    soft.setdefault(str(e.get("email")).strip().lower(), set()).add(mid)
            if len(rows) < OUTCOMES_LIMIT:
                break
        else:
            EVENTS_DOWN[0] = True
            say("ATTENZIONE troppe e-mail per leggerne gli esiti in un giro")
            return None
        OUTCOMES[0] = seen
        SOFT.clear(); SOFT.update({email: len(mids) for email, mids in soft.items()})
    return OUTCOMES[0]


def requeue(email: str, st: dict, oggi: str) -> int:
    """Le e-mail in attesa di esito di un iscritto (st["msgs"]), dal giorno dopo l'invio: respinta senza consegna ->
    i suoi bandi tornano non segnati e ripartono con l'e-mail seguente; consegnata -> dimenticata; nessuna notizia,
    o eventi illeggibili, per MSG_KEEP_DAYS -> dimenticata. Una lista, non solo l'ultima: un'e-mail ancora in
    tentativo il giorno dopo non viene coperta da quella nuova. Non solleva mai: un errore azzera la lista."""
    try:
        return _requeue(email, st, oggi)
    except Exception as e:
        say(f"ATTENZIONE controllo delle e-mail respinte per {mask(email)}: {type(e).__name__}")
        st["msgs"] = []
        return 0


def _requeue(email: str, st: dict, oggi: str) -> int:
    keep, back_n, whys = [], 0, set()
    for m in [m for m in (st.get("msgs") or []) if valid_msg(m)]:
        if m["day"] >= oggi:
            keep.append(m)
            continue
        old = day(m["day"], MSG_KEEP_DAYS) <= oggi
        known = outcomes(oggi)
        if known is None:
            if not old:
                keep.append(m)
            continue
        kinds = known.get(str(m["id"]), set())
        fate = "consegnate" if "delivered" in kinds else "respinte" if kinds & BOUNCED else "senza notizie"
        TALLY[fate] = TALLY.get(fate, 0) + 1
        if "delivered" in kinds:
            continue
        if kinds & BOUNCED:
            keys, restored = rettifiche.rollback(st, m)
            back = [k for k in keys if k in st["sent"]]
            for k in back:
                del st["sent"][k]
                st.get("open", {}).pop(k, None)
            if m["day"] == st.get("mailed") and (back or restored):
                # L'ultimo invio non è arrivato. Per il confronto risaliamo
                # all'ultimo avviso rimasto o, senza watch, alla pubblicazione
                # già annunciata più recente. Le chiavi P: avanzano anche per
                # rettifiche mai inviate. "mailed" resta il blocco giornaliero.
                dates = [d for k, d in st["sent"].items() if not k.startswith("P:")]
                dates.extend(v["mail"] for v in st.get("watch", {}).values() if v["mail"])
                st["last"] = max(dates, default=st["floor"])
            back_n += restored + (len([k for k in back if not k.startswith("P:")]) or len(back))
            whys |= kinds & BOUNCED
            continue
        if not old:
            keep.append(m)
    st["msgs"] = keep[-MSG_MAX:]
    if back_n:
        why = ", ".join(sorted(whys))
        say(f"e-mail a {mask(email)} respinta ({why}): {back_n} bandi di nuovo in coda")
        # Un rifiuto passeggero si ripara da solo con la prossima e-mail: il proprietario lo sa solo se si ripete.
        # L'indirizzo di prova del proprietario (inoltro ImprovMX) non fa allarme.
        if email != SENDER["email"] and (whys != {"softBounces"} or SOFT.get(email, 0) > 1):
            problem(ckey("respinta", email), f"un avviso a {mask(email)} è stato respinto",
                    f"Il suo server l'ha rifiutato ({why}). I bandi ancora aperti di quell'e-mail ripartono con "
                    "la prossima.")
    return back_n


def first_publication_day(st: dict, hw: str) -> str:
    """Primo giorno incluso sia nella selezione sia nella spiegazione dei recuperi."""
    return max(st["floor"], day(hw, -LOOKBACK_DAYS))


def remember(st, row, *, accepted=False):
    """Aggiorna il termine di conservazione, senza anticipare il confronto di watch.

    Ogni invio accettato dal cambio di regola mette il progetto in open.
    La sola lettura dei dati aggiorna la scadenza senza cambiare regime.
    La v14 elimina P: dopo 45 giorni dalla data in sent. Le diamo quindi la
    data che, sommati quei 45 giorni, porta alla fine del periodo dovuto.
    """
    key = "P:" + str(row["projectId"])
    sent = st["sent"]
    published = pub_day(row)
    old = st.get("open", {}).get(key)
    if not accepted and not old:
        sent[key] = max(sent[key], published)
        return
    if old:
        previous = dict(publicationNumber=old["number"], publicationDate=old["day"])
        if rettifiche.publication_order(row) < rettifiche.publication_order(previous):
            return
        published = max(old["day"], published)
    # Una lacuna non cancella il termine conosciuto. Una vera anticipazione
    # invece lo sostituisce, anche quando la rettifica non è ancora consegnata.
    known = old or st.get("watch", {}).get(key, {})
    due = rettifiche.deadline(row.get("offerDeadline"))[:10] or known.get("due", "")[:10]
    st.setdefault("open", {})[key] = dict(number=str(row.get("publicationNumber") or ""),
                                        day=published, due=due)
    base = day(due, DEADLINE_GRACE_DAYS - KEEP_SENT_DAYS) if due > published else published
    sent[key] = max(published, base)


def prune_sent(st, today):
    """Compiuti i 45 giorni resta solo chi è ancora entro il secondo giorno dopo la scadenza."""
    cutoff = day(today, -KEEP_SENT_DAYS)
    grace = day(today, -DEADLINE_GRACE_DAYS)
    active = st.get("open", {})
    for key, published in list(st["sent"].items()):
        if key in active:
            published = active[key]["day"]
            if active[key]["due"] >= grace:
                continue
        if published <= cutoff:
            del st["sent"][key]
            active.pop(key, None)
    rettifiche.prune(st)
    # Un contatto trattenuto non passa da requeue. Nemmeno una vecchia
    # ricevuta in attesa deve conservare i riferimenti ormai cancellati.
    messages = st["msgs"]
    if "pending" in st:
        pending = st["pending"]
        msg, undo = pending["msg"], pending["undo"]
        messages = messages + [msg]
        for field in ("sent", "open"):
            if field in undo:
                undo[field] = {k: v for k, v in undo[field].items() if k in st["sent"]}
        if "before" in msg:
            msg["before"] = {k: v for k, v in msg["before"].items() if k in st["sent"]}
    for msg in messages:
        msg["keys"] = [k for k in msg["keys"] if isinstance(k, str) and k in st["sent"]]
    st["msgs"] = [m for m in st["msgs"] if m["keys"] or m.get("before")]
    prune_retry(st, cutoff)


def prune_retry(st, cutoff=""):
    if "retry" in st:
        st["retry"] = {k: d for k, d in st["retry"].items()
                       if d > cutoff and ("pending" in st or k not in st["sent"])}
        if not st["retry"]:
            del st["retry"]


def missing_works(contact, st, today, rows_all):
    """Solo il primo invio accettato dal passaggio chiude il recupero, non un giro a vuoto."""
    if not (st["floor"] < RICORDA_DAL <= today) or (st.get("mailed") or "") >= RICORDA_DAL:
        return
    _, sectors = mail_v3.selection(contact)  # lista vuota per «tutti», anche insieme a 45
    if not sectors or "45" not in sectors:
        return
    modified = when(contact.get("modifiedAt") or contact.get("createdAt"))
    if modified and modified.astimezone(rettifiche.ZURICH).date().isoformat() >= RICORDA_DAL:
        return
    # Scegliere la versione corrente prima di controllare data e settore.
    latest = rettifiche.latest_tenders(t for t in rows_all if st["floor"] <= pub_day(t) <= today)
    for pid, t in latest.items():
        if (pub_day(t) < RICORDA_DAL and t.get("pubType", "tender") == "tender"
                and t.get("cpvCode") and mail_v3._works_only(t, sectors)):
            due = rettifiche.deadline(t.get("offerDeadline"))
            if due and not mail_v3._passed(due, today):
                yield pid, t


def select(contact: dict, rows_all: list, st: dict, hw: str, today: str, lang: str, *, before_prune=()) -> list:
    floor = first_publication_day(st, hw)
    out, seen = [], set()
    # Una rettifica può cambiare termine, condizioni o cantone. Non ripescare
    # la versione precedente se la corrente è scaduta o non supera i filtri.
    # Con un archivio fermo da settimane non riproporre ciò che abbiamo
    # dovuto cancellare nel frattempo, anche se il bando è ancora aperto.
    oldest = day(today, -KEEP_SENT_DAYS)
    # Un invio non accettato può essere stato preparato proprio al giorno 14.
    # Conserva la coda già scelta senza ampliare la finestra per le altre gare.
    retry = st.get("retry", {})

    def eligible(t):
        published = pub_day(t)
        if not oldest < published <= today:
            return False
        if published >= floor:
            return True
        return bool(retry) and retry.get("P:" + str(t.get("projectId")), floor) <= published

    current = rettifiche.latest_tenders(t for t in rows_all if eligible(t))
    for pid, t in missing_works(contact, st, today, rows_all):
        if pid not in current and not any(k in before_prune for k in keys_of(t)):
            current[pid] = t
    for t in current.values():
        ks = keys_of(t)
        if (not ks or any(k in st["sent"] or k in seen for k in ks)
                or expired(t, today) or not has_page(t.get("projectId"), lang) or not wants(contact, t)
                or rettifiche.abandonment(t, today) or rettifiche.suspension(t)):
            continue
        seen.update(ks); out.append(t)
    out.sort(key=lambda x: (str(x.get("offerDeadline") or "9999"), pub_day(x)))
    if RETTIFICHE_ATTIVE:
        # Per i già avvisati conta il progetto, anche oltre i 14 giorni e
        # indipendentemente da cantone e settore della nuova pubblicazione.
        known = rettifiche.latest_tenders(
            t for t in rows_all if t.get("projectId") and "P:" + str(t["projectId"]) in st["sent"]
            and "" < pub_day(t) <= today)
        for t in known.values():
            if t.get("pubType", "tender") != "tender" or not t.get("publicationId"):
                continue
            if rettifiche.abandonment(t, today):
                continue
            update = rettifiche.consider(st, t, today)
            if update and has_page(t["projectId"], lang):
                out.append(update)
    return out


def load_state() -> dict:
    if not STATE.exists():
        return {}
    try:
        s = json.loads(STATE.read_text())
        if isinstance(s, dict):
            return s
        raise ValueError("non e' un dizionario")
    except (ValueError, OSError) as e:
        # uno stato rovinato non deve zittire gli avvisi per sempre, ne' restare in giro con indirizzi dentro
        STATE.unlink()
        say(f"ATTENZIONE stato illeggibile ({type(e).__name__}): cancellato, si riparte da zero")
        return {}


def save_state(state: dict) -> None:
    tmp = STATE.with_suffix(".json.tmp")
    try:
        with tmp.open("w") as f:
            f.write(json.dumps(state, indent=1, sort_keys=True))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, STATE)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def live(url: str, timeout: float = 20) -> bool:
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "auftragsregister-avvisi/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def wait_live(plan: list) -> bool:
    """Aspetta che GitHub Pages serva tutte le pagine da inviare (deploy 1-3 minuti). La piu' recente non basta:
    una rettifica porta la data di oggi ma la sua pagina c'era gia', e le gare nuove slittavano a domani.
    Se allo scadere ne manca qualcuna si parte lo stesso, purche' ci sia la piu' recente."""
    rows = sorted({(pub_day(t), lang, str(t.get("projectId"))) for _e, _c, _s, lang, rs in plan for t in rs},
                  reverse=True)
    if not rows:
        return True
    newest, missing = rows[0], rows
    deadline = time.time() + LIVE_WAIT_S
    while True:
        still = []
        for r in missing:
            url, left = f"{SITE}/{r[1]}/auftrag/{r[2]}/", deadline - time.time()
            if left > 1 and live(url, min(20, left)):
                SEEN_LIVE.add(url)
            else:
                still.append(r)
        missing = still
        if not missing:
            return True
        if time.time() + 20 >= deadline:
            return newest not in missing
        time.sleep(20)


def only_live(plan: list) -> list:
    """Una passata su ogni pagina da linkare: una riga la cui pagina non e' ancora online resta non
    inviata e non segnata, e parte al giro successivo (un bando indicizzato tardi e' in un altro deploy).
    Le pagine già viste da wait_live non si richiedono; le altre hanno un minuto in tutto."""
    ok = {url: True for url in SEEN_LIVE}
    deadline = time.time() + LAST_LOOK_S
    out = []
    for email, c, st, lang, rows in plan:
        keep = []
        for t in rows:
            url = f"{SITE}/{lang}/auftrag/{t.get('projectId')}/"
            if url not in ok:
                left = deadline - time.time()
                ok[url] = left > 1 and live(url, min(20, left))
            if ok[url]:
                keep.append(t)
        out.append((email, c, st, lang, keep))
    return out


def reserve(st, news, changes, hw, oggi, subject):
    """La v30 vede già lo stato di un invio riuscito. Per annullarlo bastano
    le chiavi nuove e i valori sostituiti dalle sole rettifiche mostrate."""
    out = dict(st, sent=st["sent"].copy(), last=hw, mailed=oggi)
    if "open" in st:
        out["open"] = st["open"].copy()
    msg = {"day": oggi, "keys": [k for t in news for k in keys_of(t)]}
    for t in news:  # anche i bandi contati nel +N
        for k in keys_of(t):
            out["sent"][k] = pub_day(t)
    if oggi >= RICORDA_DAL:
        for t in news + changes:
            if t.get("projectId"):
                remember(out, t, accepted=True)
    if RETTIFICHE_ATTIVE:
        watch = st.get("watch", {}).copy()
        for t in news:
            watch["P:" + str(t["projectId"])] = rettifiche.snapshot(t, oggi)[0]
        for t in changes:
            key = "P:" + str(t["projectId"])
            msg.setdefault("before", {})[key] = t["_change"].before
            watch[key] = dict(t["_change"].current, mail=oggi)
        if watch:
            out["watch"] = watch
    undo = {"last": st["last"], "mailed": st.get("mailed")}
    for field in ("sent", "open"):
        if field in st:
            undo[field] = {k: st[field][k] for k in msg.get("before", {}) if k in st[field]}
    out["pending"] = dict(subject=subject, at=ora_ch().timestamp(), msg=msg, undo=undo)
    return out


def release(st, pending):
    """Prima della selezione ordinaria sui dati aggiornati, annulla la prenotazione."""
    undo, msg = pending["undo"], pending["msg"]
    floor = first_publication_day(st, st["last"])
    st.update(last=undo["last"], mailed=undo["mailed"])
    for key in msg["keys"]:
        if key.startswith("P:") and key in st["sent"]:
            opened = st.get("open", {}).get(key)
            published = opened["day"] if opened else st["sent"][key]
            if published >= floor:  # per i lavori più vecchi decide ancora missing_works
                st.setdefault("retry", {})[key] = published
    if "watch" in st:
        undo["watch"] = msg.get("before", {})
    for field in ("sent", "watch", "open"):
        if field not in undo:
            st.pop(field, None)
            continue
        table = st.setdefault(field, {})
        for key in msg["keys"] + list(msg.get("before", {})):
            table.pop(key, None)
        table.update(undo[field])
    del st["pending"]


def confirm(st, mid):
    msg = st.pop("pending")["msg"]
    prune_retry(st)
    st["msgs"] = (st["msgs"] + [dict(msg, id=str(mid))])[-MSG_MAX:]


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def request_events(email, days, cache):
    """Una lettura per persona nel giro. Una pagina incompleta non prova un'assenza."""
    if email not in cache:
        rows = events(email=email, event="requests", days=days)
        complete = rows is not None and len(rows) < EVENTS_LIMIT
        found = []
        for row in rows or []:
            stamp = str(row.get("date") or "").strip()
            # Python 3.9 accetta +01:00 ma non +0100. Non supporre un fuso se manca.
            stamp = re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", stamp)
            instant = when(stamp) if re.search(r"[T ]\d\d:\d\d.*(Z|[+-]\d\d:\d\d)$", stamp) else None
            subject, mid = row.get("subject"), row.get("messageId")
            if (row.get("event") != "requests" or str(row.get("email")).strip().lower() != email
                    or not instant or not isinstance(subject, str) or not subject
                    or not isinstance(mid, str) or not mid.strip()):
                complete = False
                continue
            found.append((instant, subject, mid))
        cache[email] = found, complete
    return cache[email]


def reconcile(active, work, today):
    """Prima cerca le conferme, poi verifica le assenze con un altro avviso del giorno."""
    # Una prenotazione della v31 non contiene l'oggetto. Resta sospesa e conta nell'allarme.
    pending = {email: work[email]["pending"] for email, _ in active
               if work[email].get("pending", {}).get("subject")}
    if not pending:
        return
    first = min(item["msg"]["day"] for item in pending.values())
    age = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(first)).days
    days = max(5, age + 2)
    cache, absent = {}, {}
    for email, item in pending.items():
        rows, complete = request_events(email, days, cache)
        for instant, subject, mid in rows:
            if subject == item["subject"] and instant.timestamp() >= item["at"] - EVENT_SKEW:
                confirm(work[email], mid)
                break
        else:
            if complete and ora_ch().timestamp() - item["at"] >= EVENT_GRACE:
                absent[email] = item

    people = {fingerprint(email): email for email, _ in active}
    for email, item in absent.items():
        for key, (at, expected) in item.get("peers", {}).items():
            if EVENTS_DOWN[0]:
                return
            other = people.get(key)
            if not other or other == email:
                continue
            rows, _ = request_events(other, days, cache)
            if any(instant.timestamp() >= at - EVENT_SKEW and fingerprint(subject) == expected
                   and instant.astimezone(rettifiche.ZURICH).date().isoformat() == item["msg"]["day"]
                   for instant, subject, _ in rows):
                release(work[email], item)
                break


def report_pending(work, today):
    dates = [st["pending"]["msg"]["day"] for st in work.values()
             if isinstance(st, dict) and st.get("pending")]
    if dates:
        first = min(dates)
        detail = f"{len(dates)} e-mail in dubbio. Primo invio in dubbio del {first}."
        say("ATTENZIONE " + detail)
        if day(first, DOUBT_DAYS) <= today:
            problem("incerti", "avvisi in attesa di conferma da Brevo",
                    detail + " Gli invii interessati restano sospesi. Controlla gli eventi transazionali di Brevo.")


def deliver(plan: list, work: dict, hw: str, today: str, oggi: str, previous=None) -> tuple:
    """L'invio: per ogni iscritto UNA e-mail al giorno (oggi = giorno svizzero, oggi_ch()), mai di piu'. Chi l'ha gia'
    ricevuta oggi (secondo giro, pagine arrivate tardi, nightly rilanciato) aspetta: nulla segnato, "last" fermo
    all'ultima e-mail, e domani i suoi bandi partono insieme ai nuovi (al massimo 40 schede piu' "+ N").
    Ritorna (inviati, senza novita', errori, rinviati a domani)."""
    sent = skipped = failed = later = 0
    # Solo le prenotazioni in dubbio conservano le impronte degli altri avvisi.
    # Il primo del giro vale anche per l'ultimo. Un giro precedente non vale mai.
    earlier = {}
    waiting = [st["pending"] for st in work.values() if isinstance(st, dict)
               and st.get("pending", {}).get("subject") and st["pending"]["msg"]["day"] == oggi]
    for email, c, st, lang, rows in plan:
        try:
            if rows and st.get("mailed") == oggi:
                later += 1
            else:
                if rows:
                    # "last" avanza anche nei giri senza e-mail. "mailed" può
                    # invece cadere in un giorno senza pubblicazioni. Non
                    # andare oltre i dati disponibili, né inventare un primo avviso.
                    mailed = st.get("mailed") or ""
                    cutoff = min(mailed, st["last"] or mailed)
                    since = (previous or {}).get(email, st["last"]) or day(st["floor"], -1)
                    payload, news, changes = prepare(
                        email, c, lang, rows, since, today, cutoff, window_start=first_publication_day(st, hw))
                    reserved = reserve(st, news, changes, hw, oggi, payload["subject"])
                    item = reserved["pending"]
                    item["peers"] = earlier.copy()
                    key = fingerprint(email)
                    candidate = (item["at"], fingerprint(item["subject"]))
                    for other in waiting:
                        other.setdefault("peers", {})[key] = candidate
                    # La v30 legge le gare come inviate anche se ci fermiamo subito dopo il POST.
                    save_state({**work, email: reserved})
                    work[email] = reserved
                    earlier[key] = candidate
                    waiting.append(item)
                    try:
                        result = api("POST", "/smtp/email", payload)
                    except urllib.error.HTTPError as exc:
                        if exc.code in (408, 429, 502, 503, 504):
                            continue  # risposta incerta, nessun secondo tentativo
                        del earlier[key]
                        waiting.pop()
                        for other in waiting:
                            del other["peers"][key]
                        work[email] = st
                        save_state(work)
                        raise
                    except (OSError, http.client.HTTPException, ValueError):
                        continue  # risposta persa: niente secondo POST
                    if not isinstance(result, dict) or not result.get("messageId"):
                        continue  # risposta incompleta: recuperare l'id dagli eventi
                    confirm(reserved, result["messageId"])
                    waiting.pop()
                    save_state(work)
                    sent += 1
                else:
                    skipped += 1
                    st["last"] = hw
        except Exception as e:
            failed += 1
            detail = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else type(e).__name__
            say(f"errore invio: {detail}")
    return sent, skipped, failed, later


def main() -> int:
    if not KEYFILE.exists():
        say("nessuna API key Brevo (~/.brevo_api_key): invio saltato"); return 0
    with LOCK.open("w") as lock:
        return _locked_main(lock)


def _locked_main(lock) -> int:
    EVENTS_DOWN[0] = False
    OUTCOMES[0] = WAITING[0] = None
    TALLY.clear()
    SEEN_LIVE.clear()
    waited = time.time() + LOCK_WAIT_S
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if time.time() >= waited:
                say("ATTENZIONE un altro invio e' in corso da oltre 15 minuti: salto")
                problem("lock", "un giro degli avvisi è rimasto bloccato", "Un altro invio era in corso da oltre "
                        "15 minuti: questo giro è saltato.")
                return 0
            time.sleep(15)
    if not DATA.exists():
        say("nessun dato pubblicato (dati/gare_pubblicate.json): invio saltato")
        problem("nodati", "mancano i dati pubblicati", "dati/gare_pubblicate.json non c'è: nessun invio.")
        return 0
    try:
        rows_all = json.loads(DATA.read_text())
    except (ValueError, OSError):
        say("ATTENZIONE dati pubblicati illeggibili: invio saltato")
        problem("nodati", "i dati pubblicati sono illeggibili", "dati/gare_pubblicate.json è rovinato: nessun invio.")
        return 0
    rows_all = [t for t in (rows_all if isinstance(rows_all, list) else []) if isinstance(t, dict)]
    today = oggi_ch()
    days = [d for d in (pub_day(t) for t in rows_all) if d and d <= today]
    if not days:
        say("nessun bando nei dati: invio saltato")
        problem("nodati", "nei dati pubblicati non c'è nessun bando", "Nessun invio.")
        return 0
    hw = max(days)                     # il giorno piu' recente nei dati (futuri esclusi)
    age_h = (time.time() - DATA.stat().st_mtime) / 3600
    if age_h > 36:
        say(f"ATTENZIONE dati pubblicati fermi da {age_h:.0f} ore (dati fino al {hw}): il nightly ha pubblicato?")
    try:   # i controlli per l'allarme non devono mai fermare gli invii
        published = datetime.datetime.fromtimestamp(DATA.stat().st_mtime).date().isoformat()
        if (published < oggi_ch() and ora_ch().hour >= ALARM_HOUR and not nightly_running()):
            problem("fermi", "oggi il sito non è stato aggiornato",
                    f"Ultima pubblicazione: {published}, {age_h:.0f} ore fa (dati fino al {hw}). Finché il giro "
                    "notturno non pubblica, gli iscritti non ricevono i bandi nuovi. Le cause stanno in "
                    "~/auftragsregister/launchd.log e aggiorna.log.")
        check_nightly(oggi_ch())
    except Exception as e:
        say(f"ATTENZIONE controlli per l'allarme saltati: {type(e).__name__}")

    read_on = rettifiche.annullate()[0]
    if read_on and day(read_on, 3) <= today:
        say(f"ATTENZIONE gare annullate non lette dal {read_on}")
    state = load_state()
    WAITING[0] = min((m["day"] for st in state.values() if isinstance(st, dict)
                      for m in st.get("msgs") or [] if valid_msg(m)), default=None)
    try:
        people = contacts()
        blk = blocked()
    except Exception:
        report_pending(state, today)
        raise
    work = dict(state)

    now = datetime.datetime.now(datetime.timezone.utc)
    active, leaving, held, seen = [], [], [], set()
    for c in people:
        email = (c.get("email") or "").strip().lower()
        if not email or email in seen:
            continue
        seen.add(email)
        if c.get("emailBlacklisted"):
            leaving.append(email)
            continue
        b = blk.get(email)
        if b is None:
            active.append((email, c))
            continue
        bt, reason = when(b[0]), b[1]
        mod = when(c.get("modifiedAt"))
        if reason in LEAVE:
            resub = bool(bt and mod and mod > bt + datetime.timedelta(minutes=RESUB_MARGIN_MIN))
            if resub and now - mod < datetime.timedelta(days=HOLD_DAYS):
                left = HOLD_DAYS - (now - mod).days
                say(f"ATTENZIONE {mask(email)} disiscritto ma modificato dopo il blocco: forse si e' reiscritto. "
                    f"Nessun invio; se confermato, sbloccarlo a mano in Brevo entro {left} giorni")
                problem(ckey("tenuto", email), f"{mask(email)} si è disiscritto e poi iscritto di nuovo",
                        "Brevo lo tiene bloccato, quindi non riceve avvisi. Se la nuova iscrizione è vera, "
                        f"sbloccalo tu in Brevo (contatti bloccati delle e-mail transazionali) entro {left} giorni; "
                        "altrimenti esce dalla lista.")
                held.append(email)
            else:
                if resub:
                    say(f"ATTENZIONE {mask(email)}: reiscrizione non sbloccata entro {HOLD_DAYS} giorni, tolto dalla lista")
                leaving.append(email)
        else:
            say(f"{mask(email)} bloccato da Brevo ({reason or '?'}): nessun invio, contatto tenuto")
            problem(ckey("bloccato", email), f"Brevo blocca gli invii a {mask(email)} ({reason or '?'})",
                    "Di solito è un indirizzo che non esiste più. Nessuna azione urgente.")
            held.append(email)

    # La durata dipende dai dati pubblicati, anche senza invio o con pagine
    # non ancora online. La stessa pulizia vale per tutti gli stati locali.
    latest = rettifiche.latest_tenders(
        t for t in rows_all if t.get("projectId") and t.get("pubType", "tender") == "tender"
        and "" < pub_day(t) <= today)
    latest = {"P:" + str(pid): row for pid, row in latest.items()}

    def refresh(st):
        for key in st["sent"]:
            if key in latest:
                remember(st, latest[key])
        prune_sent(st, today)

    for email in held:
        if email in work:
            st = contact_state(work[email], hw)
            refresh(st)
            work[email] = st

    # chi se n'e' andato: fuori dalla lista, scelte svuotate, via i nostri dati (il blocco resta a Brevo)
    gone_now = 0
    for email in leaving:
        work.pop(email, None)
        gone_now += 1
        leave(email)
    # chi manca dalla lista senza blocco (disiscritto altrove, o un intoppo di Brevo): via dopo GONE_GRACE_DAYS
    present = {e for e, _c in active} | set(leaving) | set(held)
    for email in list(work):
        if email in present:
            continue
        if email in blk and blk[email][1] in LEAVE:
            work.pop(email)
            gone_now += 1
            continue
        st = contact_state(work[email], hw)
        if st.get("gone") and day(st["gone"], GONE_GRACE_DAYS) <= today:
            work.pop(email); gone_now += 1
        else:
            st["gone"] = st.get("gone") or today
            refresh(st)
            work[email] = st

    for email, c in active:
        st = contact_state(work.get(email), hw)
        st["gone"] = None
        work[email] = st
    reconcile(active, work, today)
    plan, previous = [], {}
    for email, c in active:
        st = work[email]
        if "pending" in st:
            refresh(st)
            continue
        previous[email] = st["last"]  # la data del modello ordinario precede la ricostruzione dopo un rifiuto
        requeue(email, st, today)
        lang = lang_of(c)
        before_prune = set(st["sent"])  # anche le gare dimenticate oggi erano già state inviate
        refresh(st)
        try:
            rows = select(c, rows_all, st, hw, today, lang, before_prune=before_prune)
        except Exception as e:     # una riga strana non deve fermare tutti
            say(f"ATTENZIONE selezione per {mask(email)}: {type(e).__name__}"); rows = []
            problem("selezione", "errore nella scelta dei bandi per un iscritto", f"{mask(email)}: {type(e).__name__}")
        plan.append((email, c, st, lang, rows))
    if TALLY:
        say("e-mail precedenti: " + ", ".join(f"{n} {fate}" for fate, n in sorted(TALLY.items())))

    if not wait_live(plan):
        save_state(work)
        report_pending(work, today)
        say("il sito non serve ancora le pagine nuove: invio rimandato al prossimo giro")
        if ora_ch().hour >= ALARM_HOUR:
            problem("pagine", "GitHub Pages non serve le pagine nuove",
                    "Gli avvisi di oggi aspettano. Controlla che il sito pubblichi (GitHub Pages).")
        return 0
    plan = only_live(plan)

    sent, skipped, failed, later = deliver(plan, work, hw, today, oggi_ch(), previous)
    save_state(work)
    report_pending(work, today)
    if failed:
        problem("invio", f"{failed} e-mail di avviso non sono partite",
                "Brevo le ha rifiutate: il dettaglio è in avvisi/avvisi.log. Ripartono al prossimo giro.")
    say(f"inviati {sent}, senza novita' {skipped}, errori {failed}, dati fino al {hw}"
        + (f", rinviati a domani {later} (e-mail di oggi gia' partita)" if later else "")
        + (f", dati cancellati per {gone_now} disiscritti" if gone_now else ""))
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except SystemExit:
        raise
    except BaseException as exc:
        import traceback
        say(f"ATTENZIONE errore imprevisto: {type(exc).__name__}")
        say("  " + "".join(traceback.format_tb(exc.__traceback__)).strip().replace("\n", "\n  ")[-1500:])
        problem("errore", "il programma degli avvisi si è fermato", type(exc).__name__)
        code = 1
    notify_owner()
    sys.exit(code)
