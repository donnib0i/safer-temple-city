# City reel template (Safer SGV)

A 20 to 30 second vertical reel (9:16) for one city. Fill the `{{blanks}}` from that city's
`data/cities/<slug>/outputs/key_stats.json` (the field paths are written next to each blank) and
`data/reference/sgv_cities.csv`. **Every number on screen has to come from those two files.** If a
blank has no number behind it, cut the line, don't round it up.

Rules carried over from Safer Temple City:
- Source on screen, every time: "UC Berkeley TIMS / SWITRS, reported injury crashes, {{first year}}–{{last year}}".
- "Reported injury crashes" not "accidents". Not "the most dangerous intersection in America".
- No crash photos, no victims, no case numbers, no exact times or dates of a single crash.
- First person singular ("I mapped..."), it's one person's project. Don't say "we".
- Last full year only for year-over-year claims (the newest SWITRS year is provisional).
- Compare cities by **rates** (per 1,000 residents or per road-mile), never raw counts: Pasadena has 100x
  Irwindale's population.

## Fill-in sheet

| Blank | Where it comes from |
|---|---|
| `{{city}}` | `city` |
| `{{years}}` | `first_date` → `last_date` (years only) |
| `{{crashes}}` | `counts.crashes` |
| `{{people_hurt}}` | `counts.people_hurt_or_killed` |
| `{{killed}}` | `counts.people_killed` (victims file) |
| `{{ksi}}` | `counts.people_ksi` (killed or seriously injured) |
| `{{walk_bike_ksi}}` | `counts.walk_bike_ksi_people` |
| `{{top1}}`, `{{top1_n}}` | `where.top10[0].name`, `.crashes_total` (check `in_city`; if `on_boundary` is true, say "on the {{city}} line") |
| `{{top2}}`, `{{top3}}` | `where.top10[1]`, `[2]` |
| `{{slot}}`, `{{slot_n}}` | `when.busiest_slot`, `when.busiest_slot_crashes` |
| `{{worst_hour}}` | `when.worst_hour` |
| `{{after_school}}` | weekday 3–6 PM crashes (`key_stats.md` "busiest weekday 3-hour window" line, only if that window *is* 3–6 PM) |
| `{{top_factor}}` | first key of `why.top_factors` |
| `{{per_1k}}` | `{{crashes}}` ÷ years ÷ `population` × 1,000 (sgv_cities.csv). Show 1 decimal. |
| `{{schools_near}}` | schools within 1/4 mile of `{{top1}}` (`data/cities/<slug>/reference/schools.geojson`, OSM, check the names) |

## Hook options (first 1.5 seconds, text on screen + voice)

Pick one. The best hook is the one with the most specific, checkable number.

1. "{{top1}}. {{top1_n}} injury crashes since {{first year}}. That's {{city}}'s #1." (map zooms to the corner)
2. "If you live in {{city}}, this is the corner to be careful at." (pin drops on {{top1}})
3. "{{people_hurt}} people hurt on {{city}} streets in {{n years}} years. Here's where." (heat map fills in)
4. "The worst time to cross a street in {{city}}: {{slot}}." (clock graphic)
5. "{{walk_bike_ksi}} people walking or biking in {{city}} were killed or seriously hurt since {{first year}}."
6. Local-first (works for a city next to Temple City): "I mapped every injury crash in Temple City. {{city}} asked for theirs, so here it is."
   (only if someone actually asked; otherwise use 1–5)

## Scenes (≈ 25 s)

| # | Time | On screen | Voice / text |
|---|---|---|---|
| 1 | 0–2 s | Hook (above). Big number, city outline on black. | Hook line |
| 2 | 2–6 s | Map of `{{city}}`: every crash as a dot, then the dots collapse into intersection circles. | "Every reported injury crash in {{city}}, {{years}}. {{crashes}} of them." |
| 3 | 6–12 s | Top 3 corners, one at a time, with counts. Street View still or a clean map tile, no crash photos. | "Top three: {{top1}} ({{top1_n}}), {{top2}}, {{top3}}." |
| 4 | 12–17 s | When: bar chart by hour, the `{{slot}}` bar highlighted. | "The busiest time: {{slot}}. Most common cause: {{top_factor}}." |
| 5 | 17–21 s | Who: walk/bike KSI number, school pins within 1/4 mile of {{top1}} if any. | "{{walk_bike_ksi}} people on foot or bike were killed or seriously hurt." |
| 6 | 21–25 s | Site URL + QR. | "Look up your own street: {{site url}}. Link in bio." |
| End card | 1 s | Source line. | — |

Black / grey / white, one accent color for the top corner. Burned-in captions (most people watch muted).
Make a 繁體 / 简体 / Español / Tiếng Việt caption version for the cities where that's most of the audience
(Alhambra, Arcadia, Monterey Park, Rosemead, San Gabriel, Temple City: Chinese; El Monte, Baldwin Park,
La Puente, South El Monte, Azusa: Spanish; Rosemead, El Monte: Vietnamese too). Translations need a
native speaker's read before posting, same rule as the site.

## Caption

```
I mapped every reported injury crash in {{city}} from {{first year}} to {{last year}} ({{crashes}} crashes,
{{people_hurt}} people hurt, {{killed}} killed).

#1 corner: {{top1}} ({{top1_n}} crashes)
Busiest time: {{slot}}
{{walk_bike_ksi}} people walking or biking were killed or seriously injured.

Look up your street (free, no sign-up): {{site url}}
Data: UC Berkeley TIMS / SWITRS, reported injury crashes. Personal project, not a city service.
```

## Hashtags

Pick 5–8, city ones first:
`#{{CityNoSpaces}}` (e.g. #ElMonte #Arcadia #Rosemead #SanGabriel #Alhambra #MontereyPark #Pasadena)
`#SanGabrielValley` `#SGV` `#626` `#LosAngelesCounty` `#VisionZero` `#TrafficSafety` `#StreetSafety`
`#SafeRoutesToSchool` (if the school stat is in) `#WalkableCities` `#DataViz`

## Who to tag

Tag in the post or the caption only when the post is about them, and keep it factual (it's a data post,
not a complaint). The city accounts below are **verified**: each link was read off the city's own homepage
on Nov 29 2026. Everything marked *unverified* needs a quick check (open it, confirm it's the official
account and still active) before tagging.

### City governments

| City | Instagram | X / Twitter | Facebook | Source |
|---|---|---|---|---|
| Temple City | [@connectwithtc](https://www.instagram.com/connectwithtc) | [@ConnectwithTC](https://twitter.com/ConnectwithTC) | [ConnectwithTC](https://www.facebook.com/ConnectwithTC) | templecityca.gov |
| El Monte | *not on homepage* | [@MyElMonte](https://twitter.com/MyElMonte) | *not on homepage* | elmonteca.gov |
| Arcadia | [@arcadiacagov](https://www.instagram.com/arcadiacagov) | [@ArcadiaCAgov](https://x.com/ArcadiaCAgov) | [ArcadiaCAgov](https://www.facebook.com/ArcadiaCAgov) | arcadiaca.gov (also [Nextdoor](https://nextdoor.com/city/arcadia--ca)) |
| Rosemead | [@cityofrosemead](https://www.instagram.com/cityofrosemead) | [@cityofrosemead](https://www.twitter.com/cityofrosemead) | [rosemeadca](https://www.facebook.com/rosemeadca) | rosemeadca.gov |
| San Gabriel | *not found* | *not found* | *not found* | sgch.org homepage lists none; check the footer by hand |
| Alhambra | *not on homepage* | *not on homepage* | *not on homepage* | alhambraca.gov lists only [YouTube](https://www.youtube.com/user/CityofAlhambra) |
| Monterey Park | [@cityofmontereypark](https://www.instagram.com/cityofmontereypark) | [@CityofMPK](https://x.com/CityofMPK) | [CityofMontereyPark](https://www.facebook.com/CityofMontereyPark) | montereypark.ca.gov |
| Pasadena | [@cityofpasadena](https://www.instagram.com/cityofpasadena) | [@pasadenagov](https://x.com/pasadenagov) | [cityofpasadena](https://www.facebook.com/cityofpasadena) | cityofpasadena.net |
| Azusa | *not found* | *not found* | *not found* | azusaca.gov homepage lists none |
| Baldwin Park | [@baldwinpark_cagov](https://www.instagram.com/baldwinpark_cagov) | — | — | baldwinpark.com |
| Covina | [@cityofcovina](https://www.instagram.com/cityofcovina) | [@cityofcovina](https://twitter.com/cityofcovina) | [cityofcovina](https://www.facebook.com/cityofcovina) | covinaca.gov |
| Duarte | *unverified* | *unverified* | *unverified* | cityofduarte.ca.gov blocked the check (403) |
| Glendora | *unverified* | *unverified* | *unverified* | glendoraca.gov didn't load |
| Irwindale | *not found* | *not found* | *not found* | irwindaleca.gov homepage lists none |
| La Puente | [@cityoflapuenteofficial](https://instagram.com/cityoflapuenteofficial) | [@CityofLaPuente](https://twitter.com/CityofLaPuente) | [cityoflapuente](https://www.facebook.com/cityoflapuente) | lapuente.org |
| Monrovia | *unverified* | *unverified* | *unverified* | monroviaca.gov blocked the check (403) |
| San Marino | [@cityofsanmarino](https://www.instagram.com/cityofsanmarino) | [@cityofsanmarino](https://x.com/cityofsanmarino) | [CityofSanMarinoCA](https://www.facebook.com/CityofSanMarinoCA) | sanmarinoca.gov |
| Sierra Madre | *unverified* | *unverified* | *unverified* | cityofsierramadre.com didn't load |
| South El Monte | *not found* | *not found* | *not found* | cityofsouthelmonte.org homepage lists none |
| South Pasadena | *unverified* | *unverified* | *unverified* | southpasadenaca.gov blocked the check (403) |
| West Covina | [@westcovinacity](https://www.instagram.com/westcovinacity) | [@westcovinacity](https://x.com/westcovinacity) | [WestCovinaCity](https://www.facebook.com/WestCovinaCity) | westcovina.gov |

### Local news and community (pitch a story, or tag when they've covered the corner)

| Outlet | Covers | Links (verified from their own site Nov 29 2026 unless marked) |
|---|---|---|
| San Gabriel Valley Tribune | whole SGV | [sgvtribune.com](https://www.sgvtribune.com/), [X @sgvtribune](https://twitter.com/sgvtribune), [Facebook](https://www.facebook.com/SGVTribune). Instagram *unverified*. |
| Pasadena Star-News | Pasadena, Altadena, Sierra Madre, South Pas | [pasadenastarnews.com](https://www.pasadenastarnews.com/), [Facebook](https://www.facebook.com/pasadenastarnews). X / IG *unverified*. |
| Pasadena Now | Pasadena | [pasadenanow.com](https://pasadenanow.com/main/), [X @ePasadenaNow](https://twitter.com/ePasadenaNow), [Facebook](https://www.facebook.com/pasadena.now) |
| Colorado Boulevard | Pasadena, SGV | [coloradoboulevard.net](https://www.coloradoboulevard.net/), [IG @coloradoblvd](https://www.instagram.com/coloradoblvd), [X @coloradoblvdnet](https://twitter.com/coloradoblvdnet) |
| The South Pasadenan | South Pasadena, San Marino | [southpasadenan.com](https://southpasadenan.com/), [IG @southpasadenan](https://www.instagram.com/southpasadenan), [X @SouthPasadenan](https://twitter.com/southpasadenan) |
| LAist | LA region | [laist.com](https://laist.com/), [IG @laistofficial](https://www.instagram.com/laistofficial), [TikTok](https://www.tiktok.com/@laistofficial) |
| Streetsblog LA | street safety, Vision Zero | [la.streetsblog.org](https://la.streetsblog.org/). Socials *unverified*. Best fit for the data angle. |
| Beacon Media (Arcadia Weekly, Monrovia Weekly, etc.) | Arcadia, Monrovia, Duarte, Sierra Madre | *unverified*: beaconmedianews.com didn't load |
| ActiveSGV | walking, biking, safe streets in the SGV | [activesgv.org](https://www.activesgv.org/), [IG @activesgv](https://instagram.com/activesgv), [Facebook](https://facebook.com/activesgv). Most likely to reshare. |
| San Gabriel Valley Council of Governments | regional transportation | [sgvcog.org](https://www.sgvcog.org/) (blocked the scripted check; links seen in its page code: [IG @sgvcog](https://instagram.com/sgvcog), [X @SGVCOG](https://twitter.com/SGVCOG), [Facebook](https://facebook.com/sgvcog), so *treat as unverified*) |

Community pages (city Facebook groups, city subreddits, Nextdoor, Xiaohongshu for the Chinese-speaking
parents): read each group's rules first, many ban self-promotion.
Post as a resident sharing a free tool, not as an ad. *None of these were checked.*

## Before posting (checklist)

- [ ] Every number traced to `key_stats.json` / `sgv_cities.csv`
- [ ] Top corner checked: `in_city` true, or the caption says "on the city line"
- [ ] Source line on the end card
- [ ] No case IDs, exact crash dates/times, victim details
- [ ] Tagged accounts opened and confirmed (anything *unverified* above)
- [ ] Translated captions read by a native speaker
