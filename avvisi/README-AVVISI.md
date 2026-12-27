# Avvisi bandi — come funziona (attivo dal 18.9.2026, riscritto il 24.9.2026, e-mail v3 dal 21.10.2026)

Tutto automatico, gratis (Brevo piano Free: 300 e-mail/giorno). Nessun passo manuale per le iscrizioni.

## Flusso
1. **Iscrizione**: modulo su `/{de,fr,it,en}/ausschreibungen/abo/` (e-mail + cantoni + settori, lingua = lingua della pagina).
   Il modulo posta direttamente a Brevo (form "Avvisi bandi", id 6aacf0ec31d42a059fbbc677, campi EMAIL/KANTON/BRANCHE/SPRACHE).
   Con JavaScript la risposta appare nella pagina; senza JavaScript Brevo rimanda a `https://auftragsregister.ch/abo/check/`.
2. **Double opt-in**: Brevo manda l'e-mail "Bitte bestätigen · Merci de confirmer · Confermi · Please confirm" (modello id 1,
   mittente abo@auftragsregister.ch, testo in 4 lingue). Solo dopo il clic il contatto entra nella lista **"Avvisi bandi" (id 3)**
   con gli attributi KANTON ("ZH,BE" o "ALLE"), BRANCHE (prime 2 cifre CPV, "45,72" o "ALLE"), SPRACHE (de/fr/it/en).
   Dopo il clic Brevo rimanda a `https://auftragsregister.ch/abo/ok/`.
3. **Invio**: `aggiorna.py` chiama `invia_avvisi.py` subito dopo una pubblicazione verificata (push riuscito, nessun
   commit in sospeso); in piu' un giro di riserva launchd `ch.auftragsregister.avvisi` alle 12:30. Lo script legge SOLO
   `dati/gare_pubblicate.json` (la copia che il nightly scrive quando le pagine sono su GitHub), aspetta che GitHub Pages
   serva le pagine e manda a ogni contatto della lista 3 i bandi che non ha ancora ricevuto (per pubblicazione e per
   progetto: le rettifiche non si riannunciano), pubblicati da non piu' di 14 giorni, non scaduti, con la loro pagina sul
   sito, che corrispondono a cantone/settore. **Una sola e-mail al giorno per iscritto**, mai divisa in parti (vedi
   «L'e-mail» qui sotto). Nessuna novita' = nessuna e-mail. Due giri lo stesso giorno sono innocui: chi ha gia' ricevuto
   l'e-mail del giorno (giorno svizzero) non ne riceve una seconda; i bandi trovati dopo (pagine arrivate tardi, nightly
   rilanciato) restano non segnati e partono con l'e-mail del giorno dopo. Un invio fallito non conta: si riprova al giro
   dopo, anche lo stesso giorno. Stato per contatto in `avvisi/stato.json` (mai nel repo: `.gitignore`), con `mailed` =
   giorno dell'ultima e-mail (gli stati scritti prima del 21.10.2026 non ce l'hanno e valgono "nessuna e-mail oggi").
   Solo alla prima e-mail accettata dal 28.12.2026, chi aveva già scelto il 45 e non ha cambiato scelta recupera anche oltre i 14 giorni i lavori ancora aperti nei suoi cantoni, pubblicati dall’iscrizione al 27.12 con un CPV non scelto e mai inviati.
   Prima dell’invio si salvano gare, oggetto e ora in `stato.json`. Se manca la risposta dopo 60 secondi o il programma si interrompe, dal giro successivo si cerca tra gli eventi `requests` del destinatario lo stesso oggetto dalla prenotazione in poi (due minuti di tolleranza) e si recupera il `messageId`.
   Se l’avviso manca, si riprova dopo almeno un’ora solo se Brevo mostra un altro avviso a un’altra persona nello stesso giorno svizzero, nello stesso giro o in uno successivo. Con un 429 l’invio resta in dubbio. Dopo due giorni il proprietario riceve il numero degli invii sospesi e la data del primo, senza indirizzi.
4. **Disiscrizione**: link in fondo a ogni e-mail (tag Brevo `{{ unsubscribe }}` → blocco transazionale di Brevo). Al giro
   dopo lo script toglie il contatto dalla lista 3, ne svuota KANTON/BRANCHE/SPRACHE e cancella il suo stato locale.
   **Il contatto e il blocco restano a Brevo**: cancellarlo farebbe perdere il blocco, e sbloccare chi si e' disiscritto
   e' illecito. Lo script non cancella e non sblocca MAI nessuno.
   Chi scrive "Stop" a abo@: in Brevo → Transazionale → contatti bloccati, bloccarlo a mano (motivo adminBlocked); al giro
   dopo lo script fa il resto. Rimbalzi definitivi: nessun invio, contatto tenuto.
   Se un disiscritto risulta modificato dopo il blocco (forse si e' reiscritto) il log lo segnala, e dal 3.12.2026 arriva
   anche l'allarme al proprietario: decidere a mano entro 7 giorni se sbloccarlo in Brevo (solo se la nuova iscrizione
   e' confermata).
5. **Cambiare cantoni o settori**: iscriversi di nuovo dal sito con le nuove scelte e confermare. Brevo sostituisce le
   scelte del contatto, che resta in lista 3 e non viene bloccato (provato il 3.12.2026 con abo@: ZH,BE/72 → ZH/72,48).
   Fino al 3.12.2026 l'e-mail e la pagina /abo/ok/ (lingue.py `abo_change`) dicevano di disiscriversi prima: chi lo
   faceva finiva bloccato e trattenuto.
6. **Allarme al proprietario** (dal 3.12.2026): ogni giro raccoglie i problemi e li manda in UNA e-mail all'indirizzo
   in `~/.avvisi_proprietario` (una riga, fuori dal repo): dati non pubblicati oggi e `dati/ultimo_ok.txt` non di oggi
   (solo dalle 12 e solo se aggiorna.py non sta girando: un nightly lento non e' un guasto), righe ATTENZIONE/ERRORE
   del giro notturno dopo l'ultima pubblicazione di oggi (non quelle `avvisi`), pagine non servite dopo le 12, invii
   falliti, e-mail respinte, iscritti trattenuti o bloccati, errori imprevisti. Lo stesso problema al massimo una volta
   al giorno; per un contatto ogni 7 giorni, «bloccato» una volta l'anno (memoria in `avvisi/allarme.json`, gitignored,
   chiavi a impronta, niente indirizzi). I crash di aggiorna.py (es. Apify 401) finiscono in `launchd.log`, non in
   aggiorna.log: l'allarme lo dice. Senza quel file tutto resta nel log. Limite: se il Mac e' spento non parte niente.
7. **E-mail respinte** (dal 3.12.2026): per ogni iscritto si ricordano le e-mail ancora senza esito, con i bandi che
   contenevano (`msgs` in `stato.json`, max 10). Dal giorno dopo si leggono i loro eventi Brevo: respinta senza consegna (softBounces,
   hardBounces, blocked, invalid, error) → quei bandi tornano non segnati e ripartono con l'e-mail seguente, con
   allarme al proprietario (non per abo@); consegnata, o nessuna notizia per 3 giorni → dimenticata. Prima un bando
   era «inviato» appena Brevo accettava l'e-mail: il 25-26.11.2026 due avvisi respinti per SpamCop sono andati persi.
8. **Titoli nella lingua dell'iscritto** (dal 3.12.2026): ogni scheda dell'e-mail usa il titolo della pagina del bando
   sul sito in quella lingua (`<h1 class="rec">` di `docs/<lingua>/auftrag/<id>/`), cioe' la traduzione di simap quando
   genera.py la giudica sana, altrimenti il testo pubblicato. Prima l'e-mail usava sempre il testo pubblicato: dal 24.11
   al 2.12 62 bandi su 237 agli iscritti francofoni avevano il titolo francese sul sito e tedesco nell'e-mail.

## Durata del ricordo di una gara

La data di passaggio è `RICORDA_DAL` in `lingue.py`. La leggono sia il mittente sia le quattro informative.
Conta il giorno svizzero in cui Brevo accetta l’e-mail per quel destinatario. Dal giorno del passaggio
ogni gara inclusa entra in `open`, anche se era già stata inviata. Valgono anche i primi invii nel «+ N».
Le variazioni rimaste in coda e i tentativi falliti non fanno entrare una gara in `open`.

- Ogni voce di `open` è indicizzata con `P:` e l’identificativo del progetto. Contiene il numero della pubblicazione,
  il giorno dell’ultima pubblicazione e il giorno della scadenza nota in Svizzera. Un dato mancante non cancella
  una scadenza nota. Una nuova data può avvicinare o allontanare il termine.
- Alla scadenza dei 45 giorni dall’ultima pubblicazione si elimina la gara, salvo che sia ancora entro il secondo
  giorno successivo al termine dell’offerta o della domanda di partecipazione. Le gare inviate solo prima del
  passaggio restano fuori da `open` e si eliminano dopo 45 giorni. Non serve una migrazione.
- In `sent` restano date ISO. Per un progetto in `open`, la data di `P:` è la più recente fra l’ultima pubblicazione e
  la scadenza meno 43 giorni. Così la versione 14, aggiungendo 45 giorni, conserva anche i progetti ancora aperti.
  Gli identificativi delle singole pubblicazioni conservano la data originale.
- `watch` è la base per confrontare le scadenze. In caso di rifiuto il mittente ripristina il confronto precedente
  da `msgs.before`. La data conosciuta per la conservazione resta quella di `open`. Se viene respinto il primo invio,
  si elimina anche la sua voce in `open`. Una disiscrizione elimina tutto lo stato locale dell’indirizzo.

## L'e-mail (modello v3, dal 21.10.2026)
- Modello: `avvisi/mail_v3.py`, design A2 «Brass» approvato il 20.10.2026 (banda nera con il numero dei nuovi bandi e la
  scelta, schede bianche, pulsante ottone), nella lingua dell'iscritto (SPRACHE). HTML e testo semplice (`textContent`).
- **Al massimo 40 schede**. Si scelgono le gare come prima, dando precedenza alle variazioni già seguite.
  Seguono i primi invii, suddivisi in nuovi, rettificati di qualsiasi data e pubblicati in precedenza.
  Oggetto e testata contano una volta ogni gara, comprese quelle nel «+ N». Se il primo termine utile
  riguarda una scheda successiva del nuovo elenco, la testata ne indica il titolo e il collegamento.
- Le 00:00 svizzere si leggono come le 24:00 del giorno precedente. Nella scheda la data ufficiale
  appare sotto. Il conto dei giorni parte dall’ultimo giorno utile e il confronto usa l’istante ufficiale.
- A parità di titolo visibile, committente e scadenza si riporta il numero di pubblicazione su ogni scheda.
  Anche tra gruppi diversi si aggiunge il primo capoverso con una parola esclusiva di almeno cinque lettere,
  se tutte le gare ne hanno uno entro 140 caratteri e nessuno presenta indizi di dati personali.
- Dalla cartella del sito, `python3 -B test_avvisi_soli.py` esegue le prove locali. Con `--esempi` rigenera gli
  esempi HTML e testo. Con `--dicembre` confronta con `partenza/` un invio per giorno e lingua sui dati locali.
- **Oltre 40**: sotto le schede la riga «+ 23 weitere neue Ausschreibungen auf der Website» (fr «+ 23 autres nouveaux
  appels d’offres sur le site», it «+ 23 altri nuovi bandi sul sito», en «+ 23 more new tenders on the website») e il
  pulsante verso la lista del sito filtrata per la scelta: `/{lingua}/ausschreibungen/?k=ZH&b=45&sort=neu` (piu' nuovi
  prima). La lista filtra un solo cantone e una sola branca: con piu' cantoni o piu' branche resta il filtro possibile.
  Anche i bandi contati nel «+ N» sono segnati come inviati: annunciati e sul sito, il giorno dopo non tornano.
- Peso: sotto i 100 KB (40 schede reali: 78-82 KB). Solo con titoli lunghissimi l'e-mail mostra meno schede e conta il
  resto nel «+ N». Gmail taglia oltre i 102 KB (e nasconde il link di disiscrizione): se Brevo allunga i link per il
  conteggio dei clic, impostare `PER_LINK` in `mail_v3.py` (byte in piu' per link).
- Pro: spazio spento (`pro=False`), nessun link a `/pro/`.
- In fondo: «Abmelden» (`{{ unsubscribe }}`, l'unico tag Brevo), Datenschutz, Impressum, fonte simap.ch e la nota di
  simap obbligatoria, testuale e in tedesco.

## Dove guardare
- Iscritti: Brevo → Contatti → Liste → "Avvisi bandi" (oppure API: `GET /v3/contacts/lists/3/contacts`).
- Invii: Brevo → Transazionale → Log; log locale `avvisi/avvisi.log` (indirizzi mascherati) e in `aggiorna.log` la riga `avvisi:`.
  La riga finale di ogni giro: `inviati N, senza novita' N, errori N, dati fino al …`, piu' `rinviati a domani N` se
  qualcuno aveva gia' ricevuto l'e-mail del giorno.
- Chiave API: `~/.brevo_api_key` (600). Se manca, lo script salta l'invio senza errori.
- Allarmi al proprietario: oggetto «Allarme avvisi bandi: …», mittente «Allarme avvisi» <abo@>; nel log la riga
  `allarme inviato al proprietario: …`.
- Modelli e-mail (id 1 double opt-in, 3 conferma finale, 4 disiscrizione): modificabili via API `PUT /v3/smtp/templates/{id}`.

## Test fatto il 18.9.2026
Iscrizione via endpoint con attributi → e-mail DOI ricevuta (via ImprovMX su Gmail) → clic → contatto in lista 3 con
KANTON/BRANCHE/SPRACHE corretti → `invia_avvisi.py` ha mandato 2 e-mail (DE 6 bandi ZH/BE cpv 72, FR 19 bandi TI/GE cpv 45)
con link di disiscrizione funzionante. Contatto di prova rimasto: abo@auftragsregister.ch (ZH,BE / 72 / de).

## Limiti
- Piano Free: 300 e-mail/giorno → fino a ~250 iscritti attivi al giorno; oltre, passare al piano a pagamento.
- Il modulo Brevo mostra un avviso "consigliato reCAPTCHA": non attivo (il modulo del sito ha un campo honeypot).
- Il Mac deve essere acceso: se il nightly salta, il recupero automatico (ogni 2 ore, 08-18, max 2 rilanci) lo rilancia
  finche' `dati/ultimo_ok.txt` non ha la data di oggi.
- Fino al 24.9.2026 gli avvisi non potevano funzionare: il giro fisso delle 08:50 partiva prima che il nightly
  scrivesse i bandi del giorno e lo stato salvava "oggi". Riscritto con tre giri di revisione indipendente.
