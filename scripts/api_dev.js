// Run api/reviews.js locally (scripts/serve.py forwards /api/ here). Reviews go to cache/reviews_dev.json;
// set "approved": true on an entry there to see it on the page.
//   node scripts/api_dev.js [port]        default 8766
'use strict';
const http = require('http');
const path = require('path');

process.env.REVIEWS_DEV_FILE ||= path.join(__dirname, '..', 'cache', 'reviews_dev.json');
process.env.REVIEW_SALT ||= 'local-dev-only';
delete process.env.SUPABASE_URL;  // never write to the real database from a dev server
require('fs').mkdirSync(path.dirname(process.env.REVIEWS_DEV_FILE), { recursive: true });

const reviews = require('../api/reviews.js');
const port = Number(process.argv[2] || 8766);
http.createServer((req, res) => {
  if (req.url.split('?')[0].replace(/\/$/, '') === '/api/reviews') return reviews(req, res);
  res.statusCode = 404; res.end('Not found');
}).listen(port, '127.0.0.1', () => console.log(`api on http://127.0.0.1:${port} -> ${process.env.REVIEWS_DEV_FILE}`));
