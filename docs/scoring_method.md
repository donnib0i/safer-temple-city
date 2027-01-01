# How corners are scored, and where the method is weak

For anyone who has to defend the ranking in front of a city. Written Dec 31 2026 from the code, not from memory.
Scores, ranks and data were not changed. Figures marked **[rerun]** were computed for this note on the El Monte or 20-city CHP data; the rest are
in [model_validation.md](model_validation.md) and [model_validation_all_cities.md](model_validation_all_cities.md).

**Short version:** the score is a fair first list of corners to look at. It mostly ranks where reported injury crashes pile up. It doesn't say
which corner is worst for the traffic it carries, which has the most deaths, or what to build.

## The score in plain words

1. Count the injury crashes police reported at a corner (`src/match.py`: nearest corner within 250 ft, or the one matching both street names).
2. Estimate what's typical for a corner like it: kind of street, 4 legs or fewer, signal, lanes, marked crosswalks (`fit_nb` in `src/risk_model.py`).
   Temple City also uses schools and bus stops within 1/4 mile.
3. Mix the two. This is called empirical Bayes. It keeps one unlucky year from sending a quiet corner to the top.
4. Sort the city's corners by the result (injury crashes a year) and show the place in line as 0 to 100 (`score()`).

Each city is fitted and ranked on its own. An 80 in Alhambra and an 80 in Azusa are different crash rates.

## One corner, start to finish: Valley Blvd & Baldwin Ave, El Monte

Traced with the repo's own functions on the CHP data on this PC. The result matches the
[published report](https://safer-sgv.vercel.app/el-monte/valley-blvd-and-baldwin-ave/): score 100, rank 1 of 759, 5.31 a year, typical 4.45, 3% / 97%.

| Step | Number |
|---|---|
| Data | Jan 6 2016 to Jun 30 2026 = 10.483 years |
| Crashes matched here | **56** (7 killed or seriously injured someone) |
| Starting rate: a small corner on home streets, no signal, before lanes | 0.0372 a year |
| x major street | 3.797 |
| x 4 legs | 2.125 |
| x signal | 1.821 |
| x 6 lanes (1.300 per lane, six times over) | 4.817 |
| x 10 marked crosswalks | 1.690 |
| = typical rate | **4.445 a year**, or 46.59 over the whole period |
| Spread between similar corners (alpha) | 0.6430 |
| Weight on "typical" = 1 / (1 + 0.6430 x 46.59) | **0.0323** |
| Mix = 0.0323 x 46.59 + 0.9677 x 56 | 55.70 crashes |
| Per year = 55.70 / 10.483 | **5.31** |
| Highest of 759 corners | **100** |

(The factors are rounded, so multiplying them by hand gives 4.44 to 4.45.)

*To repeat it:* `full_scores(load_city("el-monte"))` with `merge_split` set to `False`. The live corner pages were built before the Dec 29 fix
that joins leftover junction pieces. With that fix El Monte has 758 corners, and this one has typical 4.43, still 5.31, still 100.

*Not possible here:* a Temple City trace. Its raw TIMS files aren't on this PC.

**Where the mixing matters: two El Monte corners with 5 crashes each [rerun]**

| Corner | Typical, a year | Weight on its own record | Result, a year | Score |
|---|---|---|---|---|
| Klingerman St & Maxson Rd | 0.13 | 47% | 0.30 | 72 |
| Peck Rd & Fineview St | 2.52 | 94% | 0.59 | 83 |

Same record, different score, because one sits on a much bigger street. An engineer will notice that the second corner has *fewer* crashes than its
type and still scores higher. That's how this measure works: it ranks expected crashes, not "worse than it should be".

## Hard questions

**1. Is this the Highway Safety Manual method?**
Partly. Ranking by expected crashes with empirical Bayes is one of the manual's screening measures, and it corrects for regression to the mean
([HSM ch. 4, 2009 draft](https://ftp.granit.unh.edu/submissions/NHDOTOUT/craig/HSM/Chapter%204_NetworkScreening.pdf), Exhibits 4-8 and 4-19). The weight formula
is the same as the manual's (Equation C-9, [Part C draft](https://ftp.granit.unh.edu/submissions/NHDOTOUT/craig/HSM/PartC_Introduction%20and%20Application%20Guidance.pdf)).
But the manual's own prediction formulas require daily traffic volumes, and ours has none. Say "based on" the manual, not "the manual's method".

**2. Where is the traffic volume?** *Weakest point.*
It isn't there. Street type, lanes and signals stand in for it. So a high score can simply mean a busy corner, and we can't say what the risk is per car
or per person crossing. Caltrans tells cities to bring in exposure data because crash counts alone "can sometimes provide misleading information"
([Local Roadway Safety Manual 2026](https://dot.ca.gov/-/media/dot-media/programs/local-assistance/documents/hsip/2026/lrsm2026final.pdf), section 2.7).
The defense: for "where do the most people get hurt", total crashes is the right thing to rank. It's the wrong thing for "which corner is badly designed".

**3. A death counts the same as a sore neck?** *Weak.*
Yes. All injury crashes count once. Severity is shown next to the score but isn't in it. Weighting was tried in one form (each corner's own severe share)
and lost on the 2015-2021 Temple City selection split. Severe crashes at one corner are few, so the manual warns that severity weights can overemphasize places
with a small number of them (Exhibit 4-20). It still matters a lot. El Monte's top 20 under other rules **[rerun]**:

| Rank by | Same corners in top 10 | Same in top 20 | First place |
|---|---|---|---|
| Plain crash count | 10 | 20 | Valley & Baldwin |
| Crash cost, Caltrans 2026 values, no smoothing | 4 | 12 | Valley & Baldwin |
| Crash cost, smoothed (minor injuries at a flat $150,000) | 5 | 15 | Valley & Baldwin |
| Killed or seriously injured crashes only | 4 | 10 | Valley & Baldwin |
| Walking and biking crashes only | 6 | 12 | Garvey & Santa Anita |
| Crashes above what's typical | 4 | 10 | Peck & Valley (see question 6) |

Half the list changes with the question. A council should pick the question first.

**4. How is this different from a High Injury Network?**
SCAG's regional network uses only fatal and serious crashes, five years of them, on one-mile stretches of street, and keeps the stretches that hold
65% of victims. SCAG also says such a network "is not an assessment of whether a street or location is dangerous", and that analysis at single
intersections "has a high level of variability" ([method, 2022](https://ftip.scag.ca.gov/sites/default/files/2024-05/scag-hin-methodology-072022.pdf)).
Ours uses all injury crashes at single corners. That gives more data per corner and less focus on deaths. If a city already has a network, show both.

**5. If it nearly equals a plain count, what is the model for?**
At the top, very little. In the 20 cities on CHP data, 17 to 20 of the top 20 corners are the same as sorting by crash count **[rerun]**.
The model helps in the middle and bottom of the list, where one or two crashes would otherwise decide the order. Don't sell it as more than that.

**6. Are the inputs right?** *We found a mistake.*
Lanes, signals and crosswalks come from OpenStreetMap, which volunteers edit. One error is ours: where a freeway or ramp touches a corner, the corner's street
type is "motorway", the formula has no such type, and it's **treated like a home street**. That's 100 corners in 15 cities **[rerun]**. Peck Rd & Valley Blvd in El Monte
shows as 4.9 times its "typical" 0.92. If the corner is treated as a major street instead, typical becomes 2.84, the ratio 1.7, and the corner moves from rank 6 to 3.
Rosemead Blvd & Glendon Way in Rosemead would go from 11 to 4. High-crash corners by freeways are probably ranked too low, and "times typical" there shouldn't be quoted.

**7. Is 99 really different from 95?** *Weak.*
The 0 to 100 number is a place in line, and it hides the size of the gaps. El Monte **[rerun]**:

| Score | Injury crashes a year |
|---|---|
| 50 | 0.12 |
| 60 | 0.16 |
| 90 | 1.1 to 1.2 |
| 95 | 2.1 to 2.3 |
| 99 | 4.2 to 5.0 |
| 100 | 5.3 |

From 50 to 60 is one more crash every 20 years or so. From 90 to 99 is about four times as many. Also, 303 corners with **no** reported crash still get a score, as high as 56 in El Monte
and 85 in Sierra Madre.

**8. How sure is the order?**
Not very, from one place to the next. Drawing from the model's own uncertainty 4,000 times, Valley & Baldwin is first in 36% of draws and lands between 1st and 9th in 95%
of them. The corner ranked 10th lands between 2nd and 22nd; the 50th, between 30th and 88th **[rerun]**. That leaves out errors in the map data and the formula, so the real
ranges are wider. Say "among the highest", not "number one".

**9. What about crashes nobody reported?** *Weak, and we can't fix it.*
A review of hospital-linkage studies put police reporting at 44 to 75% for pedestrian crashes and 7 to 46% for bicycle crashes, with the caution that linking records is
itself imperfect ([UC Berkeley, 2018](https://its.berkeley.edu/node/3085)). Those are other places and years, not San Gabriel Valley figures. If reporting differs by neighborhood, the
ranking is tilted against the places that report less. Some city-years also look short in the state file, and the score treats them as full years.

**10. Why ten years?**
More years mean steadier counts at quiet corners, but a corner rebuilt in 2022 still carries its old crashes. SCAG chose five because ten "may be too long, spotlighting problems
that have since been resolved". Using only July 2021 to June 2026 in El Monte keeps 17 of the top 20 and puts Garvey & Peck first **[rerun]**. We have no list of rebuilt corners. Ask the city.

**11. Why 250 feet?**
It's a choice, and it can pull in crashes at driveways that have nothing to do with the corner. At 150 or 100 feet, El Monte keeps all of the top 10 and 19 of the top 20, though Garvey & Peck
moves to first **[rerun]**. At 250 feet, 477 of El Monte's 3,696 crashes match no corner and aren't in any score. Two close corners can also trade crashes.

**12. What about corners on a city line?**
They're likely undercounted. A crash is filed under the city named on the report, and each city is scored only on its own file.

**13. Did you test it on data it hadn't seen?**
Yes: fitted through 2021, checked on 2022 to June 2026 for where someone was killed or seriously injured.
- Sorting all corners (ROC-AUC, 0.5 is a coin flip): ahead of the plain count in 19 of 21 cities, with a typical gain of 0.037. In El Monte it's 0.848 against 0.836, too close to call.
- Top 20 corners, the part a city would use: ahead in 6 cities, tied in 5, behind in 10. **About a tie.**
- Size of the numbers: El Monte had 1,540 crashes in the check years against 1,260 expected, so 22% more than the model said.

**14. How far does that test go?**
- "19 of 21" includes Temple City, where the model was designed. Without it, 18 of 20.
- The cities are neighbors with the same police reporting system and period, so they aren't 21 fully separate experiments. The quoted p = 0.0001 assumes they are.
- One set of model choices, made on Temple City, was used everywhere. The numbers inside are refitted per city, but nobody checked whether each city needs different inputs.
- The published scores use every year through June 2026. The *method* was tested; those exact scores can't be until more years pass.
- 2022 to 2026 has now been looked at several times. The next honest test needs new data.
- It tests finding crash locations. It doesn't test whether fixing a corner would prevent crashes.

**15. So which corner should we fix first?**
The score can't answer that. Use it for a shortlist, then look at severity, who was hurt, traffic counts, recent changes and the site itself. The Caltrans manual also calls for field assessments before
choosing (section 2.8).

## What the live site says today

Checked Dec 31 2026 on safer-sgv.vercel.app. The city map page gives one sentence. The ranked list (`/<city>/corners/`) and the printed reports have a real explanation at the bottom, including the missing
traffic counts. Nothing next to "Risk score 100 of 100" on the map links to it.

| Live wording | Problem |
|---|---|
| "trusted more the more crashes it has" (list) and "the more crashes a place has, the more its own record counts" (report) | **Wrong.** The weight depends on how many crashes are *typical* there, not on how many it had. See the two 5-crash corners above |
| "Traffic engineers fix this with the Highway Safety Manual's empirical Bayes method, and so does this score" | Leaves out that the manual's formulas use traffic volumes |
| "Which corners in El Monte need fixing first?" and "which corners to fix first" (`/compare/`) | The score doesn't measure need or what a fix would do |
| "It ranks where crashes are likely" | Clashes with "It isn't a prediction" on the city page |
| "19 of 21 ... (CHP CCRS data, fit 2016-2021)" (Temple City) | One of the 21 is Temple City itself, on TIMS data from 2015. The top-20 tie isn't mentioned |
| "4.9x ... typical for its type", "Busiest road here is motorway" (Peck & Valley) | The street-type mistake in question 6. "Busiest" also means the map's street class, not measured traffic |
| "Tested honestly" | Say what was tested and let readers judge |

These are in the older templates (`site_src/risk/`, `site_src/sgv/`) and were not edited here. The city page's sentence was corrected in `en.json`.

## Recommended changes, in order (Dante decides)

| # | Change | Why | Cost | How to test it |
|---|---|---|---|---|
| 1 | Give freeway-ramp corners the type of their biggest city street, and correct the wrong sentences above | Known mistakes, 100 corners | Half a day plus a rebuild | Unit test on a ramp corner; rerun the 2022-2026 check; list every corner that moves more than 5 places |
| 2 | Show "about 5 injury crashes a year" and a rank range next to the score, or bands instead of 0 to 100 | The score overstates small gaps | 1 day | Ask 5 people what 99 against 95 means, before and after; check that ranges from 2016-2021 hold in later years about 95% of the time |
| 3 | Freeze today's scores with a date and a file hash | The only clean future test, and nearly free | 1 hour | Score 2027 crashes once, with the measure written down now |
| 4 | Add traffic volume to the typical rate. The route study already uses federal 2020 counts, though few side streets have any | The first question an engineer will ask | 2 to 3 days | Same rule as before: keep it only if it wins on the selection years; check errors at low, middle and high volume; repeat with rough volumes |
| 5 | Add a second list ranked by severity (smoothed, Caltrans costs), with the current list kept | Cities fund deaths and serious injuries first | 1 to 2 days | Share of later killed-or-serious crashes in the top 20, against the current list and a plain count |
| 6 | Add "more crashes than typical" as a column. `excess_per_yr` is already computed | Closer to "something is wrong here" | Half a day, **after 1 and 4** | Does the excess in 2016-2021 show up again in 2022-2026? |
| 7 | Handle under-counted years, and pool crashes across city lines | Fairer inputs | 2 days | Compare ranks before and after; hand-check 10 border corners |

Do 1 to 3 before any council meeting. Have 4 at least planned.

## Routing: Dijkstra, A* and the big engines

**What the route tool does now** (branch `sgv-safer-route`, built, switched off). Every street direction is a step with a cost:
`cost = seconds + strength x estimated crashes per million trips`. Dijkstra's algorithm always extends the cheapest path found so far, so when it reaches the destination no cheaper path is left.
The tool runs it once for the fastest route and once for each of six strengths, then keeps the lowest-crash route that is at most 20% **and** at most 4 minutes longer.
Turns cost time too, so it searches from street to street, not corner to corner.
- Testing: SciPy's `dijkstra` in `src/safer_route_paths.py`.
- On the page: about 25 lines of JavaScript (`search` in `site_src/sgv_route/core.js`) that run on the visitor's own device.
- `src/corridors.py` uses NetworkX's Dijkstra to follow a road from end to end.

**Dijkstra and A\***: same answer, different amount of searching. `S` start, `E` end, `o` corners checked.

```
   Dijkstra: spreads in every direction      A*: leans toward the destination

        . o o o o o . .                           . . . . . . . .
        o o o o o o o .                           . . o o o o . .
        o o S o o o E .                           . o S o o o E .
        o o o o o o o .                           . . o o o o . .
        . o o o o o . .                           . . . . . . . .

   ranks by: cost so far                     ranks by: cost so far + a guess of what's left
```

The guess must never be too high, or A* can miss the best route. Straight-line distance at the fastest speed on the map is a guess that works here, since crash cost only adds.

**Would a bigger engine beat it?**

| Engine | Good at | Fit here |
|---|---|---|
| [OSRM](https://github.com/Project-OSRM/osrm-backend) | Very fast at large scale | Costs can be [loaded from a file](https://github.com/Project-OSRM/osrm-backend/wiki/Traffic), but each strength needs its own prepared copy |
| [Valhalla](https://valhalla.github.io/valhalla/concepts/costing/dynamic-costing/) | Changing the cost at request time | A crash cost means writing C++ |
| [GraphHopper](https://github.com/graphhopper/graphhopper/blob/master/docs/core/custom-models.md) | Per-request rules in JSON | The rules use attributes it already knows; ours would need adding in Java |
| [pgRouting](https://docs.pgrouting.org/latest/en/pgr_dijkstra.html) | Cost is a column in a database query | Easiest to adapt, but needs a running PostgreSQL server |

**Pick: keep what's there.** All four need a server and send people's trips to it. The current search covers all 21 cities (67,052 street directions) and does all seven runs in about 0.1 seconds
(median of 180 random trips in Node on this PC; 0.3 at worst; not timed on a phone). If phones turn out slow, add A* to the same function. **Backup: pgRouting**, if the site ever needs trips on a server.
An engine wouldn't improve the part that's uncertain, which is the crash and traffic numbers.

## Sources and what wasn't checked
- HSM chapters are the 2009 draft hosted by New Hampshire's GRANIT, because the final manual is sold by AASHTO. Check exhibit numbers against the final before quoting.
- Crash costs: Caltrans LRSM v1.8 (May 2026), Appendix D: $2,379,000 per fatal or severe crash at a signal, $3,784,000 without one, $213,000 visible injury, $121,000 complaint of pain.
- Background on the method: Hauer and others, [Estimating Safety by the Empirical Bayes Method: A Tutorial](https://journals.sagepub.com/doi/10.3141/1784-16) (2002). Only the abstract was available.
- FHWA's screening pages refused automated access and weren't read. The Berkeley review was read as an abstract.
- Engine claims come from each project's own pages. The C++, Java and "own prepared copy" points are our reading of them. None was installed.
