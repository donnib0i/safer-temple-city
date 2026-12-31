/* /route/ page: search boxes, map, result. The route itself is found in worker.js with core.js. No outside service, nothing sent. */
/* global L, RouteCore */
(function () {
  'use strict';
  var $ = function (i) { return document.getElementById(i); }, C = JSON.parse($('rt-data').textContent), RM = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var g = null, places = [], ends = { from: null, to: null }, id = 0, other = { from: 'to', to: 'from' };
  var say = function (t, bad) { $('say').textContent = t; $('say').className = bad ? 'bad' : ''; };
  var el = function (tag, text, cls) { var e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
  var many = function (n, w) { return n.toLocaleString('en-US') + ' ' + w + (n === 1 ? '' : w.slice(-2) === 'sh' ? 'es' : 's'); };

  // ---------------------------------------------------------------- map
  var map = L.map('map', { zoomControl: false, attributionControl: false, zoomSnap: .25, zoomDelta: .75, minZoom: 10, maxZoom: 18, zoomAnimation: false, fadeAnimation: false, inertia: !RM, tap: false });
  map.setView([34.093, -118.02], 11);
  document.querySelectorAll('[data-zoom]').forEach(function (b) { b.onclick = function () { map.setZoom(map.getZoom() + +b.dataset.zoom); }; });
  var lines = L.layerGroup().addTo(map), pins = {};
  var Streets = L.Layer.extend({
    onAdd: function () { this.c = L.DomUtil.create('canvas', '', map.getPane('tilePane')); this.c.setAttribute('aria-hidden', 'true'); map.on('moveend resize viewreset', this.draw, this); this.draw(); },
    draw: function () {
      var P = .4, sz = map.getSize(), dpr = Math.min(devicePixelRatio || 1, 2), W = Math.round(sz.x * (1 + 2 * P)), H = Math.round(sz.y * (1 + 2 * P)), z = map.getZoom(), x = this.c.getContext('2d');
      this.c.width = W * dpr; this.c.height = H * dpr; this.c.style.width = W + 'px'; this.c.style.height = H + 'px';
      L.DomUtil.setPosition(this.c, map.containerPointToLayerPoint([-sz.x * P, -sz.y * P])); x.setTransform(dpr, 0, 0, dpr, 0, 0);
      // straight-line Mercator: x is even in longitude; y is close enough to even in latitude over a few miles, so map by the real edges
      var o = map.containerPointToLatLng([-sz.x * P, -sz.y * P]), k = 256 * Math.pow(2, z) / 360, yy = function (la) { return Math.log(Math.tan(Math.PI / 4 + la * Math.PI / 360)) * 180 / Math.PI; }, oy = yy(o.lat);
      var X = function (lo) { return (lo - o.lng) * k; }, Y = function (la) { return (oy - yy(la)) * k; };
      x.lineCap = x.lineJoin = 'round';
      C.cities.forEach(function (c) { x.beginPath(); c.boundary.forEach(function (r) { for (var i = 0; i < r.length; i += 2) x[i ? 'lineTo' : 'moveTo'](X(r[i]), Y(r[i + 1])); x.closePath(); }); x.fillStyle = '#212b61'; x.fill(); x.strokeStyle = '#7d89cc'; x.lineWidth = 1; x.setLineDash([1, 5]); x.stroke(); x.setLineDash([]); });
      if (!g) return;
      var w = Math.pow(1.5, z - 13), sets = [[[2, 3], '#3a4688', Math.max(.5, 1.2 * w)], [[4], '#5262ad', 1.6 * w], [[5], '#6b7cc9', 2.2 * w], [[6, 7], '#8291dc', 2.8 * w]], seen = [], s, i;
      for (s = 0; s < g.s_a.length; s++) { var a = g.s_a[s], q = X(g.node_lon[a] / 1e5), r = Y(g.node_lat[a] / 1e5); if (q > -300 && r > -300 && q < W + 300 && r < H + 300) seen.push(s); }
      sets.forEach(function (t) {
        if (t[0][0] === 2 && z < 12.5) return; x.beginPath();
        seen.forEach(function (s) { if (t[0].indexOf(g.s_cls[s]) < 0) return; RouteCore.line(g, s).forEach(function (p, i) { x[i ? 'lineTo' : 'moveTo'](X(p[1]), Y(p[0])); }); });
        x.strokeStyle = t[1]; x.lineWidth = Math.min(t[2], 16); x.stroke();
      });
      // the lights: every corner with crashes on record, brighter and bigger with more
      for (i = 0; i < g.j_n.length; i++) { var n = g.j_n[i]; if (n < (z < 12 ? 12 : z < 13.5 ? 4 : 1)) continue; var px = X(g.j_lon[i] / 1e5), py = Y(g.j_lat[i] / 1e5); if (px < -20 || py < -20 || px > W + 20 || py > H + 20) continue;
        x.beginPath(); x.arc(px, py, Math.min(13, (1 + Math.sqrt(n) * .55) * Math.pow(1.22, z - 12)), 0, 6.2832); x.fillStyle = n >= 40 ? '#ffd28acc' : n >= 15 ? '#ff8a4caa' : '#b0657f99'; x.fill(); }
      var put = [], f = z >= 15 ? 13 : 11.5; x.font = '600 ' + f + 'px "Albert Sans",sans-serif'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.lineWidth = 4; x.lineJoin = 'round';
      if (z < 13) C.cities.forEach(function (c) { var a = X(c.at[1]), b = Y(c.at[0]); x.strokeStyle = '#1a2350'; x.strokeText(c.name, a, b); x.fillStyle = '#fff'; x.fillText(c.name, a, b); });
      else seen.filter(function (s) { return g.s_cls[s] >= (z < 14.5 ? 5 : z < 16 ? 4 : 2) && g.s_name[s]; }).sort(function (a, b) { return g.s_cls[b] - g.s_cls[a]; }).forEach(function (s) {
        var t = g.names[g.s_name[s]], a = g.s_a[s], b = g.s_b[s], x1 = X(g.node_lon[a] / 1e5), y1 = Y(g.node_lat[a] / 1e5), x2 = X(g.node_lon[b] / 1e5), y2 = Y(g.node_lat[b] / 1e5), tw = x.measureText(t).width;
        if (Math.hypot(x2 - x1, y2 - y1) < tw * .7) return; var mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
        if (put.some(function (p) { var d = Math.hypot(p[0] - mx, p[1] - my); return d < (p[2] + tw) * .6 || (p[3] === t && d < 420); })) return; put.push([mx, my, tw, t]);
        var an = Math.atan2(y2 - y1, x2 - x1); if (an > Math.PI / 2) an -= Math.PI; if (an < -Math.PI / 2) an += Math.PI;
        x.save(); x.translate(mx, my); x.rotate(an); x.strokeStyle = '#1a2350'; x.strokeText(t, 0, 0); x.fillStyle = '#dfe5ff'; x.fillText(t, 0, 0); x.restore();
      });
    }
  });
  var streets = new Streets().addTo(map);
  var icon = function (cls, n, s) { return L.divIcon({ className: cls, iconSize: [s, s], html: n || '' }); };

  // ---------------------------------------------------------------- places you can search
  function index() {
    var by = {}, city = function (i) { return i === 255 ? '' : C.names[g.cities[i]] || ''; };
    for (var j = 0; j < g.j_n.length; j++) {
      if (!g.names[g.j_name[2 * j]] || !g.names[g.j_name[2 * j + 1]]) continue;
      var n = RouteCore.corner(g, j), k = n + '|' + g.j_city[j]; (by[k] = by[k] || []).push({ name: n, city: city(g.j_city[j]), lat: g.j_lat[j] / 1e5, lon: g.j_lon[j] / 1e5, w: g.j_rank[j] * 100 + Math.min(g.j_n[j], 99) });
    }
    Object.keys(by).forEach(function (k) {
      var kept = []; by[k].sort(function (a, b) { return b.w - a.w; }).forEach(function (p) { if (!kept.some(function (q) { return Math.hypot((q.lat - p.lat) * 69, (q.lon - p.lon) * 57) < .25; })) kept.push(p); });
      // two streets that cross twice: say which crossing
      if (kept.length > 1) { var ew = Math.abs(kept[0].lon - kept[1].lon) * 57 > Math.abs(kept[0].lat - kept[1].lat) * 69, key = ew ? 'lon' : 'lat', o = kept.slice().sort(function (a, b) { return a[key] - b[key]; });
        o.forEach(function (p, i) { p.city += i === 0 ? (ew ? ', west crossing' : ', south crossing') : i === o.length - 1 ? (ew ? ', east crossing' : ', north crossing') : ', middle crossing'; }); }
      places = places.concat(kept);
    });
    C.schools.forEach(function (s) { places.push({ name: s[0], city: 'School in ' + s[3], lat: s[1], lon: s[2], w: 450 }); });
    places.forEach(function (p) { p.key = ' ' + words(p.name + ' ' + p.city); });
  }
  var SHORT = { boulevard: 'blvd', avenue: 'ave', street: 'st', road: 'rd', drive: 'dr', and: '', at: '', north: 'n', south: 's', east: 'e', west: 'w', lane: 'ln', place: 'pl', court: 'ct' };
  function words(t) { return t.toLowerCase().normalize('NFD').replace(/[^a-z0-9 ]/g, ' ').split(/\s+/).map(function (w) { return w in SHORT ? SHORT[w] : w; }).filter(Boolean).join(' '); }
  function find(t) {
    var q = words(t).split(' ').filter(Boolean); if (!q.length) return [];
    return places.filter(function (p) { return q.every(function (w) { return p.key.indexOf(' ' + w) >= 0; }); }).sort(function (a, b) { return b.w - a.w; }).slice(0, 8);
  }

  function box(k) {
    var i = $(k), ul = $(k + '-list'), hits = [], on = -1, typed = false;
    function shut() { ul.hidden = true; i.setAttribute('aria-expanded', 'false'); i.removeAttribute('aria-activedescendant'); on = -1; }
    function mark(n) { on = n; Array.prototype.forEach.call(ul.children, function (li, q) { li.setAttribute('aria-selected', q === n); if (q === n) { i.setAttribute('aria-activedescendant', li.id); li.scrollIntoView({ block: 'nearest' }); } }); }
    function pick(n) { var p = hits[n]; if (!p) return; typed = false; shut(); set(k, p.lat, p.lon, p.name); if (!ends[other[k]]) $(other[k]).focus(); }
    i.addEventListener('input', function () {
      typed = true; hits = find(i.value); ul.textContent = '';
      if (!words(i.value)) return shut();
      hits.forEach(function (p, n) { var li = el('li', p.name); li.id = k + '-' + n; li.setAttribute('role', 'option'); li.appendChild(el('small', p.city)); li.onpointerdown = function (e) { e.preventDefault(); }; li.onclick = function () { pick(n); }; ul.appendChild(li); });
      if (!hits.length) { var no = el('li', 'No match. Try two street names, or tap the map.', 'none'); no.setAttribute('role', 'option'); no.setAttribute('aria-disabled', 'true'); ul.appendChild(no); }
      ul.hidden = false; i.setAttribute('aria-expanded', 'true'); if (hits.length) mark(0);
    });
    i.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { shut(); return; }
      if (e.key === 'Enter') { e.preventDefault(); if (!ul.hidden) pick(on); return; }
      if (ul.hidden || !hits.length || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return;
      e.preventDefault(); mark((on + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % hits.length);
    });
    i.addEventListener('focus', function () { i.select(); hint(k); });
    i.addEventListener('blur', function () { shut(); if (typed) { i.value = ends[k] ? ends[k].name : ''; typed = false; } });
  }

  // ---------------------------------------------------------------- the trip
  var next = 'from';
  function hint(k) { next = k || (!ends.from ? 'from' : !ends.to ? 'to' : ''); $('tap').textContent = !g ? '' : next === 'from' ? 'Tap your start' : next === 'to' ? 'Tap your end' : ''; }
  function near(p) {      // what to call a spot picked on the map
    var b = '', d = 1e9, kx = Math.cos(p.lat * Math.PI / 180); for (var j = 0; j < g.j_n.length; j++) { var q = Math.hypot((g.j_lon[j] / 1e5 - p.lon) * kx, g.j_lat[j] / 1e5 - p.lat) * 364000; if (q < d && RouteCore.corner(g, j)) { d = q; b = RouteCore.corner(g, j); } }
    return d < 1500 ? (d < 120 ? '' : 'Near ') + b : 'Spot on the map';
  }
  function set(k, lat, lon, name) {
    var n = RouteCore.nearest(g, lat, lon);
    if (n.feet > 1500) return say('That spot is outside the 21 cities. Pick a place inside the outlined area.', true);
    var p = { node: n.node, lat: g.node_lat[n.node] / 1e5, lon: g.node_lon[n.node] / 1e5 }; p.name = name || near(p); ends[k] = p; $(k).value = p.name;
    pin(k); hint(); $('clear').disabled = false; $('swap').disabled = !(ends.from && ends.to); go();
  }
  function pin(k) { if (pins[k]) pins[k].remove(); if (ends[k]) pins[k] = L.marker([ends[k].lat, ends[k].lon], { icon: icon('pinx ' + k, '', 20), interactive: false, keyboard: false, zIndexOffset: 900 }).addTo(map); }
  function go() {
    $('result').hidden = true; lines.clearLayers();
    if (!ends.from || !ends.to) return say(ends.from ? 'Now pick your end.' : ends.to ? 'Now pick your start.' : 'Pick a start and an end.');
    if (ends.from.node === ends.to.node) return say('Start and end are the same spot. Pick a different end.', true);
    say('Finding both routes...'); W.postMessage({ id: ++id, from: ends.from.node, to: ends.to.node });
  }
  function mins(s) { var m = Math.max(1, Math.round(s / 60)); return m; }
  function longer(s) { return s < 20 ? 'a few seconds' : s < 55 ? 'under a minute' : s < 90 ? 'about a minute' : 'about ' + Math.round(s / 60) + ' minutes'; }
  function show(r) {
    if (!r) return say("We couldn't find a street route between those two spots.", true);
    var F = r.fast, W_ = r.low, extra = W_.sec - F.sec, less = F.crashes - W_.crashes, cut = Math.round((1 - W_.risk / F.risk) * 20) * 5;
    var onLow = new Set(W_.corners), skip = F.corners.filter(function (j) { return !onLow.has(j) && g.j_n[j] > 2; }).sort(function (a, b) { return g.j_n[b] - g.j_n[a]; }).slice(0, 3);
    var watch = W_.corners.filter(function (j) { return g.j_n[j] > 9; }).sort(function (a, b) { return g.j_n[b] - g.j_n[a]; }).slice(0, 2);
    $('head').textContent = r.same ? 'Here the fastest streets are also the lower-crash route.' : less > 0 ? 'Takes ' + longer(extra) + ' longer and passes ' + many(less, 'fewer past crash') + '.' : 'Takes ' + longer(extra) + ' longer, with fewer past crashes for the traffic it carries.';
    [['low', W_], ['fast', F]].forEach(function (q) { var b = $(q[0] + '-min'); b.textContent = mins(q[1].sec); b.appendChild(el('small', 'min')); var n = $(q[0] + '-n'); n.textContent = ''; n.appendChild(el('b', q[1].crashes.toLocaleString('en-US'))); n.appendChild(document.createTextNode(' past crashes on its streets and corners')); });
    $('est').textContent = '';
    if (!r.same) {
      if (less <= 0) $('est').appendChild(document.createTextNode('It has as many or more crashes on record, but on roads with far more cars. '));
      $('est').appendChild(document.createTextNode('Counting traffic, crashes per trip are ')); $('est').appendChild(el('b', cut >= 5 ? 'roughly ' + cut + '% lower' : 'only slightly lower')); $('est').appendChild(document.createTextNode(cut >= 5 ? '. That is an estimate from past years.' : '. The two routes are close to a tie.'));
    } else $('est').textContent = 'We found nothing with fewer past crashes per trip within our limit (20% or 4 minutes longer).';
    fill('skips', r.same ? [] : skip, true); fill('still', watch, false); $('tc').hidden = !(F.temple || W_.temple); $('result').hidden = false;
    var low = RouteCore.shape(g, W_.path), fast = RouteCore.shape(g, F.path);
    var put = function (p, o) { L.polyline(p, Object.assign({ interactive: false, lineCap: 'round', lineJoin: 'round', smoothFactor: .5 }, o)).addTo(lines); };
    put(low, { color: '#10183f', weight: 13, opacity: .85 }); put(fast, { color: '#10183f', weight: 8, opacity: .85 }); put(low, { color: '#7fe3c4', weight: 8 }); put(fast, { color: '#e9edff', weight: 3.5, dashArray: '7 8', lineCap: 'butt' });
    if (!r.same) skip.forEach(function (j, i) { L.marker([g.j_lat[j] / 1e5, g.j_lon[j] / 1e5], { icon: icon('sk', String(i + 1), 24), interactive: false, keyboard: false }).addTo(lines); });
    map.fitBounds(L.latLngBounds(low.concat(fast)), { padding: [34, 34], animate: false, maxZoom: 16 });
    say(r.same ? 'One route found.' : 'Two routes found: ' + mins(F.sec) + ' minutes on the fastest streets, ' + mins(W_.sec) + ' on the lower-crash route.');
  }
  function fill(k, js, numbered) {
    var u = $(k).lastElementChild; u.textContent = ''; $(k).hidden = !js.length;
    js.forEach(function (j, i) { var li = el('li'); if (numbered) { var n = el('i', i + 1, 'sk'); n.setAttribute('aria-hidden', 'true'); li.appendChild(n); } li.appendChild(el('span', RouteCore.corner(g, j) || 'Unnamed corner')); li.appendChild(el('span', many(g.j_n[j], 'crash'))); u.appendChild(li); });
  }

  map.on('click', function (e) { if (g) set(next || 'to', e.latlng.lat, e.latlng.lng); });
  map.getContainer().addEventListener('keydown', function (e) { if (e.key === 'Enter' && g) { var c = map.getCenter(); set(next || 'to', c.lat, c.lng); } });
  // the ring in the middle shows only while the map is being moved with the keyboard
  map.getContainer().addEventListener('keydown', function (e) { if (/^(Arrow|Enter|[-+=])/.test(e.key)) $('mapbox').classList.add('keys'); });
  ['pointerdown', 'focusout'].forEach(function (t) { map.getContainer().addEventListener(t, function () { $('mapbox').classList.remove('keys'); }); });
  $('swap').onclick = function () { var a = ends.from; ends.from = ends.to; ends.to = a; ['from', 'to'].forEach(function (k) { $(k).value = ends[k].name; pin(k); }); go(); };
  $('clear').onclick = function () { ['from', 'to'].forEach(function (k) { ends[k] = null; $(k).value = ''; pin(k); }); id++; $('swap').disabled = $('clear').disabled = true; hint(); go(); $('from').focus(); };
  $('ends').onsubmit = function (e) { e.preventDefault(); };
  box('from'); box('to');

  var broken = function () { say("The street file didn't load. Check your connection and reload the page.", true); };
  if (!window.Worker || !window.DecompressionStream) return say('This browser is too old for the route finder. The city maps still work.', true);
  var W = new Worker(C.worker); W.onerror = broken;
  W.onmessage = function (e) {
    var m = e.data; if (m.failed) return broken();
    if (m.ready) { g = RouteCore.build(RouteCore.open(m.ready)); index(); $('from').disabled = $('to').disabled = false; streets.draw(); hint(); return go(); }
    if (m.id === id) show(m.routes);
  };
  W.postMessage({ core: C.core, file: C.file });
  if (document.fonts) document.fonts.ready.then(function () { streets.draw(); });
})();
