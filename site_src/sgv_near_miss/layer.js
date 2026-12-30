/* City pages: show the "Report a near-miss" button only while reports can really be saved, and put approved reports on the
   crash map as their own layer, off until someone turns it on. They are never added to a crash count, a rank or a score. */
(function () {
  'use strict';
  const box = document.getElementById('nm-ask'); if (!box) return;
  const T = JSON.parse(document.getElementById('nm-copy').textContent), slug = box.dataset.city;
  const el = (tag, text, cls) => { const e = document.createElement(tag); if (text) e.textContent = text; if (cls) e.className = cls; return e; };
  fetch('/api/near-miss?city=' + slug).then((r) => r.json()).then((r) => {
    if (r.open !== true) return;
    box.hidden = false;
    if (window.app && window.L && r.reports.length) layer(r.reports);
  }).catch(() => {});

  function layer(reports) {
    const app = window.app, stage = document.getElementById('stage'), at = {};
    reports.forEach((r) => { (at[r.place + r.lat + r.lon] = at[r.place + r.lat + r.lon] || []).push(r); });
    // one mark per corner, always the same size: no "most reported" contest
    const marks = L.layerGroup(Object.values(at).map((g) => {
      const label = T.layer_marker.replace('{place}', g[0].place), card = el('article', '', 'cc');
      card.tabIndex = -1; const head = el('p', '', 'cc-sev'); head.append(el('i', '', 'nmdot'), T.layer_title); card.append(head, el('h3', g[0].place));
      const dl = el('dl'); g.slice(0, 6).forEach((r) => { const d = el('div'); d.append(el('dt', r.month), el('dd', T.kinds[r.kind])); dl.append(d); }); card.append(dl, el('p', T.layer_note, 'nmnote'));
      const m = L.marker([g[0].lat, g[0].lon], { title: label, alt: label, icon: L.divIcon({ className: 'nmmark', iconSize: [44, 44], html: '<i></i>' }) });
      m.on('add', () => m.getElement().setAttribute('aria-label', label));
      m.bindPopup(card, { className: 'cc-pop', maxWidth: 300, minWidth: 250, autoPanPadding: [14, 14], offset: [0, -4] });
      m.on('click', () => { app.map.closePopup(); m.openPopup(); });
      m.on('popupopen', () => card.focus({ preventScroll: true }));
      return m;
    }));
    const row = el('label'), tick = el('input'); tick.type = 'checkbox'; tick.name = 'neighbors'; row.append(tick, T.layer);
    document.getElementById('layers').append(row);
    const key = el('span', T.layer, 'n'); key.prepend(el('i')); key.hidden = true; stage.querySelector('.key').append(key);
    tick.addEventListener('change', () => { tick.checked ? marks.addTo(app.map) : marks.remove(); key.hidden = !tick.checked; });
  }
})();
