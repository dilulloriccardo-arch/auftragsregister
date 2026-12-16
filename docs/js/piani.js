(function () {
var d = document, LL = {"de":{"pz_soon":"Bald","pz_b_h":"Ausschreibungen Pro","pz_b_t":"Feinere Auswahl nach CPV-Code und Stichwörtern, Hinweise auf Berichtigungen und nahe Fristen, beliebig viele Ausschreibungen pro E-Mail, Export als CSV.","pz_b_p":"Kostenpflichtiger Dienst – Preis zum Start","pz_b_s":"Warteliste Ausschreibungen Pro","pz_v_h":"Neue Zuschläge jede Woche","pz_v_t":"Jeden Montag die Firmen, die neu einen öffentlichen Auftrag gewonnen haben, nach Kanton, Branche und Betrag, als E-Mail und CSV. Für alle, die diesen Firmen verkaufen.","pz_v_p":"Kostenpflichtiger Dienst – Preis zum Start","pz_v_s":"Warteliste Neue Zuschläge","pz_btn":"Interessiert","pz_ok":"Danke. Für die Warteliste:","pz_mail":"E-Mail an abo@auftragsregister.ch","pz_note":"Noch nichts zu bezahlen: Wir melden uns, wenn es startet."},"fr":{"pz_soon":"Bientôt","pz_b_h":"Appels d’offres Pro","pz_b_t":"Sélection plus fine par code CPV et mots-clés, alertes sur les rectificatifs et les délais proches, nombre illimité d’appels d’offres par e-mail, export CSV.","pz_b_p":"Service payant – prix au lancement","pz_b_s":"Liste d’attente Appels d’offres Pro","pz_v_h":"Nouvelles adjudications chaque semaine","pz_v_t":"Chaque lundi, les entreprises qui viennent de remporter un marché public, par canton, secteur et montant, par e-mail et en CSV. Pour ceux qui vendent à ces entreprises.","pz_v_p":"Service payant – prix au lancement","pz_v_s":"Liste d’attente Nouvelles adjudications","pz_btn":"Ça m’intéresse","pz_ok":"Merci. Pour la liste d’attente :","pz_mail":"e-mail à abo@auftragsregister.ch","pz_note":"Rien à payer pour l’instant : nous vous écrirons au lancement."},"it":{"pz_soon":"In arrivo","pz_b_h":"Bandi Pro","pz_b_t":"Scelta più fine per codice CPV e parole chiave, avvisi su rettifiche e scadenze vicine, bandi senza limite in ogni e-mail, export CSV.","pz_b_p":"Servizio a pagamento – prezzo al lancio","pz_b_s":"Lista d’attesa Bandi Pro","pz_v_h":"Nuovi vincitori ogni settimana","pz_v_t":"Ogni lunedì le aziende che hanno appena vinto un appalto pubblico, per cantone, settore e importo, via e-mail e in CSV. Per chi vende a queste aziende.","pz_v_p":"Servizio a pagamento – prezzo al lancio","pz_v_s":"Lista d’attesa Nuovi vincitori","pz_btn":"Mi interessa","pz_ok":"Grazie. Per la lista d’attesa:","pz_mail":"scrivi ad abo@auftragsregister.ch","pz_note":"Per ora non si paga nulla: ti scriviamo quando parte."},"en":{"pz_soon":"Coming soon","pz_b_h":"Tenders Pro","pz_b_t":"Finer choice by CPV code and keywords, alerts on corrections and near deadlines, any number of tenders per e-mail, CSV export.","pz_b_p":"Paid service – price at launch","pz_b_s":"Waitlist Tenders Pro","pz_v_h":"New winners every week","pz_v_t":"Every Monday the companies that have just won a public contract, by canton, sector and amount, by e-mail and as CSV. For anyone who sells to them.","pz_v_p":"Paid service – price at launch","pz_v_s":"Waitlist New winners","pz_btn":"I’m interested","pz_ok":"Thank you. To join the waitlist:","pz_mail":"e-mail abo@auftragsregister.ch","pz_note":"Nothing to pay yet: we will write when it starts."}}, l = d.documentElement.lang, L = LL[l] || LL.de, p = location.pathname;
var plan = /\/ausschreibungen\/abo\/$/.test(p) ? 'bandi' : /\/unternehmen\/[^/]+\/$/.test(p) && d.querySelector('.title h1.rec') ? 'vincitori' : '';
if (!plan) return;
var at = plan == 'bandi' ? d.getElementById('abo') : d.querySelector('main .alert') || d.querySelector('main .figures');
if (!at) return;
function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); }
var k = plan == 'bandi' ? 'b' : 'v', box = d.createElement('div');
box.className = 'glass alert piano';
box.setAttribute('data-piano', plan);
box.innerHTML = '<div class="pad top"><p class="lead"><span class="tag">' + esc(L.pz_soon) + '</span> ' + esc(L['pz_' + k + '_h']) + '</p>'
+ '<p>' + esc(L['pz_' + k + '_t']) + '<br><strong>' + esc(L['pz_' + k + '_p']) + '</strong></p>'
+ '<p class="act"><a class="btn" href="#" role="button">' + esc(L.pz_btn) + '</a></p>'
+ '<p class="pz-ok" hidden></p></div>';
at.parentNode.insertBefore(box, at.nextSibling);
var b = box.querySelector('a.btn'), ok = box.querySelector('.pz-ok');
b.addEventListener('click', function (ev) {
ev.preventDefault();
if (window.posthog && posthog.capture) posthog.capture('piano_interesse', { piano: plan, lingua: l });
var subj = encodeURIComponent(L['pz_' + k + '_s']);
ok.innerHTML = esc(L.pz_ok) + ' <a href="mailto:abo@auftragsregister.ch?subject=' + subj + '">' + esc(L.pz_mail) + '</a>. ' + esc(L.pz_note);
ok.hidden = false; b.parentNode.hidden = true; ok.setAttribute('tabindex', '-1'); ok.focus();
});
})();
