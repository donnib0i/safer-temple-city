# Safer Temple City: progress

Live: https://www.safer-temple-city.com (Vercel, static site in `site/` + `api/reviews.js`)
Live: https://safer-sgv.vercel.app (Safer SGV, separate Vercel project, built by `scripts/build_sgv_site.py`)



## Dec 31 2026 (PC): five languages + scoring fix, LIVE (branch `sgv-languages`) - START HERE
### Done
- [x] Scoring bug: 100 corners in 15 cities touch a freeway ramp and were scored like home streets. They now use their biggest city street
      (`city_street_class` in `src/risk_model.py`). 20 cities rebuilt: same crash counts, same #1 corners, AUC still beats a plain count in 18 of 20.
- [x] Wording: "hurt or killed", how a corner's own record is weighed, slogans and "need fixing first" gone. Temple City's pages fixed by hand (raw data is on the Mac).
- [x] es, vi, zh-hant, zh-hans: 393 strings each, checker clean, match the final English. Agency names are in `GLOSSARY.md`.
- [x] The build hung on Chinese pages (regex backtracking in `finish_page()`); fixed, with a test.
- [x] Checks: 156 tests; `langs.mjs` ok in all four; 180 school handouts fit one page (`onepage.mjs`); 22 filming scripts, 0 problems.
      Build: 3,249 pages, 88.1 of 100 MB, 0 broken links.
- [x] `docs/scoring_method.md`: the method and 15 hard questions. `docs/how_the_score_works_draft.md`: public page text, not wired in.
- [x] Deployed Dec 31 to safer-sgv.vercel.app. Roll back to before all this: `vercel rollback https://safer-ndoznvfad-donnys-projects-67cc244e.vercel.app --scope donnys-projects-67cc244e`
- [x] The first deploy had lost "Schools within 1/4 mile" on ~1,000 corner reports: they were rebuilt on the PC, which has no `reference/schools.geojson`.
      Put back from git (24 corners without a usable old list use `data/local/schools.json`). The build now stops if a report says "School layer not available".
      **Rebuilding site/sgv on the PC will drop it again: rebuild on the Mac, or copy the reference folders over first.**
- [x] Mouse wheel zooms the crash maps (it only worked full screen before). At the whole-city view, scrolling down moves the page. Test: `mockup_checks/wheel.mjs`. Deployed Dec 31. Undo only this: `vercel rollback https://safer-dni6ltx08-donnys-projects-67cc244e.vercel.app --scope donnys-projects-67cc244e`
### Next
2. One native speaker per language reads home, one city and one school page.
3. Scoring changes still open, ranked in `docs/scoring_method.md`: rank range next to the score, freeze today's scores, traffic volume, severity list.
### Blockers / Dante decides
- safer-temple-city.com gets these fixes only when this is merged to main.
- Temple City itself wasn't rescored: run `src/risk_model.py` on the Mac to see if any corner there touches a freeway ramp.

## Dec 30 2026 (PC, night): Safer SGV in five languages, stage 1 (branch `sgv-languages`, not deployed, not merged)
Everything is ready for translators. No translation is written yet, so the site still builds in English only.

### Done
- [x] Every sentence on the new pages (home, 21 cities, schools, commutes: 365 pages) comes from `site_src/sgv_i18n/en.json`, 393 strings.
- [x] Language bar, hreflang, sitemap, dates and numbers per language, Vietnamese and Chinese fonts from the phone itself.
- [x] Checker (`scripts/sgv_i18n_check.py`), `GLOSSARY.md`, tests, a fake language for testing. An unfinished language is skipped by the build.
- [x] English pages unchanged, proved with `scripts/compare_builds.py`.
- [x] Size with all four: about 89 MB. Vercel Hobby allows 100 MB per CLI upload, and the build stops above that. To fit, multi-language
      builds share one style file per page type, and translated school pages share the map drawings (`/assets/maps/`).
### Next
1. Fill in `es.json`, `vi.json`, `zh-hant.json`, `zh-hans.json` (rules in `GLOSSARY.md`), one person or agent per file.
2. Full build, then `node scripts/mockup_checks/langs.mjs <url> <shots> es vi zh-hant zh-hans`. A native speaker reads each language.
### Blockers / Dante decides
- Still English, and labelled so: about 1,400 corner and street reports, ranked corners, compare. Share images are English in every language.
- No room for a sixth language or many more pages under 100 MB without another diet.
- Needs Dante's OK to deploy.

## Dec 30 2026 (PC, late): visitor counting (branch `sgv-analytics`, not deployed, not merged)
### Done
- [x] Cause, two halves: Web Analytics was never enabled on the `safer-sgv` Vercel project (script address = 404), and the redesign's
      shared template had no script tag, so 365 of 1,769 pages (home, cities, schools, commutes) couldn't count even with it on.
- [x] Tag added in `site_src/sgv_city/_base.html.j2`. The build now fails if any page has no counting script, or two.
### Next
1. Dante: Vercel -> `safer-sgv` -> Analytics -> Enable. Do this BEFORE the deploy: the script address only appears on the next one.
2. Build, link and deploy (steps in the Dec 28 entry), then `python scripts/check_visits_live.py`. It fails until both halves are live.
### Blockers
- Needs Dante's OK to deploy.

## Dec 30 2026 (PC): Irwindale settled, everything combined on `sgv-launch` (nothing live changed)
### Done
- [x] Dante said yes: 34 crashes at Arrow Hwy & Live Oak Ave that don't say which of the two crossings count as location unknown
      (750 total unchanged, 521 mapped, 229 not). New #1: Arrow Hwy & Irwindale Ave, 29 crashes. The page says both Live Oak ends could rank higher.
      Fix is `scripts/patches/ccrs-two-crossings.patch` (applied by `sgv_city_data.sh`); `scripts/sgv_city_reports.py <city>` rebuilds one city's reports.
- [x] Temple City has the new map page. Design, schools, commutes, near-miss (off) and Irwindale build together: 1,769 pages, 0 broken links, 115 tests pass.
### Next
1. [x] LIVE Dec 30 at https://safer-sgv.vercel.app (Dante's go). 300 sampled pages identical to the build, 20 URLs + live browser checks ok.
   Roll back: `vercel rollback https://safer-a56v2lg61-donnys-projects-67cc244e.vercel.app --scope donnys-projects-67cc244e`
   Dec 30, later: 1,401 older pages (corner + street reports, ranked corners, compare, 404) restyled to match (`scripts/old_pages_skin.py`) and live.
   Phone check: `node scripts/mockup_checks/mobile.mjs <shots> https://safer-sgv.vercel.app 320,390`. Print layout unchanged. Not tested on a real iPhone.
   Undo only the restyle: `vercel rollback https://safer-fc6v3fjea-donnys-projects-67cc244e.vercel.app --scope donnys-projects-67cc244e`
   Still old: safer-temple-city.com/sgv/irwindale/ (updates only when this branch is merged to main).
2. Same guess, smaller, if these cities are ever re-run: Alhambra (Huntington & Main, 4 crashes), La Puente (Francisquito & Hacienda, 3).
### Blockers
- Old Irwindale notes below (HOLD, 35 crashes at the west end) are out of date.

## Safer SGV launch branch (branch `sgv-launch`, Dec 30 2026, PC) - START HERE
City maps, schools, commutes and the near-miss form in one build, and Temple City has the same page as the other 20. Not deployed, not merged.

- Build everything: `../safer-temple-city/.venv/Scripts/python.exe -X utf8 scripts/build_sgv_site.py` (about 2 minutes)
- Look at it: `../safer-temple-city/.venv/Scripts/python.exe scripts/serve.py 8123 site-sgv` -> http://127.0.0.1:8123
- Temple City's data file: `src/temple_city_public.py` -> `data/sgv/temple-city.js`. Reads only pages already published in `site/`.

### Done
- [x] `/temple-city/` = crash map page. Ranked list at `/temple-city/corners/`, old `/risk/...` links and `/temple-city/<corner>/` still work.
- [x] Its source is TIMS from Jan 2015, the others are CHP from Jan 2016. The page, the home card and the home footer say so, and the home total
      (34,927 in 20 cities) leaves it out. School and road counts are unchanged.
- [x] Left out on purpose: after dark, and who was involved (the card shows the kind of collision). Neither is in the published data.
- [x] Same header and footer links on every new page. Near-miss is off (`config/near_miss.json`): no page mentions it.

### Next
1. Dante opens `/temple-city/` on his phone.
2. Decide the two things below, set the domain in `config/sgv_site.toml`, then deploy (steps in the Dec 28 entry).
### Blockers / Dante decides
- Irwindale Arrow Hwy & Live Oak: how to count the 31 crashes with no coordinates. Not touched.
- Near-miss: needs `docs/near_miss.md` steps 1 to 4 before it can be switched on.
- With the raw TIMS file from the Mac, Temple City could get the after-dark filter too.

## School + commute pages (branch `sgv-local-pages`, Dec 29 2026, PC)
`/schools/<school>/` (326) and `/commute/<road>/` (15), built on design A. Nothing deployed, nothing merged, `site/` untouched.

- Counts: `python -X utf8 src/local_pages_data.py` (PC only, needs the raw city data, about 3 minutes) -> `data/local/`
- Pages: `python -X utf8 scripts/build_sgv_site.py`, then `python scripts/serve.py 8137 site-sgv`
- Domain for links, share images and the sitemap: one line, `config/sgv_site.toml`. Which roads get a page: `config/roads.toml`.

### Done
- [x] School pages: map, corners to watch, crashes at arriving/leaving hours, parent checklist, one-page print with a code.
- [x] Road pages: whole road, mile by mile with city lines, commute hours, corners in driving order. Rule: at least 5 miles and
      2 cities, then the 15 with the most crashes. Freeways aren't in this data and every road page says so.
- [x] Share image per page, canonical links, sitemap.xml, robots.txt. 6 thin school pages are kept out of Google.
- [x] The build recounts the figures from the city map rows and fails if a page and the data disagree. Tests: `test_corridors.py`,
      `test_local_pages.py`.

### Next
1. Dante looks at Valley Blvd and one school page on a phone, then decides on merge + deploy.
2. Set the final domain in `config/sgv_site.toml` before deploy.
### Blockers / Dante decides
- Irwindale Arrow Hwy & Live Oak is left out of every "corner to watch" list (`UNSURE_CORNERS`) until he picks how to count it.
- Temple City stretches of Baldwin, Las Tunas and Santa Anita say "not included yet" (different source, TIMS).
- 21 schools near Temple City keep the published counts that add both sources; no 1/4 mile arrival split for those.

## Report a near-miss, Safer SGV (branch `sgv-near-miss`, Dec 29 2026, PC)
Built, tested locally, **switched off**. Not deployed; no Supabase project touched. Next: Dante does `docs/near_miss.md` steps 1-4 (~20 min).

- [x] `/report/`: pin or corner list -> what, who, when, note -> thank you. All 21 cities, Temple City included. Button on every city page.
- [x] `api/near-miss.js` + `db/near_misses.sql`: same pattern as reviews. Exact pin never stored (nearest corner instead), not approved by default,
      5/hour per connection, duplicate guard, notes never public and erased after 180 days.
- [x] Approved reports = separate map layer, off by default, never in a count or score.
- [x] Form and buttons stay hidden unless `/api/near-miss` says storage works. Switch: `config/near_miss.json` (off = site output is byte-identical).
- [x] Broken signal -> that city's own report page (`site_src/sgv_near_miss/city_contacts.json`, sources + date).
- Preview: `scripts/build_sgv_site.py --near-miss`, `node scripts/api_dev.js`, `scripts/serve.py 8124 site-sgv`. Checks: `scripts/mockup_checks/near_miss.mjs`.
- Known gaps: no contact address on the site for delete requests; Duarte + Monrovia link to the city's main site and Azusa's form wasn't opened (their sites block scripts: check by hand);
  English only; no email alert for new reports.

## Safer SGV design A (branch `sgv-design-a`, Dec 29 2026, PC)
Dante picked mockup A. It's now a generated site: `/` = valley map + pick your city, `/<city>/` = design A for that city.
Nothing is deployed and nothing is merged. safer-temple-city.com (`site/`) is untouched.

- Build all of it: `../safer-temple-city/.venv/Scripts/python.exe -X utf8 scripts/build_sgv_site.py` (about a minute)
- Look at it: `../safer-temple-city/.venv/Scripts/python.exe scripts/serve.py 8123 site-sgv` -> http://127.0.0.1:8123
- Add or refresh a city: `bash scripts/sgv_city_data.sh "Pasadena" data/sgv`, then `scripts/sgv_city_check.py data/sgv`, then build.
- Browser checks: `scripts/mockup_checks/site.mjs` (see the README there).

### Done
- [x] `scripts/sgv_city_pages.py` + `site_src/sgv_city/`: one template, one data file per city (`data/sgv/<slug>.js`).
      The build recounts the figures from the crash rows, reads every number back out of the finished HTML, and fails on a
      mismatch or on a number that was typed in. Headlines change with the data ("most of the worst crashes happen after
      dark" only shows where that's over half).
- [x] Added to the mockup: numbered top-ranked corners, heat map, schools (326 of 326 placed, CDE points), legend, layers panel,
      corner + school cards with report links, own fonts, text in the HTML, under-counted-years note.
- [x] Ranked lists moved from `/<city>/` to `/<city>/corners/`; the comparison table is at `/compare/`. Corner reports, /schools/,
      short links and old /sgv/ + /risk/ links still work.
- [x] All 20 cities with CHP data are in (every one but Temple City). Map crashes vs the published table for 2017-25: 18 match
      exactly, El Monte is +1 and Pasadena is -3 (most likely ties: some reports have two entries with the same version and
      `src/sources/ccrs.py` on `safer-sgv` picks one arbitrarily; not proven, needs a fixed tie rule; nothing was adjusted).
      HOLD before deploy: Irwindale's #1 corner (Arrow Hwy & Live Oak, west end) has 35 crashes but 31 have no coordinates
      and may belong to the east end. Dante picks: count them as location unknown (recommended) or say so on the page.
- [x] Top-ranked corners sit on the intersection the model scored (`scripts/sgv_corner_points.py`). Guessing from police wording put
      one Glendora corner 825 m off, so the guess is only a fallback now.
- [x] House numbers in crash locations are shown as the block (`src/public_place.py`), and the build fails if one gets through.

### Next
1. Dante looks at it on his phone, then says go for the deploy (steps are in the Dec 28 entry).
2. Feedback form: left out on purpose, Safer SGV has no storage yet.
3. Share cards (og:image) per city, and Spanish + Chinese versions.
4. Web Analytics: see the visitor counting entry at the top.

### Blockers / caveats
- House numbers from police reports (about 70 locations, some already block numbers) are still in this PUBLIC repo's history: `mockups/el-monte.js` and commit
  bcfada4 on this branch. It's public state data, but squash the branch when merging, and clean the mockup file.
- The printable reports and /compare/ are from the Dec 23 build, so a count there can be a crash or two off. The page says so where it applies.
- Arcadia, Baldwin Park, Irwindale and Sierra Madre are missing a location on 16 to 26% of crashes. The pages say how many.

## Last session: 2026-12-29 (PC)
Branch `vk/7a74-safer-sgv-deploy` (not merged). Nothing live changed since Safer SGV went up at safer-sgv.vercel.app.
Next: **open `mockups/index.html`, pick A, B or C** (Claude's pick: A, backup B). Tell Claude the letter, then it does:
1. Finish El Monte in that direction: schools, heat map, risk circles, legend, feedback form, self-hosted fonts, page text in the HTML.
2. Vercel PREVIEW link + phone/desktop screenshots. Stop for Dante's OK.
3. All 21 cities: `bash scripts/sgv_city_data.sh "Rosemead"` per city (Git Bash, public data, no Mac needed; Temple City = TIMS, Mac only).
   Check map count = page count for each, rerun the link check, label cities with missing locations or low years.
4. Only when Dante says go: production deploy (steps in the Dec 28 entry below).
Checks: `scripts/mockup_checks/README.md`.
Dante decides: (a) A/B/C, (b) Supabase access so a test feedback entry can be confirmed and deleted, (c) OK to fix the
"49 killed or seriously hurt" label on safer-temple-city.com (it counts crashes, not people).
Watch out: `main` has a newer commit (e8cbf2b, tiktok_scripts); merge it in first. Merging to main redeploys safer-temple-city.com.

## Dec 29 2026 (PC, evening): SGV data for every city + number fixes (branch `sgv-data-and-fixes`, nothing live changed)
### Done
- [x] Map data built for all 20 SGV cities (Temple City = TIMS, Mac only). NOT committed here: police locations can hold house
      numbers and this repo is public. The cleaned copies are in `data/sgv/` on branch `sgv-design-a`.
      Check any time: `python scripts/sgv_city_check.py <folder>`. 18 of 20 match the published page exactly:

| City | All crashes in map file (2016-Jun 2026) | Dots on map | Map 2017-25 | Page 2017-25 | Match | Missing a location | Low years |
|---|---|---|---|---|---|---|---|
| Alhambra | 2,446 | 2,304 | 2,067 | 2,067 | yes | 5.8% | 2023, 2025 (page has *) |
| Arcadia | 2,084 | 1,702 | 1,725 | 1,725 | yes | 18.3% | none |
| Azusa | 1,357 | 1,228 | 1,046 | 1,046 | yes | 9.5% | 2023, 2024 (page has *) |
| Baldwin Park | 1,862 | 1,564 | 1,615 | 1,615 | yes | 16.0% | none |
| Covina | 1,125 | 1,102 | 955 | 955 | yes | 2.0% | none |
| Duarte | 462 | 450 | 399 | 399 | yes | 2.6% | none |
| El Monte | 3,696 | 3,621 | 3,253 | 3,252 | +1 | 2.0% | 2016 (page has *) |
| Glendora | 1,519 | 1,323 | 1,266 | 1,266 | yes | 12.9% | none |
| Irwindale | 750 | 555 | 613 | 613 | yes | 26.0% | none |
| La Puente | 992 | 979 | 816 | 816 | yes | 1.3% | 2019, 2022, 2023 (page has *) |
| Monrovia | 1,280 | 1,132 | 1,087 | 1,087 | yes | 11.6% | none |
| Monterey Park | 2,128 | 1,864 | 1,808 | 1,808 | yes | 12.4% | none |
| Pasadena | 6,518 | 5,891 | 5,588 | 5,591 | -3 | 9.6% | none |
| Rosemead | 1,671 | 1,658 | 1,400 | 1,400 | yes | 0.8% | none |
| San Gabriel | 1,357 | 1,291 | 1,124 | 1,124 | yes | 4.9% | 2022, 2023 (page has *) |
| San Marino | 568 | 516 | 484 | 484 | yes | 9.2% | 2022, 2023 (page has *) |
| Sierra Madre | 115 | 90 | 96 | 96 | yes | 21.7% | 2024 (page has *) |
| South El Monte | 924 | 883 | 784 | 784 | yes | 4.4% | none |
| South Pasadena | 680 | 604 | 583 | 583 | yes | 11.2% | none |
| West Covina | 3,393 | 2,927 | 2,858 | 2,858 | yes | 13.7% | none |

- [x] Why El Monte is +1 and Pasadena -3: almost certainly ties in the source data, NOT newly filed crashes (no 2017-25 crash used here was added or changed since Nov 1).
      Some police report numbers have two entries with the same version, one with an injury and one without; the converter
      (`ccrs.py`, safer-sgv branch) keeps "the last one" after a sort that doesn't settle ties, so two runs or machines can pick differently (old Mac files not checked).
      Possible totals: El Monte 3,252-3,254, Pasadena 5,587-5,593. Both page and map numbers fall inside.
- [x] Walk/bike crashes "5 of 4" at Sierra Madre Blvd & Auburn Ave: one 2026 crash hit a walker AND a biker and was added twice.
      Now counted once (right answer: 4 of 4). It was the only top-25 corner on the site showing more than its total.
- [x] Safer SGV labels: "49 that killed or seriously hurt someone" on the corridor cards, same fix on report tiles + descriptions
      (they had the same mistake). Done in `build_sgv_site.py`, so `site/` and safer-temple-city.com are unchanged.
- [x] Irwindale Arrow Hwy & Live Oak Ave: 3 entries -> 2. Really two junctions 1.7 mi apart ("west end" / "east end") plus a
      leftover map node 499 ft from the east one, now joined to it. `merge_split_junctions` in the SGV configs; off for Temple City.
- [x] Old links /sgv/* and /risk/* work live (307 -> 200, checked with plain GETs). The 404 was only the first deploy.
### Next
1. Rebuild `site/` so the walk/bike and Irwindale fixes reach the pages (needs `make site` on the Mac; also changes
   safer-temple-city.com/sgv/). Then rerun `python scripts/build_sgv_site.py`.
2. Make the tie rule fixed in `ccrs.py` on the safer-sgv branch (e.g. newest CreatedDate wins), then rerun El Monte + Pasadena.
### Blockers / Dante decides
- **Irwindale's published #1 corner (Arrow & Live Oak, 35 crashes) is shaky. Don't film it yet.** 31 of the 35 have no coordinates
  and were put at the west end only because it's inside the city line. Where the police did log a point, it was the
  east end about 2 to 1 (12 vs 6). Choice: show those crashes as "location unknown", or keep the guess and say so.
- OK to fix the same label on safer-temple-city.com? In `site_src/risk/index.html.j2` change
  `{{ c.h.ksi }} killed or seriously hurt` to `{{ c.h.ksi }} that killed or seriously hurt someone`.
- Label on the map pages: Irwindale 26%, Sierra Madre 22%, Arcadia 18%, Baldwin Park 16% of crashes have no location.

## Dec 29 2026: Safer SGV redesign (branch vk/7a74-safer-sgv-deploy, nothing live changed)
- [x] Audit. SGV crash data rebuilt on the PC from public CHP CCRS (`git archive origin/safer-sgv` -> ../safer-sgv-wt, then
      ccrs_fetch -> intersections -> ccrs -> load_data -> validate -> match). El Monte matches the live page: same 759 intersections;
      1 extra crash (a tie in the source data, see above; not newly filed) (3,253 vs 3,252 for 2017-25; Valley Blvd 613 vs 612).
- [x] `src/city_map_data.py`: one city's map data + every page figure (reuses build_map.crash_payload). El Monte 80 KB gzipped.
- [x] 3 directions, El Monte, real data: open `mockups/index.html` (A Until Morning, B The Crossing, C Street Atlas).
      Checked phone + desktop: 6 filter counts = data, tap, paging, Escape, keyboard, full screen, reduced motion, no console errors.
- Next: **Dante picks A, B or C.** Then finish El Monte (schools + heat + risk circles + feedback form), Vercel preview, approval, all cities.
- Bug on the live sites: corridor cards say "49 killed or seriously hurt" but that number counts crashes, not people. Fix in the rollout
      for Safer SGV; safer-temple-city.com needs Dante's OK (site_src/risk/index.html.j2).
- Blockers: Safer SGV has no feedback form or storage (/api/reviews is 404 there). Testing + deleting an entry needs Supabase access.

## Dec 28 2026 (PC, late): Safer SGV as its own site
- [x] PR #7 merged (672e65a): /sgv/, /schools/, short links live on safer-temple-city.com.
- [x] `scripts/build_sgv_site.py` -> site-sgv/ (gitignored): standalone Safer SGV site built from site/ (no data needed).
      / = pick your city (21 cards + comparison table), /<city>/, /temple-city/, /schools/, short links /elmonte.
      0 broken internal links (the script checks), 1,728 pages, 33 MB.
- [x] Dec 29: LIVE at https://safer-sgv.vercel.app (own Vercel project `safer-sgv`, no Git connected, so pushes don't deploy it).
      Checked live: 1,727 pages + 8 assets = 200 and identical to the local build; 22 short-link URLs (/elmonte ...) and
      21 old-style links (/sgv/<city>/, /risk/) redirect to the right page. Fixed: old-style links 404'd on the first deploy.
- To redeploy (the build wipes site-sgv/ and its Vercel link, so link again every time or it can land in the wrong project):
      `python scripts/build_sgv_site.py`
      `npx vercel link --cwd site-sgv --yes --scope donnys-projects-67cc244e --project safer-sgv`
      `npx vercel deploy site-sgv --prod`
- Next: buy the domain, then switch the project to a Git build running this script.

## Dec 28 2026 (PC): TikTok series + city pages ready to share
- [x] `scripts/tiktok_scripts.py`: one on-camera script per SGV city + an SGV opener, every number read off site/
      (never typed). Writes private/tiktok/ (gitignored). Re-run after any rebuild.
- [x] Short links: /elmonte, /el-monte, /templecity ... -> city page (307). In build_site.py AND hand-applied to
      site/vercel.json so they work before the next rebuild.
- [x] Link previews: og:title/description on every /risk/ and /sgv/ page (site_src/risk/_base.html.j2). Takes effect
      on the next rebuild (needs the SGV data, so Mac only). No og:image: the only card is Temple City's.
- Next: Mac rebuild (`make site`) to pick up the og tags; per-city share card images (og_image.py) would be the upgrade.

## Dec 23 2026 (late): safer-expand branch (Safe Routes to School + SGV hub + model upgrade)

PR base = main (#5 and #6 are merged): `gh pr view safer-expand`. Vercel preview only, nothing merged or deployed to prod.

### Done
- [x] **Safe Routes to School** `/schools/`: 326 schools (CDE public 2025-26 + private 2024-25, homeschool / virtual /
      juvenile court left out, same-campus programs merged) in 21 cities, each with a one-page printable brief
      (headless Chrome print = 1 page, checked on 4 briefs). Crashes POOLED across cities so a school near a city line sees both
      sides; one window for every school, Jan 2016 - Jun 2026. Ranked by weekday 2-6 PM crashes that hurt a kid (<=17) within 1/2 mi.
      #1 Willard F. Payne Elementary (El Monte): 30 within 1/2 mi (7 within 1/4), 19 walk/bike KSI. Temple City #1: St. Luke
      Catholic School 14 (3 within 1/4). 313 of 326 schools have at least one. Code: `src/safe_routes.py`, `make schools`.
- [x] **SGV hub** `/sgv/`: 21 cities, totals + KSI per 10k residents (safer-sgv's sgv_comparison.json, CCRS 2017-2025):
      2,396 killed or seriously injured, 310 killed, 875 walking/biking; South El Monte has the highest rate (5.53 per 10k a year).
      Irwindale shown, not ranked (1,377 residents). Each SGV city: `/sgv/<slug>/` full ranked list + one-page reports for its
      top 50 intersections + top 10 corridors (all 5,849 pages would be ~80 MB in git; top 50 keeps site/ at ~39 MB).
      SGV configs now `publish = true`.
- [x] **Model upgrade**: schools + bus stops within 1/4 mi added to the SPF. Rule set before running: keep it only if it beats
      the current model on the 2015-18 -> 2019-21 selection split on both AUC and PR-AUC. It did, by a hair (AUC 0.875 -> 0.886,
      PR-AUC 0.258 -> 0.264), so Temple City uses it (`exposure = true` in temple-city.toml). Test 2022-26: ROC-AUC 0.884 -> 0.883,
      PR-AUC 0.418 -> 0.419, so no real change. SGV cities (schools only, no bus layer) stay on the base model: test AUC went up
      in 10 of 20, a coin flip. Written up at the bottom of docs/model_validation.md.
- [x] checks.py: new site checks (0 broken internal links across ~18k links incl. #anchors; no exact dates on risk/SGV/school
      pages; Temple City school counts recomputed a second way). 45 PASS / 9 WARN / 0 FAIL.
- [x] Pitch PDF is 2 pages now (page 2 = Safe Routes + SGV); demo script + email have a schools/PTA add-on (outputs/pitch/, gitignored).

### Next
1. Merge the safer-expand PR, then check prod: /schools/, /sgv/, and print one brief from a phone.
2. Send one school brief to a real PTA or principal (Temple City: St. Luke or Longden) and watch Vercel Analytics.
3. Translate /schools/ (TODO(i18n)): parents are the audience, and the landing page is in 5 languages.
4. Ideas: walking distance along streets instead of straight-line circles; a school-day calendar filter.

### Blockers / caveats
- SGV numbers come from ~/Projects/safer-sgv-wt (not in this repo). Rebuilding the site needs that folder.
- Six SGV cities have a suspiciously low year in CCRS (marked * on /sgv/): check TIMS before quoting their rates.
- Bus stops only exist for Temple City, so the exposure model is Temple City only.
## Dec 28 2026: tests + Stop hook (d-kit)
- Done: `tests/test_core.py` (5 tests: name matching, reassignment rule, counts + 2015-21/2022-26 split, NB fit, AUC).
  `.claude/hooks/check.py` runs them whenever Claude finishes and sends it back on a failure (proved in main + worktree).
  `scipy` was missing from requirements.txt: added `scipy==1.17.1`. `CLAUDE.md` has the commands.
- Next: Mac runs `python3 ~/.claude/d-kit/install.py --project . --apply` (hook settings are per machine).
- Blockers: none. Note: `make` doesn't work on the PC (`.venv/bin/python` path).

## Dec 28 2026: TikTok series
- Ep 1 script + shot list: ~/D/safer-series/ep01-las-tunas-rosemead.md (PC). Las Tunas & Rosemead is #3 by score,
  but #1 of 185 for people walking/biking hit (9) and for after-dark crashes (17 of 33). Use that hook, not "most dangerous".
- PR #7 (schools + /sgv/) is CLEAN + mergeable; /schools/ and /sgv/ 404 on prod until it merges. Needed for ep 5.

## Dec 23 2026: risk-report branch (Intersection Risk Score + Safety Reports)

PR #6 (base `share-previews`, stacked on #5): https://github.com/donnib0i/safer-temple-city/pull/6
Preview (Vercel login needed): https://safer-temple-city-git-risk-report-donnys-projects-67cc244e.vercel.app/risk/
Preview smoke test (via `vercel curl`): /, /risk/, reports, corridors, /map/, /sitemap.xml, /og-en.png, flyer, /api/reviews/ all 200.

### Audit (Step 0)
- Reviews: 0 approved/public (`GET /api/reviews/` returns `[]`). Total rows in Supabase NOT checked: the Vercel env vars
  are encrypted/sensitive, so `vercel env pull` gives blank values and there's no Supabase CLI login here. Last known: 2 test rows (Dec 6).
- PR #5: still OPEN, checks green, not merged. Prod still 404s `/sitemap.xml`, `/og-en.png`, `/safer-temple-city-flyer.pdf`
  (200 on `/`, `/map/`, `/es/`, `/zh-hant/map/`, `/robots.txt`, `/api/reviews/`).

### Done
- [x] Risk model validated honestly (`docs/model_validation.md`): NB safety performance function + empirical Bayes,
      fit 2015-21, tested on 2022-Jun 2026. ROC-AUC 0.884 vs 0.854 for raw past crash count (diff CI -0.015 to +0.078),
      PR-AUC 0.418 vs 0.374. Severe (KSI) crashes predicted 34.4 vs 34 observed. Variant chosen on an inner split (2015-18 -> 2019-21).
- [x] Same test on 21 independent cities (`docs/model_validation_all_cities.md`): beats raw counts on ROC-AUC in 19 of 21
      (sign test p = 0.0001), PR-AUC in 20 of 21. Top-20 list: about a tie with raw counts (median 0 pts). Say that out loud.
- [x] `/risk/`: score for 432 intersections, 185 one-page printable reports, 18 corridor reports. English only, no scripts (CSP unchanged).
- [x] Portable: `config/cities/*.toml` (22 configs). `make reports` builds all 22 cities (5,849 report pages) into outputs/reports/.
- [x] Pitch kit in outputs/pitch/ (gitignored): 1-page PDF (`make pitch`), 60-sec demo script, 5-bullet email.

### Next
1. Merge PR #5 first, then this branch's PR (it's stacked on #5).
2. Look at the preview's /risk/ pages on a phone + print one to PDF (I checked layout with Quick Look only, not a browser print).
3. Translate site_src/risk/ (TODO(i18n)) or keep English-only and say so.
4. Model ideas, not done: pedestrian exposure (bus stops, schools) in the SPF, traffic volumes if the city shares counts.

### Blockers
- Pitch PDF says "Demo: safer-temple-city.com/risk": only true after both PRs merge. Until then use the preview link.
- Pitch has no email address on it (only the portfolio link). Add one if you want replies by email.

## Done
- Crash map + risk model, 5 languages (en, es, vi, zh-hans, zh-hant)
- Reviews: `api/reviews.js` → Supabase `reviews` table (env set on Vercel Nov 19–22). 0 real reviews as of Dec 6.
- PR #4: email alert code for new reviews (merged, but **not switched on**; see Blockers)
- PR #5 (share cards, share button, flyer PDF, sitemap, hreflang, analytics): preview checked Dec 6, all good
- Vercel Web Analytics turned on in the project (0 data until PR #5 ships the script)

## Next
1. **Merge PR #5** → production deploys → check `/sitemap.xml`, `/og-en.png`, `/safer-temple-city-flyer.pdf` return 200
2. Test a link preview (paste the URL in iMessage) and check Vercel Analytics shows a visit
3. Turn on review email alerts (below)
4. Then the distribution push: WeChat post (Control Center #457), bigger flyer run. Analytics has to be live first, or the push can't be measured.

## Blockers
- Review email alerts: Vercel is missing `RESEND_API_KEY` + `REVIEW_NOTIFY_TO`. Make a Resend account, add both with
  `vercel env add <NAME> production`, redeploy. Without a verified domain, `REVIEW_NOTIFY_TO` must be the Resend account's own email.
- Until then, new reviews only show up in Supabase → Table editor → `reviews` (tick `approved` to publish).
