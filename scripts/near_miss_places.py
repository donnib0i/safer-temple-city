"""City lines + named corners for "Report a near-miss" -> api/_near-miss-places.json, and Temple City's streets.

    python scripts/near_miss_places.py [folder with Temple City's intersections.parquet, streets.geojson, boundary]

Run it again only when a city's OpenStreetMap data changes. The API uses the file to check a pin is inside an SGV city and
to turn it into the nearest corner; the form uses the same file for its lists, so the two can't disagree.
Source: OpenStreetMap (the intersections step of the safer-sgv pipeline). No crash data in here.
Temple City isn't in ../safer-sgv-wt: run that pipeline's src/intersections.py with no --city in a scratch copy.
"""
import json
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]

import city_map_data as cmd
import risk_model as rm
import risk_report as rr
import sgv_city_pages as pages

OUT = ROOT / "api" / "_near-miss-places.json"
TC = ROOT / "data" / "near_miss" / "temple-city.json"


def title(streets) -> str:
    names = sorted({rr.title_road(s) for s in streets})
    main_roads = [n for n in names if "Frontage" not in n]       # nobody says "Irwindale Avenue Frontage Rd"
    return " & ".join(main_roads if len(main_roads) > 1 else names)


def corners(parquet: Path) -> list:
    """[name, lat, lon] for every named corner in the city or on its line, A to Z."""
    it = pd.read_parquet(parquet)
    it = it[(it["in_city"] | it["on_boundary"]) & (it["n_street_names"] >= 2)].reset_index(drop=True)
    it["title"] = it["street_names"].map(title)
    it = it[it["title"].str.contains(" & ")]          # one street under two spellings isn't a corner
    it["title"] = rr.end_labels(it)
    out = sorted([t, round(float(a), 5), round(float(o), 5)] for t, a, o in zip(it["title"], it["lat"], it["lon"]))
    assert all(" & " in c[0] and len(c[0]) <= 110 for c in out), [c for c in out if len(c[0]) > 110]
    return out


def outline(geojson: Path) -> list:
    b = gpd.read_file(geojson).to_crs(cmd.FT).simplify(20).to_crs(4326).union_all()     # same as city_map_data.py
    polys = [b] if b.geom_type == "Polygon" else list(b.geoms)
    return [[round(x, 5) for xy in q.exterior.coords for x in xy] for q in polys]


def temple_city(folder: Path) -> dict:
    st = gpd.read_file(folder / "streets.geojson")
    named = st[st["name"].notna()]
    return dict(
        name="Temple City", slug="temple-city",
        boundary=outline(folder / "temple_city_boundary.geojson"),
        major=[dict(n=rr.title_road(nm), c=g["highway"].mode()[0], l=cmd.lines(g, 12))
               for nm, g in named[named["highway"].isin(cmd.MAJOR)].groupby("name")],
        minor=cmd.lines(st[~st["highway"].isin(cmd.MAJOR | {"motorway", "busway"})], 15),
        freeway=cmd.lines(st[st["highway"] == "motorway"], 15))


def main() -> None:
    dump = lambda d: json.dumps(d, separators=(",", ":"), ensure_ascii=False) + "\n"
    cities = {}
    for slug in sorted(s for s in rm.all_slugs() if not s.startswith("temple-city")):
        c = rm.load_city(slug)
        if not (c.processed / "intersections.parquet").exists():
            sys.exit(f"{slug}: no {c.processed} (scripts/sgv_city_data.sh makes it)")
        cities[slug] = dict(name=c.name, boundary=outline(c.processed / f"{slug.replace('-', '_')}_boundary.geojson"),
                            corners=corners(c.processed / "intersections.parquet"))
    if len(sys.argv) > 1:
        folder = Path(sys.argv[1])
        t = temple_city(folder)
        TC.write_text(dump(t), encoding="utf-8", newline="\n")
        cities["temple-city"] = dict(name=t["name"], boundary=t["boundary"], corners=corners(folder / "intersections.parquet"))
    else:       # keep what's there
        cities["temple-city"] = json.loads(OUT.read_text(encoding="utf-8"))["temple-city"]
    assert len(cities) == 21, sorted(cities)
    # a corner on a shared line can fall on the neighbor's side of it: give it to that city too
    for slug, c in cities.items():
        mine = [(k[1], k[2]) for k in c["corners"]]
        for other, o in cities.items():
            for k in o["corners"] if other != slug else []:
                if pages.inside(k[1], k[2], c["boundary"]) and all(pages.metres(m, (k[1], k[2])) > 15 for m in mine):
                    c["corners"].append(k)
                    mine.append((k[1], k[2]))
        c["corners"].sort()
    OUT.write_text(dump(dict(sorted(cities.items()))), encoding="utf-8", newline="\n")
    print(f"{OUT.name}: {OUT.stat().st_size / 1e3:.0f} KB, " + ", ".join(f"{s} {len(c['corners'])}" for s, c in sorted(cities.items())))


if __name__ == "__main__":
    main()
