# Progress

## Safer SGV (branch `safer-sgv`), chunk 1 of 3: Nov 28 2026

### Done
- [x] Checked what raw data is on this Mac: **Temple City only**. `data/raw/` (and the copy in
      `~/Downloads/`) is 1,057 crashes, every row CITY = TEMPLE CITY, LA County, Jan 3 2015 to Jun 27 2026.
      No El Monte or other SGV city export exists anywhere on the Mac.
- [x] Pipeline takes a city: `src/cities.py` + `--city "El Monte"` on load_data, validate,
      intersections, match. Other cities read/write `data/cities/<slug>/` (gitignored).
- [x] `src/city_stats.py` → `key_stats.md` / `.json`: counts, KSI, worst day/hour, busiest weekday
      3-hour window, top intersections, top factors.
- [x] `make city CITY="El Monte"` runs the whole thing for one city.
- [x] Temple City proof: ran main's pipeline and this branch's side by side (same hash seed).
      All 12 processed files + 3 reports are byte-identical. key_stats reproduces 1,057 / 14 killed /
      77 seriously injured / 201 weekday 3–6 PM (19%) / top 3 = 39, 37, 33.
- [x] Ran Temple City's data through the *new-city* code path (no aliases, no TIMS check, OSM bbox):
      0 of 1,057 crashes land on a different intersection. A new city should work without hand tuning.
- [x] TIMS download steps for other cities written in `data/README.md`.

### Next (chunk 2)
- [ ] Dante: pull El Monte from TIMS (steps in `data/README.md`), drop files in
      `data/cities/el-monte/raw/`, run `make city CITY="El Monte"`, read `key_stats.md` + `match_report.md`.
- [ ] Then the rest of the SGV list in `src/cities.py`, one export each (subagents can run + check each city).
- [ ] Per city: skim the "names not in OSM" line in match_report.md and add obvious typo aliases
      to that city's entry in `src/cities.py`.

### Blockers
- No crash data for any city but Temple City. TIMS needs Dante's login, so the exports are on him.
- Not on the site: no website changes, no deploy. The map/site/audience/checks scripts are still Temple City only.
