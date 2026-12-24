#!/usr/bin/env python3
"""Avvisi bandi: dopo ogni pubblicazione del sito manda a ogni iscritto i nuovi bandi che corrispondono
al suo cantone e settore. Iscrizione, conferma (double opt-in) e disiscrizione sono di Brevo; qui si legge
la lista iscritti (API), si inviano le e-mail (API transazionale) e si cancellano i dati di chi se ne va.

Quando gira: chiamato da aggiorna.py subito dopo una pubblicazione verificata, piu' un giro di riserva via
launchd (ch.auftragsregister.avvisi, 12:30). Legge SOLO dati/gare_pubblicate.json, la copia che aggiorna.py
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
import hashlib, subprocess
import html as _html

ROOT = pathlib.Path(__file__).resolve().parent.parent
# i cantoni di un bando: lo stesso modulo che usa il sito per le sue liste (kantone.py, nella radice)
sys.path.insert(0, str(ROOT))
from kantone import cantons_of  # noqa: E402
# il modello dell'e-mail (v3, design A2 "Brass", 20.10.2026), accanto a questo file; legge lingue e kantone
sys.path.insert(0, str(ROOT / "avvisi"))
import mail_v3  # noqa: E402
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
KEEP_SENT_DAYS = 45  # gli id inviati si ricordano 45 giorni
LIVE_WAIT_S = 480    # attesa massima perche' GitHub Pages serva le pagine appena pubblicate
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
        say(f"ATTENZIONE allarme al proprietario non inviato: {type(e).__name__} {str(e)[:120]}", echo=False)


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
    GE, NE, VD e VS arrivava solo a chi aveva scelto VD, il cantone della sede). Settore: prime due cifre CPV."""
    ok_k = bool(kantone_scelti & WILDCARD) or bool(set(cantons_of(tender)[0]) & kantone_scelti)
    ok_b = bool(branche_scelte & WILDCARD) or str(tender.get("cpvCode") or "")[:2] in branche_scelte
    return ok_k and ok_b


def wants(contact: dict, tender: dict) -> bool:
    a = contact.get("attributes", {}) or {}
    return matches(_picks(a.get("KANTON")), _picks(a.get("BRANCHE"), trim=2), tender)

def lang_of(contact: dict) -> str:
    l = str((contact.get("attributes", {}) or {}).get("SPRACHE") or "de").lower()[:2]
    return l if l in ("de", "fr", "it", "en") else "de"


def order(rows: list) -> list:
    """L'ordine dell'e-mail (21.10.2026): prima i piu' urgenti, cioe' la Eingabefrist piu' vicina (giorno, poi ora;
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


def first_of_week(mailed, oggi: str) -> bool:
    """L'invito alla lista d'attesa di Bandi Pro (senza prezzi) va solo nella prima e-mail della settimana di
    ciascun iscritto, mai tutti i giorni: vero se l'ultima e-mail ("mailed") e' di un'altra settimana ISO."""
    if not mailed:
        return True
    try:
        a = datetime.date.fromisoformat(str(mailed)[:10]).isocalendar()[:2]
        b = datetime.date.fromisoformat(str(oggi)[:10]).isocalendar()[:2]
    except ValueError:
        return False
    return tuple(a) != tuple(b)


def message(email: str, contact: dict, lang: str, rows: list, since: str, today: str, pro: bool = False) -> dict:
    """L'UNICA e-mail del giorno per un iscritto, pronta per Brevo: modello v3 (mail_v3.py), i primi MAX_PER_MAIL
    bandi in ordine di urgenza come schede, gli altri contati in una riga col pulsante verso la lista del sito.
    Mai divisa: se 40 schede portassero l'HTML oltre i 100 KB (titoli lunghissimi) ne mostra meno e conta il
    resto. Pro: l'invito alla lista d'attesa (un clic su /abo/pro/, Brevo registra il clic) solo con pro=True.
    Pura: non invia nulla, non tocca lo stato."""
    slot = {"url": f"{SITE}/abo/pro/?lang={lang}"} if pro else False
    rows = order(rows)
    rows = localized(rows[:MAX_PER_MAIL], lang) + rows[MAX_PER_MAIL:]   # le schede: titolo come sul sito
    n = mail_v3.fit(lang, rows, since, contact, today, cap=MAX_PER_MAIL)
    subject, body = mail_v3.render(lang, rows, since, contact, today, cap=n, pro=slot)
    return {"sender": SENDER, "to": [{"email": email, "contactPixelTrackingConsent": False}],
            "subject": subject, "htmlContent": body,
            "textContent": mail_v3.render_text(lang, rows, since, contact, today, cap=n, pro=slot)}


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
            return {"floor": floor, "last": last if last and _DAY.match(last) else None,
                    "sent": sent, "gone": raw.get("gone"), "mailed": mailed if _DAY.match(mailed) else None,
                    "msgs": msgs[-MSG_MAX:]}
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
        try:
            if EVENTS_DOWN[0]:
                raise OSError("eventi Brevo gia' giu' in questo giro")
            time.sleep(EVENTS_PAUSE)    # Brevo: 2 richieste al secondo; dalla terza rispondeva 429 (17-23/12)
            d = api("GET", "/smtp/statistics/events?limit=100&messageId=" + urllib.parse.quote(str(m["id"]), safe=""),
                    timeout=10)
            kinds = {str(e.get("event") or "") for e in (d.get("events") or []) if isinstance(e, dict)}
        except Exception as e:
            if not EVENTS_DOWN[0]:
                EVENTS_DOWN[0] = True
                say(f"ATTENZIONE eventi Brevo non leggibili ({type(e).__name__}): e-mail respinte ricontrollate al "
                    "prossimo giro")
            if not old:
                keep.append(m)          # rete o Brevo giu': si riguarda al giro dopo (ma dopo 3 giorni si dimentica)
            continue
        if "delivered" in kinds:
            continue
        if kinds & BOUNCED:
            back = [str(k) for k in m["keys"] if str(k) in st["sent"]]
            for k in back:
                del st["sent"][k]
            back_n += len([k for k in back if not k.startswith("P:")]) or len(back)
            whys |= kinds & BOUNCED
            continue
        if not old:
            keep.append(m)
    st["msgs"] = keep[-MSG_MAX:]
    if back_n:
        why = ", ".join(sorted(whys))
        say(f"e-mail a {mask(email)} respinta ({why}): {back_n} bandi di nuovo in coda")
        if email != SENDER["email"]:   # l'indirizzo di prova del proprietario (inoltro ImprovMX) non fa allarme
            problem(ckey("respinta", email), f"un avviso a {mask(email)} è stato respinto",
                    f"Il suo server l'ha rifiutato ({why}). I bandi ancora aperti di quell'e-mail ripartono con "
                    "la prossima.")
    return back_n


def select(contact: dict, rows_all: list, st: dict, hw: str, today: str, lang: str) -> list:
    floor = max(st["floor"], day(hw, -LOOKBACK_DAYS))
    out, seen = [], set()
    for t in rows_all:
        ks = keys_of(t); d = pub_day(t)
        if (not ks or not d or d < floor or d > today or any(k in st["sent"] or k in seen for k in ks)
                or expired(t, today) or not has_page(t.get("projectId"), lang) or not wants(contact, t)):
            continue
        seen.update(ks); out.append(t)
    out.sort(key=lambda x: (str(x.get("offerDeadline") or "9999"), pub_day(x)))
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
        tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
        os.replace(tmp, STATE)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def live(url: str) -> bool:
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": "auftragsregister-avvisi/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except (urllib.error.URLError, OSError):
        return False


def wait_live(plan: list) -> bool:
    """Aspetta che GitHub Pages serva la pagina del bando piu' recente da inviare (deploy 1-3 minuti)."""
    rows = [(pub_day(t), lang, str(t.get("projectId"))) for _e, _c, _s, lang, rs in plan for t in rs]
    if not rows:
        return True
    _d, lang, pid = max(rows)
    url = f"{SITE}/{lang}/auftrag/{pid}/"
    deadline = time.time() + LIVE_WAIT_S
    while True:
        if live(url):
            return True
        if time.time() >= deadline:
            return False
        time.sleep(20)


def only_live(plan: list) -> list:
    """Una passata su ogni pagina da linkare: una riga la cui pagina non e' ancora online resta non
    inviata e non segnata, e parte al giro successivo (un bando indicizzato tardi e' in un altro deploy)."""
    ok = {}
    out = []
    for email, c, st, lang, rows in plan:
        keep = []
        for t in rows:
            url = f"{SITE}/{lang}/auftrag/{t.get('projectId')}/"
            if url not in ok:
                ok[url] = live(url)
            if ok[url]:
                keep.append(t)
        out.append((email, c, st, lang, keep))
    return out


def deliver(plan: list, work: dict, hw: str, today: str, oggi: str) -> tuple:
    """L'invio: per ogni iscritto UNA e-mail al giorno (oggi = giorno svizzero, oggi_ch()), mai di piu'. Chi l'ha gia'
    ricevuta oggi (secondo giro, pagine arrivate tardi, nightly rilanciato) aspetta: nulla segnato, "last" fermo
    all'ultima e-mail, e domani i suoi bandi partono insieme ai nuovi (al massimo 40 schede piu' "+ N").
    Ritorna (inviati, senza novita', errori, rinviati a domani)."""
    sent = skipped = failed = later = 0
    for email, c, st, lang, rows in plan:
        try:
            if rows and st.get("mailed") == oggi:
                later += 1
            else:
                if rows:
                    since = st["last"] or day(st["floor"], -1)
                    r = api("POST", "/smtp/email", message(email, c, lang, rows, since, today,   # una sola e-mail
                                                           pro=first_of_week(st.get("mailed"), oggi)))
                    for t in rows:   # segnato solo cio' che e' davvero partito: le schede E i bandi contati nel "+ N"
                        for k in keys_of(t):   # (annunciati e sul sito: domani non tornano come "nuovi")
                            st["sent"][k] = pub_day(t)
                    st["mailed"] = oggi
                    mid = r.get("messageId") if isinstance(r, dict) else None
                    if mid:
                        st["msgs"] = ([m for m in (st.get("msgs") or []) if valid_msg(m)]
                                      + [{"id": str(mid), "day": oggi, "keys": [k for t in rows for k in keys_of(t)]}]
                                      )[-MSG_MAX:]
                    save_state(work)
                    sent += 1
                else:
                    skipped += 1
                st["last"] = hw
        except Exception as e:
            failed += 1
            detail = e.read().decode(errors="replace")[:160] if isinstance(e, urllib.error.HTTPError) else str(e)[:160]
            say(f"errore invio a {mask(email)}: {type(e).__name__} {detail}")   # riprovato al prossimo giro
        keep = day(hw, -KEEP_SENT_DAYS)
        st["sent"] = {k: d for k, d in st["sent"].items() if d >= keep}
    return sent, skipped, failed, later


def main() -> int:
    if not KEYFILE.exists():
        say("nessuna API key Brevo (~/.brevo_api_key): invio saltato"); return 0
    lock = LOCK.open("w")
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
    today = datetime.date.today().isoformat()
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

    state = load_state()
    people = contacts()                # se Brevo non risponde si ferma qui, stato intatto
    blk = blocked()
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

    keep_from = day(hw, -KEEP_SENT_DAYS)   # la promessa dei 45 giorni vale anche per i contatti in attesa
    for email in held:
        if email in work:
            st = contact_state(work[email], hw)
            st["sent"] = {k: d for k, d in st["sent"].items() if d >= keep_from}
            work[email] = st

    # chi se n'e' andato: fuori dalla lista, scelte svuotate, via i nostri dati (il blocco resta a Brevo)
    gone_now = 0
    for email in leaving:
        if leave(email):
            work.pop(email, None); gone_now += 1
    # chi manca dalla lista senza blocco (disiscritto altrove, o un intoppo di Brevo): via dopo GONE_GRACE_DAYS
    present = {e for e, _c in active} | set(leaving) | set(held)
    for email in list(work):
        if email in present:
            continue
        st = contact_state(work[email], hw)
        if st.get("gone") and day(st["gone"], GONE_GRACE_DAYS) <= today:
            work.pop(email); gone_now += 1
        else:
            st["gone"] = st.get("gone") or today
            work[email] = st

    plan = []
    for email, c in active:
        st = contact_state(work.get(email), hw)
        st["gone"] = None
        requeue(email, st, oggi_ch())
        lang = lang_of(c)
        # una rettifica tardiva tiene viva la memoria del progetto: non si riannuncia dopo 45 giorni
        for t in rows_all:
            pk = "P:" + str(t.get("projectId") or "")
            if pk in st["sent"] and pub_day(t) > st["sent"][pk]:
                st["sent"][pk] = pub_day(t)
        try:
            rows = select(c, rows_all, st, hw, today, lang)
        except Exception as e:     # una riga strana non deve fermare tutti
            say(f"ATTENZIONE selezione per {mask(email)}: {type(e).__name__}"); rows = []
            problem("selezione", "errore nella scelta dei bandi per un iscritto", f"{mask(email)}: {type(e).__name__}")
        work[email] = st
        plan.append((email, c, st, lang, rows))

    if not wait_live(plan):
        save_state(work)
        say("il sito non serve ancora le pagine nuove: invio rimandato al prossimo giro")
        if ora_ch().hour >= ALARM_HOUR:
            problem("pagine", "GitHub Pages non serve le pagine nuove",
                    "Gli avvisi di oggi aspettano. Controlla che il sito pubblichi (GitHub Pages).")
        return 0
    plan = only_live(plan)

    sent, skipped, failed, later = deliver(plan, work, hw, today, oggi_ch())
    save_state(work)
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
        say(f"ATTENZIONE errore imprevisto: {type(exc).__name__}: {str(exc)[:200]}")
        say("  " + traceback.format_exc().strip().replace("\n", "\n  ")[-1500:])
        problem("errore", "il programma degli avvisi si è fermato", f"{type(exc).__name__}: {str(exc)[:200]}")
        code = 1
    notify_owner()
    sys.exit(code)
