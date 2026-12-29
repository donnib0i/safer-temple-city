"""On-camera TikTok scripts, one per SGV city plus an SGV-wide one, built from the pages in site/.

Every number is read off the published pages (site/sgv/index.html, site/sgv/<city>/index.html and its
report pages), never typed, so a script can't say something the site doesn't. Re-run after any rebuild:

    python scripts/tiktok_scripts.py            # writes private/tiktok/ (gitignored)

Rules (same as docs/city_reel_template.md on safer-sgv): say "injury crashes reported to police", compare
cities by rate, name the data source, no "most dangerous in America", first person.
"""
import html
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "private" / "tiktok"
URL = "safer-temple-city.com"

# Caveats that aren't on the pages themselves (from docs/sgv_readiness.md on the safer-sgv branch).
ON_CITY_LINE = {"azusa", "la-puente", "west-covina"}        # #1 corner sits on the city boundary
SMALL = {"san-marino", "sierra-madre"}                       # too few crashes to rank on severe injuries
NO_RATE = {"irwindale"}                                      # 1,377 residents: per-resident rates mean nothing
NO_LOCATION = {"arcadia": 18, "baldwin-park": 16, "glendora": 13, "west-covina": 13, "monterey-park": 12,
               "monrovia": 11, "south-pasadena": 11, "pasadena": 10, "sierra-madre": 22, "irwindale": 26}
LANG = {  # caption languages worth a second version (native-speaker read before posting)
    "alhambra": "繁體/简体", "arcadia": "繁體/简体", "monterey-park": "繁體/简体", "san-gabriel": "繁體/简体",
    "rosemead": "繁體/简体 + Tiếng Việt", "el-monte": "Español + Tiếng Việt", "baldwin-park": "Español",
    "la-puente": "Español", "south-el-monte": "Español", "azusa": "Español",
}
# Filming trips, grouped so one drive covers several cities (Temple City = home base).
TRIPS = [
    ("Trip 1: next door (≈15 min each)", ["rosemead", "south-el-monte", "el-monte", "san-gabriel", "arcadia"]),
    ("Trip 2: west", ["alhambra", "monterey-park", "san-marino", "south-pasadena", "pasadena"]),
    ("Trip 3: foothills", ["sierra-madre", "monrovia", "duarte", "azusa", "irwindale", "glendora"]),
    ("Trip 4: east", ["baldwin-park", "la-puente", "west-covina", "covina"]),
]


def clean(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def page_text(p: Path) -> str:
    s = p.read_text(encoding="utf-8")
    return clean(re.sub(r"<(script|style)[^>]*>.*?</\1>", "", s, flags=re.S))


def table_rows(p: Path):
    s = p.read_text(encoding="utf-8")
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", s, flags=re.S):
        yield ([clean(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, flags=re.S)],
               re.findall(r'href="([^"]+)"', tr))


def num(t: str, pat: str, cast=int):
    m = re.search(pat, t)
    if not m:
        return None
    return cast(m.group(1).replace(",", "")) if cast is not str else m.group(1)


def report(p: Path) -> dict:
    t = page_text(p)
    sch = num(t, r"Schools within ¼ mile (.*?) Bus stops", str)
    return dict(
        period=num(t, r"California · ([A-Z][a-z]{2} \d{4} – [A-Z][a-z]{2} \d{4})", str),
        of=num(t, r"Rank \d+ of ([\d,]+)"),
        # read the Crashes block: "had 1 injury crash" is singular, and "0.11 injury crashes" would match "11"
        crashes=num(t, r"Crashes (\d+) injury crash"), ksi=num(t, r"(\d+) killed or seriously injured"),
        killed=num(t, r"(\d+) people killed"), hurt=num(t, r"(\d+) people hurt or killed"),
        walking=num(t, r"(\d+) walking"), biking=num(t, r"(\d+) biking"),
        wb_ksi=num(t, r"Walking/biking and killed or seriously hurt (\d+)"),
        kids=num(t, r"Kids 17 and under (\d+)"), after_dark=num(t, r"After dark: (\d+)"),
        after_school=num(t, r"after school\): (\d+)"),
        schools=[] if not sch or sch.startswith("None") else re.findall(r"([A-Z][^()]+?) \(", sch),
        source=num(t, r"Data\. ([^,]+(?:\([^)]*\))?)", str),
    )


def hub() -> tuple[dict, str]:
    rows = {}
    for cells, _ in table_rows(SITE / "sgv" / "index.html"):
        if len(cells) >= 8 and re.search(r"residents", cells[1]):
            name = re.sub(r" [\d,]+ residents.*", "", cells[1]).strip().rstrip(" *§").strip()
            rows[name] = dict(rank=cells[0], pop=num(cells[1], r"([\d,]+) residents"), rate=cells[2],
                              ksi=cells[3], killed=cells[4], wb_ksi=cells[5], starred="*" in cells[1])
    return rows, page_text(SITE / "sgv" / "index.html")


def city(slug: str, h: dict) -> dict:
    d = SITE / "sgv" / slug
    t = page_text(d / "index.html")
    name = num(t, r"Intersection Risk Scores · (.+?) Safer", str)
    top = []
    for cells, links in table_rows(d / "index.html"):
        if len(cells) >= 6 and cells[0].isdigit() and links:
            top.append(dict(score=int(cells[0]), name=cells[1], walkbike=int(cells[5]),
                            slug=links[0].rstrip("/").split("/")[-1]))
        if len(top) == 25:
            break
    get = lambda r: dict(r, **report(d / r["slug"] / "index.html"))
    no1 = get(top[0])
    wb = get(max(top, key=lambda r: (r["walkbike"], r["score"])))
    return dict(slug=slug, name=name, hub=h.get(name), no1=no1, wb=wb)


def script(c: dict, n_ranked: int) -> str:
    s, n1, wb, hb = c["slug"], c["no1"], c["wb"], c["hub"]
    yrs = n1["period"].split(" – ")
    since = yrs[0].split()[-1]
    ppl_wb = (n1["walking"] or 0) + (n1["biking"] or 0)
    line = " (on the city line)" if s in ON_CITY_LINE else ""
    beats = []
    beats.append(("0–2s", f"You at the corner, traffic behind you. Text: \"#1 in {c['name']}\"",
                  f"\"This is the highest-risk intersection in {c['name']}.\""))
    beats.append(("", "Wide shot of the intersection",
                  f"\"{n1['name']}{line}. I pulled every injury crash reported here since {since}.\""))
    hurt = f"{n1['crashes']} crashes. {n1['hurt']} people hurt"
    if ppl_wb:
        hurt += f", {ppl_wb} of them walking or on a bike"
    beats.append(("", f"Screen-record {URL}/sgv/{s}/{n1['slug']}/, zoom on the numbers", f"\"{hurt}.\""))
    if n1["after_dark"] and n1["crashes"] and n1["after_dark"] / n1["crashes"] >= 0.4:
        frac = "More than half" if n1["after_dark"] * 2 > n1["crashes"] else f"{n1['after_dark']} of those {n1['crashes']}"
        beats.append(("", "Night shot of the same corner (2nd clip after dark)",
                      f"\"{frac} happened after dark.\""))
    elif n1["schools"]:
        beats.append(("", "Pan toward the school direction (no kids' faces)",
                      f"\"There's a school a quarter mile from here: {n1['schools'][0]}.\""))
    if hb and s not in NO_RATE | SMALL and not hb["starred"]:
        beats.append(("", "Text: SGV rank card (screenshot of /sgv/)",
                      f"\"Per resident, {c['name']} ranks #{hb['rank']} of {n_ranked} San Gabriel Valley cities "
                      f"for people killed or seriously hurt.\""))
    nxt = (f"\"If you walk, the worst corner here is {wb['name']}. That's next.\"" if wb["slug"] != n1["slug"]
           else "\"I'm doing every city in the SGV. Comment yours.\"")
    beats.append(("", f"You again. Text: \"Safer SGV · {c['name']}\"",
                  f"\"Look up your street: {URL}, link in bio.\" {nxt}"))

    tag = re.sub(r"\W", "", c["name"])
    cap = (f"I mapped every injury crash reported in {c['name']} since {since}. #1 corner: {n1['name']}"
           f" ({n1['crashes']} crashes, {n1['hurt']} people hurt). Look up your street → {URL}/sgv/{s}/ "
           f"Data: CHP CCRS. #{tag} #SGV #626 #SanGabrielValley #TrafficSafety")
    out = [f"# Safer SGV: {c['name']}", "",
           f"Numbers read from {URL}/sgv/{s}/ ({n1['period']}, {n1['source'] or 'CHP CCRS'}). Re-run "
           "`python scripts/tiktok_scripts.py` after a rebuild instead of editing numbers by hand.", "",
           "## Numbers", "", "| Fact | Number |", "|---|---|",
           f"| #1 corner (risk score) | {n1['name']}, {n1['score']}/100, of {n1['of']:,} intersections |",
           f"| Injury crashes there | {n1['crashes']} ({n1['ksi']} killed or seriously injured, {n1['killed']} killed) |",
           f"| People hurt or killed there | {n1['hurt']} ({n1['walking']} walking, {n1['biking']} biking) |",
           f"| After dark | {n1['after_dark']} of {n1['crashes']} |",
           f"| Schools within ¼ mile | {', '.join(n1['schools']) or 'none'} |",
           f"| Worst corner for walk/bike | {wb['name']} ({wb['walkbike']} walk/bike crashes) |"]
    if hb:
        out.append(f"| City, 2017–2025 | {hb['ksi']} killed or seriously injured, {hb['killed']} killed, "
                   f"{hb['wb_ksi']} walking/biking; {hb['rate']} per 10k residents/yr (rank #{hb['rank']}) |")
    out += ["", "## Script (~30s, you on camera)", "", "| Beat | On screen | You say |", "|---|---|---|"]
    out += [f"| {'0–2s hook' if i == 0 else i + 1} | {b} | {v} |" for i, (a, b, v) in enumerate(beats)]
    out += ["", "## Caption", "", cap, ""]
    flags = []
    if s in ON_CITY_LINE:
        flags.append("#1 corner is on the city line: say so (the script does).")
    if hb and hb["starred"]:
        flags.append("City has an unusually low year in CCRS, so its rank may be too low: rank line left out.")
    if s in SMALL:
        flags.append("Small numbers: don't rank this city on severe injuries.")
    if s in NO_RATE:
        flags.append("Industrial city, 1,377 residents: no per-resident rate.")
    if s in NO_LOCATION:
        flags.append(f"{NO_LOCATION[s]}% of crashes have no location, so corner counts run low.")
    if s in LANG:
        flags.append(f"Second caption: {LANG[s]} (native speaker reads it first).")
    flags.append("Film from the sidewalk. No faces up close, no plates in focus.")
    out += ["## Before posting", ""] + [f"- [ ] {f}" for f in flags]
    return "\n".join(out) + "\n"


def sgv_script(h: dict, t: str, cities: dict) -> str:
    ksi = num(t, r"([\d,]+) people killed or seriously injured on city streets, 2017-2025")
    killed = num(t, r"([\d,]+) people killed \d")
    wb = num(t, r"([\d,]+) of the killed or seriously injured were walking or biking")
    rate = num(t, r"([\d.]+) killed or seriously injured per 10,000", str)
    ranked = sorted((r for r in h.values() if r["rank"].isdigit()), key=lambda r: int(r["rank"]))
    first, second = ranked[0], ranked[1]
    n1, n2 = [next(c for c in cities.values() if c["hub"] is r) for r in (first, second)]
    return f"""# Safer SGV: the whole valley (series opener)

Numbers read from {URL}/sgv/ (CHP CCRS, 2017–2025 full years, city streets, freeways dropped).

| Fact | Number |
|---|---|
| Killed or seriously injured, 21 cities | {ksi:,} |
| Killed | {killed:,} |
| Walking or biking (of the KSI) | {wb:,} |
| Rate, all 21 cities | {rate} per 10k residents a year |
| Highest rate | {n1['name']} ({first['rate']}), then {n2['name']} ({second['rate']}) |

## Script (~30s). Film at {n1['no1']['name']} ({n1['name']}'s #1 corner)

| Time | On screen | You say |
|---|---|---|
| 0–2s | You at the corner. Text: "{killed:,} killed" | "{killed:,} people were killed on San Gabriel Valley city streets in 9 years." |
| 2–8s | Screen-record /sgv/, scroll the city table | "I pulled every injury crash reported in 21 SGV cities. {ksi:,} people killed or seriously hurt. {wb:,} of them were walking or on a bike." |
| 8–15s | Wide shot of the corner | "Per resident, the worst city is {n1['name']}. This corner, {n1['no1']['name']}, is its #1." |
| 15–22s | Text: "#2 {n2['name']}" | "Number two is {n2['name']}. I'm doing a video for every city." |
| 22–30s | You again | "Look up your city and your street: {URL}, link in bio. Comment your city and I'll do it next." |

Caption: I mapped every injury crash reported in 21 San Gabriel Valley cities (2017–2025). {killed:,} people killed, {ksi:,} killed or seriously hurt. Find your street → {URL}/sgv/ Data: CHP CCRS. #SGV #626 #SanGabrielValley #TrafficSafety #VisionZero
"""


def main() -> None:
    h, t = hub()
    slugs = sorted(p.name for p in (SITE / "sgv").iterdir() if (p / "index.html").exists())
    cities = {s: city(s, h) for s in slugs}
    n_ranked = sum(1 for r in h.values() if r["rank"].isdigit())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "00-sgv.md").write_text(sgv_script(h, t, cities), encoding="utf-8")
    for s, c in cities.items():
        (OUT / f"{s}.md").write_text(script(c, n_ranked), encoding="utf-8")
    lines = ["# Safer SGV TikTok series", "", "Order: Temple City ep 1 → 00-sgv → trip by trip below.", ""]
    for trip, ss in TRIPS:
        lines += [f"## {trip}", ""]
        lines += [f"- [ ] [{cities[x]['name']}]({x}.md): {cities[x]['no1']['name']} "
                  f"({cities[x]['no1']['crashes']} crashes)" for x in ss if x in cities]
        lines.append("")
    missing = set(cities) - {x for _, ss in TRIPS for x in ss}
    if missing:
        lines += ["## Not on a trip yet", ""] + [f"- [ ] [{cities[x]['name']}]({x}.md)" for x in sorted(missing)]
    (OUT / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(cities) + 1} scripts -> {OUT}")


if __name__ == "__main__":
    main()
