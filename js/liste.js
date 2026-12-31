/* /js/liste.js (step 3b, 15.10.2026; fix round 1, 20.10.2026): the filters of a tender list — the hub, the 26 canton
   lists, the industry lists and their full-list pages. The section holding the list says its scope (data-liste="",
   "k:ZH" or "b:45") and its size at build time (data-n); its filter bar is in the page (genera.flt_bar), shown
   only with JavaScript, so nothing moves when this script arrives.
   On the first interaction with the bar (at once when the address carries a selection), /daten/offen.json is read —
   every open tender, not only the rows the page shows — and the bar works: free text over the titles in every
   language, the authority and the CPV labels, ranked (a word of the topic or the start of a title's word before a word
   merely inside another: 'Reinigung' finds 'Gebäudereinigung' before 'Vereinigung'), a canton named in it becoming the
   canton filter ('Reinigung Zürich'); canton and industry, each option with its count for the rest of the
   selection; the order (nearest deadline or newest); new ones only (first published on the latest day); deadline
   within 7 days. The list shows 'N von M', said by a live region; the selection lives in the address
   (?q=&k=&b=&sort=&neu=1&soon=1) so it can be shared; with a selection in the address the list is scrolled to and
   its count focused. No result: what would give some (a word less, a neighbouring canton) and the alert. One
   button clears it all, one link opens the alert form with the same canton and industry. A list cut to its first
   100 rows gets them all in place ('Alle N anzeigen'); on a phone it shows 25 rows first.
   Fix round 3 (21.10.2026): the order chosen is the order shown: the matches of a word part come after a divider
   ('Weitere Treffer (Wortteil)'), each group in that order; the suggestions of an empty result are separated; the
   count takes the focus with a short highlight, not an input's ring; a keyword that names a Branche ('Reinigung')
   carries it to the alert form; /daten/offen.json (150 KB) waits for the first touch of the bar, and until then the
   count line and the next deadline come from the page and /stand.js's live count.
   Fix round 4 (21.10.2026): the stop words of the four languages off the query while another word remains ('Reinigung an
   Schulen' = 'Reinigung Schulen'); the divider above the first match of a word part, also when no row matches whole;
   a deadline passing while the page is open leaves its row in place (/stand.js) and the count line follows (A.lx).
   Fix round 6 (21.10.2026): the alert's Branche for a keyword is the one most of its tenders are in ('entretien espaces
   verts' -> 77, not 50 from 'entretien' in a Branche's name); 'Alle N anzeigen' says the live count before the data
   comes, as the count line does; no result offers the query with a word one letter away ('Meinten Sie «Reinigung»?'). */
(() => {
  var A = window.AR; if (!A || A.liste) return; A.liste = 1;
  var d = document, { l, B, fmt, esc, fold, li: LI, title, L: S } = A, L = __L__[l];
  var sec = d.querySelector('[data-liste]'); if (!sec) return;
  var scope = sec.dataset.liste || '', sk = scope.indexOf('k:') === 0 ? scope.slice(2) : '',
    sb = scope.indexOf('b:') === 0 ? scope.slice(2) : '';
  var tbl = sec.querySelector('table.tl'), tb = tbl && tbl.tBodies[0]; if (!tb) return;
  var bar = sec.querySelector('.flt'); if (!bar) return;
  var wrap = tbl.closest('.scroll') || tbl, orig = tb.innerHTML, allA = sec.querySelector('a[data-all]'),
    more = allA && allA.closest('p'), moreBtn = allA;
  var abRow = tb.querySelector('tr.ab');
  var P = new URLSearchParams(location.search);
  var st = { q: P.get('q') || '', k: (P.get('k') || '').toUpperCase(), b: P.get('b') || '', s: P.get('soon') === '1',
    n: P.get('neu') === '1', o: P.get('sort') === 'neu' ? 'neu' : '', all: false };
  var O = null, none, zs, tm = 0, wait = null, first = true, literal = false;
  var fq = bar.querySelector('input[name=q]'), fk = bar.querySelector('select[name=k]'), fb = bar.querySelector('select[name=b]'),
    fo = bar.querySelector('select[name=sort]'), fn = bar.querySelector('input[name=neu]'), fs = bar.querySelector('input[name=soon]'),
    cnt = bar.querySelector('.cnt'), abo = bar.querySelector('a.fa'), fan = bar.querySelector('.fan'), fd = bar.querySelector('details'),
    act = bar.querySelector('.fn0'), clr = bar.querySelector('button.clr'),
    label = abo.querySelector('span'), intro = abRow ? abRow.querySelector('.pad>p').textContent : '';
  // the neighbours of each canton, for 'nothing here — in Bern 3'
  var NB = { AG: 'ZH LU ZG SO BL BE', AI: 'AR SG', AR: 'AI SG', BE: 'JU SO AG LU OW NW UR VS VD FR NE', BL: 'BS AG SO JU', BS: 'BL',
    FR: 'BE VD NE', GE: 'VD', GL: 'SZ UR GR SG', GR: 'TI UR GL SG', JU: 'BE SO BL', LU: 'AG BE OW NW SZ ZG', NE: 'VD FR BE',
    NW: 'OW LU BE UR', OW: 'NW LU BE UR', SG: 'AR AI TG ZH SZ GL GR', SH: 'ZH TG', SO: 'BE JU BL AG', SZ: 'ZG LU UR GL SG ZH',
    TG: 'SH ZH SG', TI: 'VS UR GR', UR: 'SZ NW OW BE VS TI GR GL', VD: 'GE FR NE BE VS', VS: 'VD BE UR TI', ZG: 'ZH AG LU SZ',
    ZH: 'SH TG SG SZ ZG AG' };
  function cants(r) { return r[3].replace(/\*/g, '').split(' ').filter(Boolean); }
  function cut(s, n) { if (s.length <= n) return s; s = s.slice(0, n); var i = s.lastIndexOf(' '); return (i > n - 20 ? s.slice(0, i) : s).replace(/[\s,;:.\-–]+$/, '') + '…'; }
  // the query as typed, its canton (when the list has no canton of its own) and its words, the stop words off while
  // another word remains (fix round 4: 'Reinigung an Schulen' = 'Reinigung Schulen')
  function query() {
    var p = sk || literal ? { q: st.q.trim(), k: '' } : A.qparse(st.q, O);
    // Keep a pasted title literal even if its own deadline passes while the list is open.
    if (p.title) literal = true;
    p.t = A.sw(A.words(p.q));
    return p;
  }
  function setQuery(q, k) {
    fq.value = st.q = q;
    st.k = k;
    literal = true;
    render();
  }
  function ek(qp) { return sk || qp.k || st.k; }
  function active() { return !!(st.q.trim() || st.k || st.b || st.s || st.n || st.o); }
  var live = 'tr[data-deadline]:not([hidden]):not(.off)';
  function soon(iso) { return A.rel(iso).n <= 7; }
  function scoped() {
    return O.t.filter(r => {
      return A.when(r[6]) > A.now && (!sk || cants(r).includes(sk)) && (!sb || r[4].startsWith(sb));
    });
  }
  // Option counts skip their own facet. Rendering skips the seven-day limit so future matches are already in order.
  function pass(r, qp, skip) {
    var k = ek(qp);
    if (skip !== 'k' && k && !cants(r).includes(k)) return false;
    if (skip !== 'b' && st.b && !r[4].startsWith(st.b)) return false;
    if (skip !== 's' && st.s && !soon(r[6])) return false;
    if (st.n && r[7] !== O.nd) return false;
    if (qp.t.length && !A.tscore(A.twords(r, O), qp.t)) return false;
    return true;
  }
  // a row as genera.tender_table() writes it
  function row(r) {
    var t = title(r), dl = r[6], cs = cants(r), fbk = r[3].indexOf('*') >= 0, lab = (O.c[r[4]] || [])[LI] || '';
    var sub = (cs.length > 1 ? L.multi + ' · ' : '') + cut(lab, 60);
    var ref = O.refs && O.refs[l] && O.refs[l][r[0]];
    if (ref) sub = ref + (sub ? ' · ' + sub : '');
    return '<tr data-deadline="' + esc(dl) + '"' + (st.s && !soon(dl) ? ' hidden' : '') + '><td class="when mono d">' + A.dueTime(dl) + '</td>' +
      '<td><a href="' + B + '/' + l + '/auftrag/' + r[0] + '/"' + (t.l !== l && t.l !== '--' ? ' lang="' + t.l + '"' : '') + '>' + esc(t.t) + '</a>' +
      (sub ? '<span class="sub sb2">' + esc(sub) + '</span>' : '') + '</td><td>' + esc(O.b[r[5]]) + '</td><td>' +
      cs.map(k => '<abbr' + (fbk ? ' class="fb"' : '') + ' title="' + esc(O.k[k] ? O.k[k][LI] : k) + '">' + k + '</abbr>').join(' ') + '</td></tr>';
  }
  function byName(tab) { return (a, b) => { var x = fold(tab[a][LI]), y = fold(tab[b][LI]); return x < y ? -1 : x > y ? 1 : 0; }; }
  // the options of the two selects, with their counts for the rest of the selection (fix round 1: they were the
  // list's totals whatever was typed)
  function options(sc, qp) {
    var kc = {}, bc = {};
    sc.forEach(r => {
      if (pass(r, qp, 'k')) cants(r).forEach(k => { kc[k] = (kc[k] || 0) + 1; });
      if (pass(r, qp, 'b')) { var v = r[4].slice(0, 2); if (v) bc[v] = (bc[v] || 0) + 1; }
    });
    function fill(sel, tab, c, cur, all) {
      if (!sel) return;
      var keys = Object.keys(tab).filter(v => c[v] || v === cur || all).sort(byName(tab));
      sel.options.length = 1;
      keys.forEach(v => { sel.add(new Option(tab[v][LI] + ' (' + A.count(c[v] || 0) + ')', v)); });
      sel.value = cur || '';
    }
    fill(fk, O.k, kc, ek(qp), true);
    fill(fb, O.d, bc, st.b, false);
  }
  // nothing found: the query with a word one letter away (fix round 6), a word less, a neighbouring canton, the alert
  // (fix round 1); separated by ' · ' (fix round 3)
  function suggest(sc, qp, k) {
    var out = [], y = qp.t.length && A.dym(st.q, O);
    if (y) out.push('<a href="#" data-spell data-q="' + esc(y) + '">' + esc(fmt(S.z_dym, { q: y })) + '</a>');
    if (qp.t.length > 1) qp.t.forEach((w, i) => {
      var t2 = qp.t.filter((x, j) => j !== i), n = sc.filter(r => pass(r, { k: qp.k, t: t2 })).length;
      if (n) out.push('<a href="#" data-q="' + esc(qp.q.split(/\s+/).filter(x => fold(x).replace(/[^0-9a-z]/g, '') !== w).join(' ')) + '">' + esc(fmt(S.z_drop, { t: w, n: A.count(n) })) + '</a>');
    });
    if (k && !sk && NB[k]) NB[k].split(' ').forEach(c => {
      var n = sc.filter(r => cants(r).includes(c) && pass(r, qp, 'k')).length;
      if (n && out.length < 6) out.push('<a href="#" data-k="' + c + '">' + esc(fmt(L.z_near, { c: O.k[c][LI], n: A.count(n) })) + '</a>');
    });
    var mail = abo.querySelector('strong').textContent + ' – ' + label.textContent;
    out.push('<a rel="nofollow" href="' + esc(abo.href) + '">' + esc(mail) + '</a>');
    var html = '<strong>' + esc(S.z_h) + '</strong> ' + out.join(' · ');
    // Compare what we generated. HTML serialization can change quotes and empty attributes.
    if (zs._html === html) return;
    var a = zs.contains(d.activeElement) && d.activeElement;
    zs.innerHTML = zs._html = html;
    // A neighbouring count may have changed while the same action still has focus.
    if (a) for (var link of zs.querySelectorAll('a'))
      if (link.href === a.href && link.dataset.q === a.dataset.q && link.dataset.k === a.dataset.k)
        link.focus({ preventScroll: true });
  }
  // the alert with the list's canton and Branche; a keyword's Branche (the alert itself filters by canton and Branche
  // only): the one most of the tenders it finds are in, by their topic (a word in their CPV labels: no town, no
  // authority), a word part's match a tenth, those shown or else all the open ones; a tie to the Branche of the query's
  // synonym (fix round 3: 'Reinigung' -> 90; fix round 6: from the tenders, not from a word of a Branche's name:
  // 'entretien espaces verts' gave 50, not 77; 'manutenzione strade Ticino', none in Ticino: 45)
  function aboLink(k, b, qp, sc) {
    var a = [], c = {}, v = '', x;
    function most(rs) {
      rs.forEach(r => {
        var f = A.twords(r, O), w = A.tscore(f, qp.t) && (A.tier(f, qp.t) ? .1 : 1);
        if (w && O.d[x = r[4].slice(0, 2)] && A.topic(f, qp.t))
          c[x] = (c[x] || 0) + w + (qp.t.some(q => !(A.syn[q] || '').indexOf(x)) ? .01 : 0);
      });
      for (x in c) if (!v || c[x] > c[v]) v = x;
    }
    if (!b && qp.q) {
      most(sc.filter(r => pass(r, qp))); if (!v) most(sc);
      // no tender: the Branche of the query's synonym ('Übersetzung' -> 79)
      qp.t.forEach(q => { x = (A.syn[q] || '').slice(0, 2); if (!v && O.d[x]) v = x; });
    }
    b = b || v;
    if (k) a.push('k=' + k); if (b) a.push('b=' + b);
    var href = B + '/' + l + '/ausschreibungen/abo/' + (a.length ? '?' + a.join('&') : ''),
      changed = k !== sk || b !== sb, note = !!(qp.q || st.n || st.s),
      sel = (k ? O.k[k][LI] : L.all_ch) + ' · ' + (b ? O.d[b][LI] : L.all_b),
      feed = sk ? O.k[sk][LI] : sb ? O.d[sb][LI] : L.all_ch;
    abo.href = href;
    label.textContent = sel;
    fan.hidden = !note;
    fan.textContent = (v ? fmt(L.f_mail_guess, { b: O.d[v][LI] }) : qp.q ? L.f_mail_kw : '') +
      (st.n || st.s ? ' ' + L.f_mail_scope : '');
    // render() replaces the phone row on reset. Update the live boxes, including the
    // desktop one outside the section. RSS stays tied to the original list.
    d.querySelectorAll('tr.ab .alert,.ab-out .alert').forEach(box => {
      var btn = box.querySelector('a.btn'), rss = box.querySelector('a.tag');
      box.dataset.k = k; box.dataset.b = b;
      btn.href = href;
      if (a.length) btn.rel = 'nofollow'; else btn.removeAttribute('rel');
      box.querySelector('.pad>p').textContent = changed ? fmt(L.f_mail_box, { s: sel }) : intro;
      if (rss) rss.textContent = L.feed_link + (changed ? ' · ' + feed : '');
    });
  }
  function place(rows) {
    var tier = tb.querySelector('tr.tier'), at = rows[Math.min(10, rows.length) - 1];
    if (tier) {
      tier.hidden = !tb.querySelector('tr.tier~tr[data-deadline]:not([hidden])');
      tier.firstChild.textContent = rows.length && tier.compareDocumentPosition(rows[0]) & 2 ? S.tier_w : S.tier_a;
    }
    if (abRow && !abRow.contains(d.activeElement)) {
      var after = at ? at.nextSibling : null;
      if (after !== abRow) tb.insertBefore(abRow, after);
    }
  }
  // Only a new selection changes the query and folds the table. The clock
  // recounts the selection that is on screen, even during a pending edit.
  var qp, on;
  function render() {
    clearTimeout(tm);
    qp = query(); on = active() || st.all;
    var sc = scoped(), n, k = ek(qp), rows;
    if (on) {
      rows = sc.filter(r => pass(r, qp, 's'));
      var neu = st.o === 'neu', html = '', weak = false;
      // strong: every word of the query in the topic, a title's word start or a compound's end; weak ones after them
      rows.forEach(r => { r.ti = qp.t.length && A.tier(A.twords(r, O), qp.t); });
      rows.sort((a, b) => {
        return a.ti - b.ti || (neu ? (a[7] < b[7] ? 1 : a[7] > b[7] ? -1 : 0) : 0) || (A.when(a[6]) - A.when(b[6]));
      });
      // the order chosen holds within each group; the matches of a word part after a divider of their own
      // (fix round 4: above the first match of a word part even when it is the first row, or the only one; fix round 5:
      // 'Treffer als Wortteil' then, 'Weitere Treffer' only after whole matches)
      rows.forEach(r => {
        if (!weak && r.ti) {
          weak = true;
          html += '<tr class="tier"><td colspan="4"></td></tr>';
        }
        html += row(r);
      });
      tb.innerHTML = html;
    } else {
      tb.innerHTML = orig;
    }
    if (on) place(tb.querySelectorAll(live));
    A.deco(tb);
    n = tb.querySelectorAll(live).length;
    A.roles(tbl);
    // the notes on the page's own rows (hidden since the build; 'the 100 nearest of …') belong to those rows
    sec.querySelectorAll('p.xh,p.fn').forEach(x => { x.hidden = on; });
    // on a phone, 25 rows and 'Alle N anzeigen' (the whole list when the page shows only its first rows)
    A.cut(tbl, on ? n : sc.length, !on && more && showAll);
    if (more) more.hidden = on || n >= sc.length || !!tbl._cb;
    pre(null, sc);
    var na = [qp.q, !sk && k, st.b, st.s, st.n, st.o].filter(Boolean).length;
    if (act) act.textContent = na ? ' ' + (na === 1 ? L.f_active_1 : fmt(L.f_active, { n: na })) : '';
    clr.hidden = !na;
    var p = [];
    if (qp.q) p.push('q=' + encodeURIComponent(qp.q));
    // Keep an ambiguous keyword literal even when all cantons are selected.
    if (!sk && (k || (literal && qp.q && A.qparse(qp.q, O).k))) p.push('k=' + k);
    if (st.b) p.push('b=' + st.b); if (st.o) p.push('sort=' + st.o);
    if (st.n) p.push('neu=1'); if (st.s) p.push('soon=1');
    var search = p.length ? '?' + p.join('&') : '';
    d.querySelectorAll('.langs a[hreflang]').forEach(link => { link.search = search; });
    try { history.replaceState(null, '', location.pathname + search + location.hash); } catch (e) { }
    A.totop();
    if (first) {
      first = false;
      // a selection in the address (the search's hand-off, a shared link): the list in view, its count said and
      // briefly lit (fix round 3: no 3-px ring on a line of text)
      if (active()) {
        if (fd) fd.open = true;
        bar.scrollIntoView();
        cnt.focus({ preventScroll: true });
        cnt.classList.remove('hl'); void cnt.offsetWidth; cnt.classList.add('hl');
      }
    }
  }
  function bind() {
    none = d.createElement('p'); none.className = 'flt-none'; none.hidden = true; none.textContent = L.f_none;
    zs = d.createElement('p'); zs.className = 'zs'; zs.hidden = true;
    wrap.before(none, zs);
    // what the reader did before the data came stands (the field typed in, a box ticked)
    if (sk || !O.k[st.k]) st.k = '';
    // A valid canton parameter means the link already supplies the keywords separately.
    literal = !!st.k || P.get('k') === '';
    if (fq.value) { st.q = fq.value; literal = false; }
    if (fs.checked) st.s = true; if (fn && fn.checked) st.n = true; if (fo && fo.value) st.o = fo.value;
    qp = query();
    if (qp.k) { st.q = qp.q; st.k = qp.k; literal = true; }
    fq.value = st.q; fs.checked = st.s; if (fn) fn.checked = st.n; if (fo) fo.value = st.o;
    if (sb) st.b = '';
    if (st.b && (!/^[0-9]{2}$/.test(st.b) || !O.d[st.b])) st.b = '';
    fq.addEventListener('input', () => {
      if (st.q !== fq.value) literal = false;
      st.q = fq.value;
      clearTimeout(tm); tm = setTimeout(render, 200);
    });
    if (fk) fk.addEventListener('change', () => { setQuery(query().q, fk.value); });
    if (fb) fb.addEventListener('change', () => { st.b = fb.value; render(); });
    if (fo) fo.addEventListener('change', () => { st.o = fo.value; render(); });
    if (fn) fn.addEventListener('change', () => { st.n = fn.checked; render(); });
    fs.addEventListener('change', () => { st.s = fs.checked; render(); });
    clr.addEventListener('click', () => {
      st.q = st.k = st.b = st.o = ''; st.s = st.n = false; fq.value = ''; fs.checked = false; if (fn) fn.checked = false;
      literal = false; if (fo) fo.value = ''; render(); fq.focus();
    });
    zs.addEventListener('click', ev => {
      var a = ev.target.closest('a[data-q],a[data-k]'); if (!a) return;
      ev.preventDefault();
      var k = a.dataset.k, q = a.dataset.q;
      if (k) setQuery(qp.q, k);
      else {
        var p = !sk && a.hasAttribute('data-spell') && A.qparse(q, O, literal && st.q);
        setQuery(p ? p.q : q, (p && p.k) || qp.k || st.k);
      }
    });
    // a phone turned wide: the controls in view
    if (A.ph.addEventListener) A.ph.addEventListener('change', () => { if (!A.ph.matches && fd) fd.open = true; });
  }
  function ready() {
    if (!wait) wait = A.json('/daten/offen.json').then(o => { O = o; bind(); render(); }, () => { wait = null; });
    return wait;
  }
  // all rows in place: the cut list's link (to its full page) or, on the hub, a button
  function showAll(ev) {
    if (ev) ev.preventDefault();
    var k = tb.querySelectorAll(live).length;
    ready().then(() => {
      if (!O) { if (allA) location.href = allA.href; return; }
      st.all = true; tbl.dataset.all = '1'; render();
      var r = tb.querySelectorAll('tr[data-deadline]')[k], a = r && r.querySelector('a');
      if (a) a.focus();
    });
  }
  var total = +sec.dataset.n || 0;
  if (!allA && total > tb.querySelectorAll('tr[data-deadline]').length) {
    more = d.createElement('p');
    more.innerHTML = '<button type="button" class="all"></button>';
    wrap.after(more);
    moreBtn = more.firstChild;
  }
  if (moreBtn) moreBtn.addEventListener('click', showAll);
  // a phone's cut table (stand.js): one button, with the whole count, for the whole list
  if (tbl._cb && more) { A.cut(tbl, total, showAll); more.hidden = true; }
  // Recount in place, keeping the rows, focus and phone disclosure as they were.
  function pre(c, sc) {
    // Future matches are already in sort order. Reveal the new arrivals at Swiss midnight.
    var added = st.s && tb.querySelectorAll('tr[hidden]:is(.soon,.today):not(.off,[data-gone])');
    if (added) added.forEach(r => { r.hidden = false; });
    sc = sc || O && scoped();
    var rows = tb.querySelectorAll(live), n = rows.length,
      m = sc ? sc.length : c ? A.ocv(c, scope || '*') : total,
      k = A.count(n), txt = !on && !n && m ? tbl.caption.textContent + ' (' + A.count(m) + ')' :
        fmt(!on && n < m ? L.f_first : L.f_count, { k, n: k, m: A.count(m) });
    if (cnt.textContent !== txt) cnt.textContent = txt;
    if (sc) {
      options(sc, qp);
      aboLink(ek(qp), st.b || sb, qp, sc);
      // An exhausted preview says nothing about the remaining matches beyond it.
      none.hidden = zs.hidden = (on ? n : m) > 0;
      wrap.hidden = !n && !tb.querySelector('tr.off:not([hidden])');
      if (!none.hidden) suggest(sc, qp, ek(qp));
    }
    if (added && added.length) place(rows);
    // the whole list's button and the phone's too (fix round 6: 'Alle 1’492' under '… von 1’448')
    if (moreBtn) moreBtn.textContent = fmt(S.all_n, { n: A.count(m) });
    if (tbl._cb) tbl._cb.firstChild.textContent = fmt(S.all_n, { n: A.count(on ? n : m) });
  }
  A.lx = () => {
    // Once loaded, the full list already has the deadlines needed by the filters.
    if (O) pre();
    A.oc.then(c => { if (!O) pre(c); });
  };
  if (active()) ready();
  else {
    pre(null);
    // the first touch of the bar (a pointer over it, the focus in it) fetches the data
    bar.addEventListener('pointerover', ready, { once: true });
    bar.addEventListener('focusin', ready, { once: true });
  }
  A.lx();
})();
