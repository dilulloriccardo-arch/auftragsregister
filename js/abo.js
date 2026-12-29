/* /js/abo.js (step 3b, 15.10.2026; it was the inline ABO_JS): the alert form on /xx/ausschreibungen/abo/.
   The form posts to Brevo (double opt-in). Without JavaScript the browser submits it and Brevo redirects
   to /abo/check/; with it the answer shows in place, in the page's language, and the canton and
   industry pills are folded into the two text attributes the daily sender reads (KANTON, BRANCHE:
   codes joined by commas, or ALLE).
   Step 3b: the button is never disabled while sending (aria-disabled: the focus stays on it), and the
   focus moves to the answer; the e-mail field says aria-invalid and points at its error
   (aria-describedby); each industry group's summary says how many it has chosen, in visually hidden
   text; and a preview counts what the selection would bring: the new tenders a week, from the last 8 weeks of first
   publications (/daten/abo-rate.json; the open ones now and the note went on 23.10.2026).
   The prefill reads ?k=ZH&b=45 (the links of the pages' alert boxes): only the 26 canton codes and
   two-digit CPV divisions. The form already lists every canton and division.
   Fix round 1 (20.10.2026): the selection said in words over the button ('Sie abonnieren: Zürich · Bauarbeiten'),
   a box that filters the 45 Branchen as one types, the preview's line in the page from the start (nothing moves). */
(function () {
  var d = document, f = d.getElementById('abo'); if (!f) return;
  var LL = __L__, A = window.AR, l = d.documentElement.lang, L = LL[l] || LL.de;
  var m = f.querySelector('.msg'), b = f.querySelector('button[type=submit]'), em = f.elements.EMAIL, er = d.getElementById('abo-email-err'), busy = false;
  function fmt(s, o) { return String(s).replace(/\{(\w+)\}/g, function (x, k) { return k in o ? o[k] : x; }); }
  function selected(n) { return Array.from(f.querySelectorAll('input[name=' + n + ']:checked')); }
  function vals(n) { return selected(n).map(x => x.value); }
  function j(n) { var v = vals(n); return v.length ? v.join(',') : 'ALLE'; }
  function fill() {
    f.elements.KANTON.value = j('k'); f.elements.BRANCHE.value = j('b');
    // Carry only checked codes across languages, never the e-mail address.
    var query = ['k', 'b'].map(n => vals(n).length ? n + '=' + vals(n).join(',') : '').filter(Boolean);
    d.querySelectorAll('.langs a[hreflang]').forEach(link => { link.search = query.join('&'); });
  }
  // the e-mail field and its error, tied together
  f.setAttribute('novalidate', '');
  m.setAttribute('tabindex', '-1');
  function check() {
    var v = em.value.trim(), bad = !v ? L.email_missing : !/^[^\s@]+@[^\s@.]+(\.[^\s@.]+)*\.[^\s@.]{2,}$/.test(v) ? L.email_bad : '';
    if (bad) { em.setAttribute('aria-invalid', 'true'); er.textContent = bad; er.hidden = false; }
    else { em.removeAttribute('aria-invalid'); er.textContent = ''; er.hidden = true; }
    return !bad;
  }
  em.addEventListener('blur', function () { if (em.value.trim()) check(); });
  em.addEventListener('input', function () { if (em.getAttribute('aria-invalid')) check(); });
  f.addEventListener('submit', function (ev) {
    ev.preventDefault();
    if (busy) return;
    fill();
    if (!check()) { em.focus(); return; }
    // a group opened, no sector ticked: say once that it means every sector (19.12.2026)
    var og = f.querySelector('details.grp[open] input[name=b]');
    if (og && !vals('b').length && !f.dataset.nb) {
      f.dataset.nb = '1'; m.className = 'msg err'; m.textContent = L.no_b; og.focus(); return;
    }
    busy = true; b.setAttribute('aria-disabled', 'true'); m.className = 'msg'; m.textContent = f.dataset.sending;
    function failed(message) {
      busy = false; b.removeAttribute('aria-disabled'); m.className = 'msg err'; m.textContent = message;
      m.focus();
    }
    fetch(f.action + '?isAjax=1', { method: 'POST', body: new FormData(f) }).then(function (r) {
      return r.json().then(function (reply) {
        // A confirmed success keeps the button inert: one confirmation e-mail is enough.
        if (r.ok && reply && reply.success === true) { m.textContent = f.dataset.ok; m.focus(); }
        else failed(r.status < 500 && reply && reply.success === false ? f.dataset.err : f.dataset.uncertain);
      });
    }).catch(function () {
      // The service may already have received the POST even though we lost the reply.
      failed(f.dataset.uncertain);
    });
  });
  // how many each industry group has chosen, for a screen reader (the dot says it to the eye)
  function counts() {
    [].forEach.call(f.querySelectorAll('details.grp'), function (g) {
      var s = g.querySelector('summary .sr');
      if (!s) { s = d.createElement('span'); s.className = 'sr'; g.querySelector('summary').appendChild(s); }
      s.textContent = ' ' + fmt(L.sel, { n: g.querySelectorAll('input:checked').length });
    });
  }
  // the preview: the new tenders a week the selection brings, from the last 8 weeks of first publications (its line is
  // in the page). 'Strictly necessary' (23.10.2026): no count of the open ones now, no note on how it is computed
  var pv = f.querySelector('.pv'), sm = f.querySelector('.sumry'), R = null;
  function week(w) {
    var s = w >= 10 ? String(Math.round(w)) : (Math.round(w * 10) / 10).toFixed(1).replace(/\.0$/, '');
    return l === 'en' ? s : s.replace('.', ',');
  }
  function preview() {
    if (!R) return;
    var ks = vals('k'), bs = vals('b'), n = 0;
    for (var [cantons, sector, count, also45] of R) {
      if ((!bs.length || bs.includes(sector) || (also45 && bs.includes('45'))) &&
          (!ks.length || cantons.some(k => ks.includes(k)))) n += count;
    }
    var w = n / 8;
    pv.textContent = w > 0 && w < 1 ? L.pv_lt : fmt(L.pv, { w: week(w) });
  }
  // the selection in words, beside the button: 'Sie abonnieren: Zürich, Bern · Bauarbeiten' (fix round 1)
  function names(n) {
    return selected(n).map(function (x) {
      var t = x.nextElementSibling, b = t && t.querySelector('b');
      return t ? (b ? t.textContent.slice(b.textContent.length) : t.textContent).trim() : x.value;
    });
  }
  function summary() {
    if (!sm) return;
    var k = names('k'), b = names('b');
    sm.textContent = fmt(L.sum_sel, { s: (k.length ? k.join(', ') : L.all_ch) + ' · ' + (b.length ? b.join(', ') : L.all_b) });
  }
  function changed() { fill(); counts(); preview(); summary(); if (vals('b').length && m.textContent === L.no_b) { m.className = 'msg'; m.textContent = ''; } }
  // the Branchen as one types (fix round 1): the pills that match, their groups opened, the others hidden
  var bq = d.getElementById('abo-bq'), bqn = f.querySelector('.bqn');
  if (bq && A) bq.addEventListener('input', function () {
    var q = A.fold(bq.value.trim()), hit = 0;
    [].forEach.call(f.querySelectorAll('details.grp'), function (g) {
      var n = 0;
      [].forEach.call(g.querySelectorAll('label'), function (lb) {
        var ok = !q || A.fold(lb.textContent).indexOf(q) >= 0;
        lb.hidden = !ok; if (ok) n++;
      });
      g.hidden = !n; if (q) g.open = n > 0; hit += n;
    });
    if (bqn) { bqn.hidden = !!hit || !q; bqn.textContent = hit || !q ? '' : fmt(L.bf_none, { q: bq.value.trim() }); }
  });
  // Enter in the filter box does not send the form
  if (bq) bq.addEventListener('keydown', function (ev) { if (ev.key === 'Enter') ev.preventDefault(); });
  f.addEventListener('change', changed);
  // The generated checkboxes are the allowlist. Restore every distinct valid choice.
  function pre() {
    if (!location.search || !window.URLSearchParams) return;
    var q = new URLSearchParams(location.search), hit = false;
    ['k', 'b'].forEach(function (name) {
      var boxes = new Map();
      f.querySelectorAll('input[name=' + name + ']').forEach(x => boxes.set(x.value, x));
      for (var code of q.getAll(name).join(',').split(',')) {
        var i = boxes.get(code.trim().toUpperCase());
        if (!i) continue;
        boxes.delete(i.value);
        i.checked = hit = true;
        var group = i.closest('details');
        if (group) group.open = true;
        if (!boxes.size) break;
      }
    });
    if (hit) {
      f.parentNode.scrollIntoView({ block: 'start' });
      if (window.matchMedia && matchMedia('(pointer:fine)').matches) em.focus({ preventScroll: true });
    }
  }
  pre(); changed();
  if (A) {
    var go = function () {
      // Separate the grouped rows from any cached counts for the same day.
      A.json('/daten/abo-rate.json?v=3').then(function (x) { R = x.rows; preview(); }, function () { });
    };
    if (window.requestIdleCallback) requestIdleCallback(go, { timeout: 2000 }); else setTimeout(go, 800);
  }
})();
