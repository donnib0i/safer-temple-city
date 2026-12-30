"""Temple City's data file for Safer SGV, built only from what this repo already publishes.

    ../safer-temple-city/.venv/Scripts/python.exe -X utf8 src/temple_city_public.py        # -> data/sgv/temple-city.js

The raw records (UC Berkeley TIMS, Jan 2015 on) are on another computer, so nothing here touches them. Inputs:
    site/map/index.html                      every mapped crash, the scored intersections, the city line, the published totals
    site/risk/index.html                     the ranked corners and corridors
    data/local/temple-city-streets.geojson   street lines (OpenStreetMap)
    data/local/schools.json                  only the months the school counts cover

What the published map doesn't have is left out, never estimated:
    after dark                       no flag on the crashes and no citywide figure anywhere in site/, so there's no such key here
    who was involved                 not published; the collision type is, so `who` holds that and `who_label` says so
Temple City is the only city from this source, and it starts a year earlier. `tims` marks it, and sgv_city_pages.py keeps
it out of every total that covers the other cities.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import geopandas as gpd

import city_map_data as cmd
import risk_report as rr
from public_place import clean

ROOT = Path(__file__).resolve().parents[1]
MAP, RISK = ROOT / "site" / "map" / "index.html", ROOT / "site" / "risk" / "index.html"
STREETS = ROOT / "data" / "local" / "temple-city-streets.geojson"
SCHOOLS = ROOT / "data" / "local" / "schools.json"
OUT = ROOT / "data" / "sgv" / "temple-city.js"
WHEN = re.compile(r"([A-Z][a-z]{2}) (\d{4}) · (\d{1,2}) ([AP]M)–\d{1,2} [AP]M")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
WALKBIKE, AFTER = 3, 32


def payload(page: str) -> dict:
    return json.JSONDecoder().raw_decode(page[page.index('{"crashes":{"rows"'):])[0]


def when(s: str) -> tuple[int, int, int]:
    """'Jan 2015 · 4 PM–5 PM' -> (2015, 1, 16). Anything else (an exact date, a missing time) stops the build."""
    m = WHEN.fullmatch(s)
    assert m, f"not month + hour: {s!r}"
    return int(m[2]), MONTHS.index(m[1]) + 1, int(m[3]) % 12 + 12 * (m[4] == "PM")


def published(page: str) -> dict:
    """The totals the map page states in words. They cover the few records that can't be a dot, so rows can't give them."""
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S)))

    def one(pattern: str) -> list[int]:
        m = set(re.findall(pattern, t))
        assert len(m) == 1, (pattern, m)
        m = m.pop()
        return [int(x.replace(",", "")) for x in ([m] if isinstance(m, str) else m)]
    crashes, killed, serious = one(r"([\d,]+) Injury crashes ([\d,]+) People killed ([\d,]+) Seriously injured")   # the last two are people
    severe, _ = one(r"([\d,]+) of the ([\d,]+) crashes killed or seriously injured someone")
    killed_again, killed_mapped, more = one(r"([\d,]+) people were killed\. The map shows ([\d,]+): ([\d,]+) more death")
    off, mapped, total = one(r"([\d,]+) crashes have a recorded location far outside the city [^.]*so the map shows ([\d,]+) of the ([\d,]+)")
    after, = one(r"([\d,]+) crashes on weekdays from 3 to 6 PM, more than any other 3 hours of the week")
    serious_from, = one(r"Serious-injury counts before (\d{4}) are low because of a change in how injuries were recorded")
    assert killed == killed_again == killed_mapped + more and crashes == total == mapped + off
    return dict(crashes=crashes, killed=killed, serious=serious, severe=severe, killed_mapped=killed_mapped, off=off, mapped=mapped, after=after,
                serious_from=str(serious_from))


def figures(rows: list[list], types: list[str], pub: dict) -> tuple[dict, list]:
    """Page figures, counted from the rows and held against the published totals. Rows come out in the shape every city uses."""
    out, times = [], [when(r[4]) for r in rows]
    for r, (year, _, _) in zip(rows, times):
        lat, lon, sev, flags, text, _cause, kind, place, killed, injured = r
        assert sev in (0, 1, 2, 3) and not flags & ~63 and killed + injured > 0 and (sev == 0) == (killed > 0), r
        out.append([lat, lon, sev, flags, text, place, killed, injured, kind, year])
    severe = [r for r in out if r[2] <= 1]
    count = lambda rs, bit: sum(bool(r[3] & bit) for r in rs)
    years = list(range(min(t[0] for t in times), max(t[0] for t in times) + 1))
    first, last = min(times), max(times)
    f = dict(
        crashes=pub["crashes"], mapped=len(out), unmapped=pub["off"],
        killed=pub["killed"], killed_mapped=sum(r[6] for r in out), serious=pub["serious"], ksi=pub["killed"] + pub["serious"],     # people
        fatal_crashes=sum(r[2] == 0 for r in out), serious_crashes=sum(r[2] == 1 for r in out), ksi_crashes=len(severe),
        wb=count(out, WALKBIKE), wb_ksi_crashes=count(severe, WALKBIKE), after=count(out, AFTER),
        by_year=[sum(t[0] == y for t in times) for y in years], years=years,          # crashes on the map
        by_hour=[sum(t[2] == h for t in times) for h in range(24)],
        serious_from=pub["serious_from"], first=f"{MONTHS[first[1] - 1]} {first[0]}", last=f"{MONTHS[last[1] - 1]} {last[0]}")
    assert f["mapped"] == pub["mapped"] and f["killed_mapped"] == pub["killed_mapped"] and f["after"] == pub["after"]
    assert f["ksi_crashes"] == pub["severe"], "a severe crash is missing from the map"
    return f, out


def corner_points(corners: list[dict], inters: list[list]) -> None:
    """Each ranked corner's point = the scored intersection of that name on the published map. The counts must agree too."""
    at = {}
    for r in inters:
        at.setdefault(r[2], []).append(r)
    for c in corners:
        hits = [r for r in at.get(c["name"], []) if (r[3], r[4]) == (c["crashes"], c["ksi"])]
        assert len(hits) == 1, f"{c['name']}: {len(hits)} intersections on the map with its name and counts"
        c["lat"], c["lon"] = hits[0][0], hits[0][1]


def build() -> dict:
    page = MAP.read_text(encoding="utf-8")
    p, pub = payload(page), published(page)
    cr = p["crashes"]
    f, rows = figures(cr["rows"], cr["types"], pub)
    places = sorted({r[5] for r in rows})
    at = {k: i for i, k in enumerate(places)}
    rows = [r[:5] + [at[r[5]]] + r[6:] for r in rows]
    d = cmd.ranked(RISK.read_text(encoding="utf-8"))
    assert f"{f['first']} – {f['last']}" in RISK.read_text(encoding="utf-8"), "the ranked list covers other months"
    corner_points(d["corners"], p["inters"]["rows"])

    # same line rules as city_map_data.build(). A street with two names on the map keeps the first one.
    st = gpd.read_file(STREETS)
    st["name"] = st["name"].map(lambda s: s.split(" / ")[0], na_action="ignore")
    named = st[st["name"].notna()]
    major = [dict(n=rr.title_road(nm), c=g["highway"].mode()[0], l=cmd.lines(g, 12))
             for nm, g in named[named["highway"].isin(cmd.MAJOR)].groupby("name")]
    drawn = {m["n"] for m in major}
    lost = [c["name"] for c in d["corridors"][:5] if c["name"] not in drawn or not any(c["name"] in x for x in places)]
    assert not lost, f"streets the map can't light up: {lost}"
    b = gpd.GeoDataFrame.from_features(p["boundary"]["features"], crs=4326).to_crs(cmd.FT).simplify(20).to_crs(4326).union_all()
    polys = [b] if b.geom_type == "Polygon" else list(b.geoms)
    d = clean(dict(
        name="Temple City", slug="temple-city", source="UC Berkeley TIMS (SWITRS)", tims=True, who_label="Kind of collision",
        school_first=json.loads(SCHOOLS.read_text(encoding="utf-8"))["first"],
        figures=f, rows=rows, who=cr["types"], places=places,
        boundary=[[round(x, 5) for xy in q.exterior.coords for x in xy] for q in polys],
        major=major, minor=cmd.lines(st[~st["highway"].isin(cmd.MAJOR | {"motorway", "busway"})], 15),
        freeway=cmd.lines(st[st["highway"] == "motorway"], 15), **d))
    assert "dark" not in f and not any(r[3] & 64 for r in d["rows"])
    return d


def main() -> None:
    d = build()
    OUT.write_text("window.CITY=" + json.dumps(d, separators=(",", ":"), ensure_ascii=False) + ";\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in d["figures"].items() if not isinstance(v, list)}))
    print(f"{OUT.name}: {OUT.stat().st_size / 1e3:.0f} KB, {len(d['rows'])} dots, {len(d['major'])} major streets, {len(d['minor'])} minor lines")


if __name__ == "__main__":
    main()
