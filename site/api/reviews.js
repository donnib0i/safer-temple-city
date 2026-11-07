// Reviews for the landing page (Vercel serverless function, no dependencies).
//
//   POST /api/reviews   the landing page's form; stored as NOT approved, then 303 back to the page
//   GET  /api/reviews   approved reviews, newest first, as JSON
//
// Nothing is shown on the site until it is approved: Supabase table editor -> reviews -> tick "approved".
// Stored per note: text, name, role, language, and a salted hash of the sender's connection (erased after a day,
// only used for the hourly limit). The landing page tells visitors this.
// Env (Vercel project settings, never in the repo):
//   SUPABASE_URL          https://<project>.supabase.co
//   SUPABASE_SECRET_KEY   server-only key (sb_secret_... or the legacy service_role key)
//   REVIEW_SALT           any long random string
// Optional, an email for each stored note (sent through Resend; if unset or failing, the note is still saved):
//   RESEND_API_KEY        re_...
//   REVIEW_NOTIFY_TO      where the alert goes
//   REVIEW_NOTIFY_FROM    sender; defaults to Resend's test sender, which only delivers to the Resend account's own email
// Local dev without Supabase: REVIEWS_DEV_FILE=cache/reviews_dev.json (see scripts/api_dev.js).
'use strict';
const crypto = require('crypto');
const net = require('net');
const fs = require('fs');

const LANGS = { en: '', 'zh-hant': 'zh-hant/', 'zh-hans': 'zh-hans/', vi: 'vi/', es: 'es/' };
const ROLES = new Set(['parent', 'caregiver', 'older-adult', 'neighbor', 'other']);
const MIN_TEXT = { default: 10, 'zh-hant': 5, 'zh-hans': 5 }, MIN_LETTERS = { default: 5, 'zh-hant': 3, 'zh-hans': 3 };
const MAX_TEXT = 600, MAX_NAME = 40, MAX_BODY = 8192;
const MAX_LINES = 10, MAX_MARKS = 3;     // so one note can't deface the page
const PER_IP_HOUR = 3, ALL_HOUR = 120;   // per connection, and for everyone together

const has = (obj, key) => typeof key === 'string' && Object.prototype.hasOwnProperty.call(obj, key);

// Strip control, invisible and direction-changing characters (but keep the joiners and selectors that hold emoji
// together); cap stacked accents, line count and length. Input is cut first so the work stays linear and small.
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
const letters = (s) => (s.match(/[\p{L}\p{N}]/gu) || []).length;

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

function supabase(url, key) {
  const headers = { apikey: key, 'Content-Type': 'application/json' };
  if (key.startsWith('eyJ')) headers.Authorization = `Bearer ${key}`;  // legacy service_role JWT
  const rest = async (path, init = {}) => {
    const r = await fetch(`${url}/rest/v1/${path}`, { ...init, headers: { ...headers, ...(init.headers || {}) } });
    if (!r.ok) throw new Error(`supabase ${r.status}`);
    return r;
  };
  return {
    approved: async () => (await rest('reviews?select=name,role,text,lang,approved&approved=eq.true&order=created_at.desc&limit=50')).json(),
    // Limit check + insert run in one locked transaction in Postgres (db/reviews.sql), so parallel posts can't race it.
    submit: async (row) => (await rest('rpc/submit_review', { method: 'POST', body: JSON.stringify({
      p_name: row.name, p_role: row.role, p_text: row.text, p_lang: row.lang, p_ip_hash: row.ip_hash,
      p_per_ip: PER_IP_HOUR, p_all: ALL_HOUR }) })).json(),
  };
}

function devFile(path) {
  const load = () => { try { const rows = JSON.parse(fs.readFileSync(path, 'utf8')); return Array.isArray(rows) ? rows : []; } catch (e) { return []; } };
  return {
    approved: async () => load().filter((r) => r && r.approved === true)  // (hash erasure: see submit; prod uses pg_cron)
      .sort((a, b) => (String(a.created_at) < String(b.created_at) ? 1 : -1)).slice(0, 50),
    submit: async (row) => {  // same rules as submit_review() in db/reviews.sql (synchronous, so no race)
      const rows = load(), now = Date.now();
      const hourAgo = new Date(now - 3600e3).toISOString(), dayAgo = new Date(now - 86400e3).toISOString();
      for (const r of rows) if (r.ip_hash && r.created_at < dayAgo) r.ip_hash = null;
      const recent = rows.filter((r) => r.created_at > hourAgo);
      if (recent.filter((r) => r.ip_hash === row.ip_hash).length >= PER_IP_HOUR || recent.length >= ALL_HOUR) return 'limit';
      rows.push({ id: rows.length + 1, created_at: new Date(now).toISOString(), approved: false, ...row, name: row.name || null });
      fs.writeFileSync(path, JSON.stringify(rows, null, 2));
      return 'ok';
    },
  };
}

function store() {
  const url = process.env.SUPABASE_URL, key = process.env.SUPABASE_SECRET_KEY;
  if (url && key) return supabase(url.replace(/\/+$/, ''), key);
  if (process.env.REVIEWS_DEV_FILE) return devFile(process.env.REVIEWS_DEV_FILE);
  return null;
}

// Plain-text email, so nothing a visitor types is rendered as HTML. Waits at most 4 s (the function has 10).
async function notify(row) {
  const key = process.env.RESEND_API_KEY, to = process.env.REVIEW_NOTIFY_TO;
  if (!key || !to) return;
  const ref = (String(process.env.SUPABASE_URL || '').match(/^https:\/\/([a-z0-9]+)\.supabase\.co/) || [])[1];
  const text = [row.text, '', `Name: ${row.name || '(none)'}`, `Role: ${row.role}`, `Language: ${row.lang}`, '',
    'Not on the site until you tick "approved":',
    ref ? `https://supabase.com/dashboard/project/${ref}/editor` : 'Supabase -> Table editor -> reviews'].join('\n');
  try {
    const r = await fetch('https://api.resend.com/emails', {
      method: 'POST', signal: AbortSignal.timeout(4000),
      headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({ from: process.env.REVIEW_NOTIFY_FROM || 'Safer Temple City <onboarding@resend.dev>',
                             to: [to], subject: `New note on Safer Temple City (${row.role}, ${row.lang})`, text }),
    });
    if (!r.ok) console.error('reviews notify', r.status, (await r.text()).slice(0, 200));
  } catch (e) {
    console.error('reviews notify', e.message);
  }
}

function send(res, status, type, body, extra = {}) {
  res.statusCode = status;
  res.setHeader('Content-Type', type);
  res.setHeader('X-Content-Type-Options', 'nosniff');
  for (const [k, v] of Object.entries(extra)) res.setHeader(k, v);
  res.end(body);
}

// What the page gets: only published notes with sane fields, whatever is in the store.
function publicRows(rows) {
  if (!Array.isArray(rows)) return [];
  return rows.filter((r) => r && r.approved === true && typeof r.text === 'string' && r.text).map((r) => ({
    name: typeof r.name === 'string' ? r.name : '',
    role: ROLES.has(r.role) ? r.role : 'other',
    text: r.text,
    lang: has(LANGS, r.lang) ? r.lang : 'en',
  }));
}

module.exports = async function handler(req, res) {
  const db = store();

  if (req.method === 'GET' || req.method === 'HEAD') {
    try {
      const out = publicRows(db ? await db.approved() : []);
      send(res, 200, 'application/json; charset=utf-8', req.method === 'HEAD' ? undefined : JSON.stringify(out),
           { 'Cache-Control': 'public, max-age=0, s-maxage=60, stale-while-revalidate=60' });  // un-approving shows within ~2 min
    } catch (e) {
      console.error('reviews GET', e.message);
      send(res, 502, 'application/json; charset=utf-8', '[]', { 'Cache-Control': 'no-store' });
    }
    return;
  }
  if (req.method !== 'POST') {
    send(res, 405, 'text/plain; charset=utf-8', 'Method not allowed', { Allow: 'GET, HEAD, POST' });
    return;
  }

  // Only the site's own form may post here.
  const host = req.headers.host || '';
  const proto = String(req.headers['x-forwarded-proto'] || 'http').split(',')[0].trim();
  const origin = req.headers.origin, site = req.headers['sec-fetch-site'];
  let sameOrigin = site === undefined || site === 'same-origin' || site === 'none';
  if (origin !== undefined) sameOrigin = sameOrigin && origin === `${proto}://${host}`;  // also rejects "null"
  if (!sameOrigin) { send(res, 403, 'text/plain; charset=utf-8', 'Forbidden'); return; }
  if (String(req.headers['content-type'] || '').split(';')[0].trim().toLowerCase() !== 'application/x-www-form-urlencoded') {
    send(res, 415, 'text/plain; charset=utf-8', 'Unsupported form encoding'); return;
  }

  if (Number(req.headers['content-length'] || 0) > MAX_BODY) { send(res, 413, 'text/plain; charset=utf-8', 'Too large'); return; }
  let form;
  try { form = await readForm(req); } catch (e) { send(res, 413, 'text/plain; charset=utf-8', 'Too large'); return; }
  const lang = has(LANGS, form.lang) ? form.lang : 'en';
  const back = (status) => send(res, 303, 'text/plain; charset=utf-8', '', { Location: `/${LANGS[lang]}#review-${status}`, 'Cache-Control': 'no-store' });

  if (form.website) { back('thanks'); return; }  // hidden trap field: bots fill it, people can't see it
  const text = clean(form.text, MAX_TEXT);
  const minText = MIN_TEXT[lang] || MIN_TEXT.default, minLetters = MIN_LETTERS[lang] || MIN_LETTERS.default;
  if (Array.from(text).length < minText || letters(text) < minLetters) { back('error'); return; }
  let name = clean(form.name, MAX_NAME, 1).replace(/\s+/g, ' ');
  if (!letters(name)) name = '';
  const role = ROLES.has(form.role) ? form.role : 'other';

  const salt = process.env.REVIEW_SALT;
  if (!db || !salt) { console.error('reviews: storage or REVIEW_SALT not configured'); back('error'); return; }
  const ipHash = crypto.createHash('sha256').update(`${salt}:${ipKey(clientIp(req))}`).digest('hex');
  try {
    const row = { name, role, text, lang };
    const ok = await db.submit({ ...row, ip_hash: ipHash }) === 'ok';
    if (ok) await notify(row);
    back(ok ? 'thanks' : 'limit');
  } catch (e) {
    console.error('reviews POST', e.message);
    back('error');
  }
};
