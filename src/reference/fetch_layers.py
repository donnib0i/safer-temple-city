"""Pre-fetch the map layers for every Safer SGV city, so a crash export is the only thing missing.

Per city (writes into the city's gitignored folder, data/cities/<slug>/):
  processed/<city>_boundary.geojson, intersections.parquet/.geojson, streets.geojson
      built by src/intersections.py itself (same code path as `make city`), so nothing differs
  reference/schools.geojson   OSM amenity=school (points; campuses -> centroid), city + 1/4 mile
  reference/parks.geojson     OSM leisure=park polygons, city + 1/4 mile
  reference/arterials.geojson trunk / primary / secondary streets from streets.geojson (no extra fetch)
  reference/layers_summary.json  counts for data/reference/sgv_layers.csv

Downloads go through osmnx's HTTP cache in cache/ (gitignored), so a rerun is offline.
Throttled: one city at a time, a pause between every Overpass / Nominatim call (osmnx also waits for
a free Overpass slot and keeps Nominatim to 1 request/sec).

Run:  .venv/bin/python src/reference/fetch_layers.py --all          # every SGV city in src/cities.py
      .venv/bin/python src/reference/fetch_layers.py --city Rosemead
      .venv/bin/python src/reference/fetch_layers.py --summary      # rebuild the CSV from summaries
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SRC))
import cities  # noqa: E402

ROOT = cities.ROOT
PAUSE_S = 1.5          # between our own Overpass / Nominatim calls
CITY_PAUSE_S = 5       # between cities
CONTEXT_BUFFER_FT = 1320  # 1/4 mile: "near a school" works for corners on the city line
ARTERIALS = {"trunk", "primary", "secondary"}

# Cities whose name search returns the wrong polygon (checked Nov 29 2026). Looked up by OSM
# relation id instead. src/cities.py `_OSM_RELATION` is the source of truth (both are there now);
# this table stays as a fallback for older checkouts.
#   Covina   "Covina, California, USA" -> West Covina (relation 9319968). Right one: 112060, 7.0 sq mi
#   Rosemead no polygon at all (relation tagged admin=8, not admin_level=8). Right one: 10435737, 5.2 sq mi
OSM_RELATION = {"Covina": 112060, "Rosemead": 10435737}


def relation_id(city: cities.City) -> int | None:
    return getattr(city, "osm_relation", None) or OSM_RELATION.get(city.name)


def geocode(city: cities.City):
    """The city's boundary GeoDataFrame (osmnx; caller sets the cache folder)."""
    import osmnx as ox
    rel = relation_id(city)
    return ox.geocode_to_gdf(f"R{rel}", by_osmid=True) if rel else ox.geocode_to_gdf(city.place)


# Priority order (docs/tims_export_checklist.md), then the rest alphabetically.
PRIORITY = ["El Monte", "Arcadia", "Rosemead", "San Gabriel", "Alhambra", "Monterey Park", "Pasadena"]


def sgv_cities() -> list[cities.City]:
    rest = sorted(c.name for c in cities.CITIES.values()
                  if c is not cities.TEMPLE_CITY and c.name not in PRIORITY and c.slug == cities._slug(c.name))
    return [cities.get(n) for n in PRIORITY + rest]


def ref_dir(city: cities.City) -> Path:
    return city.base / "reference"


# --------------------------------------------------------------------------- one city
def build_one(name: str, force: bool) -> None:
    city = cities.get(name)
    if force or not (city.processed / "intersections.parquet").exists():
        _run_intersections(city)
    else:
        print(f"[{city.name}] intersections already built, skipping (--force to rebuild)")
    time.sleep(PAUSE_S)
    _context_layers(city)


def _run_intersections(city: cities.City) -> None:
    """Run src/intersections.py's own main() for this city.

    The only change: the boundary comes from geocode() above, which looks Covina and Rosemead up by
    OSM relation id (their name search returns West Covina / no polygon).
    """
    sys.argv = [str(SRC / "intersections.py"), "--city", city.name]
    import intersections as I  # reads the city from sys.argv at import
    _overpass_mirror()
    assert I.CITY is city, (I.CITY, city)
    I.get_boundary = lambda: geocode(city)[["geometry", "display_name", "osm_id"]].to_crs(I.CRS_WGS)
    I.main()


def _overpass_mirror() -> None:
    """OVERPASS_URL=<.../api/interpreter> picks a mirror when overpass-api.de is refusing connections.

    Mirrors often have no /status endpoint, so osmnx's slot check is switched off and PAUSE_S
    between calls does the throttling instead.
    """
    import osmnx as ox
    from intersections import overpass_url_from_env  # same https + host allowlist check
    url = overpass_url_from_env()
    if url:
        ox.settings.overpass_url = url
        ox.settings.overpass_rate_limit = False


def _osm(poly, tags):
    import osmnx as ox
    try:
        return ox.features_from_polygon(poly, tags=tags).reset_index()
    except ox._errors.InsufficientResponseError:
        return None


def _context_layers(city: cities.City) -> None:
    import geopandas as gpd
    import osmnx as ox
    import pandas as pd

    ox.settings.use_cache = True
    ox.settings.cache_folder = str(ROOT / "cache")
    ox.settings.log_console = False
    _overpass_mirror()
    out = ref_dir(city)
    out.mkdir(parents=True, exist_ok=True)

    ft = "EPSG:2229"
    b = gpd.read_file(city.boundary_file)
    b_ft = b.to_crs(ft)
    poly_ft = b_ft.geometry.union_all()
    area = gpd.GeoSeries([poly_ft.buffer(CONTEXT_BUFFER_FT)], crs=ft).to_crs("EPSG:4326").iloc[0]

    def keep(df, cols):
        cols = [c for c in cols if c in df.columns]
        return df[cols + ["geometry"]]

    # schools: one point per feature (a campus polygon and a node for the same school both show up;
    # flagged as possible_duplicate when within 300 ft with the same name, not dropped)
    s = _osm(area, {"amenity": "school"})
    time.sleep(PAUSE_S)
    if s is not None and len(s):
        s = keep(s, ["element", "id", "name", "amenity", "operator", "isced:level", "grades"]).to_crs(ft)
        s["geometry"] = s.geometry.representative_point()
        s["in_city"] = s.within(poly_ft)
        s["possible_duplicate"] = False
        for nm, g in s[s["name"].notna()].groupby("name"):
            if len(g) > 1:
                xy = g.geometry
                for i in g.index[1:]:
                    if xy.loc[g.index[0]].distance(xy.loc[i]) < 300:
                        s.loc[i, "possible_duplicate"] = True
        s.to_crs("EPSG:4326").to_file(out / "schools.geojson", driver="GeoJSON")
    else:
        s = gpd.GeoDataFrame({"in_city": [], "possible_duplicate": []}, geometry=[], crs=ft)

    p = _osm(area, {"leisure": "park"})
    time.sleep(PAUSE_S)
    if p is not None and len(p):
        p = keep(p, ["element", "id", "name", "operator", "access"]).to_crs(ft)
        p = p[p.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
        p["in_city"] = p.intersects(poly_ft)
        p["acres"] = (p.area / 43560).round(2)
        p.to_crs("EPSG:4326").to_file(out / "parks.geojson", driver="GeoJSON")
    else:
        p = gpd.GeoDataFrame({"in_city": [], "acres": []}, geometry=[], crs=ft)

    st = gpd.read_file(city.processed / "streets.geojson")
    art = st[st["highway"].isin(ARTERIALS)].copy()
    art.to_file(out / "arterials.geojson", driver="GeoJSON")

    inter = pd.read_parquet(city.processed / "intersections.parquet")
    ic = inter[inter["in_city"]]

    # road-miles: same definition as src/compare_cities.py on safer-sgv (drivable OSM edges clipped
    # to the city line; one-way edges count half, since a divided road is drawn as two one-way lines)
    def miles(df):
        if not len(df):
            return 0.0
        c = df.to_crs(ft).clip(b_ft)
        w = c["oneway"].astype(bool).map({True: 0.5, False: 1.0})
        return round(float((c.length * w).sum() / 5280), 1)

    summary = {
        "city": city.name, "slug": city.slug,
        "osm_boundary": f"{b['osm_id'].iloc[0]}" if "osm_id" in b else None,
        "osm_display_name": b["display_name"].iloc[0] if "display_name" in b else None,
        "osm_area_sqmi": round(float(b_ft.area.sum() / 5280**2), 2),
        "intersections_total": int(len(inter)),
        "intersections_in_city": int(len(ic)),
        "signalized_in_city": int(ic["signalized"].sum()),
        "street_edges": int(len(st)),
        "road_miles_osm": miles(st),
        "arterial_miles_osm": miles(art),
        "schools_in_city": int((s["in_city"] & ~s["possible_duplicate"]).sum()),
        "schools_in_buffer": int((~s["in_city"] & ~s["possible_duplicate"]).sum()),
        "parks_in_city": int(p["in_city"].sum()),
        "fetched": time.strftime("%Y-%m-%d"),
    }
    (out / "layers_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"[{city.name}] {json.dumps(summary)}")


# --------------------------------------------------------------------------- all cities
def write_summary_csv() -> Path:
    import pandas as pd
    rows = []
    for c in sgv_cities():
        f = ref_dir(c) / "layers_summary.json"
        rows.append(json.loads(f.read_text()) if f.exists() else {"city": c.name, "slug": c.slug})
    out = ROOT / "data" / "reference" / "sgv_layers.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    print(f"wrote {out}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--city")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--force", action="store_true", help="rebuild intersections even if present")
    ap.add_argument("--retries", type=int, default=3, help="retry failed cities (Overpass busy)")
    ap.add_argument("--summary", action="store_true", help="only rebuild data/reference/sgv_layers.csv")
    a = ap.parse_args()
    if a.city:
        build_one(a.city, a.force)
        return
    if a.all:
        todo = sgv_cities()
        for attempt in range(1, a.retries + 2):
            failed = []
            for c in todo:
                # a fresh process per city: intersections.py binds its city at import time
                cmd = [sys.executable, __file__, "--city", c.name] + (["--force"] if a.force else [])
                if subprocess.run(cmd, cwd=ROOT).returncode:
                    failed.append(c)
                time.sleep(CITY_PAUSE_S)
            if not failed:
                break
            todo = failed
            print(f"attempt {attempt}: failed {[c.name for c in failed]}; waiting 120 s before retrying")
            time.sleep(120)
        failed = [c.name for c in failed]
        write_summary_csv()
        if failed:
            raise SystemExit(f"failed: {failed}")
        return
    if a.summary:
        write_summary_csv()
        return
    ap.print_help()


if __name__ == "__main__":
    main()
