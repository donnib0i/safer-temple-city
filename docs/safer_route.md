# Lower-crash route: does it work?

**Driving: yes on the test written in advance, but the size of the gain is uncertain. Walking: no, it failed its test.**
"Nobody has this" is not true in general (see Prior art). Page: `/route/`, built, **off by default**.

## How it works, in plain words
1. One street map of all 21 cities (OpenStreetMap), with one-ways and turn bans. No freeways or ramps: their crashes aren't in our data.
2. Every corner and street piece gets an estimate of injury crashes a year: what places like it usually see, blended with its own record.
   Few crashes on record -> lean on similar places. Zero crashes never means zero risk.
3. Divide by the traffic there. That gives crashes **per trip**, so a busy road isn't punished just for being busy.
4. Cost of a route = time + strength x crashes per trip. Try six strengths, keep the lowest-crash route that is at most 20% **and** at most
   4 minutes longer than the fastest.

## Driving: results on 2022-2026, years the model never saw
2,500 made-up trips (corner on a home street to a school or a busy street, median 8 min). Fit on 2016-2021.

| Route | Minutes added | Crashes per million trips | Lower-crash route compared with it |
|---|---|---|---|
| **Lower-crash route** | +0.78 | **2.68** | |
| Fastest streets | 0 | 3.48 | **-23%** (95%: -29 to -17) |
| Avoid big roads (best simple rule) | +0.92 | 3.48 | **-23%** (-29 to -17) |
| Stay on big roads | +0.51 | 3.61 | -26% (-31 to -21) |
| Fewest left turns | +0.66 | 3.77 | -29% (-35 to -23) |

Same routes, other traffic numbers (rule 5):

| Traffic numbers used to score | vs fastest | vs the best simple rule |
|---|---|---|
| Counted where we have them (main) | -23% (-29 to -17) | -23% (-29 to -17) |
| Typical number per kind of road | -13% (-17 to -9) | -17% (-22 to -11) |
| Side streets at half | -18% (-24 to -11) | -19% (-25 to -12) |
| Side streets at double | -26% (-31 to -20) | -17% (-23 to -11) |

- **Pass** by the rules below: beats the best simple rule, interval clear of zero, same direction with every set of traffic numbers.
- 81% of trips change route; those take 0.96 min longer. Per trip: 61% better, 21% same, 18% **worse**.
- Without trips through Temple City (other source): -23% vs fastest, -24% vs the best simple rule.
- **Plain crash counts, no traffic:** 24% fewer than the fastest, but **8.5% more than "avoid big roads"** (+3.5 to +13.7). The win over that
  rule exists only per trip. If you don't accept dividing by traffic, avoiding big roads wins.

<details><summary>By city (trips starting there, vs fastest)</summary>

| City | Trips | Change (95%) |
|---|---|---|
| Alhambra | 148 | -11% (-25 to +2) |
| Arcadia | 162 | -19% (-30 to -8) |
| Azusa | 93 | -28% (-45 to -7) |
| Baldwin Park | 112 | -23% (-35 to -8) |
| Covina | 139 | -42% (-66 to -10) |
| Duarte | 65 | -19% (-33 to -3) |
| El Monte | 138 | -20% (-28 to -10) |
| Glendora | 192 | -15% (-26 to -1) |
| Irwindale | 16 | -10% (-29 to +9) |
| La Puente | 76 | -14% (-29 to -4) |
| Monrovia | 106 | -20% (-32 to -7) |
| Monterey Park | 119 | -19% (-34 to -2) |
| Pasadena | 361 | -25% (-36 to -14) |
| Rosemead | 76 | -8% (-23 to +10) |
| San Gabriel | 87 | -22% (-38 to -6) |
| San Marino | 75 | -34% (-51 to -11) |
| Sierra Madre | 46 | -25% (-40 to -6) |
| South El Monte | 33 | -23% (-43 to -0) |
| South Pasadena | 79 | -20% (-35 to -2) |
| Temple City | 79 | -17% (-31 to -0) |
| West Covina | 298 | -30% (-46 to -13) |
</details>

## Walking: failed
Rule: beat the best of "avoid big roads" / "stay on big roads", interval not touching zero, assuming 4 times as many walkers on big roads.

| Walkers on big roads | vs fastest walk | vs "avoid big roads" |
|---|---|---|
| Same as side streets | -13% (-18 to -8) | -2% (-7 to +3) |
| **4 times (the rule)** | -11% (-16 to -5) | **-6% (-11 to +1): touches zero, fail** |
| 10 times | -8% (-15 to 0) | -9% (-16 to -1) |

Costs 0.41 min. Crash history adds nothing measurable over road type alone (-2%, -6 to +2). So there is no walking mode.

**Order of events, checked in the old session's log and the commits (Dec 30 2026):** walking rules 11:49:38. First try on 2016-2021 only
(11:50): crash weight too weak, +0.05 min. Weight raised and tried again on 2016-2021 only, committed 11:52:01. Then the 2022-2026 check, once,
11:53:06. So `safer_route_walk_final.json` is **after** the fix, and the walking routes were not scored on 2022-2026 before it. Nothing was rerun.
One caveat: the driving result on 2022-2026 (which includes crashes that hurt walkers) had been seen 28 seconds before the walking rules were
written, so those rules weren't written blind to that period.

## The rules, written down before looking at 2022-2026
1. Fit on 2016-2021 only. Any choice (how hard to weigh crashes, model form) is made inside those years: fit 2016-2019, check 2020-2021.
2. Score = injury crashes that really happened in 2022-2026 on the streets and corners of a route, divided by the vehicles that
   passed there. That is crashes **per trip**, not crashes per street.
3. Every method picks its route for the same trips under the same cap: at most 20% and at most 4 minutes longer than the fastest.
4. Dumb baselines: avoid big roads, fewest left turns, stay on big roads. The bar is the **best** of the three.
5. Pass = lower held-out risk than the best baseline, 95% interval not touching zero, **and** the same direction when the traffic
   volumes are swapped for rough ones (typical volume per kind of road; small streets at half and at double the guess).
   Reason: a wrong volume would be wrong in both the fit and the check, so it could fake a win.
6. Under-counted city-years are left out of both sides, and each city is scaled for crashes with no location.

**Locked before the final run (from 2016-2021 only):** the route's model trusts the counted volumes halfway (log scale) between the count
and the typical volume for that kind of road. Fully trusting them looked best on the main check (30% lower risk than the fastest route)
but almost vanished with rough volumes (4%), so part of that gain was probably errors in the volumes. Halfway had the best worst case.

**Walking, rules written before its run:** same trips-and-cap test, on crashes that hurt a person walking. Nobody counts walkers here, so
"per walk" needs a guess of how many more people walk a big road than a side street: the route's model assumes 4 times, and the check is
repeated at 1 (no difference), 4 and 10 times. Pass = beats the best of "avoid big roads" and "stay on big roads", interval not touching
zero at 4, same direction at 1 and 10. Biking is not tested: no bike volumes and no bike-lane data in the model.

## Independent check (Dec 30 2026)
A separate reviewer agent (read only) audited both tests. It found no crash data from the check years in the fit, the strength or the route choice.
It gave **pass** for driving and **fail** for walking, and said not to use driving as a safety claim until its open questions were run.
They were run after the result was known, so they are stress tests, not a second clean test (`src/safer_route_audit.py`):

| Question | Answer |
|---|---|
| Could wrong traffic numbers fake the win? | **Partly, yes.** See below. |
| Lefts and side-street entries cost more risk? (x2, x3) | Still ahead: -15 to -20% vs fastest, -13 to -23% vs the closest simple rule |
| Suspiciously low counts on bigger roads (3% of their length) | Set to typical: -17% vs fastest, -19% vs avoid big roads |
| A few places carry it? | Without the 10 areas that matter most: -16% vs fastest. Without 50: -11% (-18% vs the closest simple rule) |
| Stronger simple rules, tuned on 2016-2021, plus "fewest lights" and "fewest corners" | -22% or better; -11% or better with typical traffic |
| Other made-up trips (3 sets), 12 refits on redrawn crashes, no lights or lanes in the model | -20 to -24% vs fastest |
| Wider areas in the interval (4,000 and 8,000 ft) | Same intervals within a point |
| Is the statistical model needed? | **Barely.** Past crashes divided by traffic, no model, does about as well (3% worse; 1% better with typical traffic) |

**Wrong traffic numbers.** Side streets have almost no counts (6% of residential miles), so most use one typical number. Where we have both, the
typical number is off by a lot (spread 0.8 on a log scale, about 2x either way). A street that is busier than we think looks dangerous in both
periods, which fakes a win. We built a made-up world where crash history tells you nothing new and only the traffic numbers are wrong:

| Hidden error in traffic numbers | Gain of crash history over road type, measured | Really there |
|---|---|---|
| 0.5 | -2 to -4% | +2 to +3% (none) |
| 0.8 on every street (worst case) | -11 to -15% | +5 to +7% (none) |
| Our real result | -16% | unknown |

In the worst case nearly all of what crash history adds could be fake. The route would still really beat the fastest by 11 to 13% and avoiding
big roads by 3 to 6% there, because it also avoids road types with more crashes per trip (true in that world by construction).
**Our reading (a judgment, not a computed interval): the pass stands, and the real gain vs the fastest is likely between about 10% and 23%.** Real counts on side streets would settle it.

## Prior art: is it true that nobody has this?
**No.** The idea is old and parts of it are in products. We found no public tool for these cities, and none that shows a held-out test like this one.
One evening of searching, so "we found none", not "there is none".

| Who | What it does | Not the same because |
|---|---|---|
| [Google Maps, 2021](https://blog.google/products/maps/google-maps-101-ai-power-new-features-io-2021/) | Prefers routes with less hard braking when the time is about equal | Phone data, no crash records mentioned, doesn't show you the trade |
| [Waze, 2023](https://blog.google/waze/crash-history-alerts-arrive-to-the-waze-map/) | Alerts before a crash-prone road, from crash history | The announcement describes a warning, not another route |
| [SAFERout NYC](https://zekebergida.github.io/saferout_nyc) | Walking and biking routes compared by past crashes | New York, raw counts, no traffic, no test described |
| [enRoute, UC Berkeley 2023](https://www.ischool.berkeley.edu/node/17521) | Scores running routes with pedestrian crashes and assaults | Student project, Toronto |
| [Krumm & Horvitz, Microsoft](https://www.microsoft.com/en-us/research/publication/risk-aware-planning-methods-case-study-safe-driving-routes/) | Crash risk per road + shortest path: the same core method | Research. Their safest route took 1.7 times as long for half the risk |
| [UBC, 2023](https://apsc.ubc.ca/news/2023/new-algorithm-maps-safest-routes-for-city-drivers) | Safest route from drone near-miss data | Small part of downtown Athens |
| [Texas A&M, 2022](https://engineering.tamu.edu/news/2022/02/cven-navigation-tools-could-steer-drivers-to-shortest-but-not-safest-route.html) (search summary only, page not read) | Shortest vs safest between Texas cities | Highways between cities |

What is different here: local streets of 21 cities, free, shows both routes and the cost in minutes, weighs by traffic, runs on your device, and
publishes a test on later years with its failures. Say **that**, not "nobody has done this".

## Limits
- Past police reports, not a prediction. Never call it "safe" or "safest". No claim about any one driver or about how bad a crash would be.
- Sends more driving onto neighborhood streets: 25% of the distance vs 11% for the fastest. People there may not like it, and if many
  drivers did it the numbers would change.
- About 11% of crashes have no usable place (34% in Irwindale). Each city is scaled up evenly, which assumes they're missing at random.
- Traffic: federal counts from 2020, typical numbers elsewhere. Times are usual speeds, not live. Streets are today's map.
- Trips are made up, and stay inside the 21 cities. Which years count as under-counted was decided with later years in view (2 city-years).
- 2022-2026 was used before to validate the corner scores on this site, so it isn't an untouched period for this kind of model.
- The page's estimates are refitted on 2016 to June 2026. The method is the tested one; that exact fit can't be tested yet.
- Temple City counts come from TIMS, the rest from CHP. The page says so when a trip touches it.

## Say / don't say
- OK: "In a test on later years, the lower-crash route had about 23% fewer crashes per estimated trip than the fastest streets (13 to 26% depending
  on the traffic numbers), for about 47 more seconds."
- Not OK: "23% safer", "cuts your risk", "prevents crashes", "nobody has this", anything about walking.

## Run it
```
python -X utf8 src/safer_route_fetch.py && python -X utf8 src/safer_route_graph.py      # PC only: streets + traffic counts
python -X utf8 src/safer_route_test.py final                                            # the driving test (about 3 min)
python -X utf8 src/safer_route_audit.py saved|robust|null                               # the audit's questions
python -X utf8 src/safer_route_export.py                                                # -> data/route/ (committed, totals only)
python -X utf8 src/safer_route_parity.py                                                # page's JavaScript = tested Python?
python -X utf8 scripts/build_sgv_site.py --route                                        # preview; config/route.json switches it on for good
```
