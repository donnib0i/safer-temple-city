// Safer SGV "Report a near-miss", in a real browser against the local API and its dev file (never Supabase).
//   python scripts/build_sgv_site.py --near-miss ; node scripts/api_dev.js ; python scripts/serve.py 8124 site-sgv
//   node scripts/mockup_checks/near_miss.mjs http://127.0.0.1:8124 outputs/near_miss
// Starts by emptying cache/near_miss_dev.json. One browser, one page at a time.
import { chromium } from 'playwright-core';
import fs from 'node:fs';
const [,, base, out] = process.argv, FILE = 'cache/near_miss_dev.json'; fs.mkdirSync(out, { recursive: true });
const rows = () => (fs.existsSync(FILE) ? JSON.parse(fs.readFileSync(FILE, 'utf8')) : []), save = (r) => fs.writeFileSync(FILE, JSON.stringify(r, null, 2)); save([]);
const b = await chromium.launch({ channel: 'msedge', headless: true }); let bad = 0;
const PHONE = { viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true }, DESK = { viewport: { width: 1440, height: 900 } };
const check = (n, ok, more = '') => { if (!ok) bad++; console.log((ok ? 'ok   ' : 'FAIL ') + n, ok ? '' : more); };
async function open(o, path, ctx = {}) {
  const c = await b.newContext({ ...o, ...ctx }), p = await c.newPage(), errs = [];
  p.on('pageerror', (e) => errs.push(e.message)); p.on('console', (m) => m.type() === 'error' && errs.push(m.text())); p.on('response', (r) => r.status() >= 400 && errs.push(r.status() + ' ' + r.url()));
  await p.goto(base + path); await p.waitForTimeout(1200); return { c, p, errs };
}
const wide = (p) => p.evaluate(() => document.documentElement.scrollWidth <= innerWidth);
const small = (p) => p.evaluate(() => [...document.querySelectorAll('.nm button,.nm a,.nm select,.nm .opts label,.nm summary,.nmask a')].filter((e) => { const r = e.getBoundingClientRect(); return r.height && (r.height < 43.5 || r.width < 43.5); }).map((e) => e.outerHTML.slice(0, 70)));
const pick = (p, name, v) => p.locator(`.opts label:has([name=${name}][value=${v}])`).click();
const state = (p) => p.evaluate(() => nm.state());
// the streets are really under the pin: the canvas sits centred on the map, and there are light street pixels on it
const drawn = (p) => p.evaluate(() => { const c = document.querySelector('#pinmap canvas'), a = c.getBoundingClientRect(), m = document.getElementById('pinmap').getBoundingClientRect(), w = c.width, h = c.height, d = c.getContext('2d').getImageData(w * .3, h * .3, w * .4, h * .4).data; let n = 0; for (let i = 0; i < d.length; i += 4) if (d[i] > 60 && d[i + 2] > 140) n++;
  const off = Math.hypot(a.x + a.width / 2 - m.x - m.width / 2, a.y + a.height / 2 - m.y - m.height / 2); return off < 3 && n > 200 ? '' : `off by ${Math.round(off)} px, ${n} street pixels`; });
const TC = [34.1062, -118.0601];

{ // phone, from the city button to thank you
  const { c, p, errs } = await open(PHONE, '/el-monte/'); const a = p.locator('#nm-ask a');
  check('city button shows when the API is up', await a.isVisible()); await a.scrollIntoViewIfNeeded(); await p.waitForTimeout(900); await p.screenshot({ path: `${out}/phone-city-button.png` });
  check('no layer switch with nothing approved', !(await p.locator('#layers [name=neighbors]').count()));
  await a.click(); await p.waitForTimeout(2000);
  check('form opens at that city', (await state(p)).slug === 'el-monte' && await p.locator('#nm').isVisible()); check('fits 390px', await wide(p)); const s = await small(p); check('tap targets', !s.length, s);
  await p.screenshot({ path: `${out}/phone-form.png` });
  await p.click('#send'); check('no pin: says so, sends nothing', (await p.textContent('#err')).includes('Drop a pin') && !rows().length); await p.waitForTimeout(500);
  await p.locator('#pinbox').scrollIntoViewIfNeeded(); const m = await p.locator('#pinmap').boundingBox(); await p.touchscreen.tap(m.x + m.width / 2, m.y + m.height / 2); await p.waitForTimeout(1200);
  const s1 = await state(p); check('tap drops the pin and zooms in', !!s1.pin && await p.evaluate(() => nm.map.getZoom() >= 15)); const n1 = await p.textContent('#spot b'); check('names the nearest corner', / & /.test(n1), n1);
  check('streets are drawn under the pin', !(await drawn(p)), await drawn(p)); await p.screenshot({ path: `${out}/phone-pin.png` });
  const pb = await p.locator('.nmpin').boundingBox(); await p.mouse.move(pb.x + 22, pb.y + 20); await p.mouse.down(); await p.mouse.move(pb.x + 92, pb.y + 70, { steps: 8 }); await p.mouse.up(); await p.waitForTimeout(500);
  const s2 = await state(p); check('the pin can be dragged', s2.pin && (s2.pin.lat !== s1.pin.lat || s2.pin.lon !== s1.pin.lon)); const corner = await p.textContent('#spot b');
  await pick(p, 'kind', 'signal'); const tell = await p.textContent('#tell'); check('broken signal: the city contact shows', tell.includes('El Monte') && (await p.locator('#tell a').first().getAttribute('href')).includes('elmonte'));
  await p.locator('#tell').scrollIntoViewIfNeeded(); await p.screenshot({ path: `${out}/phone-signal.png` });
  await pick(p, 'kind', 'near-miss'); check('...and goes away for other answers', !(await p.locator('#tell').isVisible()));
  await pick(p, 'who', 'walking'); await pick(p, 'who', 'school-kid');
  await p.click('#send'); check('no time: says so', (await p.textContent('#err')).includes('time')); await pick(p, 'time', 'after-school'); await pick(p, 'day', 'weekday');
  await p.fill('#note', 'Driver turned right without looking. Call 626-555-0134'); await p.locator('#note').scrollIntoViewIfNeeded(); await p.screenshot({ path: `${out}/phone-questions.png` });
  check('nothing saved yet', !rows().length); await p.click('#send'); await p.waitForSelector('#thanks:not([hidden])'); const r = rows();
  check('saved once, unapproved, as the corner on screen', r.length === 1 && r[0].approved === false && r[0].place === corner && r[0].city === 'el-monte', JSON.stringify(r)); check('phone number removed', r[0].note.endsWith('Call [removed]'), r[0].note);
  check('thanks names the place and says it is not public', (await p.textContent('#thanks')).includes(corner) && (await p.textContent('#thanks')).includes("isn't on the map yet")); check('El Monte has a map, so no such note', !(await p.locator('#nomap').isVisible())); check('thanks has focus', await p.evaluate(() => document.activeElement.id === 'thanks'));
  await p.screenshot({ path: `${out}/phone-thanks.png` }); check('thanks fits 390px', await wide(p));
  await p.click('#again'); await p.waitForTimeout(600); check('report another starts clean', await p.locator('#nm').isVisible() && !(await state(p)).pin && !(await p.locator('.opts input:checked').count()));
  check('no console errors', !errs.length, errs); await p.waitForTimeout(600); check('streets are drawn after a second go', !(await drawn(p)), await drawn(p)); await p.evaluate(() => scrollTo(0, 0)); await p.screenshot({ path: `${out}/phone-form-full.png`, fullPage: true }); await c.close();
}
{ // same answers again: told, not saved
  const { c, p, errs } = await open(PHONE, '/report/#el-monte'); const r0 = rows()[0]; await p.evaluate(([a, o]) => nm.drop(a, o), [r0.lat, r0.lon]); await p.waitForTimeout(300);
  await pick(p, 'kind', 'near-miss'); await pick(p, 'who', 'walking'); await pick(p, 'who', 'school-kid'); await pick(p, 'time', 'after-school'); await pick(p, 'day', 'weekday'); await p.click('#send'); await p.waitForTimeout(600);
  check('duplicate: says it was not saved twice', (await p.textContent('#err')).includes("didn't save it twice") && rows().length === 1 && !(await p.locator('#thanks').isVisible()));
  await p.route('**/api/near-miss', (x) => x.abort()); await pick(p, 'kind', 'speeding'); await p.click('#send'); await p.waitForTimeout(600);
  check('no connection: says nothing was saved, keeps the answers', (await p.textContent('#err')).includes('nothing was saved') && !(await p.locator('#thanks').isVisible()) && await p.locator('[name=kind][value=speeding]').isChecked());
  check('only the expected failures in the console', errs.every((e) => /409|Failed to load|ERR_FAILED/.test(e)), errs); await c.close();
}
{ // location
  let x = await open(PHONE, '/report/', { permissions: [] }); check('nobody is asked for location on load', !(await x.p.textContent('#spot'))); check('valley map is centred', !(await drawn(x.p)).startsWith('off') || (await drawn(x.p)).startsWith('off by 0 px'), await drawn(x.p)); await x.p.screenshot({ path: `${out}/phone-valley.png` });
  await x.p.click('#locate'); await x.p.waitForTimeout(900); check('location denied: a kind message and the lists open', (await x.p.textContent('#spot')).includes("that's fine") && await x.p.locator('#street').isVisible(), await x.p.textContent('#spot'));
  await x.p.screenshot({ path: `${out}/phone-location-denied.png` }); check('no console errors (denied)', !x.errs.length, x.errs); await x.c.close();
  x = await open(PHONE, '/report/', { permissions: ['geolocation'], geolocation: { latitude: TC[0], longitude: TC[1], accuracy: 20 } }); await x.p.click('#locate'); await x.p.waitForTimeout(1500);
  check('location allowed: finds Temple City and a corner', (await state(x.p)).slug === 'temple-city' && / & /.test(await x.p.textContent('#spot b')), JSON.stringify(await state(x.p))); check('no console errors (allowed)', !x.errs.length, x.errs); await x.c.close();
  x = await open(PHONE, '/report/', { permissions: ['geolocation'], geolocation: { latitude: 34.05, longitude: -118.25 } }); await x.p.click('#locate'); await x.p.waitForTimeout(1200); check('downtown LA: kindly refused', (await x.p.textContent('#spot')).includes('outside the 21 cities') && !(await state(x.p)).pin); await x.c.close();
}
{ // keyboard only, reduced motion
  const { c, p, errs } = await open(DESK, '/report/', { reducedMotion: 'reduce' }); await p.keyboard.press('Tab'); let n = 0; const at = () => p.evaluate(() => document.activeElement.id || document.activeElement.name || document.activeElement.tagName);
  const tab = async (to) => { for (n = 0; n < 40 && (await at()) !== to; n++) await p.keyboard.press('Tab'); return (await at()) === to; };
  check('Tab reaches the city list', await tab('city')); await p.keyboard.type('Temple'); await p.waitForTimeout(1200); check('city by typing', (await state(p)).slug === 'temple-city');
  check('Tab reaches the lists', await tab('SUMMARY')); await p.keyboard.press('Enter'); check('street list', await tab('street')); await p.keyboard.type('Las Tunas'); await p.waitForTimeout(200); await tab('cross'); await p.keyboard.type('Rosemead'); await p.waitForTimeout(700);
  check('corner by typing', (await p.textContent('#spot b')) === 'Las Tunas Dr & Rosemead Blvd', await p.textContent('#spot'));
  await tab('kind'); await p.keyboard.press('ArrowDown'); await p.keyboard.press('ArrowDown'); await tab('who'); await p.keyboard.press('Space'); await tab('time'); await p.keyboard.press('Space'); await tab('day'); await p.keyboard.press('Space');
  await tab('send'); await p.keyboard.press('Enter'); await p.waitForTimeout(700); const r = rows().at(-1);
  check('keyboard only: saved', await p.locator('#thanks').isVisible() && r.city === 'temple-city' && r.place === 'Las Tunas Dr & Rosemead Blvd' && r.kind === 'signal' && r.who[0] === 'walking', JSON.stringify(r));
  check('Temple City: says there is no map yet', (await p.textContent('#thanks')).includes("doesn't have a crash map here yet")); check('thanks repeats the city contact for a signal', (await p.textContent('#tell2')).includes('(626) 285-7187')); await p.screenshot({ path: `${out}/desk-thanks-signal.png` });
  await p.click('#again'); await p.waitForTimeout(300); await p.focus('#pinmap'); for (let i = 0; i < 6; i++) await p.keyboard.press('+'); await p.waitForTimeout(400); await p.keyboard.press('Enter'); await p.waitForTimeout(400); check('Enter on the map drops the pin', !!(await state(p)).pin);
  check('no console errors (keyboard)', !errs.length, errs); await c.close();
}
{ // desktop form, and every city: the corner on screen is the one the API saves
  const { c, p, errs } = await open(DESK, '/report/#pasadena'); await p.waitForTimeout(600); const m = await p.locator('#pinmap').boundingBox(); await p.mouse.click(m.x + m.width * .45, m.y + m.height * .7); await p.waitForTimeout(1300); await pick(p, 'kind', 'speeding'); check('streets are drawn (desktop)', !(await drawn(p)), await drawn(p)); await p.screenshot({ path: `${out}/desk-form.png` }); check('desktop fits', await wide(p));
  const r = await p.evaluate(async () => { const D = JSON.parse(document.getElementById('nm-data').textContent), out = []; for (const s of Object.keys(D.cities)) { const cs = (await (await fetch(D.cities[s].data)).json()).corners; for (let i = 0; i < 4; i++) { const k = cs[Math.floor(cs.length * (i + .5) / 4)], la = k[1] + (i - 1.5) * 4e-4, lo = k[2] + (i % 2 ? 6e-4 : -3e-4); const ok = await nm.drop(la, lo); out.push([s, la, lo, ok ? document.querySelector('#spot b').textContent : null, nm.state().slug]); } } return out; });
  const { createRequire } = await import('node:module'); const { place } = createRequire(import.meta.url)('../../api/near-miss.js'); const off = r.filter(([, la, lo, name, slug]) => { const q = place(la, lo); return q.error ? name !== null : q.place !== name || q.city !== slug; });
  check(`form and API agree on ${r.length} spots in 21 cities`, r.length === 84 && !off.length, JSON.stringify(off.slice(0, 5))); check('no console errors (desktop)', !errs.length, errs); await c.close();
}
{ // approve in the dev file, look at the map
  const one = rows()[0]; save([...rows().map((r) => ({ ...r, approved: true })), { ...one, id: 90, kind: 'speeding', approved: true, created_at: '2026-11-20T20:00:00Z' }, { ...one, id: 91, place: 'Hidden & Unapproved', approved: false }]);
  for (const [name, o] of [['phone', PHONE], ['desk', DESK]]) {
    const { c, p, errs } = await open(o, '/el-monte/'); await p.waitForTimeout(2600); const count = await p.textContent('#count'); check(`${name}: layer off by default`, !(await p.locator('.nmmark').count()));
    if (name === 'phone') { await p.click('#explore'); await p.waitForTimeout(500); }
    await p.click('#layersbtn'); await p.click('#layers [name=neighbors]'); check(`${name}: one mark for the corner`, (await p.locator('.nmmark').count()) === 1); await p.waitForTimeout(200); await p.screenshot({ path: `${out}/${name}-layer.png` });
    await p.keyboard.press('Escape'); await p.evaluate(([a, z]) => app.map.setView(a, z, { animate: false }), [[one.lat, one.lon], 15.5]); await p.waitForTimeout(400); await p.locator('.nmmark').click(); await p.waitForTimeout(800); const t = await p.textContent('.cc-pop');
    check(`${name}: card says neighbors, not verified; months and kinds only`, t.includes('Reported by neighbors, not verified') && t.includes('Nov 2026') && t.includes('Speeding') && !t.includes('Driver turned') && !t.includes('Hidden'), t); check(`${name}: crash count unchanged`, (await p.textContent('#count')) === count);
    if (name === 'desk') await p.evaluate(() => scrollTo({ top: 0, behavior: 'instant' })); await p.waitForTimeout(300); await p.screenshot({ path: `${out}/${name}-layer-card.png` }); await p.keyboard.press('Escape'); await p.waitForTimeout(400); check(`${name}: Escape closes the card`, !(await p.locator('.cc-pop').count())); check(`${name}: no console errors (map)`, !errs.length, errs); await c.close();
  }
  const { c, p, errs } = await open(PHONE, '/temple-city/'); check('Temple City has the button too', await p.locator('#nm-ask a').isVisible() && await wide(p)); await p.screenshot({ path: `${out}/phone-temple-city-button.png` }); // that page already loads Vercel Analytics, which only exists on Vercel
  const ours = errs.filter((e) => !e.includes('/_vercel/')); check('no console errors (Temple City, but for Vercel Analytics)', ours.length <= 1 && ours.every((e) => e.startsWith('Failed to load')), errs); await c.close();
}
{ // storage not set up: no form, no button
  for (const path of ['/report/#el-monte', '/el-monte/', '/temple-city/']) { const c = await b.newContext(PHONE), p = await c.newPage(); await p.route('**/api/near-miss*', (x) => x.fulfill({ json: { open: false, reports: [] } })); await p.goto(base + path); await p.waitForTimeout(1200);
    check(`closed: nothing to fill in on ${path}`, path.startsWith('/report') ? !(await p.locator('#nm').isVisible()) && await p.locator('#shut').isVisible() : !(await p.locator('#nm-ask').isVisible())); if (path.startsWith('/report')) await p.screenshot({ path: `${out}/phone-closed.png` }); await c.close(); }
}
await b.close(); console.log(bad ? bad + ' FAILED' : 'all ok'); process.exit(bad ? 1 : 0);
