document.querySelectorAll('table.sortable').forEach(function (t) {
  var ths = t.querySelectorAll('thead th');
  ths.forEach(function (th, i) {
    th.style.cursor = 'pointer'; th.title = 'Ordenar';
    th.addEventListener('click', function () {
      var tb = t.tBodies[0], rows = Array.prototype.slice.call(tb.rows);
      var asc = th.dataset.dir !== 'asc'; th.dataset.dir = asc ? 'asc' : 'desc';
      var val = function (r) {
        var c = r.cells[i], v = c.dataset.v || c.textContent.trim();
        var n = parseFloat(v.replace(/[^\d,.-]/g, '').replace(/\./g, '').replace(',', '.'));
        return c.dataset.v ? parseFloat(c.dataset.v) : (isNaN(n) || /^[A-Za-zÀ-ú]/.test(v) ? v.toLowerCase() : n);
      };
      rows.sort(function (a, b) {
        var x = val(a), y = val(b);
        if (x === y) return 0;
        if (typeof x !== typeof y) return typeof x === 'number' ? -1 : 1;
        return (x > y ? 1 : -1) * (asc ? 1 : -1);
      });
      rows.forEach(function (r) { tb.appendChild(r); });
    });
  });
});
