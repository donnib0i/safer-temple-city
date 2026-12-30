/* School and road pages: share, print, find a school. Every page works without it. */
(function () {
  'use strict';
  document.documentElement.classList.add('js');
  var all = function (s) { return Array.prototype.slice.call(document.querySelectorAll(s)); };
  var canon = document.querySelector('link[rel=canonical]');
  // the live address when we're on it; the page's own address while previewing on a computer
  var url = canon && new URL(canon.href).host === location.host ? canon.href : location.href.split(/[?#]/)[0];
  all('[data-share]').forEach(function (b) {
    var said = b.parentNode.querySelector('[data-said]'), say = function (t) { said.textContent = t; setTimeout(function () { said.textContent = ''; }, 6000); };
    b.hidden = false;
    b.addEventListener('click', function () {
      if (navigator.share) return navigator.share({ title: document.title, url: url }).catch(function (e) { if (e.name !== 'AbortError') copy(); });
      copy();
    });
    function copy() {
      if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(url).then(function () { say('Link copied'); }, function () { say('Copy this: ' + url); });
      else say('Copy this: ' + url);
    }
  });
  all('[data-print]').forEach(function (b) { b.hidden = false; b.addEventListener('click', function () { print(); }); });

  // road list: hover or focus a name to light its road on the map
  all('.slist [data-road]').forEach(function (a) {
    var line = document.querySelector('.rr [data-road="' + a.dataset.road + '"]'), on = function (v) { return function () { line.classList.toggle('lit', v); }; };
    ['mouseenter', 'focus'].forEach(function (e) { a.addEventListener(e, on(true)); }); ['mouseleave', 'blur'].forEach(function (e) { a.addEventListener(e, on(false)); });
  });

  var q = document.getElementById('sq'); if (!q) return;
  var sel = document.getElementById('sc'), note = document.getElementById('sn'), none = document.getElementById('none'), start = note.innerHTML;
  var norm = function (s) { return s.toLowerCase().normalize('NFD').replace(/[^a-z0-9 ]/g, ''); };
  var groups = all('.slist .city').map(function (g) { return { el: g, slug: g.dataset.city, items: Array.prototype.map.call(g.querySelectorAll('li'), function (li) { return { el: li, n: norm(li.dataset.name) }; }) }; });
  function filter() {
    var words = norm(q.value).split(' ').filter(Boolean), city = sel.value, total = 0;
    groups.forEach(function (g) {
      var k = 0; g.items.forEach(function (i) { var hit = (!city || g.slug === city) && words.every(function (w) { return i.n.indexOf(w) >= 0; }); i.el.hidden = !hit; k += hit; });
      g.el.hidden = !k; total += k;
    });
    none.hidden = total > 0;
    if (words.length || city) note.textContent = total + (total === 1 ? ' school' : ' schools'); else note.innerHTML = start;
  }
  function fromLink() { var c = location.hash.slice(1); if (groups.some(function (g) { return g.slug === c; })) { sel.value = c; filter(); scrollTo(0, 0); } }
  document.getElementById('sf').hidden = false;
  document.getElementById('sf').addEventListener('submit', function (e) { e.preventDefault(); var a = document.querySelector('.city:not([hidden]) li:not([hidden]) a'); if (q.value && a && /^1 /.test(note.textContent)) location.href = a.href; else document.getElementById('list').scrollIntoView(); });
  q.addEventListener('input', filter); sel.addEventListener('change', function () { history.replaceState(null, '', sel.value ? '#' + sel.value : location.pathname); filter(); });
  addEventListener('hashchange', fromLink); fromLink();
})();
