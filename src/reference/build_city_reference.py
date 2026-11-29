"""data/reference/sgv_cities.csv: the denominators for per-city crash rates (Safer SGV).

One row per SGV city in src/cities.py (Temple City first, as the baseline):
  population, population_moe   US Census ACS 5-year 2020-2024, table B01003 (total population),
                               from the Census summary file (no API key needed). Same file
                               src/features.py and src/compare_cities.py use.
  land_area_sqmi               US Census 2024 Gazetteer, places, California (ALAND_SQMI)
  osm_area_sqmi                area of the OSM boundary the pipeline uses (sanity check vs Census)
  road_miles_osm               drivable OSM streets inside the city line, centerline miles
                               (one-way edges count half: a divided road is two one-way lines)
  arterial_miles_osm           same, trunk / primary / secondary only
  intersections_in_city, signalized_in_city   from src/intersections.py (45 ft consolidation)
  tims_location_code           SWITRS CNTY_CITY_LOC. Only filled when read off a real export
                               (Temple City's is 1971); TIMS doesn't publish the list.

Inputs are cached in cache/reference/ (gitignored). Layer counts come from
data/cities/<slug>/reference/layers_summary.json (src/reference/fetch_layers.py).

Run:  .venv/bin/python src/reference/build_city_reference.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import requests

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cities  # noqa: E402
from fetch_layers import sgv_cities  # noqa: E402

ROOT = cities.ROOT
CACHE = ROOT / "cache" / "reference"
OUT = ROOT / "data" / "reference" / "sgv_cities.csv"

ACS_URL = ("https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/"
           "5YRData/acsdt5y2024-b01003.dat")
ACS_SHARED = ROOT / "cache" / "features" / "raw" / "acsdt5y2024-b01003.dat"  # features.py's copy
ACS_SOURCE = "US Census Bureau ACS 5-year 2020-2024, table B01003 (summary file acsdt5y2024-b01003.dat)"
GAZ_URL = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_gaz_place_06.txt"
GAZ_SOURCE = "US Census Bureau 2024 Gazetteer Files, places, California (2024_gaz_place_06.txt)"

# Read off a real TIMS export's CNTY_CITY_LOC column. Add a city once its export is on disk
# (src/reference/readiness.py prints the code it finds).
TIMS_CODES = {"Temple City": "1971"}


def _get(url: str, path: Path) -> Path:
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(url, timeout=300, headers={"User-Agent": "safer-sgv reference builder"})
        r.raise_for_status()
        path.write_bytes(r.content)
    return path


def acs_population() -> dict[str, tuple[int, int]]:
    """GEOID (7-digit state+place) -> (estimate, margin of error)."""
    f = ACS_SHARED if ACS_SHARED.exists() else _get(ACS_URL, CACHE / "acsdt5y2024-b01003.dat")
    out = {}
    with open(f) as fh:
        hdr = fh.readline().rstrip("\n").split("|")
        assert hdr[:3] == ["GEO_ID", "B01003_E001", "B01003_M001"], hdr
        for line in fh:
            if line.startswith("1600000US06"):
                g, e, m = line.rstrip("\n").split("|")[:3]
                out[g.removeprefix("1600000US")] = (int(e), int(m))
    return out


def gazetteer() -> dict[str, dict]:
    """'El Monte' -> Gazetteer row for 'El Monte city'."""
    f = _get(GAZ_URL, CACHE / "2024_gaz_place_06.txt")
    with open(f) as fh:
        rows = [{k.strip(): v.strip() for k, v in r.items()} for r in csv.DictReader(fh, delimiter="\t")]
    return {r["NAME"].removesuffix(" city"): r for r in rows if r["NAME"].endswith(" city")}


def tims_code_from_export(city: cities.City) -> str | None:
    f = city.raw / f"{city.file_stem}_crashes_all.csv"
    if not f.exists():
        return None
    with open(f, newline="") as fh:
        codes = {r.get("CNTY_CITY_LOC", "").strip() for r in csv.DictReader(fh)} - {""}
    return next(iter(codes)) if len(codes) == 1 else None


def main() -> None:
    pop, gaz = acs_population(), gazetteer()
    rows = []
    for c in [cities.TEMPLE_CITY] + sgv_cities():
        g = gaz.get(c.name)
        notes = []
        geoid = g["GEOID"] if g else ""
        est, moe = pop.get(geoid, (None, None))
        if not g:
            notes.append("no Census Gazetteer place match")
        if est is None:
            notes.append("no ACS B01003 row")
        summ = c.base / "reference" / "layers_summary.json"
        if c is cities.TEMPLE_CITY:
            summ = ROOT / "data" / "reference" / "_none"  # Temple City's layers live in data/processed
        L = json.loads(summ.read_text()) if summ.exists() else {}
        if c is cities.TEMPLE_CITY:
            notes.append("baseline city: its OSM layers are built by `make data` into data/processed "
                         "(455 intersections), not by fetch_layers.py")
        elif not L:
            notes.append("OSM layers not fetched yet (src/reference/fetch_layers.py)")
        land = float(g["ALAND_SQMI"]) if g else None
        osm_area = L.get("osm_area_sqmi")
        if land and osm_area and abs(osm_area - land) / land > 0.08:
            notes.append(f"OSM boundary area {osm_area} vs Census land {land} sq mi differs >8% "
                         "(water / hillside parcels or a boundary mismatch; check the map)")
        code = TIMS_CODES.get(c.name) or tims_code_from_export(c)
        if not code:
            notes.append("TIMS location code: read CNTY_CITY_LOC off the export")
        rows.append({
            "city": c.name, "slug": c.slug, "id_prefix": c.id_prefix,
            "census_place_geoid": geoid,
            "population": est, "population_moe": moe,
            "land_area_sqmi": land,
            "water_area_sqmi": float(g["AWATER_SQMI"]) if g else None,
            "osm_boundary": L.get("osm_boundary", ""), "osm_area_sqmi": osm_area,
            "road_miles_osm": L.get("road_miles_osm"), "arterial_miles_osm": L.get("arterial_miles_osm"),
            "intersections_in_city": L.get("intersections_in_city"),
            "signalized_in_city": L.get("signalized_in_city"),
            "schools_in_city_osm": L.get("schools_in_city"), "parks_in_city_osm": L.get("parks_in_city"),
            "population_per_road_mile": (round(est / L["road_miles_osm"]) if est and L.get("road_miles_osm") else None),
            "tims_location_code": code or "",
            "population_source": ACS_SOURCE, "area_source": GAZ_SOURCE,
            "layers_fetched": L.get("fetched", ""),
            "notes": "; ".join(notes),
        })
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {OUT} ({len(rows)} cities)")
    for r in rows:
        print(f"  {r['city']:<15} pop {r['population']!s:>7}  land {r['land_area_sqmi']!s:>6}  "
              f"osm {r['osm_area_sqmi']!s:>6}  road mi {r['road_miles_osm']!s:>6}  {r['notes']}")


if __name__ == "__main__":
    main()
