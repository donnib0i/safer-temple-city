// api/near-miss.js, end to end over HTTP. No network: Supabase is a stand-in fetch. Run by tests/test_near_miss.py, or
//   node --test tests/near_miss_api.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const handler = require('../api/near-miss.js');
const PLACES = require('../api/_near-miss-places.json');
const FILE = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'nm-')), 'near_miss.json');
const SPOT = PLACES['el-monte'].corners.find((c) => c[0] === 'Peck Rd & Valley Blvd') || PLACES['el-monte'].corners[100];
const GOOD = { lat: SPOT[1], lon: SPOT[2], kind: 'near-miss', who: 'walking,school-kid', time: 'after-school', day: 'weekday', note: '', website: '' };

const server = http.createServer(handler);
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const HOST = `127.0.0.1:${server.address().port}`, URL_ = `http://${HOST}/api/near-miss`;
test.after(() => server.close());
const quiet = console.error; console.error = () => {}; test.after(() => { console.error = quiet; });

// node's fetch won't set Origin or Host, so use http directly
const call = (method, q, body, headers = {}) => new Promise((resolve, reject) => {
  const req = http.request(URL_ + q, { method, headers }, (res) => { let s = ''; res.on('data', (d) => (s += d)); res.on('end', () => {
    let j = null; try { j = JSON.parse(s); } catch { /* not JSON */ } resolve({ status: res.statusCode, j, s, h: res.headers }); }); });
  req.on('error', reject); req.end(body);
});
let ip = 0;
const post = (over = {}, headers = {}) => call('POST', '', new URLSearchParams({ ...GOOD, ...over }).toString(),
  { 'content-type': 'application/x-www-form-urlencoded', origin: `http://${HOST}`, 'x-forwarded-for': `10.0.0.${++ip}`, ...headers });
const get = (q = '') => call('GET', q);
const rows = () => (fs.existsSync(FILE) ? JSON.parse(fs.readFileSync(FILE, 'utf8')) : []);
test.beforeEach(() => { fs.rmSync(FILE, { force: true }); ip = 0; delete process.env.SUPABASE_URL; delete process.env.SUPABASE_SECRET_KEY;
  process.env.NEAR_MISS_DEV_FILE = FILE; process.env.NEAR_MISS_SALT = 's'; });

test('a valid report is saved, not approved, with no pin, address or raw connection', async () => {
  const r = await post({ lat: SPOT[1] + 0.0002, lon: SPOT[2] + 0.0001, note: 'Car ran the red' });
  assert.equal(r.status, 201); assert.deepEqual(r.j, { saved: true, city: 'el-monte', place: SPOT[0] });
  const [row] = rows();
  assert.deepEqual(Object.keys(row).sort(), ['approved', 'city', 'created_at', 'day_type', 'id', 'ip_hash', 'kind', 'lat', 'lon', 'note', 'place', 'time_of_day', 'who']);
  assert.equal(row.approved, false); assert.deepEqual([row.lat, row.lon], [SPOT[1], SPOT[2]]);   // the corner, not where they tapped
  assert.match(row.ip_hash, /^[0-9a-f]{64}$/); assert.ok(!JSON.stringify(row).includes('10.0.0.'));
});

const bad = { 'no pin': [{ lat: '' }, 'no-pin'], 'pin is words': [{ lat: 'abc' }, 'no-pin'], 'pin is Infinity': [{ lat: 'Infinity' }, 'no-pin'], 'pin is hex': [{ lat: '0x22' }, 'no-pin'],
  'unknown kind': [{ kind: 'bribe' }, 'kind'], 'kind is a prototype key': [{ kind: 'constructor' }, 'kind'], 'no time': [{ time: '' }, 'when'], 'unknown day': [{ day: 'someday' }, 'when'],
  'unknown who': [{ who: 'walking,ghost' }, 'who'], 'who repeated past the limit': [{ who: 'walking,walking,walking,walking,walking' }, 'who'],
  'note too long': [{ note: 'x'.repeat(301) }, 'note-long'], 'outside SGV (downtown LA)': [{ lat: 34.05, lon: -118.25 }, 'outside'], 'other side of the world': [{ lat: 0, lon: 0 }, 'outside'],
  'filled spam trap': [{ website: 'http://spam' }, 'failed'] };
for (const [name, [over, error]] of Object.entries(bad)) test(`refused: ${name}`, async () => {
  const r = await post(over); assert.equal(r.status, 400); assert.deepEqual(r.j, { error }); assert.deepEqual(rows(), []);
});

test('300 characters is fine, whatever the alphabet', async () => { assert.equal((await post({ note: '車'.repeat(300) })).status, 201); });
test('a pin in the hills, far from any corner, is refused', async () => {
  // the emptiest spot inside a city line
  let far = null;
  for (let la = 34.0; la < 34.21 && !far; la += 0.002) for (let lo = -118.2; lo < -117.8; lo += 0.002) if (handler.place(la, lo).error === 'no-street') { far = [la, lo]; break; }
  assert.ok(far, 'no empty spot found'); assert.equal((await post({ lat: far[0].toFixed(6), lon: far[1].toFixed(6) })).j.error, 'no-street');
});
test('mid-block pins are rounded and named by the nearest corner', () => {
  let seen = 0;
  for (let la = 34.03; la < 34.1; la += 0.0013) for (let lo = -118.08; lo < -117.98; lo += 0.0013) {
    const p = handler.place(la, lo); if (p.error) continue;
    if (p.place.startsWith('Near ')) { seen++; assert.equal(p.lat, Math.round(p.lat * 1000) / 1000); assert.equal(p.lon, Math.round(p.lon * 1000) / 1000); }
    else assert.ok(PLACES[p.city].corners.some((c) => c[0] === p.place && c[1] === p.lat && c[2] === p.lon));
  }
  assert.ok(seen > 20);
});
test('every corner on the form is one the API accepts, in all 21 cities', () => {
  assert.equal(Object.keys(PLACES).length, 21);
  for (const [slug, c] of Object.entries(PLACES)) for (const k of c.corners) {
    const p = handler.place(k[1], k[2]); assert.ok(!p.error, `${slug}: ${k[0]} -> ${p.error}`);
    assert.ok(p.place.length <= 160 && p.lat > 33.9 && p.lat < 34.4 && p.lon > -118.3 && p.lon < -117.7);   // the SQL's own limits
  }
});

test('HTML in a note is kept as plain text and never comes back out', async () => {
  await post({ note: '<img src=x onerror=alert(1)> car' }); assert.equal(rows()[0].note, '<img src=x onerror=alert(1)> car');
  fs.writeFileSync(FILE, JSON.stringify(rows().map((r) => ({ ...r, approved: true }))));
  const r = await get('?city=el-monte'); assert.equal(r.j.reports.length, 1); assert.ok(!r.s.includes('onerror')); assert.match(r.h['content-type'], /^application\/json/); assert.equal(r.h['x-content-type-options'], 'nosniff');
});
test('phone numbers, emails and plates are taken out of notes', async () => {
  await post({ note: 'Call (626) 555-0134 or a.b@c.com, plate 8ABC123, at 3:15 on Rt 66' });
  assert.equal(rows()[0].note, 'Call [removed] or [removed], plate [removed], at 3:15 on Rt 66');
});

test('the public only gets approved rows, and only place, rounded spot, kind and month', async () => {
  await post({ note: 'secret' }); await post({ kind: 'speeding' });
  assert.deepEqual((await get('?city=el-monte')).j, { open: true, reports: [] });   // nothing approved yet
  const [a, b] = rows(); fs.writeFileSync(FILE, JSON.stringify([{ ...a, approved: true, created_at: '2026-12-05T20:00:00Z' }, { ...b, approved: 'true' }]));
  const r = await get('?city=el-monte');
  assert.deepEqual(r.j.reports, [{ place: SPOT[0], lat: SPOT[1], lon: SPOT[2], kind: 'near-miss', month: 'Dec 2026' }]);
  for (const word of ['secret', 'ip_hash', 'after-school', 'weekday', 'school-kid', 'created_at', '2026-12-05']) assert.ok(!r.s.includes(word), word);
  assert.deepEqual((await get('?city=azusa')).j.reports, []); assert.deepEqual((await get()).j, { open: true, reports: [] });   // no list of everything
  assert.equal((await get('?city=el-monte&approved=eq.false')).j.reports.length, 1);
  for (const q of ['?city=', '?city=x', '?city=constructor', '?city=el-monte%26approved=eq.false']) assert.equal((await get(q)).status, 400);
});

test('the same report twice is saved once', async () => {
  const h = { 'x-forwarded-for': '10.9.9.9' };
  assert.equal((await post({}, h)).status, 201); const r = await post({ note: 'again' }, h); assert.equal(r.status, 409); assert.equal(r.j.error, 'duplicate');
  assert.equal((await post({ kind: 'speeding' }, h)).status, 201); assert.equal((await post()).status, 201);   // another kind, another neighbor
  assert.equal(rows().length, 3);
});
test('5 an hour per connection (IPv6 by /64), 120 an hour in all', async () => {
  const kinds = ['near-miss', 'speeding', 'signal', 'blocked-view', 'other'];
  for (const [i, kind] of kinds.entries()) assert.equal((await post({ kind }, { 'x-forwarded-for': `2600:1700:1:2::${i + 1}` })).status, 201);
  const r = await post({ time: 'night' }, { 'x-forwarded-for': '2600:1700:1:2:aaaa::9' }); assert.equal(r.status, 429); assert.equal(r.j.error, 'limit'); assert.equal(rows().length, 5);
  assert.equal((await post({}, { 'x-forwarded-for': '1.2.3.4, 10.0.7.7' })).status, 201);
  const one = rows()[0]; fs.writeFileSync(FILE, JSON.stringify(Array.from({ length: 120 }, (_, i) => ({ ...one, id: i, ip_hash: 'x' + i, created_at: new Date().toISOString() }))));
  assert.equal((await post()).status, 429);
});
test('connection codes go after a day, notes after 180 days, unapproved reports after a year', async () => {
  await post({ note: 'n' }); const one = rows()[0], ago = (d) => new Date(Date.now() - d * 86400e3).toISOString();
  fs.writeFileSync(FILE, JSON.stringify([{ ...one, id: 1, created_at: ago(2) }, { ...one, id: 2, created_at: ago(200) }, { ...one, id: 3, created_at: ago(400) }, { ...one, id: 4, created_at: ago(400), approved: true }]));
  await post(); const r = rows(); assert.deepEqual(r.map((x) => x.id), [1, 2, 4, 5]);
  assert.deepEqual(r.map((x) => [x.note, !!x.ip_hash]), [['n', false], [null, false], [null, false], [null, true]]);
});

test('only this site can post, only as a form, only a small one', async () => {
  assert.equal((await post({}, { origin: 'https://evil.example' })).status, 403); assert.equal((await post({}, { origin: 'null' })).status, 403); assert.equal((await post({}, { 'sec-fetch-site': 'cross-site' })).status, 403);
  assert.equal((await post({}, { 'content-type': 'application/json' })).status, 415); assert.equal((await post({ note: 'x'.repeat(9000) })).status, 413);
  assert.equal((await call('PUT', '')).status, 405); assert.deepEqual(rows(), []);
});

test('not set up: closed, and a post is told it was not saved', async () => {
  for (const missing of ['NEAR_MISS_DEV_FILE', 'NEAR_MISS_SALT']) {
    process.env.NEAR_MISS_DEV_FILE = FILE; process.env.NEAR_MISS_SALT = 's'; delete process.env[missing];
    const g = await get('?city=el-monte'); assert.equal(g.status, 200); assert.deepEqual(g.j, { open: false, reports: [] }); assert.equal(g.h['cache-control'], 'no-store');
    const r = await post(); assert.equal(r.status, 503); assert.deepEqual(r.j, { error: 'closed' });
  }
  assert.deepEqual(rows(), []);
});

// ---- the Supabase side, against a stand-in fetch ----
function fake(answer) {
  const seen = [], real = globalThis.fetch;
  process.env.SUPABASE_URL = 'https://example.supabase.co/'; process.env.SUPABASE_SECRET_KEY = 'sb_secret_test';
  globalThis.fetch = async (url, init) => { seen.push({ url, init }); const a = answer(url); return { ok: a.status < 300, status: a.status, json: async () => a.body }; };
  return { seen, off: () => { globalThis.fetch = real; } };
}
test('Supabase: calls the locked function with every value; the key stays in the header', async () => {
  const f = fake(() => ({ status: 200, body: 'ok' }));
  try {
    const r = await post({ note: 'hi' }); assert.equal(r.status, 201); assert.ok(!r.s.includes('sb_secret'));
    assert.equal(f.seen[0].url, 'https://example.supabase.co/rest/v1/rpc/submit_near_miss'); assert.equal(f.seen[0].init.headers.apikey, 'sb_secret_test');
    const sql = fs.readFileSync(new URL('../db/near_misses.sql', import.meta.url), 'utf8');
    const want = sql.match(/submit_near_miss\(([^)]+)\)\s*returns text/)[1].split(',').map((x) => x.trim().split(' ')[0]);
    assert.deepEqual(Object.keys(JSON.parse(f.seen[0].init.body)), want);     // same names, same order as the SQL
  } finally { f.off(); }
});
test('Supabase: limit, duplicate, down, or a surprise answer never looks saved', async () => {
  for (const [answer, status, error] of [[{ status: 200, body: 'limit' }, 429, 'limit'], [{ status: 200, body: 'duplicate' }, 409, 'duplicate'], [{ status: 500 }, 502, 'failed'], [{ status: 404 }, 502, 'failed'], [{ status: 200, body: null }, 502, 'failed']]) {
    const f = fake(() => answer); try { const r = await post(); assert.equal(r.status, status); assert.deepEqual(r.j, { error }); } finally { f.off(); }
  }
});
test('Supabase: down or table missing means closed; rows are filtered again on our side', async () => {
  let f = fake(() => ({ status: 404 })); try { assert.deepEqual((await get()).j, { open: false, reports: [] }); } finally { f.off(); }
  f = fake(() => ({ status: 200, body: [{ approved: false, city: 'el-monte', place: 'A & B', lat: '34.07', lon: '-118.03', kind: 'other', note: 'x', created_at: '2026-12-05T20:00:00Z' },
    { approved: true, city: 'el-monte', place: 'A & B', lat: '34.07', lon: '-118.03', kind: 'other', note: 'x', created_at: '2026-12-01T02:00:00Z' }] }));
  try {
    const r = await get('?city=el-monte'); assert.deepEqual(r.j.reports, [{ place: 'A & B', lat: 34.07, lon: -118.03, kind: 'other', month: 'Nov 2026' }]);   // Nov 30, 6 PM here
    assert.match(f.seen[0].url, /select=city,place,lat,lon,kind,created_at,approved&approved=eq\.true&city=eq\.el-monte&/);      // note and ip_hash are never even asked for
  } finally { f.off(); }
});
