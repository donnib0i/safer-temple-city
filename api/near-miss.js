// "Report a near-miss" for Safer SGV (Vercel serverless function, no dependencies). Same pattern as reviews.js.
//
//   GET  /api/near-miss              {"open": true|false}: is storage working? The form and buttons stay hidden unless it is
//   GET  /api/near-miss?city=<slug>  the same + that city's APPROVED reports: corner, kind, month. Nothing else, ever.
//   POST /api/near-miss              one report, stored as NOT approved. Always answers what really happened.
//
// Nothing is shown until it is approved: Supabase table editor -> near_misses -> tick "approved".
// The exact pin is never stored: it becomes the nearest corner here, before anything is saved (see place()).
// Setup, approving, deleting, what is kept and for how long: docs/near_miss.md.
// Env (Vercel project settings, never in the repo):
//   SUPABASE_URL          https://<project>.supabase.co
//   SUPABASE_SECRET_KEY   server-only key (sb_secret_... or the legacy service_role key)
//   NEAR_MISS_SALT        any long random string
// Local dev without Supabase: NEAR_MISS_DEV_FILE=cache/near_miss_dev.json (see scripts/api_dev.js).
'use strict';
const crypto = require('crypto');
const net = require('net');
const fs = require('fs');
const CITIES = require('./_near-miss-places.json');  // city lines + named corners, scripts/near_miss_places.py

const KINDS = new Set(['near-miss', 'speeding', 'signal', 'blocked-view', 'other']);
const WHO = ['walking', 'biking', 'driving', 'school-kid'];
const TIMES = new Set(['morning', 'midday', 'after-school', 'evening', 'night', 'any']);
const DAYS = new Set(['weekday', 'weekend', 'any']);
const MAX_NOTE = 300, MAX_BODY = 8192;
const PER_IP_HOUR = 5, ALL_HOUR = 120;   // per connection, and for everyone together
const AT_CORNER_M = 120;   // this close: the report goes to the corner
const NEAR_M = 500;        // up to here: a point rounded to about 100 m. Further than this from any corner isn't a street
const EDGE_M = 40;         // a pin on the far curb of a street that is the city line still counts
const NOTE_DAYS = 180, UNAPPROVED_DAYS = 365;   // same as db/near_misses.sql

const has = (obj, key) => typeof key === 'string' && Object.prototype.hasOwnProperty.call(obj, key);

// ---- the next four helpers are the same code as in reviews.js; tests/test_near_miss.py fails if they drift apart ----
const MAX_LINES = 10, MAX_MARKS = 3;
const EMOJI_GLUE = /[\u200D\uFE0E\uFE0F\u{E0020}-\u{E007F}]/u;
function clean(value, max, maxLines = MAX_LINES) {
  let s = String(value == null ? '' : value).slice(0, max * 4 + 64).replace(/\p{Cs}/gu, '').normalize('NFC')  // drop lone surrogates
    .replace(/\r\n?/g, '\n')
    .replace(/[\u0000-\u0009\u000B-\u001F\u007F-\u009F\u061C\u2028\u2029\u2800\u3164\uFFA0]/g, '')
    .replace(/[\p{Default_Ignorable_Code_Point}\p{Cf}]/gu, (c) => (EMOJI_GLUE.test(c) ? c : ''))  // invisible/format chars
    .replace(/\p{Co}/gu, '')  // private-use code points (not unassigned: an older Node's Unicode table would eat new emoji)
    .replace(/(?<!\p{Extended_Pictographic}[\u{1F3FB}-\u{1F3FF}]?[\uFE0E\uFE0F]?)\u200D|\u200D(?!\p{Extended_Pictographic})/gu, '')  // ZWJ only inside emoji
    .replace(/(?<![\p{Extended_Pictographic}#*0-9])[\uFE0E\uFE0F]/gu, '')                                       // selectors only after emoji/keycaps
    // tag letters only inside the three subdivision flags that exist (England, Scotland, Wales); no hidden text
    .replace(/\u{1F3F4}\u{E0067}\u{E0062}(?:\u{E0065}\u{E006E}\u{E0067}|\u{E0073}\u{E0063}\u{E0074}|\u{E0077}\u{E006C}\u{E0073})\u{E007F}|[\u{E0020}-\u{E007F}]/gu,
             (m) => (m.length > 2 ? m : ''))
    .replace(new RegExp(`(\\p{M}{${MAX_MARKS}})\\p{M}+`, 'gu'), '$1');
  let lines = s.split('\n').map((l) => l.trimEnd());
  s = lines.join('\n').replace(/\n{3,}/g, '\n\n').trim();
  lines = s.split('\n');
  if (lines.length > maxLines) s = lines.slice(0, maxLines - 1).join('\n') + '\n' + lines.slice(maxLines - 1).join(' ');
  return Array.from(s).slice(0, max).join('').replace(/\p{Cs}/gu, '').trim();  // no half emoji at the cut
}

// The sender's address for the rate limit, taken only from a hop the client can't write:
// Vercel's own header, else the entry the nearest proxy appended (rightmost X-Forwarded-For), else the socket.
// Anything that isn't a valid IP literal is ignored.
function clientIp(req) {
  const xff = String(req.headers['x-forwarded-for'] || '').split(',').map((x) => x.trim()).filter(Boolean);
  const candidates = [String(req.headers['x-vercel-forwarded-for'] || '').split(',')[0], xff[xff.length - 1],
                      req.socket && req.socket.remoteAddress];
  for (const c of candidates) {
    const ip = String(c || '').trim().replace(/^\[|\](:\d+)?$/g, '').split('%')[0];
    if (net.isIP(ip)) return ip;
  }
  return 'unknown';
}

// IPv6 users usually get a whole /64, so rate-limit by that rather than by single address.
function ipKey(ip) {
  ip = ip.replace(/^::ffff:(?=\d+\.\d+\.\d+\.\d+$)/i, '');
  if (!ip.includes(':')) return ip;
  const [head, tail = ''] = ip.toLowerCase().split('%')[0].split('::');
  const h = head ? head.split(':') : [], t = tail ? tail.split(':') : [];
  const full = h.concat(Array(Math.max(0, 8 - h.length - t.length)).fill('0'), t);
  return full.slice(0, 4).map((x) => x.replace(/^0+(?=.)/, '')).join(':') + '::/64';
}

async function readForm(req) {
  let body;
  try { body = req.body; } catch (e) { body = undefined; }  // Vercel parses lazily and may throw
  if (body && typeof body === 'object' && !Buffer.isBuffer(body)) {  // pre-parsed: still enforce the size cap
    if (Object.values(body).reduce((n, v) => n + String(v).length, 0) > MAX_BODY) throw new Error('body too large');
    return body;
  }
  let raw = Buffer.isBuffer(body) ? body.toString('utf8') : (typeof body === 'string' ? body : null);
  if (raw == null) {
    raw = await new Promise((resolve, reject) => {
      let data = '', over = false;
      req.setEncoding('utf8');
      req.on('data', (chunk) => { if (!over) { data += chunk; over = data.length > MAX_BODY; } });  // keep draining so we can reply
      req.on('end', () => (over ? reject(new Error('body too large')) : resolve(data)));
      req.on('error', reject);
    });
  }
  if (raw.length > MAX_BODY) throw new Error('body too large');
  return Object.fromEntries(new URLSearchParams(raw));
}

function send(res, status, type, body, extra = {}) {
  res.statusCode = status;
  res.setHeader('Content-Type', type);
  res.setHeader('X-Content-Type-Options', 'nosniff');
  for (const [k, v] of Object.entries(extra)) res.setHeader(k, v);
  res.end(body);
}
// ---- end of shared helpers ----

// People were told not to; take out what a pattern can recognise anyway: emails, phone numbers, California plates.
const redact = (s) => s
  .replace(/[^\s@<>]+@[^\s@<>]+\.[a-z]{2,}/gi, '[removed]')
  .replace(/(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)/g, '[removed]')
  .replace(/\b\d[\s-]?[a-z]{3}[\s-]?\d{3}\b/gi, '[removed]');

const metres = (a, b, c, d) => Math.hypot((a - c) * 111200, (b - d) * 111200 * Math.cos(a * Math.PI / 180));
function inside(lat, lon, rings) {
  let hit = false;
  for (const b of rings) for (let i = 0, j = b.length - 2; i < b.length; j = i, i += 2) {
    if ((b[i + 1] > lat) !== (b[j + 1] > lat) && lon < (b[j] - b[i]) * (lat - b[i + 1]) / (b[j + 1] - b[i + 1]) + b[i]) hit = !hit;
  }
  return hit;
}
function nearest(lat, lon, only) {
  let best = null, dist = Infinity;
  for (const slug of only ? [only] : Object.keys(CITIES)) for (const c of CITIES[slug].corners) {
    if (Math.abs(c[1] - lat) > 0.01) continue;
    const m = metres(lat, lon, c[1], c[2]);
    if (m < dist) { dist = m; best = { slug, name: c[0], lat: c[1], lon: c[2] }; }
  }
  return best && { ...best, m: dist };
}

// A pin -> what we're willing to know about it: the corner, or a rounded spot near one. Never the pin itself, so a
// pin dropped on somebody's house is a corner by the time it's saved.
function place(lat, lon) {
  let city = Object.keys(CITIES).find((s) => inside(lat, lon, CITIES[s].boundary));
  const near = nearest(lat, lon, city);
  if (!city) { if (!near || near.m > EDGE_M) return { error: 'outside' }; city = near.slug; }
  if (!near || near.m > NEAR_M) return { error: 'no-street' };
  if (near.m <= AT_CORNER_M) return { city, place: near.name, lat: near.lat, lon: near.lon };
  return { city, place: `Near ${near.name}`, lat: Math.round(lat * 1000) / 1000, lon: Math.round(lon * 1000) / 1000 };
}

// The form -> a row, or the reason it can't be one.
function check(form) {
  const num = (v) => (/^-?\d{1,3}(\.\d{1,15})?$/.test(String(v)) ? Number(v) : NaN);
  const lat = num(form.lat), lon = num(form.lon);
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return { error: 'no-pin' };
  if (!KINDS.has(form.kind)) return { error: 'kind' };
  if (!TIMES.has(form.time) || !DAYS.has(form.day)) return { error: 'when' };
  const picked = String(form.who || '').split(',').filter(Boolean);
  if (picked.length > WHO.length || picked.some((w) => !WHO.includes(w))) return { error: 'who' };
  const raw = String(form.note || '').replace(/\r\n?/g, '\n');
  if (Array.from(raw).length > MAX_NOTE) return { error: 'note-long' };   // say so; don't cut off what they wrote
  const at = place(lat, lon);
  if (at.error) return at;
  return { row: { ...at, kind: form.kind, who: WHO.filter((w) => picked.includes(w)), time_of_day: form.time, day_type: form.day,
                  note: redact(clean(raw, MAX_NOTE)).slice(0, MAX_NOTE + 100) || null } };
}

function supabase(url, key) {
  const headers = { apikey: key, 'Content-Type': 'application/json' };
  if (key.startsWith('eyJ')) headers.Authorization = `Bearer ${key}`;  // legacy service_role JWT
  const rest = async (path, init = {}) => {
    const r = await fetch(`${url}/rest/v1/${path}`, { ...init, signal: AbortSignal.timeout(8000), headers });
    if (!r.ok) throw new Error(`supabase ${r.status}`);
    return r.json();
  };
  return {
    approved: (city) => rest('near_misses?select=city,place,lat,lon,kind,created_at,approved&approved=eq.true' +
      (city ? `&city=eq.${city}&order=created_at.desc&limit=500` : '&limit=1')),
    // Limit check, duplicate check + insert run in one locked transaction in Postgres (db/near_misses.sql).
    submit: (row) => rest('rpc/submit_near_miss', { method: 'POST', body: JSON.stringify({
      p_city: row.city, p_place: row.place, p_lat: row.lat, p_lon: row.lon, p_kind: row.kind, p_who: row.who,
      p_time_of_day: row.time_of_day, p_day_type: row.day_type, p_note: row.note, p_ip_hash: row.ip_hash,
      p_per_ip: PER_IP_HOUR, p_all: ALL_HOUR }) }),
  };
}

function devFile(path) {
  const load = () => (fs.existsSync(path) ? JSON.parse(fs.readFileSync(path, 'utf8')) : []);
  const same = (a, b) => ['ip_hash', 'city', 'place', 'kind', 'time_of_day', 'day_type'].every((k) => a[k] === b[k]) && String(a.who) === String(b.who);
  return {
    approved: async (city) => load().filter((r) => r.approved === true && (!city || r.city === city))
      .sort((a, b) => (a.created_at < b.created_at ? 1 : -1)).slice(0, city ? 500 : 1),
    submit: async (row) => {  // same rules as submit_near_miss() in db/near_misses.sql (synchronous, so no race)
      const ago = (ms) => new Date(Date.now() - ms).toISOString(), day = 86400e3;
      const rows = load().filter((r) => r.approved === true || r.created_at > ago(UNAPPROVED_DAYS * day));
      for (const r of rows) {
        if (r.created_at < ago(day)) r.ip_hash = null;
        if (r.created_at < ago(NOTE_DAYS * day)) r.note = null;
      }
      if (rows.some((r) => same(r, row))) return 'duplicate';
      const recent = rows.filter((r) => r.created_at > ago(3600e3));
      if (recent.filter((r) => r.ip_hash === row.ip_hash).length >= PER_IP_HOUR || recent.length >= ALL_HOUR) return 'limit';
      rows.push({ id: Math.max(0, ...rows.map((r) => r.id)) + 1, created_at: ago(0), approved: false, ...row });
      fs.writeFileSync(path, JSON.stringify(rows, null, 2));
      return 'ok';
    },
  };
}

function store() {
  const url = process.env.SUPABASE_URL, key = process.env.SUPABASE_SECRET_KEY;
  if (!process.env.NEAR_MISS_SALT) return null;
  if (url && key) return supabase(url.replace(/\/+$/, ''), key);
  if (process.env.NEAR_MISS_DEV_FILE) return devFile(process.env.NEAR_MISS_DEV_FILE);
  return null;
}

// What the public gets: approved rows, these fields, whatever else is in the store. Month only, no note, no time of day.
function publicRows(rows, city) {
  return rows.filter((r) => r && r.approved === true && r.city === city && KINDS.has(r.kind) && typeof r.place === 'string')
    .map((r) => ({ place: r.place, lat: Number(r.lat), lon: Number(r.lon), kind: r.kind,
                   month: new Date(r.created_at).toLocaleDateString('en-US', { month: 'short', year: 'numeric', timeZone: 'America/Los_Angeles' }) }));
}

const JSON_TYPE = 'application/json; charset=utf-8';

module.exports = async function handler(req, res) {
  const say = (status, body, cache = 'no-store') => send(res, status, JSON_TYPE, req.method === 'HEAD' ? undefined : JSON.stringify(body),
    { 'Cache-Control': cache });
  const db = store();

  if (req.method === 'GET' || req.method === 'HEAD') {
    const city = new URL(req.url, 'http://x').searchParams.get('city');
    if (city !== null && !has(CITIES, city)) { say(400, { open: false, reports: [] }); return; }
    if (!db) { say(200, { open: false, reports: [] }); return; }
    try {
      const rows = await db.approved(city);   // also proves the table is there, so "open" is never a guess
      say(200, { open: true, reports: city ? publicRows(rows, city) : [] }, 'public, max-age=0, s-maxage=60, stale-while-revalidate=60');
    } catch (e) {
      console.error('near-miss GET', e.message);
      say(200, { open: false, reports: [] });   // 200: storage being down hides the form, it isn't the page's error
    }
    return;
  }
  if (req.method !== 'POST') { send(res, 405, 'text/plain; charset=utf-8', 'Method not allowed', { Allow: 'GET, HEAD, POST' }); return; }

  // Only the site's own form may post here (same checks as reviews.js).
  const host = req.headers.host || '';
  const proto = String(req.headers['x-forwarded-proto'] || 'http').split(',')[0].trim();
  const origin = req.headers.origin, site = req.headers['sec-fetch-site'];
  let sameOrigin = site === undefined || site === 'same-origin' || site === 'none';
  if (origin !== undefined) sameOrigin = sameOrigin && origin === `${proto}://${host}`;  // also rejects "null"
  if (!sameOrigin) { say(403, { error: 'forbidden' }); return; }
  if (String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase() !== 'application/x-www-form-urlencoded') {
    say(415, { error: 'encoding' }); return;
  }
  if (Number(req.headers['content-length'] || 0) > MAX_BODY) { say(413, { error: 'note-long' }); return; }
  let form;
  try { form = await readForm(req); } catch (e) { say(413, { error: 'note-long' }); return; }

  // Trap field: people can't see it. If a browser's autofill ever fills it for a real person, they must not be thanked
  // for a report that wasn't saved, so this is an error, not a fake success.
  if (form.website) { say(400, { error: 'failed' }); return; }
  const { row, error } = check(form);
  if (error) { say(400, { error }); return; }
  if (!db) { console.error('near-miss: storage or NEAR_MISS_SALT not configured'); say(503, { error: 'closed' }); return; }
  const ip_hash = crypto.createHash('sha256').update(`${process.env.NEAR_MISS_SALT}:${ipKey(clientIp(req))}`).digest('hex');
  try {
    const got = await db.submit({ ...row, ip_hash });
    if (got === 'ok') say(201, { saved: true, city: row.city, place: row.place });
    else if (got === 'duplicate') say(409, { error: 'duplicate' });
    else if (got === 'limit') say(429, { error: 'limit' });
    else throw new Error(`unexpected answer ${JSON.stringify(got)}`);
  } catch (e) {
    console.error('near-miss POST', e.message);
    say(502, { error: 'failed' });
  }
};
module.exports.place = place;
