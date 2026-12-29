/* Crash map engine shared by the three mockups. Leaflet handles pan/zoom/popups; streets and crashes are drawn on
   canvas from our own data (no third-party tiles), so each direction can look completely different.

   Half of El Monte's crashes share an exact point with others (up to 36 deep), because police reports name a corner.
   One dot per point would hide them, so crashes at the same point are fanned out and the card pages through them. */
(function () {
  'use strict';
  var RM = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var COARSE = matchMedia('(pointer: coarse)').matches;
  var GOLD = 2.399963;
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var SEV = ['Someone was killed', 'Serious injury', 'Visible injury', 'Complaint of pain'];
  var VIEWS = { all: 0, walkbike: 3, after: 32, kids: 8, seniors: 16, dark: 64 };

  function CrashMap(el, C, T) {
    var map = L.map(el, { zoomControl: false, attributionControl: false, zoomSnap: 0.25, zoomDelta: 0.75, minZoom: 11, maxZoom: 18,
      dragging: !COARSE, scrollWheelZoom: false, tap: false, zoomAnimation: !RM, fadeAnimation: !RM, inertia: !RM });
    var proj = function (lat, lon) { var p = map.project([lat, lon], 0); return [p.x, p.y]; };
    var flat = function (a) { var o = new Float64Array(a.length); for (var i = 0; i < a.length; i += 2) { var p = proj(a[i + 1], a[i]); o[i] = p[0]; o[i + 1] = p[1]; } return o; };
    var minor = C.minor.map(flat), free = C.freeway.map(flat), bnd = C.boundary.map(flat);
    var major = C.major.map(function (m) { return { n: m.n, c: m.c, l: m.l.map(flat) }; });
    var bounds = L.latLngBounds([]);
    C.boundary.forEach(function (b) { for (var i = 0; i < b.length; i += 2) bounds.extend([b[i + 1], b[i]]); });

    // dots, grouped by exact point; the most serious sit in the middle of a fan and are drawn last
    var spots = {}, dots = C.rows.map(function (r, i) {
      var p = proj(r[0], r[1]), d = { r: r, x: p[0], y: p[1], s: r[2], f: r[3], i: i, on: 1, a: 1 }, k = r[0] + ',' + r[1];
      (d.spot = spots[k] = spots[k] || []).push(d); return d;
    });
    Object.keys(spots).forEach(function (k) {
      spots[k].sort(function (a, b) { return a.s - b.s || b.i - a.i; }).forEach(function (d, j) { d.k = j; d.ca = Math.cos(j * GOLD) * Math.sqrt(j); d.sa = Math.sin(j * GOLD) * Math.sqrt(j); });
    });
    var bx = bounds.getNorthWest(), nw = proj(bx.lat, bx.lng), se = proj(bounds.getSouth(), bounds.getEast());
    dots.forEach(function (d) {  // when each dot appears during the reveal, 0..1
      var u = (d.x - nw[0]) / (se[0] - nw[0]), v = (d.y - nw[1]) / (se[1] - nw[1]), rnd = (d.i * 7919 % 997) / 997;
      d.t = T.reveal === 'year' ? (d.r[9] - C.figures.years[0] + rnd) / C.figures.years.length
        : T.reveal === 'sweep' ? 0.8 * u + 0.2 * rnd : 0.65 * Math.min(1, Math.hypot(u - .5, v - .5) * 1.5) + 0.35 * rnd;
      d.t = Math.max(0, Math.min(1, d.t));
    });

    var PAD = 0.35, prog = RM || T.still ? 1 : 0, hot = null, hotT = 0, sel = null, z, ox, oy;
    var rad = function (s) { var g = Math.pow(1.38, (z || 13) - 13); return Math.min(T.r[s] * g, T.r[s] * 3.4); };
    var step = function () { return (T.r[3] * 1.75) * Math.min(Math.pow(1.45, z - 13), 5); };

    var Layer = L.Layer.extend({
      onAdd: function () {
        var pane = map.getPane('overlayPane'), self = this;
        this.cs = ['cm-base', 'cm-dots'].map(function (c) { var e = L.DomUtil.create('canvas', c + ' leaflet-zoom-animated', pane); e.setAttribute('aria-hidden', 'true'); return e; });
        map.on('moveend viewreset resize', this.reset, this); map.on('zoomanim', this.anim, this); map.on('zoom', this.zoom, this);
        this.reset(); this.play();
      },
      anim: function (e) { this.place(e.center, e.zoom); },
      zoom: function () { this.place(map.getCenter(), map.getZoom()); },
      place: function (c, zz) {
        if (z == null) return;
        var s = map.getZoomScale(zz, z), vh = map.getSize().multiplyBy(0.5 + PAD), cur = map.project(this.c, zz),
          off = vh.multiplyBy(-s).add(cur).subtract(map._getNewPixelOrigin(c, zz));
        this.cs.forEach(function (e) { L.DomUtil.setTransform(e, off, s); });
      },
      reset: function () {
        var sz = map.getSize(), dpr = Math.min(devicePixelRatio || 1, 2), W = Math.round(sz.x * (1 + 2 * PAD)), H = Math.round(sz.y * (1 + 2 * PAD));
        z = map.getZoom(); this.c = map.getCenter(); this.W = W; this.H = H; this.k = Math.pow(2, z);
        var o = map.project(this.c, z); ox = o.x - W / 2; oy = o.y - H / 2;
        this.cs.forEach(function (e) {
          if (e.width !== W * dpr || e.height !== H * dpr) { e.width = W * dpr; e.height = H * dpr; e.style.width = W + 'px'; e.style.height = H + 'px'; }
          e.getContext('2d').setTransform(dpr, 0, 0, dpr, 0, 0);
        });
        this.place(this.c, z); this.base(); this.draw();
      },
      path: function (g, a) { var k = this.k; g.moveTo(a[0] * k - ox, a[1] * k - oy); for (var i = 2; i < a.length; i += 2) g.lineTo(a[i] * k - ox, a[i + 1] * k - oy); },
      stroke: function (g, set, col, w, dash) { if (!col || !w) return; g.beginPath(); for (var i = 0; i < set.length; i++) this.path(g, set[i]); g.setLineDash(dash || []); g.strokeStyle = col; g.lineWidth = w; g.stroke(); g.setLineDash([]); },
      base: function () {
        var g = this.cs[0].getContext('2d'), self = this, W = this.W, H = this.H, w = Math.pow(1.5, z - 13);
        g.clearRect(0, 0, W, H); g.lineCap = g.lineJoin = 'round';
        g.fillStyle = T.outside; g.fillRect(0, 0, W, H);
        g.beginPath(); bnd.forEach(function (b) { self.path(g, b); g.closePath(); }); g.fillStyle = T.land; g.fill();
        if (T.pattern) T.pattern(g, this, nw, se);
        this.stroke(g, free, T.freeCase, 9 * w); this.stroke(g, free, T.free, 6 * w);
        this.stroke(g, minor, T.minorCase, 2.6 * w); this.stroke(g, minor, T.minor, Math.max(.5, 1.3 * w));
        [['tertiary', .62], ['secondary', .85], ['primary', 1]].forEach(function (q) {
          var set = []; major.forEach(function (m) { if (m.c === q[0]) set.push.apply(set, m.l); });
          self.stroke(g, set, T.majorCase, T.mw * q[1] * w + 2);
        });
        [['tertiary', .62], ['secondary', .85], ['primary', 1]].forEach(function (q) {
          var set = []; major.forEach(function (m) { if (m.c === q[0]) set.push.apply(set, m.l); });
          self.stroke(g, set, T.major, T.mw * q[1] * w);
          if (T.centre && z >= 14.5) self.stroke(g, set, T.centre, 1, [7, 9]);
        });
        // fade what's outside the city, then draw the line
        g.beginPath(); g.rect(0, 0, W, H); bnd.forEach(function (b) { self.path(g, b); g.closePath(); }); g.fillStyle = T.fade; g.fill('evenodd');
        this.stroke(g, bnd.map(function (b) { return b; }), T.edge, T.edgeW || 2, T.edgeDash);
        if (hot) { var m = major.filter(function (m) { return m.n === hot; })[0];
          if (m) { this.stroke(g, m.l, T.hotCase, (T.mw + 7) * w); this.stroke(g, m.l, T.hot, (T.mw + 2.5) * w); } }
        this.labels(g);
      },
      labels: function (g) {
        var self = this, k = this.k, boxes = [], rank = { primary: 0, secondary: 1, tertiary: 2 }, fs = z >= 15 ? 12.5 : 10.5;
        g.font = T.font.replace('$', fs + 'px'); g.textAlign = 'center'; g.textBaseline = 'middle';
        var mx = this.W * PAD / (1 + 2 * PAD), my = this.H * PAD / (1 + 2 * PAD);
        major.slice().sort(function (a, b) { return (b.n === hot) - (a.n === hot) || rank[a.c] - rank[b.c]; }).forEach(function (m) {
          if (z < 13 && m.c === 'tertiary') return;
          var txt = T.upper ? m.n.toUpperCase() : m.n, tw = g.measureText(txt).width + (T.track || 0) * txt.length, put = 0, max = z >= 14.5 ? 3 : 1;
          m.l.forEach(function (a) {
            for (var i = 0; i < a.length - 2 && put < max; i += 2) {
              var x1 = a[i] * k - ox, y1 = a[i + 1] * k - oy, x2 = a[i + 2] * k - ox, y2 = a[i + 3] * k - oy, len = Math.hypot(x2 - x1, y2 - y1);
              if (len < tw * 0.8) continue;
              var x = (x1 + x2) / 2, y = (y1 + y2) / 2, r = Math.max(tw / 2, 10);
              if (x < mx + r || x > self.W - mx - r || y < my + 12 || y > self.H - my - 12) continue;
              if (boxes.some(function (b) { return Math.hypot(b[0] - x, b[1] - y) < (b[2] + r) * .82; })) continue;
              boxes.push([x, y, r]); put++;
              var t = Math.atan2(y2 - y1, x2 - x1); if (t > Math.PI / 2) t -= Math.PI; if (t < -Math.PI / 2) t += Math.PI;
              g.save(); g.translate(x, y); g.rotate(t); if (T.track && 'letterSpacing' in g) g.letterSpacing = T.track + 'px';
              g.lineWidth = 3.5; g.lineJoin = 'round'; g.strokeStyle = T.halo; g.strokeText(txt, 0, -8 - T.mw * Math.pow(1.5, z - 13) / 2); g.fillStyle = m.n === hot ? T.hotLabel || T.label : T.label; g.fillText(txt, 0, -8 - T.mw * Math.pow(1.5, z - 13) / 2); g.restore();
            }
          });
        });
      },
      draw: function () {
        var g = this.cs[1].getContext('2d'), k = this.k, W = this.W, H = this.H, st = step(), self = this, busy = false;
        g.clearRect(0, 0, W, H);
        if (T.under) { g.save(); T.under(g, dots, function (d) { return self.at(d, k, st); }, prog, W, H, rad); g.restore(); }
        for (var s = 3; s >= 0; s--) {
          var r0 = rad(s), many = [new Path2D(), new Path2D()], any = [0, 0];
          for (var i = 0; i < dots.length; i++) {
            var d = dots[i]; if (d.s !== s) continue;
            var e = prog >= 1 ? 1 : Math.max(0, Math.min(1, (prog * 1.18 - d.t) / .18)); if (!e) continue;
            var x = d.x * k - ox + d.ca * st, y = d.y * k - oy + d.sa * st; if (x < -20 || y < -20 || x > W + 20 || y > H + 20) { d.px = -1e4; continue; }
            d.px = x; d.py = y;
            var r = r0 * (e < 1 ? e * (1 + .7 * (1 - e)) : 1), q = d.on ? 0 : 1; if (q) r *= .7;
            many[q].moveTo(x + r, y); many[q].arc(x, y, r, 0, 6.2832); any[q] = 1;
          }
          if (any[1]) { g.fillStyle = T.off; g.fill(many[1]); }
          if (any[0]) {
            if (T.ring && s === 0) { g.strokeStyle = T.ring; g.lineWidth = 2.2; }
            g.fillStyle = T.sev[s]; if (T.edgeDot && r0 > 2.2) { g.strokeStyle = T.edgeDot; g.lineWidth = Math.min(1.4, r0 * .22); g.stroke(many[0]); } g.fill(many[0]);
            if (T.ring && s === 0) { g.strokeStyle = T.ring; g.lineWidth = Math.max(1.5, r0 * .32); g.stroke(many[0]); }
          }
        }
        if (sel) { g.beginPath(); g.arc(sel.px, sel.py, rad(sel.s) + 6, 0, 6.2832); g.strokeStyle = T.sel; g.lineWidth = 2.5; g.stroke(); }
      },
      at: function (d, k, st) { return [d.x * k - ox + d.ca * st, d.y * k - oy + d.sa * st]; },
      play: function () {
        if (prog >= 1) return; var self = this, t0 = null, dur = T.dur || 2400, wait = T.wait || 250;
        requestAnimationFrame(function f(t) { if (t0 === null) t0 = t; prog = Math.max(0, Math.min(1, (t - t0 - wait) / dur)); self.draw(); if (prog < 1) requestAnimationFrame(f); });
      }
    });
    var layer = new Layer();

    // ---- card ----
    var pop = null, lastFocus = null;
    function card(d, group) {
      var r = d.r, n = group.length, j = group.indexOf(d), hurt = [];
      if (r[6]) hurt.push(r[6] + (r[6] === 1 ? ' person killed' : ' people killed'));
      if (r[7]) hurt.push(r[7] + (r[7] === 1 ? ' person injured' : ' people injured'));
      return '<article class="cc s' + d.s + '" tabindex="-1" aria-label="Crash details">' +
        '<p class="cc-sev"><i style="background:' + T.sev[d.s] + '"></i>' + SEV[d.s] + '</p>' +
        '<h3>' + esc(C.places[r[5]]) + '</h3>' +
        '<dl><div><dt>When</dt><dd>' + esc(r[4].replace(' · ', ', ')) + '</dd></div>' +
        '<div><dt>Who was involved</dt><dd>' + esc(C.who[r[8]]) + '</dd></div>' +
        '<div><dt>Outcome</dt><dd>' + hurt.join(', ') + '</dd></div></dl>' +
        (n > 1 ? '<div class="cc-nav"><button type="button" data-d="-1" aria-label="Previous crash at this spot">&#8592;</button><span aria-live="polite">' + (j + 1) + ' of ' + n + ' at this spot</span><button type="button" data-d="1" aria-label="Next crash at this spot">&#8594;</button></div>' : '') +
        '</article>';
    }
    function open(d, focus) {
      var group = d.spot.filter(function (x) { return x.on; }), sz = map.getSize(); sel = d;
      if (!pop) pop = L.popup({ className: 'cc-pop', closeButton: true, autoPan: true, maxWidth: 300, minWidth: Math.min(270, sz.x - 40), autoPanPadding: [14, 14], offset: [0, -6], autoClose: false, closeOnClick: false });
      var was = map.hasLayer(pop);
      pop.setLatLng([d.r[0], d.r[1]]).setContent(card(d, group)); if (!was) pop.openOn(map);
      layer.draw();
      var b = pop.getElement(); if (!b) return;
      if (focus) { var a = b.querySelector('.cc'); a && a.focus({ preventScroll: true }); }
      Array.prototype.forEach.call(b.querySelectorAll('[data-d]'), function (x) {
        x.onclick = function (e) { e.stopPropagation(); var dir = +x.getAttribute('data-d'); open(group[(group.indexOf(d) + dir + group.length) % group.length]); var nb = pop.getElement().querySelector('[data-d="' + dir + '"]'); nb && nb.focus({ preventScroll: true }); };
      });
    }
    function close() { if (pop && map.hasLayer(pop)) map.closePopup(pop); }
    map.on('popupclose', function () { sel = null; layer.draw(); });
    map.on('click', function (e) {
      var p = map.latLngToLayerPoint(e.latlng), o = map.getPixelOrigin(), x = p.x + o.x - ox, y = p.y + o.y - oy, best = null, bd = COARSE ? 26 : 14;
      dots.forEach(function (d) { if (!d.on || d.px === -1e4) return; var q = Math.hypot(d.px - x, d.py - y) - (3 - d.s) * 1.5; if (q < bd) { bd = q; best = d; } });
      if (best) open(best, true); else close();
    });
    if (!COARSE) map.on('mousemove', function (e) {
      var p = map.latLngToLayerPoint(e.latlng), o = map.getPixelOrigin(), x = p.x + o.x - ox, y = p.y + o.y - oy;
      map.getContainer().style.cursor = dots.some(function (d) { return d.on && Math.abs(d.px - x) < 7 && Math.abs(d.py - y) < 7; }) ? 'pointer' : '';
    });
    // keyboard: Leaflet gives arrows and +/-; Enter opens the crash nearest the middle, Escape closes
    map.getContainer().addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { close(); map.getContainer().focus(); }
      if (e.key === 'Enter' && e.target === map.getContainer()) {
        var c = map.project(map.getCenter(), z), best = null, bd = 1e9;
        dots.forEach(function (d) { if (!d.on) return; var q = Math.hypot(d.px - (c.x - ox), d.py - (c.y - oy)); if (q < bd) { bd = q; best = d; } }); if (best) open(best, true);
      }
    });

    var pad = T.pad || function () { return [14, 14, 14, 14]; };  // top right bottom left
    function fit(b, anim) { var p = pad(); map[anim && !RM ? 'flyToBounds' : 'fitBounds'](b, { paddingTopLeft: [p[3], p[0]], paddingBottomRight: [p[1], p[2]], duration: 1.1, animate: !!anim && !RM }); }
    fit(bounds); layer.addTo(map);
    var api = {
      map: map, dots: dots,
      city: function () { hot = null; close(); fit(bounds, true); layer.base(); },
      street: function (n) { var m = C.major.filter(function (m) { return m.n === n; })[0]; if (!m) return; hot = n; close(); var b = L.latLngBounds([]); dots.forEach(function (d) { if (C.places[d.r[5]].indexOf(n) === 0) b.extend([d.r[0], d.r[1]]); }); fit(b.isValid() ? b : bounds, true); layer.base(); },
      corner: function (n) {  // zoom to a ranked corner and open its most serious crash
        var parts = n.split(' & '), best = null; Object.keys(spots).forEach(function (k) { var s = spots[k], hit = s.some(function (d) { var pl = C.places[d.r[5]]; return parts.filter(function (q) { return pl.split(' & ').indexOf(q) >= 0; }).length >= 2; }); if (hit && (!best || s.length > best.length)) best = s; });
        if (!best) return false; close(); hot = null; var ll = [best[0].r[0], best[0].r[1]]; if (RM) map.setView(ll, 16.5, { animate: false }); else map.flyTo(ll, 16.5, { duration: 1.1 });
        map.once('moveend', function () { setTimeout(function () { open(best[0]); }, 60); }); return true;
      },
      view: function (v) { var bit = VIEWS[v] || 0, n = 0; close(); dots.forEach(function (d) { d.on = !bit || (d.f & bit) ? 1 : 0; n += d.on; }); layer.draw(); return n; },
      drag: function (on) { map.dragging[on ? 'enable' : 'disable'](); map.scrollWheelZoom[on ? 'enable' : 'disable'](); },
      resize: function (refit) { map.invalidateSize({ animate: false }); if (refit) fit(bounds); },
      replay: function () { if (RM) return; prog = 0; layer.play(); }, open: open, redraw: function () { layer.base(); layer.draw(); }
    };
    if (document.fonts) document.fonts.ready.then(function () { layer.base(); });
    return api;
  }

  /* ---- page behaviour shared by the mockups: figures from data, count-up, ease-in, filters, full-screen map ---- */
  function page(C, T) {
    var F = C.figures; F.rest = F.ksi - F.wb_ksi; var fmt = function (n) { return Number(n).toLocaleString('en-US'); }, $ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
    var val = function (k) { var m = k.split('/'); return m.length === 2 ? Math.round(100 * F[m[0]] / F[m[1]]) : F[k]; };
    document.title = document.title.replace('{city}', C.name);
    $('[data-n]').forEach(function (e) { var v = val(e.dataset.n); if (v == null) throw new Error('no figure ' + e.dataset.n); e.textContent = typeof v === 'number' ? fmt(v) : v; e.dataset.v = v; });
    var app = CrashMap(document.getElementById('map'), C, T); window.app = app;

    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return; io.unobserve(e.target); e.target.classList.add('in');
        if (RM) return;
        $('[data-count]', e.target).concat(e.target.matches('[data-count]') ? [e.target] : []).forEach(function (n) {
          var v = +n.dataset.v, t0 = performance.now(); if (!v) return;
          requestAnimationFrame(function f(t) { var p = Math.min(1, Math.max(0, (t - t0) / 1300)); n.textContent = fmt(Math.round(v * (1 - Math.pow(1 - p, 4)))); if (p < 1) requestAnimationFrame(f); });
        });
      });
    }, { threshold: 0.18, rootMargin: '0px 0px -6% 0px' });
    $('.ease').forEach(function (e) { io.observe(e); });

    var note = document.getElementById('count'), LBL = { all: 'crashes on the map', walkbike: 'hit someone walking or biking', after: 'on weekdays, 3 to 6 PM', kids: 'hurt someone 17 or younger', seniors: 'hurt someone 65 or older', dark: 'happened after dark' };
    $('[data-view]').forEach(function (b) { b.addEventListener('click', function () {
      var v = b.dataset.view, n = app.view(v); $('[data-view]').forEach(function (x) { x.setAttribute('aria-pressed', String(x.dataset.view === v)); });
      note.innerHTML = '<b>' + fmt(n) + '</b> ' + LBL[v];
    }); });
    note.innerHTML = '<b>' + fmt(F.mapped) + '</b> ' + LBL.all;

    var stage = document.getElementById('stage');
    function toMap() { stage.scrollIntoView({ behavior: RM ? 'auto' : 'smooth', block: 'start' }); }
    var max = Math.max.apply(null, C.corridors.map(function (c) { return c.crashes; }));
    var cor = document.getElementById('corridors');
    if (cor) cor.innerHTML = C.corridors.slice(0, 5).map(function (c, i) { return '<li><button type="button" data-street="' + esc(c.name) + '"><span class="nm">' + esc(c.name) + '</span><span class="ct"><b>' + fmt(c.crashes) + '</b> crashes</span><span class="bar" aria-hidden="true"><i style="--w:' + (100 * c.crashes / max).toFixed(1) + '%;--i:' + i + '"></i></span><span class="mt">' + c.ksi + ' killed or seriously injured someone</span></button></li>'; }).join('');
    var cr = document.getElementById('corners');
    if (cr) cr.innerHTML = C.corners.slice(0, 6).map(function (c, i) { return '<li><button type="button" data-corner="' + esc(c.name) + '"><span class="rk">' + (i + 1) + '</span><span class="nm">' + esc(c.name) + '</span><span class="ct"><b>' + c.crashes + '</b> crashes</span><span class="mt">' + c.wb + ' hit someone walking or biking</span></button></li>'; }).join('');
    $('[data-street]').forEach(function (b) { b.addEventListener('click', function () { toMap(); app.street(b.dataset.street); }); });
    $('[data-corner]').forEach(function (b) { b.addEventListener('click', function () { toMap(); app.corner(b.dataset.corner); }); });
    $('[data-city]').forEach(function (b) { b.addEventListener('click', app.city); });
    $('[data-zoom]').forEach(function (b) { b.addEventListener('click', function () { app.map.setZoom(app.map.getZoom() + +b.dataset.zoom); }); });

    // phones: the page keeps scrolling over the map; "Explore" opens it full screen, where one finger moves it
    var ex = document.getElementById('explore'), LABEL = COARSE ? 'Explore the map' : 'Full screen'; ex.textContent = LABEL;
    function full(on) { document.body.classList.toggle('full', on); ex.textContent = on ? 'Done' : LABEL; ex.setAttribute('aria-pressed', String(on)); app.drag(on || !COARSE); requestAnimationFrame(function () { app.resize(true); }); }
    ex.addEventListener('click', function () { full(!document.body.classList.contains('full')); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && document.body.classList.contains('full') && !document.querySelector('.cc-pop')) full(false); });
    addEventListener('resize', function () { app.resize(false); });

    var hrs = document.getElementById('hours');
    if (hrs) { var hm = Math.max.apply(null, F.by_hour); hrs.innerHTML = F.by_hour.map(function (n, h) { return '<i style="--h:' + (100 * n / hm).toFixed(1) + '%;--i:' + h + '" class="' + (h >= 15 && h < 18 ? 'pm' : h < 6 || h >= 19 ? 'nt' : '') + '" title="' + ((h % 12) || 12) + (h < 12 ? ' AM' : ' PM') + ': ' + n + '"></i>'; }).join(''); hrs.setAttribute('role', 'img'); hrs.setAttribute('aria-label', 'Crashes by hour of day. Busiest hour: ' + ((F.by_hour.indexOf(hm) % 12) || 12) + ' PM with ' + hm + '.'); }
    return app;
  }
  window.SaferSGV = { CrashMap: CrashMap, page: page };
})();
