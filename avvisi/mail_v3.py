#!/usr/bin/env python3
"""The e-mail alert of auftragsregister.ch, version 3: design A2 "Brass" (20.10.2026).

Template only. Nothing here sends, calls Brevo or touches the network.

    render(lang, rows, since, contact=None, today=None, *, cap=CAP, changes=(), cutoff=None, window_start=None) -> (subject, html)
    render_text(...same arguments...) -> the plain-text part (Brevo's "textContent")
    fit(lang, rows, since, contact=None, today=None, *, cap=CAP, changes=(), cutoff=None, window_start=None) -> how many cards the e-mail shows

One e-mail per subscriber per day, never several (owner's decision, 21.10.2026). rows are ALL the
subscriber's tenders, new, corrected and earlier, most urgent first within each group. The email shows the
first cap of them (40) as cards and counts the others in a line above the button to the site's list
("+ 23 weitere neue Ausschreibungen auf der Website"). Subject and band count them all.
Changes take the first slots and stay pending if omitted. The optional cutoff separates earlier
publications from new ones. An empty cutoff means there has been no previous e-mail.
window_start is the inclusive publication date used to select tenders for this subscriber.
contact (the Brevo contact, for its KANTON / BRANCHE) and today (ISO date, for "noch 3 Tage") are
optional.
It reads the site's own modules, which invia_avvisi.py already puts on sys.path: kantone.cantons_of
(the cantons a tender is listed and matched under) and lingue (site name, canton names, the short
names of the CPV divisions, the deadline words of the pages), so the e-mail names things as the pages do.

Why it holds in the clients that matter
- Structure: one black band (wordmark, count, selection), then white cards on the brand's ivory.
  Light is what the dark modes know how to handle: Outlook.com, the Outlook apps and Gmail for Android
  darken the light body and leave the black band alone; Apple Mail and Outlook.com get the A2 dark
  look itself from the prefers-color-scheme and [data-ogsc]/[data-ogsb] rules; Gmail for iOS and
  Outlook for Windows invert every colour, which keeps each text on a contrasting ground.
- Tables, inline styles and bgcolor on every coloured cell, at most 600 px (a ghost table for
  Outlook). The <style> blocks only add things (phones, dark mode, fonts) and are four, so a client
  that drops one (Gmail drops a block it cannot parse) keeps the others; without any of them the
  e-mail still reads right (labels lose their capitals, nothing else).
- Buttons: a brass cell and a link with its own padding (mso-padding-alt for Outlook); the A2 cut
  corner is drawn with borders in a cell Outlook never sees.
- Fonts: inline stacks start with a font Windows has (Arial; Impact for the display type), because
  Outlook for Windows falls back to Times New Roman when the first family is missing. Phones and Macs
  get Helvetica Neue Condensed Bold from an @media screen rule; Apple Mail loads AR Gothic and
  Instrument Sans from the site (@font-face inside @media screen, which Outlook never reads).
- Urgency is said three ways: the words ("noch 3 Tage"), a ▲, and a filled red block where the other
  deadlines have an outline.
- Size: about 1.7 KB per tender (40 real tenders: 78-82 KB). The e-mail is never split: fit() shows
  fewer than 40 cards (and counts the rest) only when 40 would take the HTML past 100 KB (owner's rule),
  i.e. with pathological titles. Gmail clips at 102 KB, hiding the footer with the unsubscribe link; on
  Brevo's click-tracking links see fits().
- No "{" or "}" from the data reaches Brevo's template engine (written as entities in the HTML, split
  by a zero-width space in the subject and the text part): only {{ unsubscribe }} is a tag.
"""
from __future__ import annotations

import datetime
import html as _html
import re
import urllib.parse
import unicodedata
from collections import Counter

import lingue as L                    # the site's words (repo root on sys.path, as for kantone)
from avvisi import rettifiche
from formato import midnight
from kantone import cantons_of

SITE = "https://auftragsregister.ch"
FONTS = SITE + "/fonts/"              # AR Gothic and Instrument Sans, as the pages load them
URGENT_DAYS = 7
CAP = 40              # cards in the one e-mail of the day; the others are counted above the button to the list
BUDGET = 100_000      # bytes of HTML at most (owner's rule, 21.10.2026); 40 real cards are 78-82 KB
PER_LINK = 0          # bytes reserved per link for Brevo's click-tracking rewrite: none for now (see fits())
NBSP, NNBSP = "\u00a0", "\u202f"
WILDCARD = {"ALLE", "ALL", "TOUS", "TUTTI", "*", ""}
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DMY = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})")
_PID = re.compile(r"^[A-Za-z0-9-]{1,80}$")
MON_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# the German canton names live in genera.CANTONS (lingue.CANTON_NAMES["de"] is empty on purpose)
CANTONS_DE = {
    "AG": "Aargau", "AI": "Appenzell Innerrhoden", "AR": "Appenzell Ausserrhoden", "BE": "Bern",
    "BL": "Basel-Landschaft", "BS": "Basel-Stadt", "FR": "Freiburg", "GE": "Genf", "GL": "Glarus",
    "GR": "Graubünden", "JU": "Jura", "LU": "Luzern", "NE": "Neuenburg", "NW": "Nidwalden",
    "OW": "Obwalden", "SG": "St. Gallen", "SH": "Schaffhausen", "SO": "Solothurn", "SZ": "Schwyz",
    "TG": "Thurgau", "TI": "Tessin", "UR": "Uri", "VD": "Waadt", "VS": "Wallis", "ZG": "Zug", "ZH": "Zürich",
}

# ---------------------------------------------------------------- colours (A2 "Brass")
BLACK, IVORY, BODY, MUTED_D, GOLD, LINK_D = "#000000", "#f4f1ea", "#e2ddd1", "#a6a39b", "#d8b66a", "#f3dc9a"
BRASS, BRASS_LO, FIELD = "#c9a24e", "#9c7633", "#8a6a2d"
PAPER, CARD, LINE, CHIP = "#f4f1ea", "#ffffff", "#e2ddd1", "#fbf8f1"     # the light body
INK, MUTED, BRASS_TX = "#16130e", "#5c564c", "#7a5a1e"                  # text on the light body
RED, HOT = "#b3261e", "#ff9a8a"                                        # deadline within 7 days

# inline font stacks: a font Windows has comes first (Outlook uses only the first one)
FT = "font-family:Arial,sans-serif"
FD = "font-family:Impact,'Arial Narrow',sans-serif"

# ---------------------------------------------------------------- words
# Keep the wording of the subscription form and both versions of the e-mail in sync.
S = {
    "de": {
        "alert": "Ausschreibungen per E-Mail", "since": "Seit dem {d} publizierte Ausschreibungen",
        "n1": "1 neue Ausschreibung", "nn": "{n} neue Ausschreibungen",
        "h1": "Neue Ausschreibung", "hn": "Neue Ausschreibungen",
        "k1": "Kanton", "kn": "Kantone", "b1": "Branche", "bn": "Branchen",
        "all_k": "ganze Schweiz", "all_b": "alle Branchen", "all_b0": "alle",
        "urgent": "{u} mit Eingabefrist in den nächsten 7 Tagen",
        "web": "Alle neuen Ausschreibungen auf der Website",
        "more1": "{p} weitere neue Ausschreibung auf der Website",
        "moren": "{p} weitere neue Ausschreibungen auf der Website",
        "dl": "Eingabefrist für Angebote", "buyer": "Auftraggeber", "corr": "Berichtigung", "open": "Zur Ausschreibung",
        "why": "Sie erhalten diese E-Mail, weil Sie das Gratis-Abo «Ausschreibungen per E-Mail» von "
               "auftragsregister.ch bestellt und bestätigt haben. Ihre Auswahl: {sel}.",
        "why0": "Sie erhalten diese E-Mail, weil Sie das Gratis-Abo «Ausschreibungen per E-Mail» von "
                "auftragsregister.ch bestellt und bestätigt haben.",
        "change": "Auswahl ändern: Geben Sie im {a}Formular{z} dieselbe E-Mail-Adresse ein. Kreuzen Sie alle gewünschten "
                  "Kantone und Branchen an, auch die bisherigen. Danach erhalten Sie eine E-Mail. Bestätigen Sie über den Link darin. "
                  "Die neue Auswahl ersetzt die alte.",
        "limit": "Solange die Ausschreibungen in dieser E-Mail offen sind, schreiben wir Ihnen, wenn auf simap.ch eine "
                 "neue Frist für Angebote oder Teilnahmeanträge publiziert wird. Andere Termine und Änderungen verfolgen wir nicht. "
                 "Prüfen Sie alle Fristen und Termine (auch die Frist für den Bezug der Unterlagen und Pflichtbesichtigungen) auf simap.ch "
                 "und in den Unterlagen sofort und nochmals vor der Eingabe.",
        "no_deadline": "Prüfen Sie die Frist und die weiteren Änderungen auf simap.ch.",
        "seat": "Sitz des Auftraggebers, Ausführungsort kann abweichen", "publication": "Publikation",
        "unsub": "Abmelden", "privacy": "Datenschutz", "imprint": "Impressum",
        "source": "Quelle: simap.ch (amtliche Publikationen von Bund, Kantonen und Gemeinden)",
        "titles": "Titel erscheinen in der Sprache, in der sie publiziert wurden.", "asof": "Datenstand: {d}",
    },
    "fr": {
        "alert": "Appels d’offres par e-mail", "since": "Appels d’offres publiés depuis le {d}",
        "n1": "1 nouvel appel d’offres", "nn": "{n} nouveaux appels d’offres",
        "h1": "Nouvel appel d’offres", "hn": "Nouveaux appels d’offres",
        "k1": "Canton", "kn": "Cantons", "b1": "Secteur", "bn": "Secteurs",
        "all_k": "toute la Suisse", "all_b": "tous les secteurs", "all_b0": "tous",
        "urgent": "{u} dont le délai expire dans les 7 prochains jours",
        "web": "Tous les nouveaux appels d’offres sur le site",
        "more1": "{p} autre nouvel appel d’offres sur le site",
        "moren": "{p} autres nouveaux appels d’offres sur le site",
        "dl": "Délai de remise des offres", "buyer": "Adjudicateur", "corr": "Rectificatif",
        "open": "Voir l’appel d’offres",
        "why": "Vous recevez cet e-mail parce que vous avez confirmé votre abonnement gratuit à « Appels d’offres par "
                "e-mail » d’auftragsregister.ch avec la sélection suivante : {sel}.",
        "why0": "Vous recevez cet e-mail parce que vous avez confirmé votre abonnement gratuit à «\u202fAppels "
                "d’offres par e-mail\u202f» d’auftragsregister.ch.",
        "change": "Pour modifier votre choix, remplissez {a}le formulaire{z} avec la même adresse e-mail. Cochez tous les "
                  "cantons et secteurs voulus, y compris ceux que vous gardez. Confirmez via le lien reçu par e-mail. "
                  "Ce choix remplace l’ancien.",
        "limit": "Tant que les appels d’offres de cet e-mail sont ouverts, nous vous écrivons si un nouveau délai de "
                 "remise des offres ou des demandes de participation est publié sur simap.ch. Nous ne suivons ni les autres dates ni les autres modifications. "
                 "Dès réception, vérifiez sur simap.ch et dans le dossier tous les "
                 "délais et dates, y compris les visites et la demande des documents, puis à nouveau avant le dépôt.",
        "no_deadline": "Vérifiez le délai et les autres changements sur simap.ch.",
        "seat": "siège de l’adjudicateur ; les travaux peuvent avoir lieu ailleurs", "publication": "Publication",
        "unsub": "Se désabonner", "privacy": "Protection des données", "imprint": "Mentions légales",
        "source": "Source\u202f: simap.ch (publications officielles de la Confédération, des cantons et des communes)",
        "titles": "Les titres apparaissent dans la langue de publication.", "asof": "Données à jour au {d}",
    },
    "it": {
        "alert": "Bandi via e-mail", "since": "Bandi pubblicati dal {d}",
        "n1": "1 nuovo bando", "nn": "{n} nuovi bandi", "h1": "Nuovo bando", "hn": "Nuovi bandi",
        "k1": "Cantone", "kn": "Cantoni", "b1": "Settore", "bn": "Settori",
        "all_k": "tutta la Svizzera", "all_b": "tutti i settori", "all_b0": "tutti",
        "urgent": "{u} in scadenza nei prossimi 7 giorni",
        "web": "Tutti i nuovi bandi sul sito",
        "more1": "{p} altro nuovo bando sul sito", "moren": "{p} altri nuovi bandi sul sito",
        "dl": "Scadenza per l’offerta", "buyer": "Committente", "corr": "Rettifica", "open": "Apri il bando",
        "why": "Ricevi questa e-mail perché hai confermato l’iscrizione gratuita a «Bandi via e-mail» di "
                "auftragsregister.ch per questa scelta: {sel}.",
        "why0": "Ricevi questa e-mail perché hai confermato l’iscrizione gratuita a «Bandi via e-mail» di "
                "auftragsregister.ch.",
        "change": "Vuoi cambiare cantoni o settori? Nel {a}modulo{z} usa lo stesso indirizzo e-mail e spunta tutti quelli "
                  "che vuoi seguire, compresi quelli attuali. Conferma con il link che ricevi. La nuova scelta sostituisce "
                  "la precedente.",
        "limit": "Finché i bandi di questa e-mail sono aperti, ti scriviamo se su simap.ch esce una nuova scadenza "
                 "per l’offerta o per la domanda di partecipazione. Le altre date e le altre modifiche non le seguiamo. "
                 "Controlla subito su simap.ch e nei documenti di gara tutte le scadenze e "
                 "le date, compresi i sopralluoghi e il termine per richiedere i documenti, e ricontrollale prima di consegnare.",
        "no_deadline": "Verifica la scadenza e le altre modifiche su simap.ch.",
        "seat": "sede del committente, i lavori possono essere altrove", "publication": "Pubblicazione",
        "unsub": "Annulla l’iscrizione", "privacy": "Protezione dei dati", "imprint": "Note legali",
        "source": "Fonte: simap.ch (pubblicazioni ufficiali della Confederazione, dei Cantoni e dei Comuni)",
        "titles": "I titoli compaiono nella lingua in cui sono stati pubblicati.", "asof": "Dati aggiornati al {d}",
    },
    "en": {
        "alert": "Tenders by email", "since": "Tenders published since {d}",
        "n1": "1 new tender", "nn": "{n} new tenders", "h1": "New tender", "hn": "New tenders",
        "k1": "Canton", "kn": "Cantons", "b1": "Sector", "bn": "Sectors",
        "all_k": "all of Switzerland", "all_b": "all sectors", "all_b0": "all",
        "urgent": "{u} closing in the next 7 days",
        "web": "All new tenders on the website",
        "more1": "{p} more new tender on the website", "moren": "{p} more new tenders on the website",
        "dl": "Bid deadline", "buyer": "Contracting authority", "corr": "Correction", "open": "View tender",
        "why": "You confirmed your free subscription to Tenders by email from auftragsregister.ch. Your selection: {sel}.",
        "why0": "You are receiving this email because you confirmed your free subscription to Tenders by email "
                "from auftragsregister.ch.",
        "change": "To change your cantons or sectors, use {a}this form{z} with the same email address. Tick everything you "
                  "want to receive, including what you already receive. Then confirm via the link we email you. "
                  "Your new selection replaces the old one.",
        "limit": "As long as the tenders in this email are open, we’ll email you if simap.ch publishes a new deadline "
                 "for bids or requests to participate. We don’t track any other dates or changes. Check all deadlines and site visit "
                 "dates on simap.ch and in the tender documents now, including deadlines for requesting documents, "
                 "and check again before you submit.",
        "no_deadline": "Check the deadline and other changes on simap.ch.",
        "seat": "contracting authority’s address; the work may be elsewhere", "publication": "Publication",
        "unsub": "Unsubscribe", "privacy": "Privacy", "imprint": "Legal notice",
        "source": "Source: simap.ch (official publications of the Confederation, cantons and communes)",
        "titles": "Titles are shown in the language in which they were published.", "asof": "Data as of {d}",
    },
}
# simap's API terms (§5) require this sentence, verbatim and in German, wherever its data is passed on: the
# site's footer always carried it, the e-mails since 13.10.2026. The only copy (invia_avvisi.py has none).
SIMAP_NOTICE = ("Dies ist keine amtliche Veröffentlichung. Massgebend sind die auf der Plattform "
                "www.simap.ch veröffentlichten Daten.")


# ---------------------------------------------------------------- small helpers
def esc(s) -> str:
    """HTML-escaped, and no brace left for Brevo's template engine to read as a tag."""
    return _html.escape(str(s if s is not None else ""), quote=True).replace("{", "&#123;").replace("}", "&#125;")


def plain(s: str) -> str:
    """For what leaves as plain text (subject, text part): no tag for Brevo's template engine, as esc() does for
    the HTML. A zero-width space splits {{ {% {# and their closers; the text reads the same."""
    return re.sub(r"(?<=[}%#])\}", "\u200b}", re.sub(r"\{(?=[{%#])", "{\u200b", str(s)))


def clip(s, n: int) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def iso_day(raw) -> str:
    """'2026-10-23' from '2026-10-23T12:00:00+02:00' or '23.10.2026'; '' when it is not a date."""
    s = str(raw or "").strip()
    if _DAY.match(s[:10]):
        return s[:10]
    m = _DMY.match(s)
    return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else ""


def fdate(raw, lang: str) -> str:
    """23.10.2026 (de/fr/it) · 23 Oct 2026 (en), as formato.date() writes it."""
    d = iso_day(raw)
    if not d:
        return ""
    y, m, g = d.split("-")
    return f"{int(g)}{NBSP}{MON_EN[int(m) - 1]}{NBSP}{y}" if lang == "en" else f"{g}.{m}.{y}"


def fclock(raw, lang: str) -> str:
    """As formato.clock(): keep the published 00:00 distinct from a missing time."""
    s = str(raw or "")
    t = s[11:16] if len(s) >= 16 and s[10] == "T" else ""
    if len(t) != 5 or t[2] != ":":
        return ""
    if midnight(s):
        return {"fr": f"00{NNBSP}h{NNBSP}00", "de": f"00.00{NBSP}Uhr"}.get(lang, t)
    if lang == "de":
        return f"{int(t[:2])}.{t[3:]}{NBSP}Uhr"
    if lang == "fr":
        return f"{int(t[:2])}{NNBSP}h{NNBSP}{t[3:]}"
    return t


_MIDNIGHT = {
    "it": "{prev}, ore 24:00 (su simap.ch: {official})",
    "de": "{prev}, 24.00 Uhr (auf simap.ch: {official})",
    "fr": "{prev}, 24 h 00 (sur simap.ch : {official})",
    "en": "{prev}, 24:00 (on simap.ch: {official})",
}


def _last_day(raw):
    """Last calendar day available to the reader. Never change the stored instant."""
    day = iso_day(raw)
    if day and midnight(raw):
        return (datetime.date.fromisoformat(day) - datetime.timedelta(days=1)).isoformat()
    return day


_PAST_MIDNIGHT = {
    "it": "Su simap.ch è scritto {official}: è lo stesso momento.",
    "de": "Auf simap.ch steht {official}. Das ist derselbe Zeitpunkt.",
    "fr": "Sur simap.ch : {official}. C’est le même instant.",
    "en": "simap.ch shows {official}. It’s the same moment.",
}

_SAME_MOMENT = {
    "it": "Segna il {day}: su simap.ch è scritto {official}, lo stesso momento. "
          "A mano, di solito, si consegna solo in orario d’ufficio.",
    "de": "Notieren Sie den {day}.: Auf simap.ch steht {official}, derselbe Zeitpunkt. "
          "Persönliche Abgabe ist meist nur während der Bürozeiten möglich.",
    "fr": "Notez le {day} : simap.ch indique {official}, le même instant. "
          "Le dépôt en main propre n’est en général possible que pendant les heures de bureau.",
    "en": "Put {day} in your calendar: simap.ch shows {official}, the same moment. "
          "Delivery by hand is usually only possible during office hours.",
}


def _midnight_style(lang):
    # Only condense the note on narrow screens. Other clients wrap it at its natural width.
    scale = {"it": .93, "fr": .81, "de": .74, "en": .81}[lang]
    return ("@media (max-width:540px){.night{margin:0 -8px}}"
            "@supports (transform:scaleX(1)){@media (max-width:540px){"
            ".mn{font-size:11.5px!important;letter-spacing:-.15px;transform-origin:left top;"
            f"transform:scaleX({scale});margin-right:{100 - 100 / scale:.2f}%"
            "}}}")


def _midnight_note(raw, lang, as_html=False, *, today=None):
    if not midnight(raw):
        return ""
    official = f"{fdate(raw, lang)}, {fclock(raw, lang)}"
    # Strip the separator and year only from the day to mark in the calendar.
    day = fdate(_last_day(raw), lang)[:-5]
    if today and _passed(raw, today):
        # Keep the published time, without asking readers to mark a day that has passed.
        text = _PAST_MIDNIGHT[lang].format(official=official)
    else:
        text = _SAME_MOMENT[lang].format(day=day, official=official)
    if lang == "it":
        text = L.it_dates(text)
    if as_html:
        return f'<span class="mn" style="display:block;font-size:12px;line-height:14px;font-weight:400;text-wrap:balance">{esc(text)}</span>'
    return text


def fdeadline(raw, lang: str, *, subject=False, previous=False) -> str:
    """Only a previous midnight in the body also shows the published date and time."""
    d, c = fdate(raw, lang), fclock(raw, lang)
    if not (d and c):
        return d
    official = f"{d}, {c}"
    if midnight(raw):
        template = _MIDNIGHT[lang] if previous and not subject else _MIDNIGHT[lang].split(" (")[0]
        return template.format(prev=fdate(_last_day(raw), lang), official=official)
    return official


def days_left(raw, today: str):
    d = _last_day(raw)
    if not d or not today:
        return None
    return (datetime.date.fromisoformat(d) - datetime.date.fromisoformat(today)).days


def due(raw, today: str, lang: str):
    if midnight(raw) and iso_day(raw) == today:
        return L.T["mid_passed"][lang]
    n = days_left(raw, today)
    if n is None or n > URGENT_DAYS or n < 0:
        return None
    if n == 0:
        return L.JS["mid_today"][lang] if midnight(raw) else L.META["due_today_bare"][lang]
    if n == 1:
        return L.JS["due_tomorrow"][lang]
    return L.JS["due_days"][lang].format(n=n)


def picks(raw, trim: int = 0) -> list:
    """The chosen codes in their order; [] = all (the wildcard, as invia_avvisi._picks reads it)."""
    out = []
    for part in str(raw if raw is not None else "ALLE").split(","):
        v = part.strip().upper()
        if v in WILDCARD:
            if v:
                return []
            continue
        v = v[:trim] if trim else v
        if v not in out:
            out.append(v)
    return out


def selection(contact) -> tuple:
    """(cantons, divisions) of a Brevo contact; (None, None) without one."""
    if not contact:
        return None, None
    a = contact.get("attributes", {}) or {}
    return picks(a.get("KANTON")), picks(a.get("BRANCHE"), trim=2)


def kname(code: str, lang: str) -> str:
    return (CANTONS_DE if lang == "de" else L.CANTON_NAMES.get(lang, {})).get(code, code)


def dname(code2: str, lang: str, fallback="") -> str:
    return L.CPV_SHORT.get(lang, {}).get(code2) or str(fallback or "") or (f"CPV {code2}" if code2 else "")


def _location(t: dict) -> tuple:
    try:
        ks, source = cantons_of(t)
    except Exception:          # a strange record must not stop the e-mail
        ks, source = [], ""
    return (ks or ([str(t["canton"])] if t.get("canton") else [])), source


def row_cantons(t: dict) -> list:
    return _location(t)[0]


def _place(lang, t, *, compact=False):
    ks, source = _location(t)
    if len(ks) == 1:
        name = kname(ks[0], lang)
        return name + " (" + S[lang]["seat"] + ")" if source == "auftraggeber" else name
    if compact and len(ks) > 4:
        return _regions(lang, ks[:4], len(ks) - 4)
    return ", ".join(ks)


_CORRECTED = {
    "it": "Rettifica pubblicata il {d}", "de": "Berichtigung publiziert am {d}",
    "fr": "Rectification publiée le {d}", "en": "Correction published on {d}",
}


def _group(row, cutoff):
    if row.get("corrected"):
        return "corrected"
    day = iso_day(row.get("publicationDate"))
    return "old" if day and day < cutoff else "new"


def _publication_labels(lang, rows, cutoff, mixed):
    words = _EARLIER[lang]
    for t in rows:
        group = _group(t, cutoff)
        day = iso_day(t.get("publicationDate"))
        if group == "corrected":
            label = _CORRECTED[lang].format(d=fdate(day, lang)) if day else words["undated"]
        elif mixed and day:
            label = words[group].format(d=fdate(day, lang))
        else:
            continue
        t["_earlier"] = group == "old"
        t["_publication"] = L.it_dates(label) if lang == "it" else label


def _correction_note(s, t):
    if t.get("corrected") and not rettifiche.deadline(t.get("offerDeadline")):
        return s["no_deadline"]
    return ""


def where(lang: str, codes: list) -> str:
    """Where the tenders are, for the subject: 'im Kanton Zürich', 'in Zürich, Bern und 4 weiteren Kantonen'."""
    n = len(codes)
    if not n:
        return ""
    nm = [kname(c, lang) for c in codes[:3]]
    if lang == "fr":
        of = [L.canton_of(c, kname(c, "fr"), "fr") for c in codes[:3]]
        return ("dans le canton " + of[0] if n == 1 else
                f"dans les cantons {of[0]} et {of[1]}" if n == 2 else
                f"dans les cantons {of[0]}, {of[1]} et {of[2]}" if n == 3 else
                f"dans les cantons {of[0]}, {of[1]} et {n - 2} autres")
    if lang == "it":
        return (f"nel Canton {nm[0]}" if n == 1 else f"nei Cantoni {nm[0]} e {nm[1]}" if n == 2 else
                f"nei Cantoni {nm[0]}, {nm[1]} e {nm[2]}" if n == 3 else f"nei Cantoni {nm[0]}, {nm[1]} e altri {n - 2}")
    if lang == "en":
        return (f"in the canton of {nm[0]}" if n == 1 else f"in {nm[0]} and {nm[1]}" if n == 2 else
                f"in {nm[0]}, {nm[1]} and {nm[2]}" if n == 3 else f"in {nm[0]}, {nm[1]} and {n - 2} other cantons")
    return (f"im Kanton {nm[0]}" if n == 1 else f"in {nm[0]} und {nm[1]}" if n == 2 else
            f"in {nm[0]}, {nm[1]} und {nm[2]}" if n == 3 else f"in {nm[0]}, {nm[1]} und {n - 2} weiteren Kantonen")


def where_codes(rows: list, ks) -> list:
    """The cantons the rows were sent for (those of the selection, else each tender's first), most first."""
    cnt = {}
    for t in rows:
        rc = row_cantons(t)
        for k in ([k for k in rc if k in ks] if ks else []) or rc[:1]:
            cnt[k] = cnt.get(k, 0) + 1
    return sorted(cnt, key=lambda k: (-cnt[k], k))


def tender_url(lang: str, t: dict) -> str:
    pid = str(t.get("projectId") or "")
    return f"{SITE}/{lang}/auftrag/{pid if _PID.match(pid) else urllib.parse.quote(pid, safe='')}/"


def list_url(lang: str, ks, bs) -> str:
    """The site's list of open tenders, newest first; one canton or one Branche goes in as its filter
    (the list takes one of each: ?k=ZH&b=45&sort=neu)."""
    q = ([f"k={ks[0]}"] if ks and len(ks) == 1 else []) + ([f"b={bs[0]}"] if bs and len(bs) == 1 else [])
    return f"{SITE}/{lang}/ausschreibungen/?" + "&".join(q + ["sort=neu"])


def abo_url(lang: str, ks, bs) -> str:
    """Prefill every choice supported by the form, in the contact's order."""
    ks = [k for k in (ks or []) if k in CANTONS_DE]
    bs = [b for b in (bs or []) if b in L.CPV_SHORT[lang]]
    q = (["k=" + ",".join(ks)] if ks else []) + (["b=" + ",".join(bs)] if bs else [])
    return f"{SITE}/{lang}/ausschreibungen/abo/" + ("?" + "&".join(q) if q else "")


def _today(today) -> str:
    if isinstance(today, datetime.date):
        return today.isoformat()
    return iso_day(today) or datetime.date.today().isoformat()


_PREVIOUS = {
    "de": "Beim letzten Abgleich lagen Publikationen bis zum {d} vor",
    "fr": "Dernière vérification des publications jusqu’au {d}",
    "it": "Pubblicazioni già controllate fino al {d}",
    "en": "Previous check covered publications up to {d}",
}


def since_label(s: dict, since, lang: str) -> str:
    d = fdate(since, lang)
    if not d:
        return s["alert"]
    label = s["since"].format(d=d)
    return L.it_dates(label) if lang == "it" else label


def asof(s: dict, today, lang: str) -> str:
    """Date of the data check, with Italian elision ('Dati aggiornati all’08.10.2026')."""
    t = s["asof"].format(d=fdate(today, lang))
    return L.it_dates(t) if lang == "it" else t


def _list(names: list, more: int = 0) -> str:
    return " · ".join(names) + (f" +{more}" if more else "")


# ---------------------------------------------------------------- the parts of the e-mail
# No "}}", "%}" or "{%" anywhere: Brevo's template engine reads its own tags in htmlContent.
CSS_CORE = (  # Gmail-safe: classes, elements and @media only
    "body{margin:0!important;padding:0!important;width:100%!important;-webkit-text-size-adjust:100%;"
    "-ms-text-size-adjust:100%;}\ntable,td{border-collapse:collapse;mso-table-lspace:0pt;mso-table-rspace:0pt}\n"
    "h1,h2,p{mso-line-height-rule:exactly}\n.e{font-weight:700;letter-spacing:1.3px;text-transform:uppercase}\n"
    f".gl{{background-image:linear-gradient(100deg,{BRASS_LO} 0%,{BRASS} 22%,#f2d892 48%,#d4ae5c 74%,{BRASS} 100%)}}\n"
    f".rl{{background-image:linear-gradient(90deg,{BRASS_LO} 0%,#f2d892 45%,{BRASS} 70%,{BRASS_LO} 100%)}}\n"
    "@media (max-width:620px){.px{padding-left:16px!important;padding-right:16px!important}\n"
    ".cp{padding:14px 16px 16px!important}\n.hn{font-size:48px!important;line-height:50px!important}\n"
    ".hl{font-size:26px!important;line-height:30px!important}\n"
    ".go{clear:both;margin-top:0!important;padding-top:12px!important;text-align:left!important}\n"
    ".wm{font-size:17px!important;letter-spacing:.5px!important}\n}"
)
# Nei testi più lunghi diamo più spazio al piede senza ridurre il corpo.
_FOOTER_MOBILE = {
    "de": "@media (max-width:620px){.px.tm{padding-left:10px!important;padding-right:10px!important;letter-spacing:-.15px}\n}",
    "it": "@media (max-width:620px){.px.tm{padding-left:14px!important;padding-right:14px!important}\n}",
    "fr": "@media (max-width:620px){.px.tm{padding-left:10px!important;padding-right:10px!important;letter-spacing:-.15px}\n}@media (min-width:621px){.px.tm p:nth-of-type(2){letter-spacing:-.1px}}",
    "en": "@media (max-width:620px){.px.tm{padding-left:10px!important;padding-right:10px!important}"
          ".px.tm p:first-of-type{letter-spacing:-.25px;margin-left:-2px!important;margin-right:-2px!important}}",
}
CSS_DARK = (  # Apple Mail (prefers-color-scheme), Outlook.com ([data-ogsc]/[data-ogsb]), iOS data detectors
    ":root{color-scheme:light dark;supported-color-schemes:light dark}\n"
    "a[x-apple-data-detectors]{color:inherit!important;text-decoration:none!important;font-size:inherit!important;"
    "font-family:inherit!important;font-weight:inherit!important;line-height:inherit!important}\n"
    "@media (prefers-color-scheme:dark){"
    f".bp{{background-color:{BLACK}!important}}\n"
    f".bc{{background-color:#0d0b08!important;border-color:#2f2c27!important;border-top-color:{BRASS}!important}}\n"
    f".ch{{background-color:#15110a!important}}\n.tx{{color:{IVORY}!important}}\n.tm{{color:{MUTED_D}!important}}\n"
    f".tb{{color:{GOLD}!important}}\n.ln{{color:{LINK_D}!important}}\n.cut{{border-right-color:{BLACK}!important}}\n"
    f".ob{{border-color:{GOLD}!important}}\n.rk{{background-color:#2f2c27!important}}\n"
    f".bk{{background-color:#0d0b08!important}}\n.pt{{background-color:{BRASS}!important;color:#0b0905!important}}\n}}\n"
    + "".join(f"[data-ogsb] .{c},[data-ogab] .{c},.{c}[data-ogsb],.{c}[data-ogab]{{background-color:{v}!important}}\n"
              for c, v in (("bp", BLACK), ("bc", "#0d0b08"), ("bk", "#0d0b08"), ("ch", "#15110a")))
    + "".join(f"[data-ogsc] .{c},.{c}[data-ogsc]{{color:{v}!important}}\n"
              for c, v in (("tx", IVORY), ("tm", MUTED_D), ("tb", GOLD), ("ln", LINK_D)))
)
CSS_SYS = (  # system fonts for the clients that read @media (not Outlook for Windows): Helvetica on Apple devices,
    # a condensed face where Impact is missing (iPhone: Helvetica Neue Condensed Bold; Android: Roboto Condensed)
    "@media screen{.ft td,.ft p,.ft a,.ft span,.ft h1,.ft h2{font-family:Helvetica,Arial,sans-serif!important}\n"
    ".ft .fd,.ft .fd a,.ft .fd span{font-family:'HelveticaNeue-CondensedBold',Impact,'Arial Narrow',"
    "'sans-serif-condensed',sans-serif!important}\n}"
)
CSS_FONTS = (  # Apple Mail and the WebKit clients; Gmail drops @font-face, Outlook never reads @media
    "@media screen{"
    f"@font-face{{font-family:'AR Gothic';font-weight:400;src:url({FONTS}lg.woff2) format('woff2');size-adjust:112%;}}\n"
    f"@font-face{{font-family:'Instrument Sans';font-weight:400;src:url({FONTS}is.woff2) format('woff2')}}\n"
    f"@font-face{{font-family:'Instrument Sans';font-weight:700;src:url({FONTS}is7.woff2) format('woff2')}}\n"
    ".ft td,.ft p,.ft a,.ft span,.ft h1,.ft h2{font-family:'Instrument Sans',Helvetica,Arial,sans-serif!important}\n"
    ".ft .fd,.ft .fd a,.ft .fd span{font-family:'AR Gothic','League Gothic','HelveticaNeue-CondensedBold',Impact,"
    "sans-serif!important}\n}"
)
TABLE = 'role="presentation" cellpadding="0" cellspacing="0" border="0"'


def _ghost(inner: str) -> str:
    """A 600-px column: fluid everywhere, fixed for Outlook for Windows (which ignores max-width)."""
    return (f'<!--[if mso]><table {TABLE} width="600" align="center"><tr><td><![endif]-->'
            f'<table {TABLE} width="100%" style="max-width:600px;margin:0 auto">{inner}</table>'
            '<!--[if mso]></td></tr></table><![endif]-->')


_NOTICE = {
    "de": "",
    "fr": "Ceci n’est pas une publication officielle. Seules les données publiées sur www.simap.ch font foi.",
    "it": "Questa non è una pubblicazione ufficiale. Fanno fede solo i dati pubblicati su www.simap.ch.",
    "en": "This is not an official publication. Only the data published on www.simap.ch are authoritative.",
}

_OFFICIAL = {"it": "La stessa avvertenza in tedesco:", "fr": "La même mention en allemand :",
             "en": "The same notice in German:"}


_UPDATES = {
    "it": dict(earlier="Anticipata la scadenza per l’offerta", later="Prorogata la scadenza per l’offerta", halt="Procedura sospesa",
               interrupted="Procedura interrotta", stop="Prima di usare la scadenza precedente, verifica le istruzioni del committente.",
               paused="Termini sospesi", pause_check="Sospensione da verificare", restart="Procedura ripresa",
               many="{n} bandi aggiornati", before="Scadenza precedente per l’offerta", current="Nuova scadenza per l’offerta", past="Termine già passato",
               calendar="Se in calendario hai la scadenza precedente, cambiala con la nuova.", check="Controlla subito i tempi di consegna.",
               sent="Bando già segnalato", source="Verifica su simap.ch"),
    "de": dict(earlier="Eingabefrist vorverlegt", later="Eingabefrist verlängert", halt="Verfahren unterbrochen",
               interrupted="Verfahren unterbrochen", stop="Prüfen Sie die Hinweise des Auftraggebers, bevor Sie sich auf die bisherige Frist verlassen.",
               paused="Fristen ausgesetzt", pause_check="Unterbrechung prüfen", restart="Verfahren wieder aufgenommen",
               many="{n} geänderte Ausschreibungen", before="Bisherige Eingabefrist für Angebote", current="Neue Eingabefrist für Angebote", past="Frist bereits abgelaufen",
               calendar="Falls die bisherige Frist in Ihrem Kalender steht, ersetzen Sie sie durch die neue.", check="Prüfen Sie sofort, wie viel Zeit für die Einreichung bleibt.",
               sent="Bereits gemeldete Ausschreibung", source="Auf simap.ch prüfen"),
    "fr": dict(earlier="Délai de remise des offres avancé", later="Délai de remise des offres prolongé", halt="Procédure suspendue",
               interrupted="Procédure interrompue", stop="Vérifiez les consignes de l’adjudicateur avant de vous fier à l’ancien délai.",
               paused="Délais suspendus", pause_check="Suspension à vérifier", restart="Reprise de la procédure",
               many="{n} appels d’offres modifiés", before="Ancien délai de remise des offres", current="Nouveau délai de remise des offres", past="Délai déjà passé",
               calendar="Si l’ancien délai figure dans votre calendrier, remplacez-le par le nouveau.", check="Vérifiez sans attendre le temps nécessaire au dépôt.",
               sent="Appel d’offres déjà signalé", source="Vérifier sur simap.ch"),
    "en": dict(earlier="Bid deadline brought forward", later="Bid deadline extended", halt="Procedure suspended",
               interrupted="Procedure interrupted", stop="Check the contracting authority’s instructions before relying on the previous deadline.",
               paused="Deadlines suspended", pause_check="Check possible suspension", restart="Procedure resumed",
               many="{n} tender amendments", before="Previous bid deadline", current="New bid deadline", past="Deadline already passed",
               calendar="If the previous deadline is in your calendar, change it to the new one.", check="Check right away how much time you need to submit.",
               sent="Tender we already sent you", source="Check on simap.ch"),
}


# The same offerDeadline holds requests to participate in a selective procedure.
_APPLICATION = {
    "it": ("Anticipata la scadenza per la domanda di partecipazione", "Prorogata la scadenza per la domanda di partecipazione",
           "Nuovo termine per la domanda di partecipazione", "Termine precedente per la domanda di partecipazione"),
    "de": ("Frist für Teilnahmeanträge vorverlegt", "Frist für Teilnahmeanträge verlängert",
           "Neue Frist für Teilnahmeanträge", "Bisherige Frist für Teilnahmeanträge"),
    "fr": ("Délai de remise des demandes de participation avancé", "Délai de remise des demandes de participation prolongé",
           "Nouveau délai de remise des demandes de participation", "Ancien délai de remise des demandes de participation"),
    "en": ("Application deadline brought forward", "Application deadline extended",
           "New deadline for requests to participate", "Previous deadline for requests to participate"),
}


_PRIOR_NOTICE = {
    "it": ("Termine del preavviso anticipato", "Termine del preavviso prorogato",
           "Nuovo termine del preavviso", "Termine precedente del preavviso"),
    "de": ("Frist der Vorankündigung vorverlegt", "Frist der Vorankündigung verlängert",
           "Neue Frist der Vorankündigung", "Bisherige Frist der Vorankündigung"),
    "fr": ("Délai de l’avis préalable avancé", "Délai de l’avis préalable prolongé",
           "Nouveau délai de l’avis préalable", "Ancien délai de l’avis préalable"),
    "en": ("Prior notice deadline brought forward", "Prior notice deadline extended",
           "New prior notice deadline", "Previous prior notice deadline"),
}


_HOLD_ADVICE = {
    "halt": ("Procedura sospesa. Il committente chiede di non inviare offerte fino a nuovo avviso. La data indicata non vale come scadenza.",
             "Verfahren unterbrochen. Der Auftraggeber bittet, bis auf Weiteres kein Angebot einzureichen. Das angezeigte Datum gilt nicht als Frist.",
             "Procédure suspendue. L’adjudicateur demande de ne déposer aucune offre jusqu’à nouvel avis. La date affichée ne fait pas foi.",
             "Procedure suspended. The contracting authority asks you not to submit a bid until further notice. Do not rely on the listed deadline."),
    "paused": ("Termini sospesi. Il committente annuncerà la ripresa e le nuove date su simap.ch.",
               "Fristen stehen still. Der Auftraggeber wird die Fortsetzung und neue Termine auf simap.ch bekannt geben.",
               "Délais suspendus. L’adjudicateur annoncera la reprise et les nouvelles dates sur simap.ch.",
               "Deadlines suspended. The contracting authority will announce resumption and new dates on simap.ch."),
    "pause_check": ("La rettifica segnala una sospensione. Verifica lo stato della gara prima di usare la data indicata.",
                    "Die Berichtigung erwähnt eine Unterbrechung. Verfahrensstand vor Verwendung der Frist prüfen.",
                    "La rectification signale une suspension. Vérifiez l’état de la procédure avant de retenir cette date.",
                    "The amendment mentions a suspension. Check the procedure status before relying on this date."),
}


def _special(row):
    if (row.get("projectType") == "prior_information" or
            "uniquement le present avis prealable" in rettifiche.fold(str(row.get("specificDeadlinesAndFormalRequirements") or ""))):
        return _PRIOR_NOTICE
    if row.get("processType") == "selective":
        return _APPLICATION


def _change_words(lang, row):
    words = _UPDATES[lang]
    special = _special(row)
    if special:
        return dict(words, **dict(zip(("earlier", "later", "current", "before"), special[lang])))
    return words


_DEADLINES = {
    "it": dict(request="Scadenza per la domanda di partecipazione", prior="Scadenza del preavviso",
               next="Prima scadenza per un’offerta in questa e-mail", next_request="Prima scadenza per una domanda di partecipazione in questa e-mail",
               next_prior="Prima scadenza in questa e-mail (preavviso)",
               unknown="Ora non indicata",
               later="{n} scadenze prorogate", earlier="{n} scadenze anticipate", mixed="{n} scadenze cambiate"),
    "de": dict(request="Frist für Teilnahmeanträge", prior="Frist der Vorankündigung",
               next="Früheste Eingabefrist in dieser E-Mail", next_request="Früheste Frist für einen Teilnahmeantrag in dieser E-Mail",
               next_prior="Früheste Frist in dieser E-Mail (Vorankündigung)",
               unknown="Uhrzeit nicht angegeben",
               later="{n} Fristen verlängert", earlier="{n} Fristen vorverlegt", mixed="{n} Fristen geändert"),
    "fr": dict(request="Délai de remise des demandes de participation", prior="Délai de l’avis préalable",
               next="Première échéance de remise d’une offre dans cet e-mail", next_request="Première échéance de remise d’une demande de participation dans cet e-mail",
               next_prior="Premier délai dans cet e-mail (avis préalable)",
               unknown="Heure non précisée",
               later="{n} délais prolongés", earlier="{n} délais avancés", mixed="{n} délais modifiés"),
    "en": dict(request="Deadline for requests to participate", prior="Prior notice deadline",
               next="Earliest bid deadline in this email", next_request="Earliest deadline for a request to participate in this email",
               next_prior="Earliest deadline in this email (prior notice)",
               unknown="Time not specified",
               later="{n} deadlines extended", earlier="{n} deadlines brought forward", mixed="{n} deadlines changed"),
}


def _colon(lang):
    return " : " if lang == "fr" else ": "


def _new_date(lang, title, kind, raw, *, subject=False):
    preposition = {"it": " al ", "fr": " au ", "en": " to ",
                   "de": " bis " if kind == "later" else " auf "}[lang]
    result = title + preposition + fdeadline(raw, lang, subject=subject)
    return L.it_dates(result) if lang == "it" else result


def _headline(lang, changes, *, subject=False):
    words = _change_words(lang, changes[0])
    if len(changes) == 1:
        return words[changes[0]["_change"].kind]
    kinds = {t["_change"].kind for t in changes}
    if not kinds <= {"earlier", "later"}:
        return words["many"].format(n=len(changes))
    key = next(iter(kinds)) if len(kinds) == 1 else "mixed"
    title = _DEADLINES[lang][key].format(n=len(changes))
    dates = {t["_change"].current["due"] for t in changes}
    # Do not collapse a midnight and a daytime deadline to the same official date.
    if (subject or lang == "fr") and len({d[:10] for d in dates}) == 1 and len({_last_day(d) for d in dates}) == 1:
        common = next(iter(dates))
        if key == "mixed":
            title = {"it": "{n} scadenze spostate", "fr": "{n} délais désormais fixés",
                     "de": "{n} Fristen verschoben", "en": "{n} deadlines moved"}[lang].format(n=len(changes))
        title = _new_date(lang, title, key, common if len(dates) == 1 else common[:10], subject=subject)
    return title


_EARLIER = {
    "it": dict(undated="Rettifica pubblicata",
               why="«Dei giorni scorsi»: bando ancora aperto che non ti avevamo ancora mandato.",
               first_one="Il bando qui sotto te lo mandiamo per la prima volta.",
               first="I {n} bandi qui sotto te li mandiamo per la prima volta.",
               check="I termini per richiedere i documenti e i sopralluoghi obbligatori potrebbero essere già passati: controlla subito.",
               one="1 bando dei giorni scorsi che non ti avevamo ancora mandato",
               many="{n} bandi dei giorni scorsi che non ti avevamo ancora mandato",
               mixed="{n} dei giorni scorsi che non ti avevamo ancora mandato",
               new="Nuovo · Pubblicato il {d}", old="Dei giorni scorsi · Pubblicato il {d}",
               more1="{p} altro bando sul sito", moren="{p} altri bandi sul sito"),
    "de": dict(undated="Berichtigung publiziert",
               why="«Früher publiziert»: noch offene Ausschreibung, die wir Ihnen erst jetzt senden.",
               first_one="Die folgende Ausschreibung senden wir Ihnen zum ersten Mal.",
               first="Die {n} folgenden Ausschreibungen senden wir Ihnen zum ersten Mal.",
               check="Fristen für den Bezug der Unterlagen und Pflichtbesichtigungen können bereits vorbei sein: Prüfen Sie sie sofort.",
               one="1 früher publizierte, noch offene Ausschreibung",
               many="{n} früher publizierte, noch offene Ausschreibungen",
               new="Neu publiziert · {d}", old="Früher publiziert · {d}",
               more1="{p} weitere Ausschreibung", moren="{p} weitere Ausschreibungen"),
    "fr": dict(undated="Rectification publiée",
               why="« Publié précédemment » : appel d’offres encore ouvert que nous ne vous avions pas encore envoyé.",
               first_one="Vous recevez l’appel d’offres ci-dessous pour la première fois.",
               first="Vous recevez les {n} appels d’offres ci-dessous pour la première fois.",
               check="Les délais pour demander les documents et les visites obligatoires sont peut-être déjà passés. Vérifiez sans tarder.",
               one="1 appel d’offres publié précédemment, encore ouvert",
               many="{n} appels d’offres publiés précédemment, encore ouverts",
               new="Nouveau · Publié le {d}", old="Publié précédemment · {d}",
               more1="{p} autre appel d’offres sur le site", moren="{p} autres appels d’offres sur le site"),
    "en": dict(undated="Correction published",
               why="“Earlier tender”: still open, and we hadn’t sent it to you before.",
               first_one="We’re sending you the tender below for the first time.",
               first="We’re sending you the {n} tenders below for the first time.",
               check="Deadlines for requesting documents and dates for mandatory site visits may have passed. Check now.",
               one="1 earlier tender still open",
               many="{n} earlier tenders still open",
               new="New · Published on {d}", old="Earlier tender · Published on {d}",
               more1="{p} more tender on the website", moren="{p} more tenders on the website"),
}


def _count(s, total):
    if "breakdown" in s:
        return s["breakdown"]
    return s["n1"] if total == 1 else s["nn"].format(n=total)


_OPEN = {"de": "Ausschreibungen ansehen", "fr": "Voir les appels d’offres",
         "it": S["it"]["web"], "en": S["en"]["web"]}


_BUYER_WORKS = {
    "it": "Il committente indica lavori di costruzione",
    "de": "Bauarbeiten laut Auftraggeber",
    "fr": "Travaux de construction selon l’adjudicateur",
    "en": "Listed as construction work by the contracting authority",
}

_WORKS = {
    "it": "Abbiamo allargato «Lavori di costruzione»: adesso comprende anche i bandi che il committente classifica "
          "come lavori di costruzione, pur con un codice CPV di un altro settore.",
    "de": "Neu melden wir unter «Bauarbeiten» auch Ausschreibungen, die der Auftraggeber so einstuft, selbst wenn der "
          "CPV-Code zu einer anderen Branche gehört.",
    "fr": "Nous avons élargi « Travaux de construction » : ce secteur comprend désormais aussi les appels d’offres "
          "que l’adjudicateur classe comme travaux de construction, même si leur code CPV relève d’un autre secteur.",
    "en": "We’ve widened “Construction work”: it now also includes tenders the contracting authority lists as construction "
          "work, even if the CPV code is for another sector.",
}

_WORKS_END = {
    "it": "Non devi cambiare l’iscrizione.", "de": "Sie müssen Ihr Abo nicht ändern.",
    "fr": "Vous n’avez rien à modifier.", "en": "You don’t need to change anything.",
}

_HEADINGS = {
    "it": (("Bando rettificato", "Bandi rettificati"), ("Bando dei giorni scorsi", "Bandi dei giorni scorsi")),
    "de": (("Berichtigte Ausschreibung", "Berichtigte Ausschreibungen"),
           ("Früher publizierte, noch offene Ausschreibung", "Früher publizierte, noch offene Ausschreibungen")),
    "fr": (("Appel d’offres rectifié", "Appels d’offres rectifiés"),
           ("Appel d’offres publié précédemment, encore ouvert", "Appels d’offres publiés précédemment, encore ouverts")),
    "en": (("Corrected tender", "Corrected tenders"), ("Earlier tender", "Earlier tenders")),
}


def _works_only(t, bs):
    return ("45" in (bs or ()) and t.get("orderType") == "construction"
            and str(t.get("cpvCode") or "")[:2] not in bs)


def _sector(lang, t, bs, *, compact=False):
    code = str(t.get("cpvCode") or "")[:2]
    div = dname(code, lang, t.get("cpvLabel"))
    if not _works_only(t, bs):
        return div
    label = ("Lavori di costruzione secondo il committente" if lang == "it" and not compact
             else _BUYER_WORKS[lang])
    if lang == "it" and compact and div and not div.startswith("CPV "):
        return _BUYER_WORKS[lang] + ", ma il codice CPV indica «" + div + "»."
    if div and not div.startswith("CPV "):
        div = ("CPV : " if lang == "fr" else "CPV: ") + div
    return " · ".join(filter(None, (label, div)))


_FIRST_CORRECTIONS = {
    "it": dict(one="1 bando rettificato", many="{n} bandi rettificati",
               short=("1 rettificato", "{n} rettificati"), suffix=" che non ti avevamo ancora mandato",
               correction_one="La rettifica la trovi su simap.ch.",
               correction="Che cosa è stato rettificato lo trovi su simap.ch."),
    "de": dict(one="1 berichtigte Ausschreibung", many="{n} berichtigte Ausschreibungen",
               suffix=", die wir Ihnen erst jetzt senden", correction="Was berichtigt wurde, sehen Sie auf simap.ch."),
    "fr": dict(one="1 appel d’offres rectifié", many="{n} appels d’offres rectifiés",
               suffix=" que nous vous envoyons pour la première fois",
               correction_one="La rectification figure sur simap.ch.",
               correction="Les rectifications figurent sur simap.ch."),
    "en": dict(one="1 corrected tender", many="{n} corrected tenders",
               suffix=", sent to you for the first time", correction="See simap.ch for what was corrected."),
}


def _digest_words(lang, rows, cutoff, bs, window_start=None):
    # Classificazione unica per ordine, etichette e totali, incluso il +N.
    s = S[lang]
    groups = {kind: [] for kind in ("new", "corrected", "old")}
    for row in rows:
        groups[_group(row, cutoff)].append(row)
    fresh, corrected, earlier = map(len, groups.values())
    if not earlier and not corrected:
        return s
    _publication_labels(lang, rows, cutoff, True)
    words, corr = _EARLIER[lang], _FIRST_CORRECTIONS[lang]
    parts = [_count(s, fresh)] if fresh else []
    headings = {}
    if fresh:
        headings["new"] = s["h1" if fresh == 1 else "hn"]
    if corrected:
        phrase = corr["one" if corrected == 1 else "many"]
        if fresh and "short" in corr:
            phrase = corr["short"][corrected > 1]
        parts.append(phrase.format(n=corrected) + ("" if earlier or fresh else corr["suffix"]))
        headings["corrected"] = _HEADINGS[lang][0][corrected > 1]
    details = []
    if earlier:
        key = "mixed" if parts and "mixed" in words else "one" if earlier == 1 else "many"
        parts.append(words[key].format(n=earlier))
        headings["old"] = _HEADINGS[lang][1][earlier > 1]
        details.append(words["why"])
    if any(_works_only(t, bs) and "" < iso_day(t.get("publicationDate")) < cutoff for t in rows):
        details.append(_WORKS[lang] + " " + _WORKS_END[lang])
    n = corrected + earlier
    warning = words["first_one"] if n == 1 else words["first"].format(n=n)
    correction = corr.get("correction_one", corr["correction"]) if corrected == 1 else corr["correction"]
    check = (correction + " " if corrected else "") + words["check"]
    return dict(s, breakdown=" + ".join(parts), counts=parts, details=details,
                headings=headings if len(parts) > 1 else {}, warning=warning,
                check=check, web=_OPEN[lang], more1=words["more1"], moren=words["moren"])


def _passed(raw, today):
    if raw[:10] != today:
        return raw[:10] < today
    now = datetime.datetime.now(rettifiche.ZURICH)
    return midnight(raw) or (len(raw) > 10 and now.date().isoformat() == today and raw[11:16] <= now.strftime("%H:%M"))


_SUBJECT = {
    "it": ("Scadenza anticipata al ", "Scadenza prorogata al ", "Procedura ripresa, nuova scadenza: "),
    "de": ("Eingabefrist vorverlegt auf ", "Eingabefrist verlängert bis ", "Verfahren wieder aufgenommen, neue Frist: "),
    "fr": ("Délai avancé au ", "Délai prolongé au ", "Reprise de la procédure, nouveau délai : "),
    "en": ("Deadline brought forward to ", "Deadline extended to ", "Procedure resumed, new deadline: "),
}


def _short_title(raw, limit=42):
    """Leave room for the date. Avoid cutting through a word or leaving a dangling separator."""
    text = " ".join(str(raw or "").split())
    if len(text) <= limit:
        return text
    # Some simap titles separate the location and the lot with an underscore.
    cut = max(text.rfind(" ", 0, limit), text.rfind("_", 0, limit))
    short = text[:cut].rstrip(" ,.:;–—-/|") if cut >= 12 else ""
    short = re.sub(r" (?:à|au|de|du|di|in|im|am|für|the|and|et|e|und)$", "", short, flags=re.I)
    return (short or text[:limit - 1].rstrip()) + "…"


def _update_subject(lang, changes, total, news=None):
    title = _headline(lang, changes, subject=True)
    row = changes[0]
    first = row["_change"]
    # Do not let a date used internally during a hold reach the subject.
    if len(changes) == 1 or (first.kind in rettifiche.HOLDS and
                             any(t["_change"].kind != first.kind for t in changes)):
        detail = _change_words(lang, row)[first.kind]
        if first.kind in ("earlier", "later", "restart"):
            index = ("earlier", "later", "restart").index(first.kind)
            if _special(row) and first.kind != "restart":
                detail = _new_date(lang, detail, first.kind, first.current["due"], subject=True)
            else:
                detail = _SUBJECT[lang][index] + fdeadline(first.current["due"], lang, subject=True)
                if lang == "it":
                    detail = L.it_dates(detail)
        reference = _short_title(row.get("title")) or clip(first.current["number"], 32)
        if reference:
            detail += _colon(lang) + reference
        title = detail if len(changes) == 1 else title + " (" + detail + ")"
    if total:
        title += " | " + _count(news or S[lang], total)
    return plain(title)


def _update_card(lang, t, today, multiple, as_html, *, compact=False, tight=False):
    change = t["_change"]
    words, s = _change_words(lang, t), S[lang]
    kind = change.kind
    warning = kind != "later" and kind != "restart"
    number = clip(change.current["number"], 32)
    reference = s["publication"] + " " + number if number else ""
    status = words["sent"] + " · " + words[kind]
    ref = " · ".join(filter(None, (status, reference)))
    title = clip(t.get("title"), 220)
    buyer = clip(t.get("buyerName"), 140)
    url = tender_url(lang, t)
    official = f'https://www.simap.ch/{lang}/project-detail/{t["projectId"]}'
    new = old = new_note = ""
    if kind == "interrupted":
        advice = words["stop"]
    elif kind in ("halt", "paused", "pause_check"):
        # Nessuna data tecnica, nessun conto alla rovescia, nessun invito a presentare un'offerta.
        advice = _HOLD_ADVICE[kind][("it", "de", "fr", "en").index(lang)]
    else:
        raw = change.current["due"]
        new = fdeadline(raw, lang)
        new_note = _midnight_note(raw, lang, as_html, today=today)
        if len(raw) == 10:
            new += " · " + _DEADLINES[lang]["unknown"]
        if kind != "restart":
            old = fdeadline(change.before["due"], lang, previous=True)
        past = _passed(raw, today)
        advice = words["past" if past else "check" if warning else "calendar"]
    if compact:
        title = _short_title(title, 42 if multiple or tight else 80)
        buyer = _short_title(buyer, 33 if multiple else 42)
    if not as_html:
        if compact:
            title += " → " + url
        lines = [ref, title, s["buyer"] + _colon(lang) + buyer if buyer else ""]
        if new:
            lines.extend((words["current"] + " · " + new, new_note))
        if old:
            lines.append(words["before"] + " · " + old)
        lines.extend((words["source"] + " → " + official, advice))
        if not compact:
            lines.append(s["open"] + " → " + url)
        return "\n".join(filter(None, lines))

    # Strike the superseded deadline, leaving the equivalent simap.ch time legible.
    old_date, sep, published = old.partition(" (")
    old_html = f"<s>{esc(old_date)}</s>" + esc(sep + published)
    # Keep the publication number and its version together on phones.
    ref_html = esc(ref)
    if re.fullmatch(r"\d{1,10}-\d{1,3}", number):
        ref_html = esc(status) + ' · <span style="white-space:nowrap">' + esc(reference) + '</span>'
    accent = RED if warning else BRASS
    if compact:
        # The linked title opens the tender. Keep each amendment with both of its dates.
        inset, size, height = (4, 13, 16) if multiple or tight else (8, 15, 19)
        heading = "h2" if multiple else "h1"
        buyer_html = (f'<p class="tm" style="margin:2px 0 0;color:{MUTED}">'
                      f'{esc(s["buyer"] + _colon(lang) + buyer)}</p>') if buyer else ""
        current = (f'<p class="tx" style="margin:{inset-2}px 0 0;font-weight:700;font-size:{size}px;line-height:{height}px">'
                   f'{esc(words["current"])} · {esc(new)}{new_note}</p>') if new else ""
        previous = (f'<p class="tm" style="margin:2px 0 0;color:{MUTED}">'
                    f'{esc(words["before"])} · {old_html}</p>') if old else ""
        return (
            f'<table {TABLE} width="100%" class="bc" bgcolor="{CARD}" style="border-top:3px solid {accent}">'
            f'<tr><td bgcolor="{BLACK}" style="padding:{inset}px 12px;{FT};background-color:{BLACK}">'
            f'<{heading} style="margin:0;font-size:13px;line-height:16px;letter-spacing:-.32px;color:{IVORY}">{ref_html}</{heading}></td></tr>'
            f'<tr><td class="terms tx" style="padding:{inset}px 12px;{FT};font-size:13px;line-height:{16 if multiple or tight else 17}px;'
            f'color:{INK};overflow-wrap:anywhere">'
            f'<h2 style="margin:0;font-size:{size+1}px;line-height:{height+1}px"><a class="tx" href="{esc(url)}" '
            f'style="color:{INK}">{esc(title)}</a></h2>{buyer_html}{current}{previous}'
            f'<p style="margin:{inset-2}px 0 0"><a class="tb" href="{esc(official)}" style="color:{BRASS_TX};'
            f'font-weight:700">{esc(words["source"])}{NBSP}→</a> · {esc(advice)}</p></td></tr></table>')
    previous = (f'<p class="tm" style="margin:4px 0 0;font-size:15px;line-height:22px;color:{MUTED}">'
                f'{esc(words["before"])} · {old_html}</p>') if old else ""
    dates = (f'<p class="e tm" style="margin:0 0 3px;font-size:11px;line-height:16px;color:{MUTED}">'
             f'{esc(words["current"])}</p><p class="tx" style="margin:0;color:{INK};'
             f'font-size:23px;font-weight:700;line-height:29px">{esc(new)}{new_note}</p>{previous}') if new else ""
    buyer_line = (f'<p class="tm" style="margin:5px 0 0;font-size:14px;line-height:20px;color:{MUTED}">'
                  f'<span class="e tb" style="font-size:10px;color:{BRASS_TX}">{esc(s["buyer"])}</span>{NBSP} {esc(buyer)}</p>') if buyer else ""
    action = (f'<p style="margin:16px 0 0;font-weight:700"><a class="tb" href="{esc(url)}" '
              f'style="color:{BRASS_TX}">{esc(s["open"])}{NBSP}→</a></p>')
    return (
        f'<table {TABLE} width="100%" class="bc" bgcolor="{CARD}" style="border:1px solid {LINE};'
        f'border-top:3px solid {accent}"><tr><td class="cp terms" style="padding:20px;{FT};overflow-wrap:anywhere">'
        f'<p class="e tb" style="margin:0 0 7px;font-size:11px;line-height:16px;color:{BRASS_TX}">{ref_html}</p>'
        f'<h2 style="margin:0;font-size:18px;line-height:24px"><a class="tx" href="{esc(url)}" '
        f'style="text-decoration:none;color:{INK}">{esc(title)}</a></h2>{buyer_line}'
        f'<div style="margin:16px 0 0;border-top:1px solid {LINE};padding:15px 0 0">{dates}'
        f'<p style="margin:14px 0 0;font-size:14px;line-height:22px"><a class="tb" href="{esc(official)}" '
        f'style="color:{BRASS_TX};font-weight:700">{esc(words["source"])}{NBSP}→</a></p>'
        f'<p class="tx" style="margin:10px 0 0;font-size:15px;line-height:22px;'
        f'color:{INK}">{esc(advice)}</p></div>{action}</td></tr></table>')


def _publication_line(row):
    label = row.get("_publication")
    number = row.get("_reference")
    line = ""
    if label:
        # The wording identifies each group even without colour.
        bg, ink = (CHIP, BRASS_TX) if row["_earlier"] else (INK, IVORY)
        line = (f'<span style="display:inline-block;margin-bottom:7px;padding:4px 8px;'
                f'background-color:{bg};color:{ink};border-left:4px solid {BRASS};'
                f'font-size:14px;line-height:19px;font-weight:700">{esc(label)}</span>')
    if number:
        line += (f'<p class="tb" style="margin:0 0 6px;font-size:15px;line-height:20px;'
                 f'font-weight:700;color:{BRASS_TX}">{esc(number)}</p>')
    return line


def _summary(lang, s, shown, today):
    """Solo le schede del nuovo elenco. Ogni rettifica ha già il proprio termine."""
    dates = [(rettifiche.deadline(t.get("offerDeadline")), t) for t in shown]
    valid = [(d, t) for d, t in dates if d and not _passed(d, today)]
    if not valid:
        return False, "", ""
    first, row = min(valid, key=lambda pair: (pair[0][:10], pair[0][11:] or "24:00"))
    words = _DEADLINES[lang]
    special = _special(row)
    key = "next_request" if special is _APPLICATION else "next_prior" if special is _PRIOR_NOTICE else "next"
    if row is shown[0]:
        return False, "", ""
    name = _short_title(row.get("title"), 45) or clip(row.get("publicationNumber"), 45)
    if not name:
        return False, "", ""
    summary = words[key] + _colon(lang) + fdeadline(first, lang)
    if len(first) == 10:
        summary += " (" + words["unknown"] + ")"
    summary += " – " + name
    return bool(due(first, today, lang)), summary, tender_url(lang, row)


def _summary_link(summary):
    urgent, label, url = summary
    marker = "▲" + NBSP if urgent else ""
    return (f'<a href="{esc(url)}" style="color:inherit;text-decoration:none">'
            f'{marker}{esc(label)}</a>')


def _web_label(lang, s, ks, bs):
    # Come list_url, consideriamo solo i filtri effettivamente applicati alla lista.
    canton = ks[0] if ks and len(ks) == 1 else None
    sector = bs and len(bs) == 1
    if lang in ("it", "en"):
        return S[lang]["web"]
    if not (canton or sector) or s["web"] != S[lang]["web"]:
        return s["web"]
    if canton and not sector:
        name = kname(canton, lang)
        return {"de": f"Neue Ausschreibungen im Kanton {name} auf der Website",
                "fr": f"Nouveaux appels d’offres du canton {L.canton_of(canton, name, 'fr')} sur le site"}[lang]
    return {"de": "Neue Ausschreibungen auf der Website", "fr": "Nouveaux appels d’offres sur le site"}[lang]


def grouped(rows, cutoff):
    """Stable partition before localisation, fitting and display, preserving urgency within each group."""
    # Mantieni la precedenza e l’urgenza della selezione al limite delle 40 schede.
    def previous(row):
        day = iso_day(row.get("publicationDate"))
        return bool(day and day < cutoff)
    return sorted(rows, key=previous) if cutoff else rows


_TWINS = {
    "it": ("Due pubblicazioni distinte con lo stesso titolo: controlla tutte e due.",
           "{n} pubblicazioni distinte con lo stesso titolo: controllale tutte."),
    "de": ("Zwei separate Publikationen mit gleichem Titel: Öffnen Sie beide.",
           "{n} separate Publikationen mit gleichem Titel: Öffnen Sie alle."),
    "fr": ("Deux publications distinctes portent le même titre : ouvrez les deux.",
           "{n} publications distinctes portent le même titre : ouvrez-les toutes."),
    "en": ("Same title, two separate publications: check both.",
           "Same title, {n} separate publications: check all of them."),
}


_DIFFERENT = {
    "it": ("Stesso titolo, lavori diversi: apri tutti e due.", "Stesso titolo, lavori diversi: aprili tutti e {n}."),
    "de": ("Gleicher Titel, unterschiedliche Arbeiten: Öffnen Sie beide Ausschreibungen.",
           "Gleicher Titel, unterschiedliche Arbeiten: Öffnen Sie alle {n} Ausschreibungen."),
    "fr": ("Même titre, travaux différents : ouvrez les deux appels d’offres.",
           "Même titre, travaux différents : ouvrez les {n} appels d’offres."),
    "en": ("Same title, different work: open both tenders.", "Same title, different work: open all {n} tenders."),
}

_LETTERS = re.compile(r"[^\W\d_]+")
_CONTACT = re.compile(
    r"[@<>]|(?:\d\D*){6}|\b(?:e-?mail|mailto|tel|tél|telefon\w*|téléphone|mobile|fax|cellulare|"
    r"contact\w*|kontakt\w*|contatt\w*|responsab\w*|ansprech\w*|referente|renseignements|auskunft|"
    r"rivolgersi|informazioni|appeler|chiamare|anrufen|sachbearbeiter\w*|projektleiter\w*|"
    r"herrn?|frau|madame|monsieur|mme|mlle|signor\w*|sig|ing|arch|dr|dott|mr|mrs|ms|phone)\b|"
    r"\s(?:\[at\]|\(at\)|at)\s.*(?:dot|\.)", re.I)


def _safe_excerpt(line):
    # In caso di dubbio rinunciamo all’intero gruppo, senza ritagliare o anonimizzare la frase.
    line = unicodedata.normalize("NFKC", line)
    if not line or len(line) > 140 or _CONTACT.search(line) or any(unicodedata.category(c) == "Cf" for c in line):
        return False
    words = _LETTERS.findall(line)
    if any(w.casefold() in L.FIRST_NAMES for w in words):
        return False
    # Anche nomi non in elenco, iniziali, cognomi composti e firme in maiuscolo.
    names = [w for w in words if w.casefold() not in {"de", "di", "del", "della", "van", "von", "der", "da"}]
    return not any(a[0].isupper() and b[0].isupper() for a, b in zip(names, names[1:]))


def _excerpts(group):
    """Una parola distingue una gara solo se manca in tutte le descrizioni sorelle."""
    descriptions = []
    counts = Counter()
    for row in group:
        raw = row.get("description")
        if not isinstance(raw, str):
            return []
        paragraphs = []
        unique = set()
        for line in unicodedata.normalize("NFC", _html.unescape(raw)).splitlines():
            line = line.strip()
            words = {w.casefold() for w in _LETTERS.findall(line) if len(w) >= 5}
            paragraphs.append((line, words))
            unique.update(words)
        descriptions.append(paragraphs)
        counts.update(unique)
    result = []
    for paragraphs in descriptions:
        first = next((line for line, words in paragraphs if any(counts[w] == 1 for w in words)), "")
        if not _safe_excerpt(first):
            return []
        result.append(first)
    return result


def _mark_twins(lang, s, shown, changes):
    """Riunisci solo schede visibili, a parità di gruppo e di scadenza."""
    def identity(row):
        return (clip(row.get("title"), 220), clip(row.get("buyerName"), 140),
                rettifiche.deadline(row.get("offerDeadline")))

    def publication(row):
        return row.get("publicationNumber") or row.get("publicationId") or row.get("projectId")

    groups, references = {}, {}
    for row in shown + list(changes):
        references.setdefault(identity(row), set()).add(publication(row))
    for row in shown:
        key = identity(row)
        number = clip(row.get("publicationNumber"), 32)
        if number and len(references[key]) > 1:
            row["_reference"] = s["publication"] + " " + number
        groups.setdefault((bool(row.get("corrected")), row.get("_earlier", False), key), []).append(row)
    # Avvicina le gemelle senza attraversare un titoletto. Per scegliere gli
    # estratti, invece, devono essere considerate tutte, anche tra tipi diversi.
    shown.clear()
    families = {}
    for (_, _, key), group in groups.items():
        shown.extend(group)
        families.setdefault(key, []).extend(group)
    for family in families.values():
        count = len({publication(row) for row in family})
        if count > 1:
            excerpts = _excerpts(family)
            labels = _DIFFERENT if excerpts else _TWINS
            family[0]["_twins"] = labels[lang][count > 2].format(n=count)
            for row, excerpt in zip(family, excerpts):
                row["_excerpt"] = excerpt


def _digest(lang, rows, since, cutoff, changes, cap, today, ks, bs, window_start):
    rows = [dict(t) for t in (rows or []) if isinstance(t, dict)]
    cutoff = iso_day(since if cutoff is None else cutoff)
    rows = grouped(rows, cutoff)
    changes = _shown(changes, cap)
    shown = _shown(rows, None if cap is None else cap - len(changes))
    s = _digest_words(lang, rows, cutoff, bs, window_start)
    if "breakdown" in s:
        # Riunisci anche le rettifiche di giorni diversi in ordine di urgenza, senza cambiare il +N.
        rank = {"new": 0, "corrected": 1, "old": 2}
        def display_order(t):
            group = _group(t, cutoff)
            due = rettifiche.deadline(t.get("offerDeadline")) or "9999-12-31"
            return rank[group], due if group == "corrected" else ""
        shown = sorted(shown, key=display_order)
    if s.get("headings"):
        starts = {}
        for i, row in enumerate(shown):
            starts.setdefault(_group(row, cutoff), i)
        s["headings"] = {i: s["headings"][kind] for kind, i in starts.items()}
    _mark_twins(lang, s, shown, changes)
    if "warning" in s:
        # Le gemelle possono spostare la prima rettifica. Se è oltre il limite,
        # l’avvertenza accompagna il +N.
        s["warning_at"] = next((i for i, t in enumerate(shown)
                                if t.get("corrected") or t.get("_earlier")), len(shown))
    if changes or "breakdown" in s:
        since = ""
        # Le pagine attuali filtrano ancora soltanto per CPV.
        if bs == ["45"] and any(str(t.get("cpvCode"))[:2] != "45" for t in rows):
            bs = []
    elif any(iso_day(t.get("publicationDate")) < iso_day(since) for t in rows):
        # An unsuccessful delivery or a silent scan can leave older items in a normal e-mail.
        s = dict(s, since=_PREVIOUS[lang])
    for t in shown:
        raw = t.get("offerDeadline")
        local = rettifiche.deadline(raw)
        if changes or "breakdown" in s or midnight(raw) or midnight(local):
            t["offerDeadline"] = local
    night = any(midnight(t.get("offerDeadline")) for t in shown)
    if night or any(t.get("_twins") or t.get("_reference") for t in shown) or changes or "breakdown" in s:
        s = dict(s, compact=True)
    summary = _summary(lang, s, shown, today)
    subject = _update_subject(lang, changes, len(rows), s) if changes else subject_of(lang, rows, ks, s)
    s = dict(s, web=_web_label(lang, s, ks, bs), brief=bool(changes and shown))
    # Una rettifica in testa può sommare avvertenza, tre conteggi e una
    # variazione di scadenza. In quel caso usiamo la stessa spaziatura
    # delle variazioni multiple e teniamo l’avvertenza prima della scheda.
    s["tight"] = bool(s["brief"] and ("breakdown" in s or len(changes) > 1))
    return s, rows, shown, changes, since, subject, summary, list_url(lang, ks, bs)


def _band(lang, s, total, since, ks, bs, deadline_summary, web, changes) -> str:
    home = esc(f"{SITE}/{lang}/")
    eyebrow = since_label(s, since, lang)
    if s["brief"]:
        # The amendment itself is the masthead. Avoid repeating its status and the counts.
        return ""
    # In questi avvisi la scelta completa e il collegamento sono già in fondo.
    compact = s.get("compact", False)
    sel = ""
    if ks is not None and not changes and not compact:
        kn = [kname(k, lang) for k in ks[:4]] or [s["all_k"]]
        bn = [dname(b, lang) for b in bs[:3]] or [s["all_b0"]]     # «Settori: tutti», not «Settori: tutti i settori»
        lab = (f'<td valign="top" style="padding:3px 14px 6px 0;{FT};font-size:10px;line-height:16px;font-weight:700;'
               f'letter-spacing:1.4px;text-transform:uppercase;color:{GOLD};white-space:nowrap">')
        val = f'<td valign="top" style="padding:0 0 6px;{FT};font-size:14px;line-height:20px;color:{IVORY}">'
        sel = (f'<table {TABLE} style="margin:0 0 10px">'
               f'<tr>{lab}{s["k1"] if len(ks) == 1 else s["kn"]}</td>{val}{esc(_regions(lang, kn, max(0, len(ks) - 4)))}</td></tr>'
               f'<tr>{lab}{s["b1"] if len(bs) == 1 else s["bn"]}</td>{val}{esc(_list(bn, max(0, len(bs) - 3)))}</td></tr>'
               '</table>')
    alert = ""
    if not changes and deadline_summary[1]:
        style = "font-weight:700;color:" + (HOT if deadline_summary[0] else IVORY)
        size = "font-size:16px;line-height:20px" if compact else "font-size:18px;line-height:22px"
        alert = (f'<p style="margin:0 0 10px;{FT};{size};{style}">'
                 f'{_summary_link(deadline_summary)}</p>')
    jump = (
        f'<p style="margin:0;{FT};font-size:14px;line-height:20px"><a href="{esc(web)}" style="color:{LINK_D};'
        f'text-decoration:underline">{esc(s["web"])}{NBSP}→</a></p>') if total and not changes and not compact else ""
    if compact and not changes:
        counts = s.get("counts") or [_count(s, total)]
        title = esc(counts[0])
        for count in counts[1:]:
            title += (f' <span style="display:block;margin-top:3px;font-size:18px;line-height:22px;'
                      f'color:{LINK_D}">+ {esc(count)}</span>')
        heading = (f'<h1 style="margin:0 0 8px;{FT};font-size:21px;line-height:25px;text-wrap:balance;'
                   f'color:{IVORY}">{title}</h1>')
    elif changes:
        title = _headline(lang, changes)
        heading = (f'<h1 class="fd hl" style="margin:0 0 12px;{FD};font-size:30px;line-height:34px;'
                   f'color:{IVORY}">{esc(title)}</h1>')
        if total:
            heading += (f'<p style="margin:0 0 12px;{FT};font-size:16px;line-height:22px;'
                        f'color:{BODY}">+ {esc(_count(s, total))}</p>')
    else:
        heading = (
            f'<h1 class="fd hl" style="margin:0 0 16px;{FD};font-size:30px;line-height:34px;font-weight:400;'
            f'mso-line-height-rule:at-least;text-transform:uppercase;color:{IVORY}">'
            f'<span class="hn" style="font-size:60px;line-height:62px;color:{GOLD}">{total}</span><br>'
            f'{esc(s["h1"] if total == 1 else s["hn"])}</h1>')
    padding = "12px 32px 4px" if compact else "24px 32px 26px"
    margin = "12px 0 4px" if compact else "22px 0 8px"
    inner = (
        f'<tr><td class="px" style="padding:{padding};{FT};color:{BODY}">'
        f'<table {TABLE}><tr>'
        f'<td width="34" height="34" align="center" valign="middle" class="fd" style="width:34px;height:34px;'
        f'border:1px solid {FIELD};border-bottom:3px solid {BRASS};{FD};font-size:24px;line-height:32px;'
        f'mso-line-height-rule:exactly"><a href="{home}" style="color:{IVORY};text-decoration:none">A</a></td>'
        f'<td class="fd wm" style="padding-left:12px;{FD};font-size:20px;line-height:24px;letter-spacing:1px;'
        f'text-transform:uppercase"><a href="{home}" style="color:{IVORY};text-decoration:none">'
        f'{esc(L.T["site"][lang])}</a></td></tr></table>'
        f'<p style="margin:{margin};{FT};font-size:11px;line-height:16px;font-weight:700;letter-spacing:1.8px;'
        f'text-transform:uppercase;color:{GOLD}">{esc(eyebrow)}</p>'
        f'{heading}{sel}{alert}{jump}'
        '</td></tr>')
    return (f'<tr><td align="center" bgcolor="{BLACK}" style="background-color:{BLACK}">{_ghost(inner)}</td></tr>'
            f'<tr><td class="rl" height="3" bgcolor="{BRASS}" style="height:3px;font-size:0;line-height:3px;'
            f'mso-line-height-rule:exactly;background-color:{BRASS}">&nbsp;</td></tr>')


def _label(lang, s, t):
    if _special(t) is _APPLICATION:
        return _DEADLINES[lang]["request"]
    if _special(t) is _PRIOR_NOTICE:
        return _DEADLINES[lang]["prior"]
    return s["dl"]


def _chip(lang, s, t, today) -> str:
    """The deadline: an outlined chip, or within 7 days a filled red one with ▲ and the site's words."""
    raw = t.get("offerDeadline")
    when = esc(fdeadline(raw, lang)) or "–"
    note = _midnight_note(raw, lang, True, today=today)
    rel = due(raw, today, lang)
    if note and not rel:
        note = f'<div class="tx" style="color:{INK}">{note}</div>'
    big = f'margin:0;{FD};font-size:19px;line-height:23px'
    if rel:
        rel += " · " + _label(lang, s, t)
        color = ";color:#ffffff" if note else ""
        padding = "6px 7px 7px" if note else "7px 12px 8px"
        return (f'<table {TABLE} align="left"><tr><td bgcolor="{RED}" style="padding:{padding};{FT}{color}">'
                f'<p class="e" style="margin:0;font-size:10px;line-height:14px;color:#ffffff">▲{NBSP}{esc(rel)}</p>'
                f'<p class="fd" style="{big};color:#ffffff">{when}</p>{note}</td></tr></table>')
    padding = "5px 6px 6px" if note else "6px 11px 7px"
    return (f'<table {TABLE} align="left"><tr><td class="ch" bgcolor="{CHIP}" style="border:1px solid {BRASS};'
            f'padding:{padding};{FT}"><p class="e tb" style="margin:0;font-size:10px;'
            f'line-height:14px;color:{BRASS_TX}">{esc(_label(lang, s, t))}</p><p class="fd tx" style="{big};color:{INK}">{when}</p>{note}'
            '</td></tr></table>')


_PREHEADER_PAD = "&#847;&zwnj;&nbsp;" * 40


def _compact_notes(doc, *, compact=False):
    if compact and not fits(doc):
        style = "margin:0;font-size:14px;line-height:14px"
        doc = doc.replace(f'<p style="{style}">', '<p class="gap">')
        doc = doc.replace("</style>", f".gap{{{style}}}</style>", 1)
    return doc


def _before_card(s, i, as_html):
    heading = s.get("headings", {}).get(i, "")
    warning = i == s.get("warning_at")
    if not as_html:
        lines = [s["warning"] + " " + s["check"], ""] if warning else []
        if heading:
            lines.append(heading)
        return lines
    divider = f"padding-top:8px;border-top:3px solid {INK};" if i else ""
    if warning and heading and divider:
        # Il separatore apre l’intero gruppo, avvertenza compresa.
        section = f'<div style="{divider}">'
        divider = ""
    else:
        section = ""
    size = 16 if heading in _HEADINGS["de"][1] else 18
    title = (f'<h2 class="tx" style="margin:0 0 6px;{divider}{FT};font-size:{size}px;line-height:22px;'
             f'color:{INK}">{esc(heading)}</h2>' if heading else "")
    if not warning:
        return title
    size, height, gap = (14, 18, 8) if s["tight"] or heading else (15, 20, 14)
    spacing = "letter-spacing:-.23px;" if size == 14 else ""
    note = (f'<p class="tx" style="margin:0 0 {gap}px;padding-left:12px;border-left:4px solid {BRASS};'
            f'{FT};font-size:{size}px;line-height:{height}px;{spacing}color:{INK}">'
            f'<strong>{esc(s["warning"])}</strong> {esc(s["check"])}</p>')
    return section + note + title + ("</div>" if section else "")


def _card(lang, s, t, today, bs=None) -> str:
    """One tender: where and what (eyebrow), the title, the contracting authority, the deadline, the link."""
    url = esc(tender_url(lang, t))
    place = _place(lang, t, compact=True)
    div = _sector(lang, t, bs, compact=s.get("compact", False))
    eyebrow = esc(" · ".join(x for x in (place, div) if x))
    note = _correction_note(s, t)
    correction = f'<p class="tx">{esc(note)}</p>' if note else ""
    buyer = esc(clip(t.get("buyerName"), 140))
    compact = s.get("compact", False) or bool(t.get("corrected"))
    intro = (f'<p class="tx" style="margin:0 0 7px;{FT};font-size:15px;line-height:19px;'
             f'font-weight:700;text-wrap:balance;color:{INK}">{esc(t["_twins"])}</p>') if t.get("_twins") else ""
    excerpt = (f'<p class="tx" style="margin:0 0 6px;font-size:15px;line-height:20px;color:{INK}">'
               f'{esc(t["_excerpt"])}</p>') if t.get("_excerpt") else ""
    who = (f'<p class="tm" style="margin:0 0 {7 if compact else 14}px;font-size:14px;line-height:20px;color:{MUTED}"><span class="e tb" '
           f'style="font-size:10px;color:{BRASS_TX}">{esc(s["buyer"])}</span>{NBSP} {buyer}</p>') if buyer else ""
    location = (f'<p class="e tb" style="margin:0 0 6px;font-size:11px;line-height:16px;color:{BRASS_TX}">'
                f'{eyebrow}</p>{correction}')
    if s["seat"] in place:
        location = (f'<p class="tb" style="margin:0 0 6px;font-size:13px;line-height:16px;'
                    f'color:{BRASS_TX}">{eyebrow}</p>{correction}')
    if compact and _works_only(t, bs) and lang == "it":
        location = (f'<p class="tb" style="margin:0 0 8px;font-size:14px;line-height:19px;'
                    f'color:{BRASS_TX}">{eyebrow}</p>{correction}')
    # Sul telefono la spaziatura è già definita da .cp e .go.
    padding = "10px 14px" if compact else "16px 20px 18px"
    chip = _chip(lang, s, t, today)
    gap = 14 if compact else 26
    if midnight(t.get("offerDeadline")):
        chip = f'<div class="night">{chip}</div>'
        gap = 10
    return intro + (
        f'<table {TABLE} width="100%" class="bc" bgcolor="{CARD}" style="border:1px solid {LINE};'
        f'border-top:3px solid {BRASS}"><tr><td class="cp" style="padding:{padding};{FT}">'
        f'{_publication_line(t)}{"" if compact else location}'
        f'<h2 style="margin:0 0 {6 if who else 14}px;{FT};font-size:17px;line-height:23px"><a class="tx" href="{url}" '
        f'style="color:{INK};text-decoration:none">{esc(clip(t.get("title"), 220))}</a></h2>{excerpt}{who}'
        f'{location if compact else ""}{chip}'
        f'<p class="e go" style="margin:{gap}px 0 0;font-size:11px;line-height:16px;text-align:right"><a class="tb" '
        f'href="{url}" style="color:{BRASS_TX};text-decoration:none">{esc(s["open"])}{NBSP}→</a></p>'
        '</td></tr></table>')


def _button(label: str, href: str) -> str:
    """Brass, with the A2 cut corner where borders draw it (WebKit, Blink); Outlook gets the plain block."""
    return (f'<table {TABLE}><tr><td class="gl" bgcolor="{BRASS}" style="background-color:{BRASS};'
            f'mso-padding-alt:15px 20px 15px 24px">'
            f'<a href="{esc(href)}" style="display:block;padding:15px 20px 15px 24px;{FT};font-size:13px;'
            f'line-height:18px;font-weight:700;letter-spacing:1.6px;text-transform:uppercase;color:#0b0905;'
            f'text-decoration:none">{esc(label)}{NBSP}→</a></td>'
            f'<!--[if !mso]><!--><td width="12" valign="bottom" bgcolor="{BRASS}" style="width:12px;'
            f'background-color:{BRASS};vertical-align:bottom;font-size:0;line-height:0"><div class="cut" '
            f'style="width:0;height:0;border-top:12px solid {BRASS};border-right:12px solid {PAPER};font-size:0;'
            f'line-height:0"></div></td><!--<![endif]--></tr></table>')


def _more(s, more: int) -> str:
    """The tenders over the cap, counted in one line above the button to the site's list (never a 2nd e-mail)."""
    if more <= 0:
        return ""
    pre, post = s["more1" if more == 1 else "moren"].split("{p}")
    return (f'<p class="fd tx" style="margin:0 0 16px;{FD};font-size:24px;line-height:28px;text-transform:uppercase;'
            f'color:{INK}">{esc(pre)}<span class="tb" style="color:{BRASS_TX}">+{NBSP}{more}</span>{esc(post)}</p>')


def _footer(lang, s, ks, bs, today) -> str:
    if ks is not None:
        sel = (", ".join(kname(k, lang) for k in ks) or s["all_k"]) + " · " + (
            ", ".join(dname(b, lang) for b in bs) or s["all_b"])
        why = esc(s["why"].format(sel=sel))
    else:
        why = esc(s["why0"])
    a = (f'<a class="ln" href="{esc(abo_url(lang, ks or [], bs or []))}" style="color:{INK};'
         'text-decoration:underline">')
    pre, rest = s["change"].split("{a}")
    mid, post = rest.split("{z}")
    change = f"{esc(pre)}{a}{esc(mid)}</a>{esc(post)}"
    link = f'class="ln" style="color:{INK};text-decoration:underline"'
    simap = f'<a href="https://www.simap.ch" class="tm" style="color:{MUTED};text-decoration:underline">{{}}</a>'
    de = ' lang="de"' if lang != "de" else ""
    local = f'<p style="margin:0 0 6px">{esc(_NOTICE[lang])} {esc(_OFFICIAL[lang])}</p>' if de else ""
    return (
        f'<tr><td class="px bp tm" bgcolor="{PAPER}" style="padding:4px 32px 40px;background-color:{PAPER};{FT};'
        f'font-size:12px;line-height:18px;color:{MUTED}">'
        f'<table {TABLE} width="100%"><tr><td class="rl" height="1" bgcolor="{BRASS}" style="height:1px;font-size:0;'
        f'line-height:1px;mso-line-height-rule:exactly;background-color:{BRASS}">&nbsp;</td></tr></table>'
        f'<p style="margin:16px 0 8px">{why}</p>'
        f'<p style="margin:0 0 8px">{esc(s["limit"])}</p>'
        f'<p style="margin:0 0 12px">{change}</p>'
        f'<p style="margin:0 0 14px;font-size:13px;line-height:20px;font-weight:700">'
        f'<a href="{{{{ unsubscribe }}}}" {link}>{esc(s["unsub"])}</a> &nbsp;·&nbsp; '
        f'<a href="{esc(f"{SITE}/{lang}/datenschutz/")}" {link}>{esc(s["privacy"])}</a> &nbsp;·&nbsp; '
        f'<a href="{esc(f"{SITE}/{lang}/impressum/")}" {link}>{esc(s["imprint"])}</a></p>'
        f'<p style="margin:0 0 6px">{esc(s["source"]).replace("simap.ch", simap.format("simap.ch"), 1)}</p>'
        f'{local}<p{de} style="margin:0 0 6px;font-size:11px;line-height:16px">'
        f'{esc(SIMAP_NOTICE).replace("www.simap.ch", simap.format("www.simap.ch"))}</p>'
        f'<p style="margin:0;font-size:11px;line-height:16px">{esc(s["titles"])} {esc(asof(s, today, lang))}'
        f' · <a href="{esc(f"{SITE}/{lang}/")}" {link}>auftragsregister.ch</a></p>'
        '</td></tr>')


def _preheader(head, rows) -> str:
    titles = [" · ".join(filter(None, (t.get("_reference"), clip(t.get("title"), 70))))
              for t in rows[:2] if t.get("title")]
    return " · ".join([x for x in [head] if x] + titles)


def _regions(lang, names, n):
    """Name the remaining cantons so the number cannot be read as more tenders."""
    if not n:
        return " · ".join(names)
    extra = {"it": "e un altro cantone" if n == 1 else f"e altri {n} cantoni",
             "fr": "et un autre canton" if n == 1 else f"et {n} autres cantons",
             "de": "und ein weiterer Kanton" if n == 1 else f"und {n} weitere Kantone",
             "en": "and one other canton" if n == 1 else f"and {n} other cantons"}
    return ", ".join(names) + " " + extra[lang]


def subject_of(lang: str, rows: list, ks, s=None) -> str:
    """'63 neue Ausschreibungen im Kanton Zürich': all the new tenders, also those counted and not shown."""
    head = _count(s or S[lang], len(rows))
    codes = where_codes(rows, ks)
    if s and "breakdown" in s and codes:
        names = [kname(c, lang) for c in codes[:2]]
        return plain(head + " · " + _regions(lang, names, len(codes) - len(names)))
    w = where(lang, codes)
    return plain(f"{head} {w}" if w else head)


def _shown(rows: list, cap) -> list:
    return rows if cap is None else rows[:max(0, int(cap))]


# ---------------------------------------------------------------- the e-mail
def fits(doc: str, budget: int = BUDGET, per_link: int = PER_LINK) -> bool:
    """The owner's budget: the HTML under 100 KB. Gmail clips at 102 KB and then hides the footer with the
    unsubscribe link; per_link reserves room for Brevo lengthening each link (click tracking). v3's split()
    reserved 200 B, which cut real French e-mails to 39 cards; 0 until a real e-mail shows how long Brevo's
    links are (with 200 B each, the real 40-card e-mails would be 96-100 KB: still under the clip)."""
    return len(doc.encode("utf-8")) + per_link * doc.count('href="') <= budget


def fit(lang, rows, since, contact=None, today=None, *, cap=CAP, budget=BUDGET, per_link=PER_LINK,
        changes=(), cutoff=None, window_start=None) -> int:
    """How many cards the one e-mail of the day shows: cap, or fewer when cap cards would not fit() (very long
    titles). Never a second e-mail: the tenders left out are counted above the button to the site's list."""
    rows = [t for t in (rows or []) if isinstance(t, dict)]
    n = min(cap, len(rows) + len(changes))
    while n > 1:
        _s, doc = render(lang, rows, since, contact, today, cap=n, changes=changes, cutoff=cutoff, window_start=window_start)
        if fits(doc, budget, per_link):
            break
        n -= 1
    return n


def render(lang, rows, since, contact=None, today=None, *, cap=CAP, changes=(), cutoff=None, window_start=None):
    """(subject, html) of the one e-mail of the day. rows: ALL the subscriber's tenders, most urgent first within each group;
    the first cap are shown as cards, the others counted above the button (fit() gives the cap that fits)."""
    lang = lang if lang in S else "de"
    today = _today(today)
    ks, bs = selection(contact)
    s, rows, shown, changes, since, subject, summary, web = _digest(
        lang, rows, since, cutoff, changes, cap, today, ks, bs, window_start)
    total = len(rows)
    if changes:
        # In anteprima tutti i riferimenti brevi oppure il totale, mai uno solo fra tanti.
        refs = [clip(t["_change"].current["number"], 32) for t in changes]
        if len(changes) == 1:
            teaser = clip(changes[0].get("title"), 90) or _headline(lang, changes)
        else:
            teaser = " · ".join(refs) if len(refs) <= 3 and all(refs) else _headline(lang, changes)
    else:
        teaser = _preheader(summary[1], shown if "breakdown" in s or any(t.get("_twins") for t in shown) else rows)
    pre = esc(teaser) + _PREHEADER_PAD
    gap = f'<p style="margin:0;font-size:14px;line-height:14px">&nbsp;</p>'
    brief = s["brief"]
    cards = ("" if brief else gap).join(
        _update_card(lang, t, today, len(changes) > 1, True, compact=brief, tight=s["tight"]) for t in changes)
    if changes and shown:
        counter = (f"margin:6px 0 3px;{FT};font-size:14px;line-height:17px" if s["tight"] else
                   f"margin:10px 0 4px;{FT};font-size:16px;line-height:20px")
        cards += (f'<h2 class="tx" style="{counter};'
                  f'color:{INK}">{esc(_count(s, total))}</h2>')
        if summary[1]:
            cards += (f'<p class="tx" style="margin:0 0 6px;{FT};font-size:14px;line-height:17px;font-weight:700;'
                      f'color:{INK}">{_summary_link(summary)}</p>')
    warning_at = s.get("warning_at")
    cards += gap.join(_before_card(s, i, True) + _card(lang, s, t, today, bs)
                      for i, t in enumerate(shown))
    for detail in s.get("details", ()):
        cards += (f'<p class="tx" style="margin:18px 0 0;{FT};font-size:15px;line-height:21px;'
                  f'color:{INK}">{esc(detail)}</p>')
    if warning_at == len(shown):
        cards += gap + _before_card(s, warning_at, True)
    top = 0 if brief else 10 if s.get("headings") else 22
    button_padding = "14px 32px 20px" if s.get("headings") else "20px 32px 30px"
    body = (
        f'<tr><td class="px bp" bgcolor="{PAPER}" style="padding:{top}px 32px 6px;background-color:{PAPER}">{cards}</td></tr>'
        + (f'<tr><td class="px bp" bgcolor="{PAPER}" style="padding:{button_padding};background-color:{PAPER}">'
        f'{_more(s, total - len(shown))}{_button(s["web"], web)}</td></tr>' if total or not changes else '<tr><td height="20"></td></tr>')
        + _footer(lang, s, ks, bs, today))
    note_css = _midnight_style(lang) if 'class="mn"' in cards else ""
    doc = (
        '<!DOCTYPE html>'
        f'<html lang="{lang}" dir="ltr" xmlns="http://www.w3.org/1999/xhtml" xmlns:v="urn:schemas-microsoft-com:vml" '
        'xmlns:o="urn:schemas-microsoft-com:office:office"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="x-apple-disable-message-reformatting">'
        '<meta name="format-detection" content="telephone=no,date=no,address=no,email=no,url=no">'
        '<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">'
        f'<title>{esc(subject)}</title>'
        '<!--[if mso]><noscript><xml><o:OfficeDocumentSettings><o:PixelsPerInch>96</o:PixelsPerInch>'
        '</o:OfficeDocumentSettings></xml></noscript><![endif]-->'
        f'<style>{CSS_CORE}{_FOOTER_MOBILE.get(lang, "")}</style><style>{CSS_DARK}</style><style>{CSS_SYS}{note_css}</style><style>{CSS_FONTS}</style></head>'
        f'<body class="bp" bgcolor="{PAPER}" style="margin:0;padding:0;background-color:{PAPER}">'
        f'<div style="display:none;font-size:1px;line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;'
        f'mso-hide:all">{pre}</div>'
        f'<table {TABLE} width="100%" class="bp ft" bgcolor="{PAPER}" style="background-color:{PAPER}">'
        + _band(lang, s, total, since, ks, bs, summary, web, changes)
        + f'<tr><td align="center" class="bp" bgcolor="{PAPER}" style="background-color:{PAPER}">{_ghost(body)}</td></tr>'
        '</table></body></html>')
    return subject, doc if fits(doc) else _compact_notes(doc, compact=s.get("compact", False))


def render_text(lang, rows, since, contact=None, today=None, *, cap=CAP, changes=(), cutoff=None, window_start=None) -> str:
    """The plain-text part: what Outlook's "read as plain text" and the text-only readers show. Same rows and
    cap as render(); nothing from the data can be read as a Brevo tag, only {{ unsubscribe }} is one."""
    lang = lang if lang in S else "de"
    today = _today(today)
    ks, bs = selection(contact)
    s, rows, shown, changes, since, subject, summary, web = _digest(
        lang, rows, since, cutoff, changes, cap, today, ks, bs, window_start)
    sep = _colon(lang)
    out = [subject, ""]
    if not s["brief"]:
        out.append(since_label(s, since, lang))
    if ks is not None and not changes and not s.get("compact"):
        out.append(f'{s["k1"] if len(ks) == 1 else s["kn"]}{sep}' + (", ".join(kname(k, lang) for k in ks) or s["all_k"]))
        out.append(f'{s["b1"] if len(bs) == 1 else s["bn"]}{sep}' + ("; ".join(dname(b, lang) for b in bs) or s["all_b0"]))
    if summary[1] and not changes:
        out.extend(summary[1:])
    if not s["brief"]:
        out.append("")
    for t in changes:
        out.extend((_update_card(lang, t, today, len(changes) > 1, False, compact=s["brief"], tight=s["tight"]), ""))
    if changes and shown:
        out.append(_count(s, len(rows)))
        if summary[1]:
            out.extend(summary[1:])
        out.append("")
    warning_at = s.get("warning_at")
    for i, t in enumerate(shown):
        out.extend(_before_card(s, i, False))
        if t.get("_twins"):
            out.append(t["_twins"])
        if t.get("_publication"):
            out.append(t["_publication"])
        if t.get("_reference"):
            out.append(t["_reference"])
        place = _place(lang, t)
        rel = due(t.get("offerDeadline"), today, lang)
        dl = fdeadline(t.get("offerDeadline"), lang)
        location = " · ".join(x for x in (place, _sector(lang, t, bs, compact=s.get("compact", False))) if x)
        if not s.get("compact") and location:
            out.append(location)
        out.append(clip(t.get("title"), 220))
        if t.get("_excerpt"):
            out.append(t["_excerpt"])
        if t.get("buyerName"):
            out.append(f'{s["buyer"]}{sep}{clip(t.get("buyerName"), 140)}')
        if s.get("compact") and location:
            out.append(location)
        note = _correction_note(s, t)
        if note:
            out.append(note)
        out.append((f"▲ {rel} – " if rel else "") + f'{_label(lang, s, t)}{sep}{dl}')
        official = _midnight_note(t.get("offerDeadline"), lang, today=today)
        if official:
            out.append(official)
        out += [tender_url(lang, t), ""]
    for detail in s.get("details", ()):
        out.extend((detail, ""))
    if warning_at == len(shown):
        out.extend(_before_card(s, warning_at, False))
    more = len(rows) - len(shown)
    if more > 0:
        out.append(s["more1" if more == 1 else "moren"].replace("{p}", f"+ {more}"))
    if rows or not changes:
        out += [f'{s["web"]}{sep}{web}', ""]
    sel = ((", ".join(kname(k, lang) for k in ks) or s["all_k"]) + " · " + (
        ", ".join(dname(b, lang) for b in bs) or s["all_b"])) if ks is not None else None
    out += ["—", s["why"].format(sel=sel) if sel else s["why0"],
            s["limit"], s["change"].replace("{a}", "").replace("{z}", " (" + abo_url(lang, ks or [], bs or []) + ")"),
            f'{s["unsub"]}{sep}']
    tail = [f'{s["privacy"]}{sep}{SITE}/{lang}/datenschutz/', f'{s["imprint"]}{sep}{SITE}/{lang}/impressum/',
            s["source"], *([_NOTICE[lang], _OFFICIAL[lang]] if lang != "de" else []), SIMAP_NOTICE, asof(s, today, lang)]
    text = plain("\n".join(out)) + "{{ unsubscribe }}\n" + plain("\n".join(tail))
    return text.replace(NBSP, " ").replace(NNBSP, " ")
