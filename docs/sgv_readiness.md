# Safer SGV readiness (Nov 30 2026, Glendora + Irwindale added Dec 2)

One row per city in `src/cities.py`. Temple City is live already (TIMS); its CCRS build is the baseline in `docs/safer-sgv-ccrs.md`.

- **layers**: boundary + intersections + streets (`data/cities/<slug>/processed/`) and schools / parks / arterials (`reference/`), from `src/reference/fetch_layers.py`. Gitignored, so they live only on this Mac.
- **denominators**: ACS 5-yr 2020-2024 B01003 population, 2024 Gazetteer land area, OSM road-miles (`data/reference/sgv_cities.csv`).
- **CCRS run ok**: `make city-ccrs CITY=...` finished (fetch -> intersections -> convert -> load/validate/match/city_stats). That also proves the non-crash steps run. The 7 cities marked (e2e) also passed `src/reference/readiness.py --e2e` (synthetic export through the real `make city`, 60/60 matched).
- **headline stat**: CCRS, reported injury crashes on city streets, 2017-2025. Draft numbers: verify before posting.

| city | layers | denominators | CCRS run ok | headline stat (2017-2025) | issues |
|---|---|---|---|---|---|
| El Monte | yes (713 intersections, 77 signalized) | pop 106,109, 9.557 sq mi, 145.9 road-mi | yes (e2e) | 3,252 injury crashes, 30 killed, 263 KSI; top corner Valley Blvd & Baldwin Ave (49) | low year(s) in CCRS: 2016 (232 vs median 366) |
| Arcadia | yes (722 intersections, 64 signalized) | pop 55,170, 10.927 sq mi, 152.9 road-mi | yes (e2e) | 1,725 injury crashes, 12 killed, 82 KSI; top corner Huntington Dr & Baldwin Ave (40) | 18% of crashes have no location (corner counts undercount); ranking shakiest (see safer-sgv-ccrs.md) |
| Rosemead | yes (416 intersections, 47 signalized) | pop 50,013, 5.162 sq mi, 88.5 road-mi | yes (e2e) | 1,400 injury crashes, 15 killed, 161 KSI; top corner Garvey Ave & San Gabriel Blvd (34) | - |
| San Gabriel | yes (422 intersections, 40 signalized) | pop 38,392, 4.144 sq mi, 76.8 road-mi | yes (e2e) | 1,124 injury crashes, 12 killed, 70 KSI; top corner Valley Blvd & Del Mar Ave (34) | low year(s) in CCRS: 2022 (93 vs median 146), 2023 (107 vs median 146) |
| Alhambra | yes (820 intersections, 103 signalized) | pop 81,022, 7.631 sq mi, 154.0 road-mi | yes (e2e) | 2,067 injury crashes, 19 killed, 130 KSI; top corner Fremont Ave & Mission Rd (40) | low year(s) in CCRS: 2023 (88 vs median 260), 2025 (185 vs median 260) |
| Monterey Park | yes (692 intersections, 59 signalized) | pop 59,132, 7.672 sq mi, 129.5 road-mi | yes (e2e) | 1,808 injury crashes, 20 killed, 114 KSI; top corner Atlantic Blvd & 1st St (32) | 12% of crashes have no location (corner counts undercount) |
| Pasadena | yes (1823 intersections, 328 signalized) | pop 136,969, 22.96 sq mi, 352.7 road-mi | yes (e2e) | 5,591 injury crashes, 46 killed, 359 KSI; top corner Lake Ave & Orange Grove Blvd (49) | 10% of crashes have no location (corner counts undercount) |
| Azusa | yes (519 intersections, 47 signalized) | pop 49,031, 9.661 sq mi, 95.5 road-mi | yes | 1,046 injury crashes, 20 killed, 155 KSI; top corner Arrow Hwy & Cerritos Ave & Hollenbeck Ave (34) | low year(s) in CCRS: 2023 (62 vs median 124), 2024 (53 vs median 124); top corner is on the city line |
| Baldwin Park | yes (596 intersections, 66 signalized) | pop 70,138, 6.632 sq mi, 116.7 road-mi | yes | 1,615 injury crashes, 8 killed, 112 KSI; top corner Garvey Avenue North & Merced Ave & Puente Ave (35) | 16% of crashes have no location (corner counts undercount) |
| Covina | yes (665 intersections, 48 signalized) | pop 49,888, 7.035 sq mi, 119.7 road-mi | yes | 955 injury crashes, 5 killed, 112 KSI; top corner Badillo St & Hollenbeck Ave (23) | - |
| Duarte | yes (321 intersections, 15 signalized) | pop 22,184, 6.709 sq mi, 53.3 road-mi | yes | 399 injury crashes, 6 killed, 55 KSI; top corner Buena Vista St & Duarte Rd (17) | - |
| Glendora | yes (897 intersections, 54 signalized) | pop 50,926, 19.51 sq mi, 164.4 road-mi | yes (Dec 2) | 1,266 injury crashes, 8 killed, 124 KSI; top corner Gladstone St & Sunflower Ave (27) | 13% of crashes have no location (corner counts undercount) |
| Irwindale | yes (77 intersections, 23 signalized) | pop 1,377, 8.824 sq mi, 40.1 road-mi | yes (Dec 2) | 613 injury crashes, 13 killed, 69 KSI; top corner Arrow Hwy & Live Oak Ave (27) | pop 1,377: per-resident rates are meaningless (industrial city, 55.7 KSI per 10k is not comparable); 26% of crashes have no location |
| La Puente | yes (377 intersections, 29 signalized) | pop 37,142, 3.478 sq mi, 67.7 road-mi | yes | 816 injury crashes, 13 killed, 90 KSI; top corner Amar Rd & Unruh Ave (37) | low year(s) in CCRS: 2019 (73 vs median 107), 2022 (72 vs median 107), 2023 (75 vs median 107); top corner is on the city line |
| Monrovia | yes (477 intersections, 44 signalized) | pop 37,571, 13.632 sq mi, 94.7 road-mi | yes | 1,087 injury crashes, 3 killed, 43 KSI; top corner Duarte Rd & Mayflower Ave (31) | 11% of crashes have no location (corner counts undercount) |
| San Marino | yes (342 intersections, 27 signalized) | pop 12,216, 3.766 sq mi, 59.6 road-mi | yes | 484 injury crashes, 2 killed, 13 KSI; top corner Huntington Dr & San Marino Ave & Sierra Madre Blvd (13) | low year(s) in CCRS: 2022 (14 vs median 56), 2023 (29 vs median 56); small numbers, don't rank on KSI |
| Sierra Madre | yes (228 intersections, 2 signalized) | pop 10,940, 2.951 sq mi, 38.1 road-mi | yes | 96 injury crashes, 0 killed, 9 KSI; top corner Sierra Madre Blvd & Mountain Trail Ave & Mountain Trl (6) | low year(s) in CCRS: 2024 (8 vs median 12); 22% of crashes have no location (corner counts undercount); small numbers, don't rank on KSI |
| South El Monte | yes (203 intersections, 24 signalized) | pop 19,287, 2.844 sq mi, 42.2 road-mi | yes | 784 injury crashes, 14 killed, 96 KSI; top corner Garvey Ave & Rosemead Blvd (49) | - |
| South Pasadena | yes (331 intersections, 37 signalized) | pop 26,068, 3.409 sq mi, 60.9 road-mi | yes | 583 injury crashes, 3 killed, 46 KSI; top corner Huntington Dr & Garfield Ave (16) | 11% of crashes have no location (corner counts undercount); top corner is on the city line |
| West Covina | yes (1388 intersections, 84 signalized) | pop 107,037, 16.036 sq mi, 259.8 road-mi | yes | 2,858 injury crashes, 50 killed, 214 KSI; top corner Amar Rd & Azusa Ave (52) | 13% of crashes have no location (corner counts undercount); top corner is on the city line |

Not in the table: Temple City (live site, TIMS). Covina and Rosemead boundaries come from OSM relation ids (`_OSM_RELATION` in `src/cities.py`); their name searches return the wrong polygon.
