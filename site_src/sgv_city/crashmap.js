/* Safer SGV city map. Leaflet handles pan/zoom/popups; streets, crashes, heat, corners and schools are drawn on canvas
   from our own files (no third-party tiles).

   About half of a city's crashes share an exact point with others, because police reports name a corner.
   One dot per point would hide them, so crashes at the same point are fanned out and the card pages through them.
   Every sentence comes from window.SGV, the strings file for the page's language (scripts/sgv_i18n.py).
   Every number in the page text is already in the HTML (scripts/sgv_city_pages.py); this file never writes one of its own. */
(function () {
  'use strict';
  var RM = matchMedia('(prefers-reduced-motion: reduce)').matches;
  var COARSE = matchMedia('(pointer: coarse)').matches;
  var GOLD = 2.399963;
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  // ---- words: SGV.t holds this language's sentences. English shows the data files' own words; other languages rebuild them.
  var S = window.SGV, EN = S.lang === 'en', fmt = function (n) { return Number(n).toLocaleString(S.locale); };
  var fill = function (s, v) { return s.replace(/\{(\w+)\}/g, function (_, k) { return v[k]; }); };
  function t(key, v, n) { var s = S.t[key]; if (typeof s !== 'string') s = n === 0 && s.zero || n === 1 && s.one || s.other; return v ? fill(s, v) : s; }
  function each(items) { return items.reduce(function (a, b) { return t('list', { items: a, next: b }); }); }
  function when(s) {  // 'Jan 2016 · 4 PM–5 PM'
    var m = /^(\w{3}) (\d{4}) · (\d+) ([AP])M/.exec(s), h = m && m[3] % 12 + (m[4] === 'P' ? 12 : 0);
    return EN || !m ? t('card.time', { month: s.split(' · ')[0], hours: s.split(' · ')[1] }) : t('card.time', { month: fill(S.months[m[1]], { year: m[2] }), hours: S.hours[h] }).replace(/^./, function (c) { return c.toUpperCase(); });   // Vietnamese months start lowercase
  }
  function where(s) {
    var m; if (EN) return s;
    if ((m = /^(.+) \((west|east|north|south) end\)$/.exec(s))) return t('place.end_' + m[2], { corner: m[1] });
    if ((m = /^(.+), (\d+) block$/.exec(s))) return t('place.block', { road: where(m[1]), block: m[2] });
    if ((m = /^(.+), ([\d,]+) ft (?:([NSEW]) )?of (.+)$/.exec(s))) return t(m[3] ? 'place.offset' : 'place.offset_plain', { road: where(m[1]), feet: fmt(+m[2].replace(',', '')), direction: m[3] && t('place.' + m[3]), cross: m[4] });
    if ((m = /^(\d+) block of (.+)$/.exec(s))) return t('place.block_of', { block: m[1], road: m[2] });
    return s;
  }
  function who(s) {  // '2 drivers, 1 parked vehicle', or a kind of collision
    if (EN) return s; if (S.collisions[s]) return t('collision.' + S.collisions[s]);
    return each(s.split(', ').map(function (w) { var m = /^(\d+) (.+)$/.exec(w); return t('party.' + S.parties[m[2]], { n: m[1] }, +m[1]); }));
  }
  function towns(s) { return EN ? s : s.split(/, | and /).map(function (c) { return S.cities[c] || c; }).join(', '); }
  var english = EN ? '' : ' <span class="eng">' + esc(S.in_english) + '</span>';
  var HEAT = [[74, 63, 125], [176, 101, 127], [255, 138, 76], [255, 210, 138], [255, 250, 235]];
  var VIEWS = { all: 0, walkbike: 3, after: 32, kids: 8, seniors: 16, dark: 64, am: 128, pm: 256 };

  function CrashMap(el, C, T) {
    var map = L.map(el, { zoomControl: false, attributionControl: false, zoomSnap: 0.25, zoomDelta: 0.75, minZoom: 10, maxZoom: 18,
      dragging: !COARSE, scrollWheelZoom: !COARSE, tap: false, zoomAnimation: !RM, fadeAnimation: !RM, inertia: !RM });
    // The wheel zooms the map. Scrolling down when the whole city already shows moves the page instead, so nobody gets stuck here.
    el.addEventListener('wheel', function (e) {
      var p = pad();
      if (e.deltaY > 0 && !e.ctrlKey && !document.body.classList.contains('full') && map.getZoom() <= map.getBoundsZoom(bounds, false, L.point(p[1] + p[3], p[0] + p[2])) + 0.01) e.stopImmediatePropagation();
    }, true);
    var proj = function (lat, lon) { var p = map.project([lat, lon], 0); return [p.x, p.y]; };
    var flat = function (a) { var o = new Float64Array(a.length); for (var i = 0; i < a.length; i += 2) { var p = proj(a[i + 1], a[i]); o[i] = p[0]; o[i + 1] = p[1]; } return o; };
    var minor = C.minor.map(flat), free = C.freeway.map(flat), bnd = C.boundary.map(flat);
    var major = C.major.map(function (m) { return { n: m.c === 'gap' ? t('gap.' + S.gaps[m.n]) : m.n, c: m.c, l: m.l.map(flat) }; });
    var bounds = L.latLngBounds([]);
    bounds.extend([C.view[0], C.view[1]]).extend([C.view[2], C.view[3]]);
    var place = function (o, i) { var p = proj(o.lat, o.lon); return { o: o, x: p[0], y: p[1], i: i }; };
    var corners = C.corners.filter(function (c) { return c.lat; }).map(function (c) { return place(c, c.rank); }), schools = C.schools.map(place);
    var show = { corners: true, schools: false, heat: false };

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
      d.t = 0.65 * Math.min(1, Math.hypot(u - .5, v - .5) * 1.5) + 0.35 * rnd;
      d.t = Math.max(0, Math.min(1, d.t));
    });

    var PAD = 0.35, prog = RM ? 1 : 0, hot = C.hot || null, sel = null, z, ox, oy;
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
        this.stroke(g, free, T.free, 6 * w);
        this.stroke(g, minor, T.minor, Math.max(.5, 1.3 * w));
        [['tertiary', .62], ['secondary', .85], ['primary', 1]].forEach(function (q) {
          var set = []; major.forEach(function (m) { if (m.c === q[0]) set.push.apply(set, m.l); });
          self.stroke(g, set, T.major, T.mw * q[1] * w);
        });
        major.forEach(function (m) { if (m.c === 'gap') self.stroke(g, m.l, T.edge, 3, [1, 8]); });  // road pages: stretches with no records
        // fade what's outside the city, then draw the line
        g.beginPath(); g.rect(0, 0, W, H); bnd.forEach(function (b) { self.path(g, b); g.closePath(); }); g.fillStyle = T.fade; g.fill('evenodd');
        this.stroke(g, bnd, T.edge, T.edgeW || 2, T.edgeDash);
        if (hot) { var m = major.filter(function (m) { return m.n === hot; })[0];
          if (m) { this.stroke(g, m.l, T.hotCase, (T.mw + 7) * w); this.stroke(g, m.l, T.hot, (T.mw + 2.5) * w); } }
        this.labels(g);
      },
      labels: function (g) {
        var self = this, k = this.k, boxes = [], rank = { primary: 0, gap: 1, secondary: 2, tertiary: 3 }, fs = z >= 15 ? 12.5 : 10.5;
        g.font = T.font.replace('$', fs + 'px'); g.textAlign = 'center'; g.textBaseline = 'middle';
        var mx = this.W * PAD / (1 + 2 * PAD), my = this.H * PAD / (1 + 2 * PAD);
        major.slice().sort(function (a, b) { return (b.n === hot) - (a.n === hot) || rank[a.c] - rank[b.c]; }).forEach(function (m) {
          if (z < 13 && m.c === 'tertiary') return;
          var txt = m.n, tw = g.measureText(txt).width, put = 0, max = z >= 14.5 ? 3 : 1;
          m.l.forEach(function (a) {
            for (var i = 0; i < a.length - 2 && put < max; i += 2) {
              var x1 = a[i] * k - ox, y1 = a[i + 1] * k - oy, x2 = a[i + 2] * k - ox, y2 = a[i + 3] * k - oy, len = Math.hypot(x2 - x1, y2 - y1);
              if (len < tw * 0.8) continue;
              var x = (x1 + x2) / 2, y = (y1 + y2) / 2, r = Math.max(tw / 2, 10);
              if (x < mx + r || x > self.W - mx - r || y < my + 12 || y > self.H - my - 12) continue;
              if (boxes.some(function (b) { return Math.hypot(b[0] - x, b[1] - y) < (b[2] + r) * (b[3] === txt ? 2 : .82); })) continue;
              boxes.push([x, y, r, txt]); put++;  // the same street's name twice needs more room
              var t = Math.atan2(y2 - y1, x2 - x1); if (t > Math.PI / 2) t -= Math.PI; if (t < -Math.PI / 2) t += Math.PI;
              g.save(); g.translate(x, y); g.rotate(t); 
              g.lineWidth = 3.5; g.lineJoin = 'round'; g.strokeStyle = T.halo; g.strokeText(txt, 0, -8 - T.mw * Math.pow(1.5, z - 13) / 2); g.fillStyle = m.n === hot ? T.hotLabel || T.label : T.label; g.fillText(txt, 0, -8 - T.mw * Math.pow(1.5, z - 13) / 2); g.restore();
            }
          });
        });
      },
      draw: function () {
        var g = this.cs[1].getContext('2d'), k = this.k, W = this.W, H = this.H, st = step(), self = this;
        g.clearRect(0, 0, W, H);
        if (show.heat) { this.heat(g); this.marks(g); return; }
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
            g.fillStyle = T.sev[s]; g.fill(many[0]);
            if (T.ring && s === 0) { g.strokeStyle = T.ring; g.lineWidth = Math.max(1.5, r0 * .32); g.stroke(many[0]); }
          }
        }
        this.marks(g);
        if (sel) { g.beginPath(); g.arc(sel.px, sel.py, rad(sel.s) + 6, 0, 6.2832); g.strokeStyle = T.sel; g.lineWidth = 2.5; g.stroke(); }
      },
      // heat map: where the shown crashes pile up. Same weight for every crash, scaled to this view's busiest spot.
      heat: function (g) {
        var q = 4, w = Math.ceil(this.W / q), h = Math.ceil(this.H / q), a = new Float32Array(w * h), k = this.k, R = Math.round(Math.max(3, Math.min(11, 4 * Math.pow(1.4, z - 13)))), max = 0, i;
        var ker = []; for (var v = -R; v <= R; v++) for (var u = -R; u <= R; u++) { var e = Math.exp(-3.2 * (u * u + v * v) / (R * R)); if (e > .04) ker.push([u, v, e]); }
        dots.forEach(function (d) {
          if (!d.on) return; var x = Math.round((d.x * k - ox) / q), y = Math.round((d.y * k - oy) / q);
          if (x < -R || y < -R || x >= w + R || y >= h + R) return;
          for (var j = 0; j < ker.length; j++) { var X = x + ker[j][0], Y = y + ker[j][1]; if (X >= 0 && Y >= 0 && X < w && Y < h) a[Y * w + X] += ker[j][2]; }
        });
        for (i = 0; i < a.length; i++) if (a[i] > max) max = a[i];
        if (!max) return; if (!this.hc) this.hc = document.createElement('canvas');
        this.hc.width = w; this.hc.height = h; var c = this.hc.getContext('2d'), im = c.createImageData(w, h);
        for (i = 0; i < a.length; i++) { if (a[i] < .05) continue;
          var t = Math.sqrt(a[i] / max), p = t * (HEAT.length - 1), n = Math.min(HEAT.length - 2, Math.floor(p)), f = p - n;
          for (var b = 0; b < 3; b++) im.data[i * 4 + b] = HEAT[n][b] + (HEAT[n + 1][b] - HEAT[n][b]) * f; im.data[i * 4 + 3] = 255 * Math.min(.94, t * 1.9); }
        c.putImageData(im, 0, 0); g.imageSmoothingEnabled = true; g.drawImage(this.hc, 0, 0, w * q, h * q);
      },
      marks: function (g) {  // schools, then the top-ranked corners with their rank
        var k = this.k, big = z >= 14.5; g.textAlign = 'center'; g.textBaseline = 'middle';
        if (show.schools) schools.forEach(function (s) {
          var x = s.px = s.x * k - ox, y = s.py = s.y * k - oy, r = big ? 9 : 6; g.beginPath(); g.moveTo(x, y - r); g.lineTo(x + r, y); g.lineTo(x, y + r); g.lineTo(x - r, y); g.closePath();
          g.fillStyle = T.school; g.strokeStyle = T.ring; g.lineWidth = 2; g.fill(); g.stroke();
          if (big) { g.font = T.font.replace('$', '12.5px'); g.lineWidth = 3.5; g.lineJoin = 'round'; g.strokeStyle = T.halo; g.strokeText(s.o.name, x, y + 19); g.fillStyle = T.school; g.fillText(s.o.name, x, y + 19); }
        });
        if (show.corners) corners.slice().reverse().forEach(function (c) {
          // the ring is the 250 ft circle whose crashes count toward the corner, once that's big enough to see
          var x = c.x * k - ox, y = c.y * k - oy, r = Math.max(12, 76.2 / (40075016.7 * Math.cos(c.o.lat * Math.PI / 180) / 256 / k)); c.px = x + r * .75; c.py = y - r * .75;
          g.beginPath(); g.arc(x, y, r, 0, 6.2832); g.strokeStyle = T.ring; g.lineWidth = 5; g.stroke(); g.strokeStyle = T.corner; g.lineWidth = 2.2; g.stroke();
          g.beginPath(); g.arc(c.px, c.py, 9.5, 0, 6.2832); g.fillStyle = T.corner; g.fill(); g.strokeStyle = T.ring; g.lineWidth = 2; g.stroke();
          g.font = '700 12.5px "Albert Sans",sans-serif'; g.fillStyle = T.ring; g.fillText(c.i, c.px, c.py + .5);
        });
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
      if (r[6]) hurt.push(t('card.killed', { n: r[6] }, r[6]));
      if (r[7]) hurt.push(t('card.injured', { n: r[7] }, r[7]));
      return '<article class="cc s' + d.s + '" tabindex="-1" aria-label="' + esc(t('card.aria')) + '">' +
        '<p class="cc-sev"><i style="background:' + T.sev[d.s] + '"></i>' + t('sev.' + d.s) + '</p>' +
        '<h3>' + esc(where(C.places[r[5]])) + '</h3>' +
        '<dl><div><dt>' + t('card.when') + '</dt><dd>' + esc(when(r[4])) + '</dd></div>' +
        '<div><dt>' + t(C.who_label ? 'card.collision' : 'card.who') + '</dt><dd>' + esc(who(C.who[r[8]])) + '</dd></div>' +
        '<div><dt>' + t('card.outcome') + '</dt><dd>' + (hurt.length ? each(hurt) : '') + '</dd></div></dl>' +
        (n > 1 ? '<div class="cc-nav"><button type="button" data-d="-1" aria-label="' + esc(t('card.previous')) + '">&#8592;</button><span aria-live="polite">' + t('card.position', { i: j + 1, n: n }) + '</span><button type="button" data-d="1" aria-label="' + esc(t('card.next')) + '">&#8594;</button></div>' : '') +
        '</article>';
    }
    function popup(ll, html, focus) {
      var sz = map.getSize();
      if (!pop) pop = L.popup({ className: 'cc-pop', closeButton: true, autoPan: true, maxWidth: 300, minWidth: Math.min(270, sz.x - 40), autoPanPadding: [14, 14], offset: [0, -6], autoClose: false, closeOnClick: false });
      var was = map.hasLayer(pop); pop.setLatLng(ll).setContent(html); if (!was) pop.openOn(map); layer.draw();
      var b = pop.getElement(), x = b && b.querySelector('.leaflet-popup-close-button'); if (x) x.setAttribute('aria-label', t('map.close'));
      if (b && focus) { var a = b.querySelector('.cc'); a && a.focus({ preventScroll: true }); } return b;
    }
    function open(d, focus) {
      var group = d.spot.filter(function (x) { return x.on; }); sel = d;
      var b = popup([d.r[0], d.r[1]], card(d, group), focus); if (!b) return;
      Array.prototype.forEach.call(b.querySelectorAll('[data-d]'), function (x) {
        x.onclick = function (e) { e.stopPropagation(); var dir = +x.getAttribute('data-d'); open(group[(group.indexOf(d) + dir + group.length) % group.length]); var nb = pop.getElement().querySelector('[data-d="' + dir + '"]'); nb && nb.focus({ preventScroll: true }); };
      });
    }
    var row = function (a, b) { return '<div><dt>' + a + '</dt><dd>' + b + '</dd></div>'; };
    function openCorner(c, focus) {
      var o = c.o; sel = null;
      popup([o.lat, o.lon], '<article class="cc" tabindex="-1" aria-label="' + esc(t('corner.aria')) + '"><p class="cc-sev"><b class="pin">' + o.rank + '</b>' + (o.score ? t('corner.score', { score: o.score }) : esc(towns(o.city))) + '</p><h3>' + esc(where(o.name)) + '</h3><dl>' +
        row(t('corner.crashes'), o.crashes) + row(t('corner.ksi'), t('corner.of_them', { n: o.ksi })) + row(t('corner.wb'), t('corner.of_them', { n: o.wb })) + '</dl>' +
        (o.url ? '<a class="cc-go" href="' + esc(o.url) + '">' + t('corner.report') + english + '</a>' : '') + '</article>', focus);
    }
    function openSchool(s, focus) {
      var o = s.o; sel = null;
      popup([o.lat, o.lon], '<article class="cc" tabindex="-1" aria-label="' + esc(t('school.aria')) + '"><p class="cc-sev"><i class="dia"></i>' + t('school.label') + '</p><h3>' + esc(o.name) + '</h3><dl>' +
        row(t('school.near'), t('school.kids', { n: o.kids }, o.kids)) + '</dl><a class="cc-go" href="' + S.prefix + '/schools/' + esc(o.slug) + '/">' + t('school.link') + '</a></article>', focus);
    }
    function close() { if (pop && map.hasLayer(pop)) map.closePopup(pop); }
    map.on('popupclose', function () { sel = null; layer.draw(); });
    function hit(ll, reach) {  // what's under the finger: a corner number, a school, then the nearest crash
      var p = map.latLngToLayerPoint(ll), o = map.getPixelOrigin(), x = p.x + o.x - ox, y = p.y + o.y - oy, best = null, bd = reach;
      var near = function (set, r) { var b = null, q = r; set.forEach(function (m) { var t = Math.hypot(m.px - x, m.py - y); if (t < q) { q = t; b = m; } }); return b; };
      var c = show.corners && near(corners, COARSE ? 17 : 11); if (c) return { c: c };
      var s = show.schools && near(schools, COARSE ? 18 : 11); if (s) return { s: s };
      if (show.heat) return null;
      dots.forEach(function (d) { if (!d.on || d.px === -1e4) return; var q = Math.hypot(d.px - x, d.py - y) - (3 - d.s) * 1.5; if (q < bd) { bd = q; best = d; } });
      return best && { d: best };
    }
    map.on('click', function (e) {
      var h = hit(e.latlng, COARSE ? 26 : 14); if (!h) return close();
      if (h.c) openCorner(h.c, true); else if (h.s) openSchool(h.s, true); else open(h.d, true);
    });
    if (!COARSE) map.on('mousemove', function (e) { map.getContainer().style.cursor = hit(e.latlng, 8) ? 'pointer' : ''; });
    // keyboard: Leaflet gives arrows and +/-; Enter opens the crash nearest the middle, Escape closes
    map.getContainer().addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { close(); map.getContainer().focus(); }
      if (e.key === 'Enter' && e.target === map.getContainer() && !show.heat) {
        var c = map.project(map.getCenter(), z), best = null, bd = 1e9;
        dots.forEach(function (d) { if (!d.on) return; var q = Math.hypot(d.px - (c.x - ox), d.py - (c.y - oy)); if (q < bd) { bd = q; best = d; } }); if (best) open(best, true);
      }
    });

    var pad = T.pad || function () { return [14, 14, 14, 14]; };  // top right bottom left
    function fit(b, anim) { var p = pad(); map[anim && !RM ? 'flyToBounds' : 'fitBounds'](b, { paddingTopLeft: [p[3], p[0]], paddingBottomRight: [p[1], p[2]], duration: 1.1, animate: !!anim && !RM }); }
    fit(bounds); layer.addTo(map);
    var api = {
      map: map, dots: dots,
      city: function () { hot = C.hot || null; close(); fit(bounds, true); layer.base(); },
      street: function (n) { var m = C.major.filter(function (m) { return m.n === n; })[0]; if (!m) return; hot = n; close(); var b = L.latLngBounds([]); dots.forEach(function (d) { if (C.places[d.r[5]].indexOf(n) >= 0 && bounds.contains([d.r[0], d.r[1]])) b.extend([d.r[0], d.r[1]]); }); fit(b.isValid() ? b : bounds, true); layer.base(); },
      corner: function (rank) {  // zoom to a ranked corner and open its card
        var c = corners.filter(function (q) { return q.o.rank === rank; })[0]; if (!c) return false; close(); hot = C.hot || null; var ll = [c.o.lat, c.o.lon];
        map.once('moveend', function () { setTimeout(function () { layer.base(); openCorner(c); }, 60); });
        if (RM) map.setView(ll, 16.5, { animate: false }); else map.flyTo(ll, 16.5, { duration: 1.1 }); return true;
      },
      show: function (k, on) { show[k] = on; close(); prog = 1; layer.draw(); }, shown: show, corners: corners, schools: schools,
      view: function (v) { var bit = VIEWS[v] || 0, n = 0; close(); dots.forEach(function (d) { d.on = !bit || (d.f & bit) ? 1 : 0; n += d.on; }); layer.draw(); return n; },
      drag: function (on) { map.dragging[on ? 'enable' : 'disable'](); map.scrollWheelZoom[on ? 'enable' : 'disable'](); },
      resize: function (refit) { map.invalidateSize({ animate: false }); if (refit) fit(bounds); },
      open: open, redraw: function () { layer.base(); layer.draw(); }
    };
    if (document.fonts) document.fonts.ready.then(function () { layer.base(); });
    return api;
  }

  /* ---- page behaviour: count-up, ease-in, filters, layers, full-screen map ---- */
  function page(C, T) {
    var $ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
    document.documentElement.classList.add('js');
    var app = CrashMap(document.getElementById('map'), C, T); window.app = app;

    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (!e.isIntersecting) return; io.unobserve(e.target); e.target.classList.add('in');
        if (RM) return;
        $('[data-count]', e.target).forEach(function (n) {
          var end = n.textContent, v = +end.replace(/[.,]/g, ''), t0 = performance.now(); if (!v) return;
          requestAnimationFrame(function f(t) { var p = Math.min(1, Math.max(0, (t - t0) / 1300)); n.textContent = p < 1 ? fmt(Math.round(v * (1 - Math.pow(1 - p, 4)))) : end; if (p < 1) requestAnimationFrame(f); });
        });
      });
    }, { threshold: 0.12, rootMargin: '0px 0px -4% 0px' });
    $('.ease').forEach(function (e) { io.observe(e); });

    var note = document.getElementById('count');
    $('[data-view]').forEach(function (b) { b.addEventListener('click', function () {
      var v = b.dataset.view, n = app.view(v); $('[data-view]').forEach(function (x) { x.setAttribute('aria-pressed', String(x.dataset.view === v)); });
      note.innerHTML = t('count.' + v, { n: '<b>' + fmt(n) + '</b>' }, n);
      if (b.scrollIntoView && b.parentNode.scrollWidth > b.parentNode.clientWidth) b.parentNode.scrollTo({ left: b.offsetLeft - 60, behavior: RM ? 'auto' : 'smooth' });
    }); });

    // layers panel
    var lb = document.getElementById('layersbtn'), lp = document.getElementById('layers'), stage = document.getElementById('stage');
    function panel(on, back) { lp.hidden = !on; lb.setAttribute('aria-expanded', String(on)); if (on) app.map.closePopup(); else if (back) lb.focus(); }
    lb.addEventListener('click', function () { panel(lp.hidden); });
    lp.addEventListener('change', function (e) {
      var t = e.target; if (t.name === 'dots') { app.show('heat', t.value === 'heat'); stage.classList.toggle('heat', t.value === 'heat'); }
      else { app.show(t.name, t.checked); stage.classList.toggle('no-' + t.name, !t.checked); }
    });
    app.map.on('mousedown popupopen', function () { panel(false); });

    function toMap() { stage.scrollIntoView({ behavior: RM ? 'auto' : 'smooth', block: 'start' }); }
    function lights() { var r = lp.querySelector('[value=lights]'); if (!r.checked) { r.checked = true; stage.classList.remove('heat'); app.show('heat', false); } }
    function on(name) { var c = lp.querySelector('[name=' + name + ']'); if (!c.checked) { c.checked = true; stage.classList.remove('no-' + name); app.show(name, true); } }
    $('[data-street]').forEach(function (b) { b.addEventListener('click', function () { toMap(); lights(); app.street(b.dataset.street); }); });
    $('[data-corner]').forEach(function (b) { b.addEventListener('click', function () { toMap(); on('corners'); app.corner(+b.dataset.corner); }); });
    $('[data-city]').forEach(function (b) { b.addEventListener('click', app.city); });
    $('[data-zoom]').forEach(function (b) { b.addEventListener('click', function () { app.map.setZoom(app.map.getZoom() + +b.dataset.zoom); }); });

    // phones: the page keeps scrolling over the map; "Explore" opens it full screen, where one finger moves it
    var ex = document.getElementById('explore'), LABEL = t(COARSE ? 'map.explore' : 'map.full'); ex.textContent = LABEL;
    function full(on) { document.body.classList.toggle('full', on); ex.textContent = on ? t('map.done') : LABEL; ex.setAttribute('aria-pressed', String(on)); app.drag(on || !COARSE); requestAnimationFrame(function () { app.resize(true); }); }
    ex.addEventListener('click', function () { full(!document.body.classList.contains('full')); });
    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape') return;
      if (!lp.hidden) return panel(false, true);
      if (document.querySelector('.cc-pop')) return app.map.closePopup();
      if (document.body.classList.contains('full')) full(false);
    }, true);
    addEventListener('resize', function () { app.resize(false); });
    return app;
  }

  var lamp = {};
  function glow(c, r) { var k = c + r; if (lamp[k]) return lamp[k]; var s = document.createElement('canvas'); s.width = s.height = r * 2; var g = s.getContext('2d'), q = g.createRadialGradient(r, r, 0, r, r, r); q.addColorStop(0, c + '66'); q.addColorStop(.4, c + '22'); q.addColorStop(1, c + '00'); g.fillStyle = q; g.fillRect(0, 0, r * 2, r * 2); return lamp[k] = s; }
  page(window.CITY, { dur: 2600, r: [5.4, 4, 2.5, 1.8], sev: ['#ffffff', '#ff8a4c', '#ffd28a', '#93a2ea'], off: '#3a457f', ring: '#1a2350', sel: '#fff', corner: '#ffd28a', school: '#7fe3c4',
    outside: '#1a2350', land: '#212b61', fade: '#1a2350b3', minor: '#2f3a78', free: '#2b356e', major: '#4a5699', mw: 2.6, edge: '#7d89cc', edgeW: 1.4, edgeDash: [2, 6],
    hot: '#ffd28a', hotCase: '#ffd28a33', hotLabel: '#ffe9c4', label: '#c3cbf2', halo: '#1a2350', font: '500 $ "Albert Sans",sans-serif',
    pad: function () { return innerWidth < 900 || document.body.classList.contains('full') ? [84, 22, 78, 22] : [50, 60, 70, 60]; },
    under: function (g, ds, at, p, W, H, rad) {
      g.globalCompositeOperation = 'lighter';
      ds.forEach(function (d) { if (!d.on || d.s > 2) return; var e = Math.max(0, Math.min(1, (p * 1.18 - d.t) / .18)); if (!e) return; var q = at(d), r = Math.round(rad(d.s) * (d.s === 2 ? 3.4 : 5)); if (q[0] < -r || q[1] < -r || q[0] > W + r || q[1] > H + r) return; g.globalAlpha = e * (d.s === 2 ? .5 : 1); g.drawImage(glow(['#ffffff', '#ff8a4c', '#ffd28a'][d.s], r), q[0] - r, q[1] - r); });
    } });
})();
