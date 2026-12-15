/* /js/piani.js (15.12.2026): the waitlist test for the two paid plans, loaded by /stand.js only on a company
   page (Vincitori, after its alert box) and on the alert page (Bandi Pro, after the form). Nothing is sold and
   nothing is stored here: a click on «Interessiert» counts once in PostHog (event 'piano_interesse', with the
   plan and the page type, no address), then the box offers an e-mail to abo@ with a fixed subject; whoever
   writes joins the list by hand. The pages themselves do not change: no byte more on the 106,000 pages. */
(function () {
  var d = document, LL = __L__, l = d.documentElement.lang, L = LL[l] || LL.de, p = location.pathname;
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
