(function () {
  var q = document.getElementById('q'), res = document.getElementById('res'), idx = null;
  if (!q) return;
  var norm = function (s) { return s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase(); };
  function load(cb) {
    if (idx) return cb();
    fetch('/busca.json').then(function (r) { return r.json(); }).then(function (d) {
      idx = d.map(function (x) { x.n = norm(x.t); return x; }); cb();
    });
  }
  q.addEventListener('input', function () {
    var v = norm(q.value.trim());
    if (v.length < 2) { res.innerHTML = ''; return; }
    load(function () {
      var terms = v.split(/\s+/), out = [];
      for (var i = 0; i < idx.length && out.length < 12; i++) {
        var x = idx[i];
        if (terms.every(function (t) { return x.n.indexOf(t) >= 0; })) out.push(x);
      }
      res.innerHTML = out.map(function (x) {
        var a = document.createElement('a'); a.href = x.u; a.textContent = x.t;
        var s = document.createElement('span'); s.textContent = x.k;
        var li = document.createElement('li'); li.appendChild(a); li.appendChild(s); return li.outerHTML;
      }).join('') || '<li class="muted">Nada encontrado</li>';
    });
  });
})();
