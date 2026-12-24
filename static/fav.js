(function () {
  var b = document.getElementById('fav-bt'); if (!b) return;
  var k = 'ff_favs', u = location.pathname, t = (document.querySelector('h1') || {}).textContent || document.title;
  function get() { try { return JSON.parse(localStorage.getItem(k) || '[]'); } catch (e) { return []; } }
  function set(v) { try { localStorage.setItem(k, JSON.stringify(v.slice(0, 200))); } catch (e) {} }
  function draw() { var on = get().some(function (x) { return x.u === u; }); b.textContent = on ? '★ Salvo' : '☆ Salvar'; b.setAttribute('aria-pressed', on); }
  b.hidden = false;
  b.onclick = function () { var f = get(), i = f.findIndex(function (x) { return x.u === u; }); if (i >= 0) f.splice(i, 1); else f.unshift({ u: u, t: t.trim().slice(0, 140) }); set(f); draw(); };
  draw();
})();
