(function(){
var d=document,f=d.getElementById('abo');if(!f)return;
var LL={"de":{"email_missing":"Bitte geben Sie Ihre E-Mail-Adresse ein.","email_bad":"Diese E-Mail-Adresse ist nicht gültig. Beispiel: name@firma.ch","sel":"({n} ausgewählt)","pv":"≈ {w} neue Ausschreibungen pro Woche","pv_lt":"weniger als eine neue Ausschreibung pro Woche","sum_sel":"Sie abonnieren: {s}","all_ch":"ganze Schweiz","all_b":"alle Branchen","bf_none":"Keine Branche passt zu «{q}».","no_b":"Keine Branche angekreuzt: Sie erhalten alle Branchen. Kreuzen Sie eine Branche an oder senden Sie erneut."},"fr":{"email_missing":"Indiquez votre adresse e-mail.","email_bad":"Cette adresse e-mail n’est pas valable. Exemple : nom@entreprise.ch","sel":"(sélection : {n})","pv":"≈ {w} nouveaux appels d’offres par semaine","pv_lt":"moins d’un nouvel appel d’offres par semaine","sum_sel":"Vous vous abonnez à : {s}","all_ch":"toute la Suisse","all_b":"tous les secteurs","bf_none":"Aucun secteur ne correspond à « {q} ».","no_b":"Aucun secteur coché : vous recevrez tous les secteurs. Cochez un secteur ou envoyez à nouveau."},"it":{"email_missing":"Inserisci il tuo indirizzo e-mail.","email_bad":"Questo indirizzo e-mail non è valido. Esempio: nome@azienda.ch","sel":"(selezionati: {n})","pv":"≈ {w} nuovi bandi alla settimana","pv_lt":"meno di un nuovo bando alla settimana","sum_sel":"Ti iscrivi a: {s}","all_ch":"tutta la Svizzera","all_b":"tutti i settori","bf_none":"Nessun settore trovato per «{q}».","no_b":"Nessun settore spuntato: riceverai tutti i settori. Spunta un settore o invia di nuovo."},"en":{"email_missing":"Please enter your email address.","email_bad":"This email address is not valid. Example: name@company.ch","sel":"({n} selected)","pv":"≈ {w} new tenders a week","pv_lt":"fewer than one new tender a week","sum_sel":"You’re subscribing to: {s}","all_ch":"all of Switzerland","all_b":"all sectors","bf_none":"No sector matches “{q}”.","no_b":"No sector ticked: you will get every sector. Tick a sector or send again."}},A=window.AR,l=d.documentElement.lang,L=LL[l]||LL.de;
var m=f.querySelector('.msg'),b=f.querySelector('button[type=submit]'),em=f.elements.EMAIL,er=d.getElementById('abo-email-err'),busy=false;
function fmt(s,o){return String(s).replace(/\{(\w+)\}/g, function (x, k) { return k in o ? o[k] : x; }); }
function selected(n){return Array.from(f.querySelectorAll('input[name=' + n + ']:checked'));}
function vals(n){return selected(n).map(x=>x.value);}
function j(n){var v=vals(n);return v.length?v.join(','):'ALLE';}
function fill(){
f.elements.KANTON.value=j('k');f.elements.BRANCHE.value=j('b');
var query=['k','b'].map(n=>vals(n).length?n + '=' + vals(n).join(','):'').filter(Boolean);
d.querySelectorAll('.langs a[hreflang]').forEach(link=>{link.search=query.join('&');});
}
f.setAttribute('novalidate','');
m.setAttribute('tabindex','-1');
function check(){
var v=em.value.trim(),bad=!v?L.email_missing:!/^[^\s@]+@[^\s@.]+(\.[^\s@.]+)*\.[^\s@.]{2,}$/.test(v) ? L.email_bad : '';
if(bad){em.setAttribute('aria-invalid','true');er.textContent=bad;er.hidden=false;}
else{em.removeAttribute('aria-invalid');er.textContent='';er.hidden=true;}
return!bad;
}
em.addEventListener('blur',function(){if(em.value.trim())check();});
em.addEventListener('input',function(){if(em.getAttribute('aria-invalid'))check();});
f.addEventListener('submit',function(ev){
ev.preventDefault();
if(busy)return;
fill();
if(!check()){em.focus();return;}
var og=f.querySelector('details.grp[open] input[name=b]');
if(og&&!vals('b').length&&!f.dataset.nb){
f.dataset.nb='1';m.className='msg err';m.textContent=L.no_b;og.focus();return;
}
busy=true;b.setAttribute('aria-disabled','true');m.className='msg';m.textContent=f.dataset.sending;
function failed(message){
busy=false;b.removeAttribute('aria-disabled');m.className='msg err';m.textContent=message;
m.focus();
}
fetch(f.action + '?isAjax=1',{method:'POST',body:new FormData(f)}).then(function(r){
return r.json().then(function(reply){
if(r.ok&&reply&&reply.success===true){m.textContent=f.dataset.ok;m.focus();}
else failed(r.status<500&&reply&&reply.success===false?f.dataset.err:f.dataset.uncertain);
});
}).catch(function(){
failed(f.dataset.uncertain);
});
});
function counts(){
[].forEach.call(f.querySelectorAll('details.grp'),function(g){
var s=g.querySelector('summary .sr');
if(!s){s=d.createElement('span');s.className='sr';g.querySelector('summary').appendChild(s);}
s.textContent=' ' + fmt(L.sel,{n:g.querySelectorAll('input:checked').length});
});
}
var pv=f.querySelector('.pv'),sm=f.querySelector('.sumry'),R=null;
function week(w){
var s=w>=10?String(Math.round(w)):(Math.round(w*10)/ 10).toFixed(1).replace(/\.0$/, '');
return l==='en'?s:s.replace('.',',');
}
function preview(){
if(!R)return;
var ks=vals('k'),bs=vals('b'),n=0;
for(var[cantons,sector,count,also45]of R){
if((!bs.length||bs.includes(sector)||(also45&&bs.includes('45')))&&
(!ks.length||cantons.some(k=>ks.includes(k))))n +=count;
}
var w=n / 8;
pv.textContent=w>0&&w<1?L.pv_lt:fmt(L.pv,{w:week(w)});
}
function names(n){
return selected(n).map(function(x){
var t=x.nextElementSibling,b=t&&t.querySelector('b');
return t?(b?t.textContent.slice(b.textContent.length):t.textContent).trim():x.value;
});
}
function summary(){
if(!sm)return;
var k=names('k'),b=names('b');
sm.textContent=fmt(L.sum_sel,{s:(k.length?k.join(', '):L.all_ch)+ ' · ' +(b.length?b.join(', '):L.all_b)});
}
function changed(){fill();counts();preview();summary();if(vals('b').length&&m.textContent===L.no_b){m.className='msg';m.textContent='';}}
var bq=d.getElementById('abo-bq'),bqn=f.querySelector('.bqn');
if(bq&&A)bq.addEventListener('input',function(){
var q=A.fold(bq.value.trim()),hit=0;
[].forEach.call(f.querySelectorAll('details.grp'),function(g){
var n=0;
[].forEach.call(g.querySelectorAll('label'),function(lb){
var ok=!q||A.fold(lb.textContent).indexOf(q)>=0;
lb.hidden=!ok;if(ok)n++;
});
g.hidden=!n;if(q)g.open=n>0;hit +=n;
});
if(bqn){bqn.hidden=!!hit||!q;bqn.textContent=hit||!q?'':fmt(L.bf_none,{q:bq.value.trim()});}
});
if(bq)bq.addEventListener('keydown',function(ev){if(ev.key==='Enter')ev.preventDefault();});
f.addEventListener('change',changed);
function pre(){
if(!location.search||!window.URLSearchParams)return;
var q=new URLSearchParams(location.search),hit=false;
['k','b'].forEach(function(name){
var boxes=new Map();
f.querySelectorAll('input[name=' + name + ']').forEach(x=>boxes.set(x.value,x));
for(var code of q.getAll(name).join(',').split(',')){
var i=boxes.get(code.trim().toUpperCase());
if(!i)continue;
boxes.delete(i.value);
i.checked=hit=true;
var group=i.closest('details');
if(group)group.open=true;
if(!boxes.size)break;
}
});
if(hit){
f.parentNode.scrollIntoView({block:'start'});
if(window.matchMedia&&matchMedia('(pointer:fine)').matches)em.focus({preventScroll:true});
}
}
pre();changed();
if(A){
var go=function(){
A.json('/daten/abo-rate.json?v=3').then(function(x){R=x.rows;preview();},function(){});
};
if(window.requestIdleCallback)requestIdleCallback(go,{timeout:2000});else setTimeout(go,800);
}
})();
