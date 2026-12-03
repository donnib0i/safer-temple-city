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

## Expanded to 19 cities (Nov 30 2026)

Same method, same window (2017-2025), same sources as the table above. Added: Alhambra, Monterey Park, Pasadena, Azusa,
Baldwin Park, Covina, Duarte, La Puente, Monrovia, San Marino, Sierra Madre, South El Monte, South Pasadena, West Covina.
Not run yet: Glendora, Irwindale (layers cached, CCRS not pulled). Sorted by KSI per 10k residents.
Per-city readiness and issues: `docs/sgv_readiness.md`.

| City | Pop. | Road mi | Injury crashes/yr | per 1k residents | per road-mile | KSI people/yr | KSI per 10k residents | KSI per 100 road-mi | Walk/bike KSI/yr | flag |
|---|---|---|---|---|---|---|---|---|---|---|
| South El Monte | 19,287 | 42.2 | 87.1 | 4.52 | 2.06 | 10.7 | 5.53 | 25.2 | 4.1 | - |
| Rosemead | 50,013 | 88.5 | 155.6 | 3.11 | 1.76 | 17.9 | 3.58 | 20.2 | 7.8 | - |
| Azusa | 49,031 | 95.5 | 116.2 | 2.37 | 1.22 | 17.2 | 3.51 | 18.0 | 5.3 | low year(s) in window, may run low |
| Pasadena | 136,969 | 352.7 | 621.2 | 4.54 | 1.76 | 39.9 | 2.91 | 11.3 | 13.4 | - |
| Duarte | 22,184 | 53.3 | 44.3 | 2.00 | 0.83 | 6.1 | 2.75 | 11.5 | 2.4 | - |
| El Monte | 106,109 | 145.9 | 361.3 | 3.41 | 2.48 | 29.2 | 2.75 | 20.0 | 13.9 | - |
| La Puente | 37,142 | 67.7 | 90.7 | 2.44 | 1.34 | 10.0 | 2.69 | 14.8 | 3.2 | low year(s) in window, may run low |
| Covina | 49,888 | 119.7 | 106.1 | 2.13 | 0.89 | 12.4 | 2.49 | 10.4 | 4.4 | - |
| Temple City | 35,430 | 73.2 | 91.2 | 2.57 | 1.25 | 8.8 | 2.48 | 12.0 | 3.6 | - |
| West Covina | 107,037 | 259.8 | 317.6 | 2.97 | 1.22 | 23.8 | 2.22 | 9.2 | 6.0 | - |
| Monterey Park | 59,132 | 129.5 | 200.9 | 3.40 | 1.55 | 12.7 | 2.14 | 9.8 | 5.7 | - |
| San Gabriel | 38,392 | 76.8 | 124.9 | 3.25 | 1.63 | 7.8 | 2.03 | 10.1 | 3.7 | low year(s) in window, may run low |
| South Pasadena | 26,068 | 60.9 | 64.8 | 2.48 | 1.06 | 5.1 | 1.96 | 8.4 | 1.4 | - |
| Alhambra | 81,022 | 154.0 | 229.7 | 2.83 | 1.49 | 14.4 | 1.78 | 9.4 | 6.1 | low year(s) in window, may run low |
| Baldwin Park | 70,138 | 116.7 | 179.4 | 2.56 | 1.54 | 12.4 | 1.77 | 10.7 | 4.7 | - |
| Arcadia | 55,170 | 152.9 | 191.7 | 3.47 | 1.25 | 9.1 | 1.65 | 6.0 | 3.4 | - |
| Monrovia | 37,571 | 94.7 | 120.8 | 3.21 | 1.28 | 4.8 | 1.27 | 5.0 | 1.6 | - |
| San Marino | 12,216 | 59.6 | 53.8 | 4.40 | 0.90 | 1.4 | 1.18 | 2.4 | 0.9 | small numbers, low year(s) in window, may run low |
| Sierra Madre | 10,940 | 38.1 | 10.7 | 0.98 | 0.28 | 1.0 | 0.91 | 2.6 | 0.6 | small numbers, low year(s) in window, may run low |

Read: South El Monte has the highest KSI rate per resident and per road-mile of the 19. Pasadena has the most injury
crashes per resident (4.54 per 1k). Sierra Madre and San Marino are lowest on KSI, but their counts are too small to rank.

### Caveats for the added cities

- Same all-city caveats as above (CCRS not TIMS, freeways dropped, city = city on the report, COVID dip, provisional newest year).
- **Low years inside the window** (possible CCRS under-reporting, can't check without TIMS): Alhambra 2023 (88 vs median 260) and 2025;
  Azusa 2023-24; La Puente 2019, 2022-23; San Marino 2022-23; Sierra Madre 2024. Their rates may run low (Azusa is already 3rd highest).
- **No usable location for 10%+ of crashes** (corner counts undercount, city totals fine): Sierra Madre 22%, Baldwin Park 16%,
  West Covina 13%, Monterey Park 12%, Monrovia 11%, South Pasadena 11%, Pasadena 10%.
- **Top corner on the city line** (may be shared with the neighbour): Azusa, La Puente, South Pasadena, West Covina.
- **South El Monte**: small city (19k) with Rosemead Blvd and Garvey Ave carrying through traffic, so per-resident rates overstate local risk.
  Its top corner (Garvey Ave & Rosemead Blvd, 49) needs a map check before quoting.
- **Small numbers**: San Marino (13 KSI crashes) and Sierra Madre (8). Don't rank either on KSI.
- Pasadena PD, West Covina PD, etc. report almost all their city's crashes; each city's main agency is in its `caveats.md`.

### More draft hooks (VERIFY BEFORE POSTING)

8. **South El Monte** (verify before posting; see caveat above): "South El Monte has the highest rate of people killed or seriously
   hurt of 19 SGV cities: 5.5 per 10,000 residents a year, more than double Temple City's 2.5."
9. **West Covina** (verify before posting): "50 people were killed on West Covina's streets from 2017 to 2025, the most of 19 SGV
   cities, more than Pasadena (46), which has 30,000 more residents."
10. **Pasadena** (verify before posting): "Lake Ave & Orange Grove Blvd: 49 injury crashes from 2017 to 2025, the most of any
   corner in Pasadena."

## Glendora + Irwindale added (Dec 2 2026): 21 cities

Same method and window. `compare_cities.py` now covers 21 cities (20 SGV + Temple City's CCRS build).

| City | Pop. | Road mi | Injury crashes/yr | per 1k residents | per road-mile | KSI people/yr | KSI per 10k residents | KSI per 100 road-mi | Walk/bike KSI/yr |
|---|---|---|---|---|---|---|---|---|---|
| Glendora | 50,926 | 164.4 | 140.7 | 2.76 | 0.86 | 13.8 | 2.71 | 8.4 | 3.3 |
| Irwindale | 1,377 | 40.1 | 68.1 | 49.46 | 1.70 | 7.7 | 55.68 | 19.1 | 1.7 |

2017-2025 totals: Glendora 1,266 injury crashes, 8 killed, 124 KSI people (30 walking/biking);
Irwindale 613 injury crashes, 13 killed, 69 KSI people (15 walking/biking).

- **Glendora** ranks 7th of 18 on KSI per 10k (between El Monte 2.75 and La Puente 2.69). No low years flagged.
  13% of crashes have no usable location. Top corner Gladstone St & Sunflower Ave (27) is inside the city;
  #3 Barranca Ave & Gladstone St is on the city line.
- **Irwindale**: per-resident rates are meaningless (1,377 residents, mostly industrial / quarries with lots of
  through traffic). Don't rank it per resident; per road-mile is the only fair rate. 26% of crashes have no location.
- Hook 9 still holds with 21 cities: West Covina (50 killed) is still the most; Irwindale has 13, Glendora 8.
