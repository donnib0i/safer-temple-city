# Safer Temple City

Where and when people get hurt in crashes on Temple City, CA streets, built from UC Berkeley TIMS / SWITRS
injury-crash records (Jan 2015 – Jun 2026). The public site is written for two groups: families on the walk
home from school (weekdays 3–6 PM are the three busiest crash hours of the week) and older adults and the
people who look after them.

By Dante Fernandez. A personal project, not affiliated with the City of Temple City.

## What's here

```
site/          public website, built. Deploy this folder as-is (Vercel; headers in site/vercel.json)
  index.html     landing page
  map/           interactive crash map (one self-contained HTML file)
  zh-hant/ zh-hans/ vi/ es/   the same two pages in Traditional Chinese, Simplified Chinese,
                 Vietnamese and Spanish (language bar at the top left of the landing page)
site_src/      the words on the site, one file per language (edit these, then `make site`):
  landing/<lang>.html.j2     landing page (base.html.j2 = shared styles, header, language bar)
  map_panel/<lang>.html.j2   map side panel
  404.html
src/           pipeline, run in this order:
  load_data.py           clean the raw TIMS export
  validate.py            sanity checks and headline numbers
  intersections.py       OpenStreetMap intersections (455)
  match.py               match crashes to intersections (250 ft; reproduces TIMS's published top 3)
  features.py            schools, bus stops, senior sites, census
  analysis_ped_schools.py, sidewalks.py, volumes.py   reports
  audience.py            after-school / kids / 65+ numbers shared by the map and landing page
  i18n.py                languages: map popup/legend/button text, dates and hours, translated TIMS categories
  build_map.py           the crash map
  build_site.py          the website
  checks.py              41 pipeline checks
scripts/serve.py  local preview with production headers
data/          not committed. See data/README.md to download the TIMS files
outputs/       generated reports, not committed (some list police case numbers)
private/       drafts and notes, not committed
```

## Intersection Risk Score + Safety Reports (`/risk/`)

Every intersection gets a 0-100 score and a printable one-page report (crash history by year, who was hurt,
time of day, top causes, schools and bus stops nearby), plus corridor reports for collector and arterial streets.

- `src/risk_model.py`: negative binomial safety performance function on OSM road attributes + empirical Bayes
  (Highway Safety Manual method). Score = EB expected injury crashes per year, as a percentile within the city.
- `make risk`: out-of-time validation (fit 2015-21, test 2022-26) -> `docs/model_validation.md`.
  `make risk-all`: the same test for every city in `config/cities/` -> `docs/model_validation_all_cities.md`.
- `src/risk_report.py`: builds the static pages. `build_site.py` puts Temple City's in `site/risk/`.
  No scripts on these pages, so the CSP is unchanged. English only for now (TODO: translate `site_src/risk/`).
- `make reports`: report folders for every configured city in `outputs/reports/`. `make pitch`: one-page pitch
  PDF in `outputs/pitch/` (needs `reportlab`, not in requirements.txt).

### Run it for another California city

1. Get the city's crashes into the pipeline's processed format: a TIMS export (see `data/README.md`) or CHP CCRS
   (`make city-ccrs CITY="El Monte"` on the `safer-sgv` branch). You need the `crashes`, `crashes_matched`,
   `intersections`, `intersection_crash_counts` and `victims` parquet files.
2. Add `config/cities/<slug>.toml` (copy `temple-city.toml`; schools and bus stops are optional).
3. `.venv/bin/python src/risk_model.py validate --city <slug>`, then `.venv/bin/python src/risk_report.py --city <slug>`.

The 21 SGV configs point at `../safer-sgv-wt/data/cities/<slug>/processed` (the safer-sgv worktree on this Mac).

## Run it

```bash
make setup     # Python 3.11 virtualenv + pinned dependencies
make all       # data -> analysis -> map -> site -> checks
make serve     # http://127.0.0.1:8000, same headers as production
```

## Privacy and security

- No API keys or secrets are used. Every data source and the map tiles and fonts are keyless public endpoints.
- The public map shows each crash's month and hour only, never the exact date or police report number.
  `build_site.py` fails the build if a report number reaches the site.
- Row-level crash data, generated reports and private notes are kept out of git (see `.gitignore`).
- The site has no backend, forms or cookies. It ships a strict Content-Security-Policy: no scripts on the
  landing page; on the map, each inline script is pinned by SHA-256 hash, regenerated on every build.
- The senior care-home layer is not on the public map: most sites in that data are small board-and-care
  homes in private houses.

## How the numbers are made

Every number on the site is computed from the processed data at build time. The few sentences that
describe a pattern in words ("just over half") are guarded by assertions in `build_site.py`, so the
build fails if new data makes them untrue.

- Victim injury codes 5/6/7 are the newer codes (suspected serious, suspected minor, possible injury).
  KSI (killed or seriously injured) counts degree 1, 2 and 5.
- 16 cases appear in the parties/victims files but not the crash file, one of them a fatality: 14 people
  were killed, 13 of them on the map.
- "After school" = weekdays 3:00–5:59 PM, all year. Kids = 17 and under, older adults = 65+.

## Translations

English is the original. The Chinese, Vietnamese and Spanish text was written with AI help and each
translated page says so in its footer; have a native speaker read it before promoting those pages.
Numbers are filled in from the data in every language, and the build fails if a translation is
missing a number that the English page shows.

**Safer SGV** (`scripts/build_sgv_site.py`) keeps every sentence of its new pages in `site_src/sgv_i18n/en.json`. Each language is one
file next to it, and `GLOSSARY.md` there explains how to translate. The older corner and street reports are English only.

```bash
python scripts/sgv_i18n_check.py es               # check one translation (no name = all of them)
python scripts/build_sgv_site.py                  # builds every language whose file is complete, skips the rest
python scripts/build_sgv_site.py --pseudo         # adds a fake language to outputs/sgv-pseudo/: finds text that isn't in the catalogue
python scripts/compare_builds.py <old> <new>      # proves a change left the English pages alone
node scripts/mockup_checks/langs.mjs <url> <shots folder> es     # phone, keyboard, map cards, print, in a real browser
```

## Reviews

Visitors can leave a short note from the landing page (all five languages). Nothing appears on the
site until you approve it.

- `api/reviews.js`: Vercel serverless function. `POST` stores a note as **not approved** (spam trap field,
  3 per connection per hour, 120 per hour overall, 10–600 characters (5 in Chinese), same-site posts only), `GET` returns
  approved notes. The page shows them with `textContent`, so nothing a visitor types can run as code.
- `db/reviews.sql`: the table. Run it once in the Supabase SQL editor. Row level security is on with no
  policies, so only the server key can read or write.
- **Approve a note:** Supabase → Table editor → `reviews` → tick `approved`. Untick or delete to remove it.
- **Vercel environment variables** (never commit these): `SUPABASE_URL`, `SUPABASE_SECRET_KEY`,
  `REVIEW_SALT` (any long random string; IPs are stored only as salted hashes, for the rate limit).
- **Email alert (optional):** set `RESEND_API_KEY` and `REVIEW_NOTIFY_TO` and each stored note is also emailed
  to you as plain text. Without a verified domain in Resend, alerts only reach the email the Resend account was made
  with. A failed email never loses the note; it's in Supabase either way.
- **Local test:** `make api` in one terminal and `make serve` in another. Notes go to
  `cache/reviews_dev.json`; set `"approved": true` on one to see it on the page.

## Near-miss reports (Safer SGV only)

`/report/` on Safer SGV: drop a pin, pick what happened, no account. Same pattern as Reviews: `api/near-miss.js` + `db/near_misses.sql`,
nothing shown until approved in the Supabase table editor. Off by default (`config/near_miss.json`), and hidden in the browser whenever
storage isn't working. Setup, approving, deleting and what is stored: `docs/near_miss.md`.
