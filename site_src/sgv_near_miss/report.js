/* "Report a near-miss": pin -> corner, a few taps, send. Leaflet for pan/zoom; streets are our own files (no map tiles).
   Two rules this file must keep: the form stays hidden until the API says storage works, and "Got it" appears only after the
   API says the report was saved. The words are in copy/<lang>.json, passed in through #nm-data. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id), D = JSON.parse($('nm-data').textContent), T = D.copy, API = '/api/near-miss';
  const RM = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const fill = (s, o) => s.replace(/\{(\w+)\}/g, (m, k) => (k in o ? o[k] : m));
  const el = (tag, text, attrs) => { const e = document.createElement(tag); if (text) e.textContent = text; Object.entries(attrs || {}).forEach(([k, v]) => e.setAttribute(k, v)); return e; };
  document.documentElement.classList.add('js');

  // ---- is it open? ----
  $('wait').hidden = false;
  fetch(API).then((r) => r.json()).then((r) => r.open === true, () => false).then((open) => {
    $('wait').hidden = true;
    if (!open) { $('shut').hidden = false; return; }
    $('nm').hidden = false; start();
  });

  // ---- the same rules as place() in api/near-miss.js, so people see what will be saved before they send ----
  const metres = (a, b, c, d) => Math.hypot((a - c) * 111200, (b - d) * 111200 * Math.cos(a * Math.PI / 180));
  function inside(lat, lon, rings) {
    let hit = false;
    for (const b of rings) for (let i = 0, j = b.length - 2; i < b.length; j = i, i += 2) {
      if ((b[i + 1] > lat) !== (b[j + 1] > lat) && lon < (b[j] - b[i]) * (lat - b[i + 1]) / (b[j + 1] - b[i + 1]) + b[i]) hit = !hit;
    }
    return hit;
  }

  function start() {
    const form = $('nm'), citySel = $('city'), street = $('street'), cross = $('cross'), spot = $('spot'), others = $('others');
    let V = null, C = null, slug = '', pin = null, marker = null, seq = 0;   // outlines, open city's streets, its slug, the pin

    // ---- map ----
    const map = L.map('pinmap', { zoomControl: false, attributionControl: false, zoomSnap: 0.25, zoomDelta: 1, minZoom: 9, maxZoom: 19,
      tap: false, zoomAnimation: !RM, fadeAnimation: false, inertia: !RM });
    const rank = { primary: 0, secondary: 1, tertiary: 2 };
    const Streets = L.Layer.extend({
      onAdd() { this.c = L.DomUtil.create('canvas', 'leaflet-zoom-animated', map.getPane('overlayPane')); this.c.setAttribute('aria-hidden', 'true');
        map.on('moveend viewreset resize', this.draw, this); map.on('zoomanim', (e) => this.put(e.center, e.zoom), this); map.on('zoom', () => this.put(map.getCenter(), map.getZoom()), this); this.draw(); },
      put(at, z) { if (this.z == null) return; const s = map.getZoomScale(z, this.z);
        L.DomUtil.setTransform(this.c, map.getSize().multiplyBy(.8 * -s).add(map.project(this.at, z)).subtract(map._getNewPixelOrigin(at, z)), s); },
      draw() {
        const size = map.getSize(), W = Math.round(size.x * 1.6), H = Math.round(size.y * 1.6), dpr = Math.min(devicePixelRatio || 1, 2), z = this.z = map.getZoom(), g = this.c.getContext('2d');
        this.at = map.getCenter(); this.c.width = W * dpr; this.c.height = H * dpr; this.c.style.width = W + 'px'; this.c.style.height = H + 'px'; g.setTransform(dpr, 0, 0, dpr, 0, 0); this.put(this.at, z);
        const o = map.project(this.at, z), ox = o.x - W / 2, oy = o.y - H / 2, xy = (lat, lon) => { const p = map.project([lat, lon], z); return [p.x - ox, p.y - oy]; };
        const path = (a) => { for (let i = 0; i < a.length; i += 2) { const p = xy(a[i + 1], a[i]); i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]); } };
        const lines = (set, col, w, dash) => { g.beginPath(); set.forEach(path); g.setLineDash(dash || []); g.strokeStyle = col; g.lineWidth = w; g.stroke(); g.setLineDash([]); };
        const text = (s, x, y, col) => { g.lineWidth = 4; g.strokeStyle = '#1a2350'; g.strokeText(s, x, y); g.fillStyle = col; g.fillText(s, x, y); };
        g.lineCap = g.lineJoin = 'round'; g.textAlign = 'center'; g.textBaseline = 'middle';
        const w = Math.pow(1.5, z - 13);
        if (V) Object.keys(V).forEach((s) => { g.beginPath(); V[s].boundary.forEach((b) => { path(b); g.closePath(); }); g.fillStyle = s === slug ? '#212b61' : '#1e2857'; g.fill('evenodd'); });
        if (C) {
          lines(C.freeway, '#2b356e', 6 * w); lines(C.minor, '#46529a', Math.max(.6, 1.3 * w));
          C.major.forEach((m) => lines(m.l, '#6573c0', 2.6 * [1, .85, .62][rank[m.c]] * w));
          if (z >= 16) { g.fillStyle = '#b3bce6'; C.corners.forEach((c) => { const p = xy(c[1], c[2]); g.beginPath(); g.arc(p[0], p[1], 3, 0, 7); g.fill(); }); }
        }
        if (V) Object.keys(V).forEach((s) => lines(V[s].boundary, s === slug ? '#a9b4ee' : '#7d89cc', s === slug ? 1.8 : 1.2, [2, 6]));
        if (V && !C) { g.font = '600 ' + (size.x < 500 ? 11 : 14) + 'px "Albert Sans",sans-serif'; const put = [];
          Object.keys(V).forEach((s) => { const p = xy(V[s].at[0], V[s].at[1]), r = g.measureText(D.cities[s].name).width / 2 + 3;
            if (put.some((q) => Math.abs(q[0] - p[0]) < q[2] + r && Math.abs(q[1] - p[1]) < 14)) return; put.push([p[0], p[1], r]); text(D.cities[s].name, p[0], p[1], '#fff'); }); }
        if (C) this.names(g, xy, text, W, H, z);
      },
      names(g, xy, text, W, H, z) {   // the big streets' names, along the street, no overlaps
        g.font = '500 ' + (z >= 15 ? 14 : 12) + 'px "Albert Sans",sans-serif'; const put = [];
        C.major.slice().sort((a, b) => rank[a.c] - rank[b.c]).forEach((m) => {
          if (z < 13 && m.c === 'tertiary') return;
          const tw = g.measureText(m.n).width; let n = 0;
          m.l.forEach((a) => { let last = null; for (let i = 0; i < a.length && n < 6; i += 2) {
            const p = xy(a[i + 1], a[i]), q = last; last = p; if (!q) continue;
            const len = Math.hypot(p[0] - q[0], p[1] - q[1]); if (len < tw * .7) continue;
            for (let k = Math.min(tw, len / 2); k < len && n < 6; k += Math.max(320, tw * 2)) {
              const x = q[0] + (p[0] - q[0]) * k / len, y = q[1] + (p[1] - q[1]) * k / len;
              if (x < 0 || y < 0 || x > W || y > H || put.some((b) => Math.hypot(b[0] - x, b[1] - y) < (b[2] + tw / 2) * .85)) continue;
              put.push([x, y, tw / 2]); n++; let t = Math.atan2(p[1] - q[1], p[0] - q[0]); if (t > Math.PI / 2) t -= Math.PI; if (t < -Math.PI / 2) t += Math.PI;
              g.save(); g.translate(x, y); g.rotate(t); text(m.n, 0, 0, '#dfe4ff'); g.restore();
            } } });
        });
      }
    });
    const layer = new Streets();
    const hint = (s) => { $('hint').replaceChildren(...(s ? [el('span', s)] : [])); };
    const boundsOf = (rings) => { const b = L.latLngBounds([]); rings.forEach((r) => { for (let i = 0; i < r.length; i += 2) b.extend([r[i + 1], r[i]]); }); return b; };
    const get = (u) => fetch(u).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
    document.querySelectorAll('#pinbox [data-zoom]').forEach((b) => b.addEventListener('click', () => map.setZoom(map.getZoom() + +b.dataset.zoom)));
    const frame = (b, anim) => map.fitBounds(b, { padding: [16, 16], animate: anim && !RM });

    // ---- which city ----
    function openCity(s, keepView) {
      if (s === slug && C) return Promise.resolve(true);
      const n = ++seq; slug = s; C = null; citySel.value = s; street.disabled = cross.disabled = true;
      if (!s) { hint(T.tap_city); layer.draw(); tell(); return Promise.resolve(false); }
      if (!keepView && V) frame(boundsOf(V[s].boundary), true);
      return get(D.cities[s].data).then((c) => {
        if (n !== seq) return false;
        C = c; layer.draw(); hint(pin ? '' : T.tap_map); lists(); tell(); return true;
      }, () => { if (n === seq) { slug = ''; citySel.value = ''; hint(T.map_failed); } return false; });
    }
    function edgeCity(lat, lon) {   // the city whose line runs within 60 m of a spot that's outside all of them
      const k = Math.cos(lat * Math.PI / 180) * 111200; let best = null, bd = 60;
      Object.keys(V).forEach((s) => V[s].boundary.forEach((b) => { for (let i = 0; i + 3 < b.length; i += 2) {
        const ax = (b[i] - lon) * k, ay = (b[i + 1] - lat) * 111200, dx = (b[i + 2] - b[i]) * k, dy = (b[i + 3] - b[i + 1]) * 111200;
        const t = Math.max(0, Math.min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy || 1))), m = Math.hypot(ax + t * dx, ay + t * dy); if (m < bd) { bd = m; best = s; }
      } }));
      return best;
    }
    const cityAt = (lat, lon) => Object.keys(V).find((s) => inside(lat, lon, V[s].boundary));

    // ---- the pin ----
    const ICON = L.divIcon({ className: 'nmpin', iconSize: [44, 56], iconAnchor: [22, 53],
      html: '<svg viewBox="0 0 44 56" aria-hidden="true"><path d="M22 53C22 53 40 33 40 20.500A18 18 0 1 0 4 20.500C4 33 22 53 22 53Z" fill="#ffd28a" stroke="#1a2350" stroke-width="3"/><circle cx="22" cy="20.500" r="7" fill="#1a2350"/></svg>' });
    function near(lat, lon) { return C.corners.map((c) => ({ c, m: metres(lat, lon, c[1], c[2]) })).sort((a, b) => a.m - b.m); }
    function drop(lat, lon) {   // -> did the pin land somewhere we can take
      const home = cityAt(lat, lon), s = home || edgeCity(lat, lon);     // or the far curb of a street that is the city line
      if (!s) { bad(T.errors.outside, lat, lon); return Promise.resolve(false); }
      return openCity(s, true).then((ok) => {
        if (!ok) return false;
        const n = near(lat, lon);
        if (!home && n[0].m > 40) { bad(T.errors.outside, lat, lon); return false; }
        if (n[0].m > 500) { bad(T.errors['no-street'], lat, lon); return false; }
        pin = { lat, lon }; put(lat, lon); hint(''); spot.className = '';
        const name = n[0].m <= 120 ? n[0].c[0] : fill(T.near, { corner: n[0].c[0] });
        spot.replaceChildren(el('span', T.saved_as), el('b', name)); $('err').textContent = '';
        const more = n.slice(1, 12).filter((x) => x.m < 260 && x.c[0] !== n[0].c[0]).slice(0, 2);
        others.hidden = !more.length;
        others.replaceChildren(el('span', T.other_corners), ...more.map((x) => { const b = el('button', x.c[0], { type: 'button' }); b.addEventListener('click', () => { go(x.c[1], x.c[2]); }); return b; }));
        return true;
      });
    }
    function put(lat, lon) {
      if (!marker) {
        marker = L.marker([lat, lon], { icon: ICON, draggable: true, keyboard: false, autoPan: true }).addTo(map);
        marker.on('dragend', () => { const p = marker.getLatLng(); drop(p.lat, p.lng); });
      } else marker.setLatLng([lat, lon]);
    }
    function bad(msg, lat, lon) { pin = null; put(lat, lon); others.hidden = true; spot.className = 'bad'; spot.textContent = msg; }
    function go(lat, lon) { map.setView([lat, lon], Math.max(map.getZoom(), 16.5), { animate: !RM }); return drop(lat, lon); }
    map.on('click', (e) => {
      if (!V) return;
      const { lat, lng } = e.latlng;
      if (!C || map.getZoom() < 12.5) { const s = cityAt(lat, lng); if (s && s !== slug) { openCity(s); return; } if (!s) return; }   // first tap picks the city
      drop(lat, lng).then((ok) => { if (ok && map.getZoom() < 15) map.setView([lat, lng], 16, { animate: !RM }); });
    });
    map.getContainer().addEventListener('keydown', (e) => { if (e.key === 'Enter' && C) { e.preventDefault(); const c = map.getCenter(); drop(c.lat, c.lng); } });

    // ---- corner lists: works without the map ----
    function lists() {
      const names = new Set(); C.corners.forEach((c) => c[0].replace(/ \(\w+ end\)$/, '').split(' & ').forEach((n) => names.add(n)));
      const first = street.options[0], opts = [...names].sort((a, b) => a.localeCompare(b, 'en', { numeric: true })).map((n) => el('option', n, { value: n }));
      street.replaceChildren(first, ...opts); street.value = ''; street.disabled = false; crossOf('');
    }
    function crossOf(n) {
      const first = cross.options[0], seen = new Set();
      const opts = !n ? [] : C.corners.map((c, i) => ({ i, all: c[0] })).filter((c) => c.all.replace(/ \(\w+ end\)$/, '').split(' & ').includes(n) && !seen.has(c.all) && seen.add(c.all))
        .map((c) => { const end = (c.all.match(/ \(\w+ end\)$/) || [''])[0]; return el('option', c.all.replace(/ \(\w+ end\)$/, '').split(' & ').filter((x) => x !== n).join(' & ') + end, { value: c.i }); })
        .sort((a, b) => a.textContent.localeCompare(b.textContent, 'en', { numeric: true }));
      cross.replaceChildren(first, ...opts); cross.value = ''; cross.disabled = !n;
    }
    street.addEventListener('change', () => crossOf(street.value));
    cross.addEventListener('change', () => { if (cross.value === '') return; const c = C.corners[+cross.value]; go(c[1], c[2]); });
    citySel.addEventListener('change', () => { clearPin(); openCity(citySel.value); });
    function clearPin() { pin = null; if (marker) { marker.remove(); marker = null; } spot.textContent = ''; spot.className = ''; others.hidden = true; }

    $('locate').addEventListener('click', () => {
      const say = (m) => { spot.className = ''; spot.textContent = m; };
      if (!navigator.geolocation) { say(T.loc_failed); return; }
      say(T.locating);
      navigator.geolocation.getCurrentPosition((p) => {
        const { latitude, longitude, accuracy } = p.coords;
        go(latitude, longitude).then((ok) => { if (ok && accuracy > 150) spot.append(el('span', T.loc_rough)); });
      }, (e) => { say(e.code === 1 ? T.loc_denied : T.loc_failed); $('lists').open = true; }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
    });

    // ---- broken signal: that's the city's job ----
    const val = (n) => { const x = form.querySelector('[name=' + n + ']:checked'); return x ? x.value : ''; };
    function tellBox(box) {
      const c = D.cities[slug]; box.hidden = !(c && val('kind') === 'signal'); if (box.hidden) return;
      const k = c.contact, link = el('a', fill(k.confirmed ? T.tell_link : T.tell_link_main, { city: c.name }), { href: k.url, target: '_blank', rel: 'noopener' });
      box.replaceChildren(el('h3', T.tell_h), el('p', fill(k.confirmed ? T.tell : T.tell_main, { city: c.name })), link);
      if (k.phone) { box.append(el('a', k.phone, { href: 'tel:+1' + k.phone.replace(/\D/g, '') })); if (k.phone_note) box.append(el('p', k.phone_note, { class: 'pn' })); }
    }
    const tell = () => tellBox($('tell'));
    form.addEventListener('change', (e) => { if (e.target.name === 'kind') tell(); $('err').textContent = ''; });
    const note = $('note'), left = () => { const n = 300 - note.value.length; $('left').textContent = n <= 60 ? fill(T.left, { n }) : ''; };
    note.addEventListener('input', left);

    // ---- send ----
    const WHERE = { 'no-pin': 'city', outside: 'city', 'no-street': 'city', kind: 'q-kind', when: 'q-when', 'note-long': 'note' };
    function fail(code) {
      $('err').textContent = T.errors[code] || T.errors.failed;
      const t = $(WHERE[code]); if (!t) return;
      const f = t.matches('fieldset') ? t.querySelector('input') : t; f.focus({ preventScroll: true }); t.scrollIntoView({ block: 'center', behavior: RM ? 'auto' : 'smooth' });
      if (code === 'when' && val('time')) form.querySelector('[name=day]').focus({ preventScroll: true });
      if (WHERE[code] === 'city') { spot.className = 'bad'; if (code === 'no-pin' && !spot.textContent) spot.textContent = T.errors['no-pin']; }
    }
    let busy = false;
    form.addEventListener('submit', (e) => {
      e.preventDefault(); if (busy) return;
      if (!pin) return fail('no-pin'); if (!val('kind')) return fail('kind'); if (!val('time') || !val('day')) return fail('when');
      const who = [...form.querySelectorAll('[name=who]:checked')].map((x) => x.value).join(',');
      const body = new URLSearchParams({ lat: pin.lat.toFixed(6), lon: pin.lon.toFixed(6), kind: val('kind'), who, time: val('time'), day: val('day'), note: note.value, website: form.elements.website.value });
      busy = true; $('send').disabled = true; $('send').textContent = D.sending; $('err').textContent = '';
      fetch(API, { method: 'POST', body, signal: AbortSignal.timeout ? AbortSignal.timeout(15000) : undefined })
        .then((r) => r.json().then((j) => ({ ok: r.status === 201 && j.saved === true, j })))
        .then(({ ok, j }) => (ok ? done(j) : fail(j.error)), () => fail('failed'))
        .finally(() => { busy = false; $('send').disabled = false; $('send').textContent = D.send; });
    });
    function done(j) {
      const c = D.cities[j.city], at = fill(D.thanks_saved, { place: '\u0000', city: c.name }).split('\u0000');
      $('saved').replaceChildren(at[0], el('b', j.place), at[1]); tellBox($('tell2'));
      $('nomap').hidden = c.map; $('nomap').textContent = fill(T.no_map, { city: c.name });
      $('back').href = '/' + j.city + '/'; $('back').textContent = fill(D.back, { city: c.name });
      form.hidden = true; document.querySelector('.nm .top').hidden = true; $('shared').textContent = ''; $('thanks').hidden = false;
      scrollTo({ top: 0, behavior: 'instant' }); $('thanks').focus({ preventScroll: true });
    }
    $('again').addEventListener('click', () => {
      form.reset(); left(); citySel.value = slug; clearPin(); if (C) { hint(T.tap_map); lists(); } tell(); $('thanks').hidden = true; form.hidden = false; document.querySelector('.nm .top').hidden = false;
      map.invalidateSize(); if (V && slug) frame(boundsOf(V[slug].boundary)); scrollTo({ top: 0, behavior: 'instant' }); citySel.focus({ preventScroll: true });
    });
    $('share').addEventListener('click', () => {
      const url = location.origin + '/report/' + (slug ? '#' + slug : '');
      if (navigator.share) { navigator.share({ title: document.title, text: T.share_text, url }).catch(() => {}); return; }
      navigator.clipboard.writeText(url).then(() => { $('shared').textContent = T.copied; }, () => { $('shared').textContent = url; });
    });

    // ---- go ----
    hint(T.tap_city); map.setView([34.1, -118], 10); layer.addTo(map);
    get(D.valley).then((v) => {
      V = v; const all = L.latLngBounds([]); Object.values(V).forEach((c) => all.extend(boundsOf(c.boundary))); map.invalidateSize(); frame(all); map.setMaxBounds(all.pad(.4)); layer.draw();
      const want = location.hash.slice(1); if (D.cities[want]) openCity(want);
    }, () => hint(T.map_failed));
    addEventListener('hashchange', () => { const w = location.hash.slice(1); if (V && D.cities[w] && w !== slug) { clearPin(); openCity(w); } });
    if (document.fonts) document.fonts.ready.then(() => layer.draw());
    window.nm = { map, drop, state: () => ({ slug, pin, loaded: !!C }) };   // for the browser checks
  }
})();
