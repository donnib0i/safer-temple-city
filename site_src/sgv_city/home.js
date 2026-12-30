/* Safer SGV home: city search + tap-to-pick on the valley map. The page works without it (plain links). */
(function () {
  'use strict';
  document.documentElement.classList.add('js');
  var all = function (s) { return Array.prototype.slice.call(document.querySelectorAll(s)); };
  var q = document.getElementById('q'), items = all('#list li'), none = document.getElementById('none'), found = document.getElementById('found');
  var norm = function (s) { return s.toLowerCase().replace(/[^a-z]/g, ''); };
  function hits() { var v = norm(q.value); return items.filter(function (li) { return norm(li.dataset.name).indexOf(v) >= 0; }).sort(function (a, b) { return (norm(b.dataset.name).indexOf(v) === 0) - (norm(a.dataset.name).indexOf(v) === 0); }); }
  function mark(slug) { all('[data-slug]').forEach(function (e) { e.classList.toggle('on', e.dataset.slug === slug); }); }
  function filter() {
    var h = hits(), v = norm(q.value); items.forEach(function (li) { li.hidden = h.indexOf(li) < 0; }); none.hidden = h.length > 0;
    found.textContent = v ? h.length + (h.length === 1 ? ' city matches' : ' cities match') : '';
    if (v && h.length) choose(h[0].querySelector('a').getAttribute('href').replace(/\//g, '')); else clear();
  }
  var pick = document.getElementById('pick');
  function choose(slug) { var li = items.filter(function (l) { return l.querySelector('a').getAttribute('href') === '/' + slug + '/'; })[0]; if (!li) return; mark(slug); pick.href = '/' + slug + '/'; pick.textContent = 'Open ' + li.querySelector('b').textContent; pick.hidden = false; }
  function clear() { mark(null); pick.hidden = true; }
  q.addEventListener('input', filter);
  document.getElementById('find').addEventListener('submit', function (e) { e.preventDefault(); var h = hits(); if (norm(q.value) && h.length) location.href = h[0].querySelector('a').href; else document.getElementById('cities').scrollIntoView(); });
  // a finger can't aim at San Marino on a phone: the first tap picks the city, the button opens it
  if (matchMedia('(pointer: coarse)').matches) all('#valley .land a').forEach(function (a) { a.addEventListener('click', function (e) { e.preventDefault(); choose(a.dataset.slug); }); });
  else all('#valley .land a').forEach(function (a) { a.addEventListener('mouseenter', function () { mark(a.dataset.slug); }); a.addEventListener('mouseleave', function () { norm(q.value) ? filter() : clear(); }); });
  filter();
})();
