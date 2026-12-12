(function () {
  var f = document.getElementById('calc'); if (!f) return;
  var out = document.getElementById('calc-out');
  var ins = f.querySelectorAll('input[data-i]');
  var fmt = function (v) { return v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
  var sel = null;
  try { ins.forEach(function (i) { var v = localStorage.getItem('enem' + i.dataset.i); if (v) i.value = v; }); } catch (e) {}
  function calc() {
    var p = (f.dataset.pesos || '1,1,1,1,1').split(',').map(Number), s = 0, w = 0, n = 0;
    ins.forEach(function (i) { var v = parseFloat(i.value); if (!isNaN(v)) { s += v * p[i.dataset.i]; w += p[i.dataset.i]; n++; } try { localStorage.setItem('enem' + i.dataset.i, i.value); } catch (e) {} });
    if (n < 5) { out.textContent = 'Preencha as cinco notas do ENEM.'; return; }
    var m = s / w, c = parseFloat(f.dataset.corte), txt = (sel ? sel + ': ' : '') + 'sua nota ponderada é ' + fmt(m) + '.';
    if (!isNaN(c)) txt += m >= c ? ' Acima da nota de corte da ampla concorrência (' + fmt(c) + ').' : ' Faltam ' + fmt(c - m) + ' pontos para a nota de corte da ampla concorrência (' + fmt(c) + ').';
    out.textContent = txt;
    try { document.dispatchEvent(new CustomEvent('calc:media', { detail: m })); } catch (e) {}
  }
  ins.forEach(function (i) { i.addEventListener('input', calc); });
  var cq = document.getElementById('cq'), res = document.getElementById('cres'), idx = null;
  var norm = function (s) { return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); };
  if (cq) cq.addEventListener('input', function () {
    var v = norm(cq.value.trim()); if (v.length < 3) { res.innerHTML = ''; return; }
    var go = function () {
      var t = v.split(/\s+/), r = [];
      for (var k = 0; k < idx.length && r.length < 10; k++) if (t.every(function (x) { return idx[k].n.indexOf(x) >= 0; })) r.push(idx[k]);
      res.innerHTML = '';
      r.forEach(function (o) {
        var li = document.createElement('li'), a = document.createElement('a'); a.href = '#'; a.textContent = o.t;
        a.onclick = function (e) { e.preventDefault(); f.dataset.pesos = o.p.join(','); f.dataset.corte = o.c || ''; sel = o.t; cq.value = o.t; res.innerHTML = ''; calc(); };
        var s = document.createElement('span'); s.textContent = o.c ? 'corte ' + fmt(o.c) : ''; li.appendChild(a); li.appendChild(s); res.appendChild(li);
      });
    };
    if (idx) go(); else fetch('/sisu/ofertas.json').then(function (r) { return r.json(); }).then(function (d) { idx = d.map(function (o) { o.n = norm(o.t); return o; }); go(); });
  });
  calc();
})();
