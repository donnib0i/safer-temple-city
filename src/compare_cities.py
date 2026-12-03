"""Compare SGV cities by rates, not raw counts (cities differ a lot in size).

For each city already built (data/cities/<slug>/processed/, see `make city-ccrs`):
  - injury crashes, people killed or seriously injured (KSI), walk/bike KSI, per year
  - per 1,000 residents  (US Census ACS 5-year 2020-2024, table B01003 total population)
  - per road-mile         (OSM drivable streets inside the city line, approximate centerline miles:
                            one-way edges count half, since a divided road is drawn as two one-way lines)
  - the intersection with the most injury crashes in the window, and the one with the most KSI crashes
  - a caveats list (data source, agencies, dropped freeway crashes, geocode coverage, odd years)

Window: full calendar years 2017-2025 by default. 2016 is left out because at least one city's
police department (El Monte PD) looks under-reported in CCRS that year, and 2026 is a partial year.

Every city here is built from CCRS, Temple City included (slug temple-city-ccrs), so the comparison
is like for like. Temple City's TIMS numbers on the live site are a separate build.

Run:  .venv/bin/python src/compare_cities.py [--cities temple-city-ccrs el-monte ...] [--years 2017-2025]
Out:  data/cities/sgv_comparison.md + .json, data/cities/<slug>/outputs/caveats.md  (gitignored)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cities  # noqa: E402

ROOT = cities.ROOT
ACS_URL = ("https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/"
           "5YRData/acsdt5y2024-b01003.dat")
ACS_FILE = ROOT / "cache" / "features" / "raw" / "acsdt5y2024-b01003.dat"   # shared with features.py
ACS_LABEL = "US Census Bureau, ACS 5-year 2020-2024, table B01003 (total population)"
PLACE_FIPS = {  # California place codes (state 06). Add a city's code here before comparing it.
    "Temple City": "78148", "El Monte": "22230", "Arcadia": "02462", "Rosemead": "62896",
    "San Gabriel": "67042",
}
SMALL_KSI = 30  # fewer KSI crashes than this in the window -> "small numbers" caveat
REF_CSV = ROOT / "data" / "reference" / "sgv_cities.csv"  # src/reference/build_city_reference.py


def _place_fips() -> dict[str, str]:
    """PLACE_FIPS above, plus every city's Census place code from sgv_cities.csv (same ACS file)."""
    out = dict(PLACE_FIPS)
    if REF_CSV.exists():
        ref = pd.read_csv(REF_CSV, dtype=str)
        for name, geoid in zip(ref["city"], ref["census_place_geoid"]):
            if isinstance(geoid, str) and len(geoid) == 7 and geoid.startswith("06"):
                out.setdefault(name, geoid[2:])
    return out


def _built() -> list[str]:
    """Temple City (CCRS build) first, then every other city with a finished pipeline run."""
    rest = sorted(c.slug for c in cities.CITIES.values()
                  if c.slug not in ("temple-city", "temple-city-ccrs")
                  and (c.processed / "crashes_matched.parquet").exists())
    return ["temple-city-ccrs"] + rest


def population() -> dict[str, int]:
    if not ACS_FILE.exists():
        ACS_FILE.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(ACS_URL, timeout=300)
        r.raise_for_status()
        ACS_FILE.write_bytes(r.content)
    acs = pd.read_csv(ACS_FILE, sep="|", dtype=str).set_index("GEO_ID")["B01003_E001"]
    return {name: int(acs[f"1600000US06{fips}"]) for name, fips in _place_fips().items()
            if f"1600000US06{fips}" in acs.index}


def road_miles(city: cities.City) -> float:
    s = gpd.read_file(city.processed / "streets.geojson").to_crs("EPSG:2229")
    b = gpd.read_file(city.boundary_file).to_crs("EPSG:2229")
    s = s.clip(b)
    w = s["oneway"].astype(bool).map({True: 0.5, False: 1.0})
    return float((s.length * w).sum() / 5280)


def city_block(city: cities.City, y0: int, y1: int, pop: dict) -> dict:
    P = city.processed
    c = pd.read_parquet(P / "crashes.parquet")
    v = pd.read_parquet(P / "victims.parquet")
    m = pd.read_parquet(P / "crashes_matched.parquet")
    ic = pd.read_parquet(P / "intersection_crash_counts.parquet").set_index("intersection_id")
    allc = c
    c = c[c["year"].between(y0, y1)]
    v = v[v["CASE_ID"].isin(c["CASE_ID"])]
    yrs = y1 - y0 + 1
    walkbike = v["VICTIM_ROLE"].isin(["3", "4"])
    n = {"injury_crashes": len(c), "ksi_crashes": int(c["is_ksi"].sum()),
         "people_killed": int(v["is_killed"].sum()), "people_ksi": int(v["is_ksi"].sum()),
         "walk_bike_ksi": int((v["is_ksi"] & walkbike).sum()),
         "pedestrian_crashes": int(c["is_pedestrian"].sum())}
    p = pop.get(city.name)
    miles = road_miles(city)
    per_year = {k: x / yrs for k, x in n.items()}
    rates = {
        "injury_crashes_per_1k_residents_yr": per_year["injury_crashes"] / p * 1000 if p else None,
        "ksi_people_per_10k_residents_yr": per_year["people_ksi"] / p * 10000 if p else None,
        "injury_crashes_per_road_mile_yr": per_year["injury_crashes"] / miles,
        "ksi_people_per_100_road_miles_yr": per_year["people_ksi"] / miles * 100,
    }
    # where, same window (each crash counted once at one intersection, 250 ft; match.py)
    mm = m[m["CASE_ID"].isin(c["CASE_ID"]) & m["intersection_id"].notna()].merge(
        c[["CASE_ID", "is_ksi", "is_pedestrian", "is_bicycle"]], on="CASE_ID")
    g = mm.groupby("intersection_id").agg(crashes=("CASE_ID", "size"), ksi=("is_ksi", "sum"),
                                          ped=("is_pedestrian", "sum"), bike=("is_bicycle", "sum"))
    g = g.join(ic[["name", "in_city", "on_boundary"]])
    top = g.sort_values(["crashes", "ksi"], ascending=False).head(5)
    top_ksi = g.sort_values(["ksi", "crashes"], ascending=False).head(3)
    rec = lambda r, i: {"intersection_id": i, "name": r["name"], "crashes": int(r["crashes"]),
                        "ksi": int(r["ksi"]), "ped": int(r["ped"]), "bike": int(r["bike"]),
                        "in_city": bool(r["in_city"]), "on_boundary": bool(r["on_boundary"])}
    by_year = allc["year"].value_counts().sort_index()
    return {"city": city.name, "slug": city.slug, "years": f"{y0}-{y1}", "n_years": yrs,
            "population": p, "road_miles": round(miles, 1), "counts": n,
            "per_year": {k: round(x, 1) for k, x in per_year.items()},
            "rates": {k: (round(x, 2) if x is not None else None) for k, x in rates.items()},
            "top_intersections": [rec(r, i) for i, r in top.iterrows()],
            "top_ksi_intersections": [rec(r, i) for i, r in top_ksi.iterrows()],
            "crashes_by_year_all": {int(k): int(x) for k, x in by_year.items()},
            "caveats": caveats(city, allc, m, by_year, y0, y1)}


def caveats(city, c, m, by_year, y0, y1) -> list[str]:
    out = []
    src = city.raw / "source.json"
    s = json.loads(src.read_text()) if src.exists() else {}
    if s:
        ag = s.get("agencies", {})
        main = max(ag, key=ag.get) if ag else "?"
        out.append(f"Source: CHP CCRS on data.ca.gov (no TIMS login), injury crashes only, "
                   f"{s['start']} to {s['last_crash']}. Main reporting agency NCIC {main} "
                   f"({ag.get(main, 0)} of {s['crashes_written']} crashes); CHP (95xx) covers the rest.")
        out.append(f"{s['freeway_crashes']} freeway injury crashes (CHP-worked freeway segments through the city) are left out: "
                   "they're CHP roads, not city streets." if s.get("freeway_crashes") else
                   "No freeway crashes in this city's CCRS data.")
        geo = s.get("geocode", {})
        tot = sum(geo.values()) or 1
        out.append(f"Placed by street-name geocode (like TIMS): {geo.get('name_pair', 0) / tot:.0%}; the rest use "
                   f"the officer's lat/long or have no location ({int((m['intersection_id'].isna()).sum())} "
                   f"crashes are not within 250 ft of any intersection: mid-block or no location).")
        if s.get("private_property_dropped"):
            out.append(f"{s['private_property_dropped']} private-property crashes dropped (TIMS doesn't carry them).")
    full = by_year[(by_year.index >= 2016) & (by_year.index <= 2025)]
    med = full[~full.index.isin([2020, 2021])].median()
    low = [(int(y), int(n)) for y, n in full.items() if n < 0.75 * med and y not in (2020, 2021)]
    if low:
        inside = any(y0 <= y <= y1 for y, _ in low)
        out.append("Unusually low year(s), possibly under-reported in CCRS (can't check without TIMS): "
                   + ", ".join(f"{y} ({n} vs median {med:.0f})" for y, n in low)
                   + (". Inside the rate window, so this city's rates may run low." if inside
                      else ". Outside the rate window, so the rates don't use it."))
    out.append("2020-21 are low everywhere (COVID traffic drop); Temple City's TIMS file shows the same dip, "
               "so it's real, not a CCRS gap.")
    out_poly = int(c["coord_outlier"].sum()) if "coord_outlier" in c else 0
    nopt = int(c["lat"].isna().sum()) if "lat" in c else 0
    if nopt:
        out.append(f"{nopt} crashes ({nopt / len(c):.0%}) have no usable location (street pair not found in OSM "
                   "or ambiguous, and no officer lat/long), so they count in city totals but not at any intersection.")
    out.append("City = the city named on the police report, not a map shape. Crashes on a street that forms the "
               "city line can be filed under the neighbour; unincorporated county pockets belong to no city."
               + (f" {out_poly} crashes have a point well outside the city (bad coordinates, kept but flagged)." if out_poly else ""))
    win = c[c["year"].between(y0, y1)]
    if int(win["is_ksi"].sum()) < SMALL_KSI:
        out.append(f"Small numbers: only {int(win['is_ksi'].sum())} killed-or-severe crashes in {y0}-{y1}, so the KSI "
                   "rates move a lot with one or two crashes. Don't rank this city on KSI rates.")
    out.append(f"Rates use {y0}-{y1} (full years). The newest year in CCRS is provisional and gets revised.")
    return out


def _t(s) -> str:
    """'HUNTINGTON DR & 2ND AVE' -> 'Huntington Dr & 2nd Ave' (str.title() would give '2Nd')."""
    return " ".join(w if w == "&" else w[:1] + w[1:].lower() for w in str(s).split())


def fmt(x, nd=1):
    return "n/a" if x is None else f"{x:,.{nd}f}"


def to_md(blocks: list[dict]) -> str:
    b0 = blocks[0]
    L = ["# Safer SGV - city comparison (rates, not raw counts)", "",
         f"Source: CHP CCRS (data.ca.gov), reported injury crashes on city streets, {b0['years']} "
         f"({b0['n_years']} full years). Population: {ACS_LABEL}. Road miles: OpenStreetMap drivable "
         "streets inside the city line (approx. centerline; freeways excluded).", "",
         "| City | Pop. | Road mi | Injury crashes/yr | per 1k residents | per road-mile | KSI people/yr | "
         "KSI per 10k residents | KSI per 100 road-mi | Walk/bike KSI/yr |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for b in blocks:
        r, py = b["rates"], b["per_year"]
        L.append(f"| {b['city']} | {b['population']:,} | {b['road_miles']} | {fmt(py['injury_crashes'])} | "
                 f"{fmt(r['injury_crashes_per_1k_residents_yr'], 2)} | {fmt(r['injury_crashes_per_road_mile_yr'], 2)} | "
                 f"{fmt(py['people_ksi'])} | {fmt(r['ksi_people_per_10k_residents_yr'], 2)} | "
                 f"{fmt(r['ksi_people_per_100_road_miles_yr'], 1)} | {fmt(py['walk_bike_ksi'])} |")
    L += ["", "KSI = people killed or seriously injured (victim injury code 1, 2 or 5).", ""]
    for b in blocks:
        t = b["top_intersections"][0]
        k = b["top_ksi_intersections"][0]
        L += [f"## {b['city']}", "",
              f"- {b['years']}: {b['counts']['injury_crashes']:,} injury crashes, {b['counts']['people_killed']} people "
              f"killed, {b['counts']['people_ksi']} killed or seriously injured, {b['counts']['walk_bike_ksi']} of "
              "them walking or biking",
              f"- Most injury crashes: **{_t(t['name'])}** ({t['crashes']}, {t['ksi']} KSI)"
              + (" - on the city line" if t["on_boundary"] else ""),
              f"- Most killed-or-severe crashes: **{_t(k['name'])}** ({k['ksi']} of {k['crashes']})",
              "- Next four: " + "; ".join(f"{_t(r['name'])} {r['crashes']}" for r in b["top_intersections"][1:]),
              "- Crashes by year (all years on file): " + ", ".join(f"{y}: {n}" for y, n in b["crashes_by_year_all"].items()),
              "", "Caveats:", ""] + [f"- {x}" for x in b["caveats"]] + [""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cities", nargs="+", default=None, help="slugs; default every built city")
    ap.add_argument("--years", default="2017-2025")
    a = ap.parse_args()
    y0, y1 = (int(x) for x in a.years.split("-"))
    pop = population()
    blocks = []
    for slug in a.cities or _built():
        city = cities.get(slug)
        if not (city.processed / "crashes_matched.parquet").exists():
            print(f"skip {city.name}: not built (make city-ccrs CITY=\"{city.name}\")")
            continue
        b = city_block(city, y0, y1, pop)
        blocks.append(b)
        city.outputs.mkdir(parents=True, exist_ok=True)
        (city.outputs / "caveats.md").write_text(f"# Caveats - {city.name}\n\n" +
                                                 "\n".join(f"- {x}" for x in b["caveats"]) + "\n")
    out = ROOT / "data" / "cities" / "sgv_comparison"
    out.with_suffix(".json").write_text(json.dumps(blocks, indent=2) + "\n")
    md = to_md(blocks)
    out.with_suffix(".md").write_text(md)
    print(md)
    print(f"[saved {out}.md + .json]")


if __name__ == "__main__":
    main()
