(function () {
  var D = JSON.parse(document.getElementById('simdata').textContent);
  var $ = function (id) { return document.getElementById(id); };
  var opts = [];
  if (D.eua.publica.tuition) opts.push({ id: 'eua-publica', n: 'EUA – universidade pública', cur: 'USD', t: D.eua.publica.tuition, l: Math.max(0, ((D.eua.publica.cost || 0) - D.eua.publica.tuition) / 12) || 1200, s: 60000 });
  if (D.eua.privada.tuition) opts.push({ id: 'eua-privada', n: 'EUA – universidade privada', cur: 'USD', t: D.eua.privada.tuition, l: Math.max(0, ((D.eua.privada.cost || 0) - D.eua.privada.tuition) / 12) || 1400, s: 60000 });
  D.europa.forEach(function (p) { opts.push({ id: p.slug, n: p.nome, cur: 'EUR', t: p.propina, l: p.vida, s: 40000 }); });
  var sel = $('dest');
  opts.forEach(function (o) { var e = document.createElement('option'); e.value = o.id; e.textContent = o.n; sel.appendChild(e); });
  var q = new URLSearchParams(location.search).get('pais');
  if (q && opts.some(function (o) { return o.id === q; })) sel.value = q;
  var fmt = function (v, d) { return v.toLocaleString('pt-BR', { maximumFractionDigits: d || 0, minimumFractionDigits: d || 0 }); };
  function cur() { return opts.filter(function (o) { return o.id === sel.value; })[0]; }
  function load() {
    var o = cur();
    $('tui').value = Math.round(o.t); $('liv').value = Math.round(o.l); $('sal').value = o.s;
    $('yrs').value = o.id.indexOf('eua') === 0 ? 4 : 3;
    document.querySelectorAll('.cur').forEach(function (e) { e.textContent = o.cur === 'USD' ? 'US$' : '€'; });
    calc();
  }
  function calc() {
    var o = cur(), rate = o.cur === 'USD' ? D.usd : D.eur, sym = o.cur === 'USD' ? 'US$ ' : '€ ';
    var t = +$('tui').value || 0, l = +$('liv').value || 0, y = +$('yrs').value || 1, b = (+$('sch').value || 0) / 100, s = +$('sal').value || 0;
    var yr = t * (1 - b) + l * 12, tot = yr * y;
    $('o-tot').textContent = 'R$ ' + fmt(tot * rate);
    $('o-totl').textContent = sym + fmt(tot);
    $('o-yr').textContent = 'R$ ' + fmt(yr * rate);
    $('o-pb').textContent = s ? fmt(tot / s, 1) + ' anos' : '—';
  }
  sel.addEventListener('change', load);
  ['tui', 'liv', 'yrs', 'sch', 'sal'].forEach(function (id) { $(id).addEventListener('input', calc); });
  load();
})();
