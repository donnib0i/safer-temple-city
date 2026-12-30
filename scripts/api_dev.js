// Run api/reviews.js and api/near-miss.js locally (scripts/serve.py forwards /api/ here). Reviews go to cache/reviews_dev.json;
// set "approved": true on an entry there to see it on the page.
//   node scripts/api_dev.js [port]        default 8766
'use strict';
const http = require('http');
const path = require('path');

process.env.REVIEWS_DEV_FILE ||= path.join(__dirname, '..', 'cache', 'reviews_dev.json');
process.env.REVIEW_SALT ||= 'local-dev-only';
process.env.NEAR_MISS_DEV_FILE ||= path.join(__dirname, '..', 'cache', 'near_miss_dev.json');  // same idea, for Safer SGV's /report/
process.env.NEAR_MISS_SALT ||= 'local-dev-only';
delete process.env.SUPABASE_URL;  // never write to the real database from a dev server
require('fs').mkdirSync(path.dirname(process.env.REVIEWS_DEV_FILE), { recursive: true });

const reviews = require('../api/reviews.js');
const nearMiss = require('../api/near-miss.js');
const port = Number(process.argv[2] || 8766);
http.createServer((req, res) => {
  if (req.url.split('?')[0].replace(/\/$/, '') === '/api/reviews') return reviews(req, res);
  if (req.url.split('?')[0].replace(/\/$/, '') === '/api/near-miss') return nearMiss(req, res);
  res.statusCode = 404; res.end('Not found');
}).listen(port, '127.0.0.1', () => console.log(`api on http://127.0.0.1:${port} -> ${process.env.REVIEWS_DEV_FILE}, ${process.env.NEAR_MISS_DEV_FILE}`));
