(function () {
  var f = document.getElementById('op'); if (!f) return;
  var out = document.getElementById('op-out'), tb = document.querySelector('#op-t tbody'), tab = document.getElementById('op-t');
  var ins = f.querySelectorAll('input[data-i]'), mod = document.getElementById('op-mod'), uf = document.getElementById('op-uf'), q = document.getElementById('op-q');
  var data = null, timer = null;
  var fmt = function (v) { return v.toLocaleString('pt-BR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); };
  var norm = function (s) { return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); };
  try { ins.forEach(function (i) { var v = localStorage.getItem('enem' + i.dataset.i); if (v) i.value = v; }); } catch (e) {}
  function run() {
    var n = [], ok = true;
    ins.forEach(function (i) { var v = parseFloat(i.value); if (isNaN(v)) ok = false; n.push(v); try { localStorage.setItem('enem' + i.dataset.i, i.value); } catch (e) {} });
    if (!ok) { out.textContent = 'Preencha as cinco notas para ver os resultados.'; tab.hidden = true; return; }
    if (!data) { out.textContent = 'Carregando as notas de corte…'; fetch('/sisu/onde-passo.json').then(function (r) { return r.json(); }).then(function (d) { data = d; run(); }); return; }
    var md = mod.value, u = uf.value, qq = norm(q.value.trim()), res = [];
    for (var k = 0; k < data.length; k++) {
      var o = data[k];
      if (u && o.uf !== u) continue;
      if (qq && norm(o.t).indexOf(qq) < 0) continue;
      var bad = false; for (var j = 0; j < 5; j++) if (o.m[j] && n[j] < o.m[j]) bad = true;
      if (bad) continue;
      var s = 0, w = 0; for (j = 0; j < 5; j++) { s += n[j] * o.p[j]; w += o.p[j]; }
      var nota = s / w; if (o.mm && nota < o.mm) continue;
      var cs = []; if (o.c.AC) cs.push(o.c.AC); if (md !== 'AC') { var mc = o.c[md] || o.c[{ LB_PPI: 'LB_PP', LI_PPI: 'LI_PP' }[md]]; if (mc) cs.push(mc); }
      if (!cs.length) continue;
      var corte = Math.min.apply(null, cs);
      if (nota >= corte) res.push([o, nota, corte]);
    }
    res.sort(function (a, b) { return (b[1] - b[2]) - (a[1] - a[2]); });
    out.textContent = res.length ? 'Você teria passado em ' + res.length.toLocaleString('pt-BR') + ' cursos' + (res.length > 300 ? ' (mostrando os 300 com mais folga)' : '') + '.' : 'Nenhum curso com esses filtros. Tente outra modalidade ou retire os filtros.';
    tb.innerHTML = ''; tab.hidden = !res.length;
    res.slice(0, 300).forEach(function (r) {
      var tr = document.createElement('tr'), a = document.createElement('a'); a.href = r[0].u; a.textContent = r[0].t;
      var td = document.createElement('td'); td.appendChild(a); var sm = document.createElement('div'); sm.className = 'muted small'; sm.textContent = r[0].l; td.appendChild(sm); tr.appendChild(td);
      [fmt(r[1]), fmt(r[2]), '+' + fmt(r[1] - r[2])].forEach(function (t) { var c = document.createElement('td'); c.textContent = t; tr.appendChild(c); });
      tb.appendChild(tr);
    });
  }
  var later = function () { clearTimeout(timer); timer = setTimeout(run, 250); };
  [].forEach.call(f.querySelectorAll('input,select'), function (e) { e.addEventListener('input', later); e.addEventListener('change', later); });
  run();
})();
