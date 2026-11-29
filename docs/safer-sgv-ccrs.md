# Safer SGV: five cities from public CCRS data (draft, Nov 29 2026)

City-level totals only, no case ids. Rebuild with `make city-ccrs CITY="..."` then
`.venv/bin/python src/compare_cities.py` (full tables land in `data/cities/sgv_comparison.md`, gitignored).

## Can CCRS stand in for TIMS? Yes (tested on Temple City)

Temple City rebuilt from CCRS (`temple-city-ccrs`) vs the TIMS export the live site uses,
Jan 1 2016 to Jun 27 2026 (CCRS has no 2015):

| | TIMS | CCRS | diff |
|---|---|---|---|
| Injury crashes | 961 | 980 | +2.0% |
| Same crash (date + minute), one to one | | 959 of 961 | 99.8% |
| Same severity on those 959 | | 959 | 100% |
| Same PCF category | | 949 | 99.0% |
| KSI crashes | 74 | 77 | +3 |
| People killed | 11 | 12 | +1 |
| People seriously injured | 76 | 78 | +2 |
| People hurt or killed | 1,320 | 1,340 | +1.5% |
| Pedestrian crashes | 95 | 105 | +10 |
| Bicycle crashes | 76 | 84 | +8 |
| Top-10 intersections | | same 10 | top 3 exact (36 / 31 / 31) |

Why they differ: CCRS carries 21 crashes TIMS doesn't (mostly Rosemead Blvd / Broadway / Oak Ave edge
streets, plus a 2025 fatal on Rosemead Blvd that TIMS's provisional 2025 doesn't have yet); TIMS has 2
CCRS lacks. The ped/bike gap is mostly those extra crashes plus 5 flag differences on matched crashes (4 pedestrian, 1 bike; CCRS flags a crash
"pedestrian" from the party list, TIMS from its own field). Year-by-year counts match within 0-5.
Full report: `data/cities/temple-city-ccrs/outputs/ccrs_vs_tims.md` (gitignored, lists case ids).

## Rates, 2017-2025 (9 full years), city streets only

Population: US Census ACS 5-year 2020-2024, table B01003. Road miles: OSM drivable streets inside the
city line, approx. centerline (one-way edges count half), freeways excluded. KSI = killed or seriously injured.

| City | Pop. | Road mi | Injury crashes/yr | per 1k residents | per road-mile | KSI people/yr | KSI per 10k residents | KSI per 100 road-mi | Walk/bike KSI/yr |
|---|---|---|---|---|---|---|---|---|---|
| Temple City | 35,430 | 73.2 | 91.2 | 2.57 | 1.25 | 8.8 | 2.48 | 12.0 | 3.6 |
| El Monte | 106,109 | 145.9 | 361.3 | 3.41 | 2.48 | 29.2 | 2.75 | 20.0 | 13.9 |
| Arcadia | 55,170 | 152.9 | 191.7 | 3.47 | 1.25 | 9.1 | 1.65 | 6.0 | 3.4 |
| Rosemead | 50,013 | 88.5 | 155.6 | 3.11 | 1.76 | 17.9 | 3.58 | 20.2 | 7.8 |
| San Gabriel | 38,392 | 76.8 | 124.9 | 3.25 | 1.63 | 7.8 | 2.03 | 10.1 | 3.7 |

Read: Temple City has the fewest injury crashes per resident. El Monte has the most per road-mile.
Rosemead has the most people killed or seriously injured per resident and per road-mile.

## Per city (2017-2025)

| City | Injury crashes | Killed | KSI people | Walk/bike KSI | Most injury crashes | Most KSI crashes |
|---|---|---|---|---|---|---|
| Temple City | 821 | 11 | 79 | 32 | Las Tunas Dr & Encinita Ave (32) | Las Tunas Dr & Temple City Blvd (4 of 24) |
| El Monte | 3,252 | 30 | 263 | 125 | Valley Blvd & Baldwin Ave (49) | Valley Blvd & Baldwin Ave (6 of 49) |
| Arcadia | 1,725 | 12 | 82 | 31 | Huntington Dr & Baldwin Ave (40) | Huntington Dr & 2nd Ave (3 of 24) |
| Rosemead | 1,400 | 15 | 161 | 70 | Garvey Ave & San Gabriel Blvd (34) | Rosemead Blvd & Glendon Way (5 of 26) |
| San Gabriel | 1,124 | 12 | 70 | 33 | Valley Blvd & Del Mar Ave (34) | Del Mar Ave & Marshall St (3 of 20) |

All five top corners are inside their city (not on the city line). Each crash counts once, at the nearest
intersection within 250 ft with a street-name check (same method as the Temple City site).

## Caveats

All cities:
- Source is CHP CCRS on data.ca.gov, not TIMS. Validated against TIMS only for Temple City (above).
- Freeway crashes (CHP-worked I-10 / I-605 / SR-60 / I-210) are left out: El Monte 1,505, Rosemead 808,
  Arcadia 675, San Gabriel 245, Temple City 0 (2016 - Jun 2026). City streets only.
- "City" = the city on the police report, not a map shape. Edge streets can land in the neighbour's
  file; county islands (East San Gabriel, South San Gabriel, etc.) belong to no city.
- 2020-21 are low everywhere (COVID). The newest year is provisional and gets revised.
- Locations are a street-name geocode (like TIMS), falling back to the officer's lat/long.
- Population is all residents; road-miles is an OSM approximation. Rates ignore traffic volume
  (El Monte and Rosemead carry a lot of through traffic, so per-resident rates overstate local risk).

Per city:
- **Temple City**: matches TIMS (see top). The live site keeps its TIMS numbers (2015 - Jun 2026), so the
  site's counts (e.g. 39 at Las Tunas & Encinita) are bigger than these 2017-2025 ones. Don't mix them.
- **El Monte**: 2016 looks under-reported (232 injury crashes vs ~330-410 every other year), probably
  El Monte PD's first CCRS year; it's outside the rate window. 2% of crashes have no usable location.
- **Arcadia**: 18% of crashes (379) have no usable location (Arcadia PD often leaves lat/long blank and
  some street pairs don't resolve in OSM, e.g. racetrack gates, RT 210 ramps), so intersection counts are
  undercounts and the ranking is the shakiest of the five. City totals and rates are fine.
- **Rosemead**: "RT 164" (Rosemead Blvd) was the most common street name; mapped to Rosemead Blvd.
  Sheriff (LASD) reports almost all crashes, same agency as Temple City.
- **San Gabriel**: 2022 (93) and 2023 (107) look low vs ~145-165 in other non-COVID years, possibly
  San Gabriel PD under-reporting to CCRS. They're inside the rate window, so San Gabriel's rates may run
  low. Check against TIMS before quoting San Gabriel rates.

## Draft reel hooks (VERIFY BEFORE POSTING)

Each one uses only the numbers above. Before posting: re-pull CCRS (it gets revised), re-run, and spot-check
the corner on the map. Say "reported injury crashes, 2017-2025, CHP data".

1. **El Monte** (verify before posting): "The most dangerous intersection in El Monte is Valley Blvd &
   Baldwin Ave. 49 injury crashes in 9 years, 6 of them killing or seriously hurting someone."
2. **El Monte, people** (verify before posting): "263 people were killed or seriously hurt on El Monte's
   streets from 2017 to 2025. 125 of them were walking or on a bike."
3. **Rosemead** (verify before posting): "Rosemead has the highest rate of people killed or seriously
   injured of 5 SGV cities: 3.6 per 10,000 residents a year. Temple City: 2.5."
4. **Rosemead, corner** (verify before posting): "The intersection with the most crashes in Rosemead is
   Garvey & San Gabriel Blvd: 34 injury crashes since 2017, 9 of them hitting someone on foot."
5. **Arcadia** (verify before posting; shakiest ranking, see caveats): "The intersection with the most
   injury crashes in Arcadia is Huntington Dr & Baldwin Ave: 40 from 2017 to 2025."
6. **San Gabriel** (verify before posting): "The most dangerous intersection in San Gabriel is Valley Blvd &
   Del Mar Ave: 34 injury crashes from 2017 to 2025."
7. **Temple City** (use the site's TIMS numbers instead): "Las Tunas & Encinita: 39 injury crashes since 2015,
   the most in Temple City." (CCRS 2017-2025: 32.)

Wording note: "most dangerous" here means "most reported injury crashes". Raw counts favor busy corners;
there's no traffic-volume data, so say "most crashes", not "riskiest per car".
