"""Context features for Safer Temple City: bus stops, schools, senior facilities, population.

Each source has its own function. Raw downloads are cached under cache/features/raw/,
cleaned layers go to data/processed/:

  bus_stops.parquet              LA Metro + Foothill Transit GTFS stops (+ OSM-only bus stops)
  schools.parquet                CDE public + CDE private schools (+ OSM-only schools / kindergartens)
  seniors.parquet                CDPH SNF/ADHC, CDSS RCFE, OSM senior facilities, community centers
  census_blockgroups.parquet     ACS 2020-2024 5-yr population by block group (+ .geojson)
  intersection_features.parquet  per-intersection context features (+ .csv)

All distance math is done in EPSG:2229 (NAD83 / California zone V, US survey feet).

Run:  .venv/bin/python src/features.py            # fetch every layer, then join if intersections exist
      .venv/bin/python src/features.py --layers   # fetch/clean layers only
      .venv/bin/python src/features.py --join     # join only (layers must already exist)
"""

from __future__ import annotations

import argparse
import io
import json
import re
import time
import zipfile
from difflib import SequenceMatcher
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
import requests
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
CACHE = ROOT / "cache" / "features"
RAW = CACHE / "raw"

PLACE = "Temple City, California, USA"
CRS_WGS = "EPSG:4326"
CRS_FT = "EPSG:2229"

QMI_FT = 1320.0  # 0.25 mile
NEAR_FT = 300.0
STUDY_BUFFER_FT = QMI_FT  # layers are clipped to the city boundary buffered by 0.25 mi
STOP_MERGE_FT = 40.0  # GTFS stops of different agencies closer than this = same physical stop
OSM_STOP_MATCH_FT = 150.0  # OSM bus_stop within this of a GTFS stop counts as the same stop
SITE_MERGE_FT = 150.0  # senior-facility records closer than this = same site

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/128.0 Safari/537.36 safer-temple-city/0.1")

URLS = {
    "lacmta_gtfs": "https://gitlab.com/LACMTA/gtfs_bus/-/raw/master/gtfs_bus.zip",
    "foothill_gtfs": "https://foothilltransit.rideralerts.com/myStop/GTFS-Zip.ashx",
    "cde_public": "https://services3.arcgis.com/fdvHcZVgB2QSRNkL/arcgis/rest/services/SchoolSites2526/FeatureServer/0/query",
    "cde_private": "https://services3.arcgis.com/fdvHcZVgB2QSRNkL/arcgis/rest/services/cprs2425/FeatureServer/0/query",
    "cdph_facilities": ("https://data.chhs.ca.gov/dataset/3b5b80e8-6b8d-4715-b3c0-2699af6e72e5/resource/"
                        "f0ae5731-fef8-417f-839d-54a0ed3a126e/download/health_facility_locations.csv"),
    "ccld_rcfe": ("https://data.chhs.ca.gov/dataset/46ffcbdf-4874-4cc1-92c2-fb715e3ad014/resource/"
                  "744d1583-f9eb-45b6-b0f8-b9a9dab936a6/download/tmpacjmwy9v.csv"),
    "census_geocoder": "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress",
    "acs_b01003": "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b01003.dat",
    "acs_b01001": "https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b01001.dat",
    "cb_bg": "https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_06_bg_500k.zip",
}

# Hand-verified senior-serving locations (source: 211 LA agency profile for City of Temple City
# Parks & Recreation: physical location 10144 Bogue St; senior services intake (626) 579-0461;
# Dial-A-Ride for residents 60+ applied for at Live Oak Park).
HAND_VERIFIED_SENIOR = [
    {"name": "Live Oak Park Community Center (Temple City Parks & Rec senior services)",
     "address": "10144 Bogue St, Temple City, CA 91780",
     "ref": "https://211la.org/agencies/HxEEeKx1bsQKlvkBimJNrGNsNn6vgL/city-temple-city-parks-and-recreation-department"},
]

# cities whose RCFEs could plausibly fall within 0.25 mi of Temple City (filtered spatially after geocoding)
NEARBY_CITIES = {"TEMPLE CITY", "ARCADIA", "SAN GABRIEL", "ROSEMEAD", "EL MONTE", "SOUTH EL MONTE",
                 "EAST SAN GABRIEL", "SAN MARINO", "MONROVIA"}

ox.settings.use_cache = True
ox.settings.cache_folder = str(CACHE / "osm")
ox.settings.log_console = False


# --------------------------------------------------------------------------- helpers
def download(key: str, fname: str, url: str | None = None, force: bool = False) -> Path:
    """Download URLS[key] (or url) to RAW/fname once; reuse the cached copy afterwards."""
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / fname
    if path.exists() and path.stat().st_size > 0 and not force:
        return path
    url = url or URLS[key]
    print(f"  downloading {url}")
    with requests.get(url, headers={"User-Agent": UA}, stream=True, timeout=900) as r, \
            open(path.with_suffix(path.suffix + ".part"), "wb") as f:
        r.raise_for_status()
        for chunk in r.iter_content(1 << 20):
            f.write(chunk)
    path.with_suffix(path.suffix + ".part").rename(path)
    return path


def get_json(url: str, params: dict, cache_name: str) -> dict:
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / cache_name
    if path.exists():
        return json.loads(path.read_text())
    r = requests.get(url, params=params, headers={"User-Agent": UA}, timeout=120)
    r.raise_for_status()
    data = r.json()
    path.write_text(json.dumps(data))
    return data


def get_boundary() -> gpd.GeoDataFrame:
    """City boundary: the processed file if present, else geocode in memory (never written)."""
    f = PROCESSED / "temple_city_boundary.geojson"
    if f.exists():
        return gpd.read_file(f).to_crs(CRS_WGS)
    print("  boundary file missing; geocoding in memory")
    return ox.geocode_to_gdf(PLACE)[["geometry"]].to_crs(CRS_WGS)


def study_area(boundary: gpd.GeoDataFrame, buffer_ft: float = STUDY_BUFFER_FT):
    """(polygon in feet, polygon in WGS84) of the boundary buffered by buffer_ft."""
    poly_ft = boundary.to_crs(CRS_FT).union_all().buffer(buffer_ft)
    poly_wgs = gpd.GeoSeries([poly_ft], crs=CRS_FT).to_crs(CRS_WGS).iloc[0]
    return poly_ft, poly_wgs


def add_city_flags(gdf: gpd.GeoDataFrame, boundary: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """gdf in EPSG:2229 -> adds in_city and dist_to_city_ft (0 inside)."""
    city_ft = boundary.to_crs(CRS_FT).union_all()
    gdf["in_city"] = gdf.geometry.within(city_ft)
    gdf["dist_to_city_ft"] = gdf.geometry.distance(city_ft).round(1)
    return gdf


def finalize(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """gdf in EPSG:2229 -> add x/y ft and lat/lon, return in WGS84."""
    gdf = gdf.copy()
    gdf["x_ft"] = gdf.geometry.x.round(2)
    gdf["y_ft"] = gdf.geometry.y.round(2)
    wgs = gdf.to_crs(CRS_WGS)
    wgs["lat"] = wgs.geometry.y.round(7)
    wgs["lon"] = wgs.geometry.x.round(7)
    return wgs


def osm_features(poly_wgs, tags: dict) -> gpd.GeoDataFrame:
    try:
        g = ox.features_from_polygon(poly_wgs, tags)
    except ox._errors.InsufficientResponseError:
        return gpd.GeoDataFrame(geometry=[], crs=CRS_WGS)
    g = g.reset_index()
    g["osm_ref"] = g["element"].astype(str) + "/" + g["id"].astype(str)
    return g


def osm_points_ft(g: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """OSM features -> points in feet (polygons -> centroid computed in feet). Keeps polygon geometry."""
    g = g.to_crs(CRS_FT).copy()
    g["osm_geom_type"] = g.geometry.geom_type
    g["footprint_ft"] = g.geometry
    g = g.set_geometry(g.geometry.centroid)
    return g


def col(g: pd.DataFrame, name: str) -> pd.Series:
    return g[name] if name in g.columns else pd.Series([None] * len(g), index=g.index, dtype=object)


def norm_name(s) -> str:
    s = str(s or "").upper()
    s = re.sub(r"[^A-Z0-9 ]", " ", s)
    for a, b in [("ELEMENTARY", "ELEM"), ("SCHOOL", ""), ("INTERMEDIATE", "INT"), ("HIGH", "HS"),
                 ("ACADEMY", "ACAD"), ("SAINT", "ST"), ("THE ", "")]:
        s = re.sub(rf"\b{a}\b", b, s)
    return re.sub(r"\s+", " ", s).strip()


def name_sim(a, b) -> float:
    a, b = norm_name(a), norm_name(b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def census_geocode(address: str) -> tuple[float, float, str] | None:
    """Census one-line geocoder (no key). Cached per address. Returns (lon, lat, matched_address)."""
    cache_f = RAW / "census_geocoder_cache.json"
    cache = json.loads(cache_f.read_text()) if cache_f.exists() else {}
    if address not in cache:
        params = {"address": address, "benchmark": "Public_AR_Current", "format": "json"}
        for attempt in range(3):
            try:
                r = requests.get(URLS["census_geocoder"], params=params, headers={"User-Agent": UA}, timeout=60)
                m = r.json()["result"]["addressMatches"]
                break
            except Exception:  # noqa: BLE001 - network hiccup, retry
                time.sleep(2 * (attempt + 1))
        else:
            return None
        cache[address] = ([m[0]["coordinates"]["x"], m[0]["coordinates"]["y"], m[0]["matchedAddress"]]
                          if m else None)
        cache_f.write_text(json.dumps(cache, indent=0))
    return tuple(cache[address]) if cache[address] else None


def nominatim_geocode(address: str) -> tuple[float, float, str] | None:
    """Fallback geocoder (OSM Nominatim, 1 req/s policy). Only accepts house-level hits (place_rank >= 30)."""
    cache_f = RAW / "nominatim_cache.json"
    cache = json.loads(cache_f.read_text()) if cache_f.exists() else {}
    if address not in cache:
        time.sleep(1.1)
        r = requests.get("https://nominatim.openstreetmap.org/search",
                         params={"q": address, "format": "jsonv2", "limit": 1, "countrycodes": "us"},
                         headers={"User-Agent": "safer-temple-city/0.1 (research)"}, timeout=60)
        hits = r.json() if r.ok else []
        cache[address] = ([float(hits[0]["lon"]), float(hits[0]["lat"]), hits[0]["display_name"]]
                          if hits and int(hits[0].get("place_rank", 0)) >= 30 else None)
        cache_f.write_text(json.dumps(cache, indent=0))
    return tuple(cache[address]) if cache[address] else None


def geocode(address: str) -> tuple[float, float, str, str] | None:
    """Census geocoder first, OSM Nominatim (house-level only) as fallback. Returns (lon, lat, matched, source)."""
    hit = census_geocode(address)
    if hit:
        return (*hit, "Census geocoder (address-range interpolation)")
    hit = nominatim_geocode(address)
    if hit:
        return (*hit, "OSM Nominatim (house-level)")
    return None


def group_sites(gdf_ft: gpd.GeoDataFrame, radius_ft: float, prefix: str) -> pd.Series:
    """Single-linkage clusters of points within radius_ft -> group id per row."""
    n = len(gdf_ft)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    xy = np.c_[gdf_ft.geometry.x, gdf_ft.geometry.y]
    for i in range(n):
        d = np.hypot(*(xy[i + 1:] - xy[i]).T) if i + 1 < n else np.array([])
        for j in np.nonzero(d <= radius_ft)[0] + i + 1:
            parent[find(i)] = find(int(j))
    roots = [find(i) for i in range(n)]
    order = {r: k for k, r in enumerate(dict.fromkeys(roots))}
    return pd.Series([f"{prefix}{order[r]:04d}" for r in roots], index=gdf_ft.index)


# --------------------------------------------------------------------------- 1. bus stops
def _gtfs_stops(zpath: Path, agency: str, area_ft) -> gpd.GeoDataFrame:
    with zipfile.ZipFile(zpath) as z:
        stops = pd.read_csv(z.open("stops.txt"), dtype=str, skipinitialspace=True)
        feed = pd.read_csv(z.open("feed_info.txt"), dtype=str)
        routes = pd.read_csv(z.open("routes.txt"), dtype=str)
        trips = pd.read_csv(z.open("trips.txt"), dtype=str, usecols=["route_id", "trip_id"])
        stops["location_type"] = stops.get("location_type", pd.Series(dtype=str)).fillna("0").str.strip()
        stops = stops[stops["location_type"].isin(["", "0"])]
        stops["stop_lat"] = stops["stop_lat"].astype(float)
        stops["stop_lon"] = stops["stop_lon"].astype(float)
        g = gpd.GeoDataFrame(stops, geometry=gpd.points_from_xy(stops.stop_lon, stops.stop_lat), crs=CRS_WGS)
        g = g.to_crs(CRS_FT)
        g = g[g.within(area_ft)].copy()
        keep = set(g["stop_id"])
        # which routes serve each stop (stop_times is large: stream it, keep only our stops)
        parts = []
        for chunk in pd.read_csv(z.open("stop_times.txt"), dtype=str, usecols=["trip_id", "stop_id"],
                                 chunksize=2_000_000):
            parts.append(chunk[chunk["stop_id"].isin(keep)])
    st = pd.concat(parts).drop_duplicates()
    st = st.merge(trips, on="trip_id", how="left").merge(
        routes[["route_id", "route_short_name"]], on="route_id", how="left")
    st["route"] = st["route_short_name"].fillna(st["route_id"]).astype(str).str.split("-").str[0]
    per_stop = st.groupby("stop_id").agg(n_trips_feed=("trip_id", "nunique"),
                                         routes=("route", lambda s: ",".join(sorted(set(s), key=lambda r: (len(r), r)))))
    g = g.merge(per_stop, left_on="stop_id", right_index=True, how="left")
    # distinct trips in the whole feed (all service_ids/days) -> a relative service-intensity measure only,
    # not trips per day; feeds also cover different date ranges (see feed_dates)
    g["n_trips_feed"] = g["n_trips_feed"].fillna(0).astype(int)
    g["routes"] = g["routes"].fillna("")
    fi = feed.iloc[0]
    g["agency"] = agency
    g["source"] = "GTFS"
    g["feed_dates"] = f"{fi.get('feed_start_date', '')}-{fi.get('feed_end_date', '')}"
    g["source_id"] = agency + ":" + g["stop_id"]
    return g[["source_id", "agency", "source", "stop_id", "stop_code", "stop_name", "routes", "n_trips_feed",
              "feed_dates", "geometry"]]


def fetch_bus_stops(boundary: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    print("\n[1] bus stops")
    area_ft, area_wgs = study_area(boundary)
    layers = []
    for key, fname, agency in [("lacmta_gtfs", "lacmta_gtfs_bus.zip", "LA Metro"),
                               ("foothill_gtfs", "foothill_gtfs.zip", "Foothill Transit")]:
        try:
            g = _gtfs_stops(download(key, fname), agency, area_ft)
            print(f"  {agency}: {len(g)} stops in study area ({(g.n_trips_feed == 0).sum()} with no scheduled trips)")
            layers.append(g)
        except Exception as e:  # noqa: BLE001 - keep going with what we have
            print(f"  !! {agency} GTFS failed: {e}")
    gtfs = pd.concat(layers, ignore_index=True)
    gtfs = gpd.GeoDataFrame(gtfs, geometry="geometry", crs=CRS_FT)
    gtfs = gtfs[gtfs["n_trips_feed"] > 0].reset_index(drop=True)  # drop stops no trip in the feed serves
    gtfs["stop_group"] = group_sites(gtfs, STOP_MERGE_FT, "BS")
    gtfs["agencies_at_stop"] = gtfs["stop_group"].map(
        gtfs.groupby("stop_group")["agency"].agg(lambda s: "+".join(sorted(set(s)))))

    # OSM highway=bus_stop as cross-check / fallback
    osm = osm_features(area_wgs, {"highway": "bus_stop"})
    osm = osm_points_ft(osm) if len(osm) else osm
    if len(osm):
        osm = osm[osm.within(area_ft)].copy()
        d = gpd.sjoin_nearest(osm[["osm_ref", "geometry"]], gtfs[["source_id", "geometry"]],
                              how="left", distance_col="d_gtfs").drop_duplicates("osm_ref")
        osm["nearest_gtfs_ft"] = osm["osm_ref"].map(d.set_index("osm_ref")["d_gtfs"]).round(1)
        g2o = gpd.sjoin_nearest(gtfs[["source_id", "geometry"]], osm[["osm_ref", "geometry"]],
                                how="left", distance_col="d_osm").drop_duplicates("source_id")
        gtfs["nearest_osm_stop_ft"] = gtfs["source_id"].map(g2o.set_index("source_id")["d_osm"]).round(1)
        osm_only = osm[osm["nearest_gtfs_ft"] > OSM_STOP_MATCH_FT].copy()
        print(f"  OSM highway=bus_stop: {len(osm)}; matched to a GTFS stop within {OSM_STOP_MATCH_FT:.0f} ft: "
              f"{(osm['nearest_gtfs_ft'] <= OSM_STOP_MATCH_FT).sum()}; OSM-only: {len(osm_only)}")
        print(f"  GTFS stops with an OSM bus_stop within {OSM_STOP_MATCH_FT:.0f} ft: "
              f"{(gtfs['nearest_osm_stop_ft'] <= OSM_STOP_MATCH_FT).sum()} / {len(gtfs)}")
        osm_rows = gpd.GeoDataFrame({
            "source_id": "OSM:" + osm_only["osm_ref"],
            "agency": col(osm_only, "operator").fillna(col(osm_only, "network")).fillna("unknown (OSM)"),
            "source": "OSM-only",
            "stop_id": None,
            "stop_code": None,
            "stop_name": col(osm_only, "name"),
            "routes": col(osm_only, "route_ref").fillna(""),
            "n_trips_feed": 0,
            "feed_dates": None,
            "stop_group": None,
            "agencies_at_stop": None,
            "nearest_gtfs_ft": osm_only["nearest_gtfs_ft"],
            "geometry": osm_only.geometry.values,
        }, geometry="geometry", crs=CRS_FT)
        out = pd.concat([gtfs, osm_rows], ignore_index=True)
    else:
        out = gtfs
    out = gpd.GeoDataFrame(out, geometry="geometry", crs=CRS_FT)
    out = add_city_flags(out, boundary)
    out = finalize(out)
    out.to_parquet(PROCESSED / "bus_stops.parquet", index=False)
    print(f"  -> bus_stops.parquet: {len(out)} rows "
          f"({out.groupby('source')['source_id'].count().to_dict()}), "
          f"{gtfs['stop_group'].nunique()} distinct physical GTFS stops")
    return out


# --------------------------------------------------------------------------- 2. schools
def _arcgis_query(key: str, bbox, cache_name: str) -> gpd.GeoDataFrame:
    params = {"where": "1=1", "geometry": ",".join(f"{v:.5f}" for v in bbox),
              "geometryType": "esriGeometryEnvelope", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
              "outFields": "*", "outSR": 4326, "f": "geojson"}
    data = get_json(URLS[key], params, cache_name)
    if not data.get("features"):
        return gpd.GeoDataFrame(geometry=[], crs=CRS_WGS)
    return gpd.GeoDataFrame.from_features(data["features"], crs=CRS_WGS)


def fetch_schools(boundary: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    print("\n[2] schools")
    area_ft, area_wgs = study_area(boundary)
    bbox = area_wgs.bounds

    pub = _arcgis_query("cde_public", bbox, "cde_public_schools_2526.geojson").to_crs(CRS_FT)
    pub = pub[pub.within(area_ft) & (pub["Status"] == "Active")].copy()
    pub_rows = gpd.GeoDataFrame({
        "source_id": "CDE:" + pub["CDSCode"].astype(str),
        "source": "CDE public 2025-26",
        "name": pub["SchoolName"],
        "category": "K-12 public",
        "school_type": pub["SchoolType"],
        "grade_low": pub["GradeLow"], "grade_high": pub["GradeHigh"],
        "enrollment": pd.to_numeric(pub["EnrollTotal"], errors="coerce"),
        "district": pub["DistrictName"],
        "address": pub["Street"] + ", " + pub["City"],
        "geometry": pub.geometry.values}, crs=CRS_FT)
    print(f"  CDE public (active): {len(pub_rows)}")

    prv = _arcgis_query("cde_private", bbox, "cde_private_schools_2425.geojson")
    if len(prv):
        prv = prv.to_crs(CRS_FT)
        prv = prv[prv.within(area_ft)].copy()
    prv_rows = gpd.GeoDataFrame({
        "source_id": "CDEPRV:" + col(prv, "USER_CDS").astype(str),
        "source": "CDE private 2024-25 (geocoded by CDE, score " + col(prv, "Score").astype(str) + ")",
        "name": col(prv, "USER_Name"),
        "category": "K-12 private",
        "school_type": col(prv, "USER_Type"),
        "grade_low": col(prv, "USER_LowGrade"), "grade_high": col(prv, "USER_HighGrade"),
        "enrollment": pd.to_numeric(col(prv, "USER_TotalEnroll"), errors="coerce"),
        "district": col(prv, "USER_District"),
        "address": col(prv, "USER_Street") + ", " + col(prv, "USER_City"),
        "geometry": prv.geometry.values if len(prv) else []}, crs=CRS_FT)
    print(f"  CDE private: {len(prv_rows)}")

    osm = osm_features(area_wgs, {"amenity": ["school", "kindergarten"]})
    osm = osm_points_ft(osm)
    osm = osm[osm.within(area_ft)].copy()
    osm["amenity"] = col(osm, "amenity")
    print(f"  OSM amenity=school: {(osm.amenity == 'school').sum()}, kindergarten: {(osm.amenity == 'kindergarten').sum()}")

    # match CDE records to OSM: OSM footprint contains the CDE point, or OSM point within 600 ft with similar name
    cde = pd.concat([pub_rows, prv_rows], ignore_index=True)
    cde = gpd.GeoDataFrame(cde, geometry="geometry", crs=CRS_FT)
    cde["osm_match"] = None
    cde["osm_match_name"] = None
    used = set()
    for i, r in cde.iterrows():
        best, best_score = None, 0.0
        for j, o in osm.iterrows():
            contains = o["osm_geom_type"] in ("Polygon", "MultiPolygon") and o["footprint_ft"].buffer(50).contains(r.geometry)
            d = r.geometry.distance(o.geometry)
            sim = name_sim(r["name"], o.get("name"))
            ok = (contains and (sim >= 0.5 or pd.isna(o.get("name")))) or (d <= 600 and sim >= 0.6) or (d <= 150 and sim >= 0.4)
            score = sim + (0.5 if contains else 0) - d / 5000
            if ok and score > best_score:
                best, best_score = j, score
        if best is not None:
            cde.at[i, "osm_match"] = osm.at[best, "osm_ref"]
            cde.at[i, "osm_match_name"] = osm.at[best, "name"] if "name" in osm.columns else None
            used.add(best)
    cde["in_osm"] = cde["osm_match"].notna()

    osm_only = osm.loc[[j for j in osm.index if j not in used]]
    # an unmatched OSM feature whose name matches a CDE school nearby is a duplicate (e.g. node + campus way)
    dup = [j for j, o in osm_only.iterrows()
           if any(name_sim(o.get("name"), r["name"]) >= 0.8 and o.geometry.distance(r.geometry) <= 1500
                  for _, r in cde.iterrows())]
    osm_only = osm_only.drop(index=dup)
    osm_rows = gpd.GeoDataFrame({
        "source_id": "OSM:" + osm_only["osm_ref"],
        "source": "OSM-only",
        "name": col(osm_only, "name"),
        "category": np.where(osm_only["amenity"] == "kindergarten", "preschool/kindergarten (OSM)", "school (OSM, unverified)"),
        "school_type": col(osm_only, "school").fillna(col(osm_only, "isced:level")),
        "grade_low": None, "grade_high": None,
        "enrollment": np.nan,
        "district": None,
        "address": col(osm_only, "addr:street"),
        "osm_match": osm_only["osm_ref"], "osm_match_name": col(osm_only, "name"), "in_osm": True,
        "geometry": osm_only.geometry.values}, crs=CRS_FT)

    out = gpd.GeoDataFrame(pd.concat([cde, osm_rows], ignore_index=True), geometry="geometry", crs=CRS_FT)
    # CDE private-school affidavits include homeschool programs registered as private schools; their
    # coordinates are an office/home address, not a campus with arriving students -> excluded from metrics
    out["homeschool_program"] = out["name"].fillna("").str.contains(r"homeschool|home school", case=False)
    out["use_in_metrics"] = out["category"].isin(["K-12 public", "K-12 private"]) & ~out["homeschool_program"]
    out = add_city_flags(out, boundary)
    out = finalize(out)
    out.to_parquet(PROCESSED / "schools.parquet", index=False)

    missing = out[out["source"].str.startswith("CDE") & ~out["in_osm"]]
    print(f"  -> schools.parquet: {len(out)} rows {out['category'].value_counts().to_dict()}")
    print(f"  CDE schools NOT found in OSM ({len(missing)}):")
    for r in missing.itertuples():
        print(f"     - {r.name} [{r.category}, {r.grade_low}-{r.grade_high}, enroll={r.enrollment}] in_city={r.in_city}")
    tcusd = out[(out["category"] == "K-12 public") & out["district"].fillna("").str.contains("Temple City Unified")]
    print(f"  Temple City Unified schools in CDE: {', '.join(sorted(tcusd['name']))}")
    return out


# --------------------------------------------------------------------------- 3. senior facilities
def fetch_seniors(boundary: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    print("\n[3] senior facilities")
    area_ft, area_wgs = study_area(boundary)
    rows = []

    # CDPH licensed health facilities: skilled nursing + adult day health care (have lat/lon)
    cdph = pd.read_csv(download("cdph_facilities", "cdph_health_facilities.csv"), dtype=str, low_memory=False)
    cdph = cdph[cdph["FAC_TYPE_CODE"].isin(["SNF", "ADHC"]) & (cdph["FAC_STATUS_TYPE_CODE"] == "OPEN")]
    cdph = cdph.dropna(subset=["LATITUDE", "LONGITUDE"])
    g = gpd.GeoDataFrame(cdph, geometry=gpd.points_from_xy(cdph.LONGITUDE.astype(float), cdph.LATITUDE.astype(float)),
                         crs=CRS_WGS).to_crs(CRS_FT)
    g = g[g.within(area_ft)]
    for r in g.itertuples():
        rows.append({"source_id": f"CDPH:{r.FACID}", "source": "CDPH licensed facility list",
                     "location_source": "CDPH lat/lon", "name": r.FACNAME,
                     "facility_type": "skilled nursing facility" if r.FAC_TYPE_CODE == "SNF" else "adult day health care",
                     "category": "senior residential" if r.FAC_TYPE_CODE == "SNF" else "senior day program",
                     "capacity": pd.to_numeric(r.CAPACITY, errors="coerce"), "address": f"{r.ADDRESS}, {r.CITY}",
                     "senior_serving": True, "geometry": r.geometry})
    print(f"  CDPH SNF/ADHC (open): {len(g)}")

    # CDSS Community Care Licensing RCFEs (no coordinates -> Census geocoder)
    rc = pd.read_csv(download("ccld_rcfe", "ccld_rcfe.csv"), dtype=str)
    rc = rc[rc["facility_status"].isin(["LICENSED", "PENDING", "ON PROBATION"]) &
            rc["facility_city"].str.upper().isin(NEARBY_CITIES)]
    n_geo, n_fail = 0, []
    for r in rc.itertuples():
        addr = f"{r.facility_address}, {r.facility_city}, CA {r.facility_zip}"
        hit = geocode(addr)
        if not hit:
            n_fail.append(f"{r.facility_name} ({addr})")
            continue
        p = gpd.GeoSeries([Point(hit[0], hit[1])], crs=CRS_WGS).to_crs(CRS_FT).iloc[0]
        if not p.within(area_ft):
            continue
        n_geo += 1
        rows.append({"source_id": f"CCLD:{r.facility_number}", "source": f"CDSS CCLD RCFE list (file date {r.file_date})",
                     "location_source": hit[3], "name": r.facility_name,
                     "facility_type": "residential care for the elderly (assisted living / board & care)",
                     "category": "senior residential", "capacity": pd.to_numeric(r.facility_capacity, errors="coerce"),
                     "address": addr, "senior_serving": True, "geometry": p})
    print(f"  CDSS RCFE (licensed/pending, nearby cities): {len(rc)} candidates, {n_geo} inside study area, "
          f"{len(n_fail)} not geocoded")
    for f in n_fail:
        print(f"     not geocoded: {f}")

    # OSM
    osm = osm_features(area_wgs, {"amenity": ["social_facility", "nursing_home", "community_centre"],
                                  "social_facility": True, "building": "retirement_home"})
    if len(osm):
        osm = osm_points_ft(osm)
        osm = osm[osm.within(area_ft)]
        for r in osm.to_dict("records"):
            amen, sf, sf_for = r.get("amenity"), r.get("social_facility"), r.get("social_facility:for")
            is_senior = (sf_for in ("senior", "elderly")) or amen == "nursing_home" or \
                sf in ("nursing_home", "assisted_living") or r.get("building") == "retirement_home"
            if amen == "community_centre":
                cat, ftype = "community center", "community centre (OSM)"
            elif is_senior:
                cat, ftype = "senior (OSM)", f"{amen or ''}/{sf or ''}/{sf_for or ''}".strip("/")
            else:
                continue  # social facility not for seniors (e.g. shelters, group homes)
            rows.append({"source_id": f"OSM:{r['osm_ref']}", "source": "OSM", "location_source": "OSM",
                         "name": r.get("name") if isinstance(r.get("name"), str) else f"(unnamed OSM {ftype})",
                         "facility_type": ftype, "category": cat,
                         "capacity": pd.to_numeric(r.get("capacity"), errors="coerce"),
                         "address": " ".join(str(x) for x in [r.get("addr:housenumber"), r.get("addr:street")] if isinstance(x, str)) or None,
                         "senior_serving": bool(is_senior), "geometry": r["geometry"]})
        print(f"  OSM senior/community features in area: {sum(1 for x in rows if x['source'] == 'OSM')}")

    # hand-verified
    for h in HAND_VERIFIED_SENIOR:
        hit = geocode(h["address"])
        if not hit:
            print(f"  !! could not geocode {h['address']}")
            continue
        p = gpd.GeoSeries([Point(hit[0], hit[1])], crs=CRS_WGS).to_crs(CRS_FT).iloc[0]
        rows.append({"source_id": "HAND:" + re.sub(r"\W+", "_", h["address"]).strip("_"),
                     "source": f"hand-verified ({h['ref']})", "location_source": hit[3],
                     "name": h["name"], "facility_type": "community center with city senior services",
                     "category": "senior day program", "capacity": np.nan, "address": h["address"],
                     "senior_serving": True, "geometry": p})

    out = gpd.GeoDataFrame(rows, geometry="geometry", crs=CRS_FT)
    # OSM community centres that coincide with a hand-verified senior site inherit senior_serving
    hand = out[out["source_id"].str.startswith("HAND:")]
    for i, r in out[out["category"] == "community center"].iterrows():
        if len(hand) and hand.distance(r.geometry).min() <= 600:
            out.at[i, "senior_serving"] = True
            out.at[i, "facility_type"] += " - matches hand-verified senior site"
    out["site_group"] = group_sites(out, SITE_MERGE_FT, "SR")
    out = add_city_flags(out, boundary)
    out["layer_incomplete"] = True  # see caveats: unlicensed senior housing / independent living not covered
    out = finalize(out)
    out.to_parquet(PROCESSED / "seniors.parquet", index=False)
    print(f"  -> seniors.parquet: {len(out)} rows, {out['site_group'].nunique()} distinct sites; "
          f"senior_serving={int(out['senior_serving'].sum())}")
    print(out.groupby(["category", "source"]).size().to_string())
    return out


# --------------------------------------------------------------------------- 4. population
def _acs_rows(path: Path, prefix: str = "1500000US06037") -> pd.DataFrame:
    with open(path, encoding="utf-8") as f:
        header = f.readline().rstrip("\n")
        lines = [ln for ln in f if ln.startswith(prefix)]
    return pd.read_csv(io.StringIO(header + "\n" + "".join(lines)), sep="|", dtype={"GEO_ID": str})


def fetch_census(boundary: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    print("\n[4] census block groups (ACS 2020-2024 5-year)")
    area_ft, _ = study_area(boundary)
    city_ft = boundary.to_crs(CRS_FT).union_all()

    zpath = download("cb_bg", "cb_2024_06_bg_500k.zip")
    bg = gpd.read_file(f"zip://{zpath}")
    bg = bg[bg["COUNTYFP"] == "037"].to_crs(CRS_FT)
    bg = bg[bg.intersects(area_ft)].copy()
    bg["intersects_city"] = bg.intersects(city_ft)
    bg["share_of_bg_in_city"] = (bg.intersection(city_ft).area / bg.area).round(4)

    tot = _acs_rows(download("acs_b01003", "acsdt5y2024-b01003.dat"))
    age = _acs_rows(download("acs_b01001", "acsdt5y2024-b01001.dat"))
    e = lambda n: f"B01001_E{n:03d}"  # noqa: E731
    age = age.copy()
    age["pop_age_table"] = age[e(1)]
    age["pop_under18"] = age[[e(n) for n in [3, 4, 5, 6, 27, 28, 29, 30]]].sum(axis=1)
    age["pop_65plus"] = age[[e(n) for n in list(range(20, 26)) + list(range(44, 50))]].sum(axis=1)
    tot = tot.rename(columns={"B01003_E001": "pop_total", "B01003_M001": "pop_total_moe"})
    acs = tot[["GEO_ID", "pop_total", "pop_total_moe"]].merge(
        age[["GEO_ID", "pop_age_table", "pop_under18", "pop_65plus"]], on="GEO_ID", how="left")

    bg = bg.merge(acs, left_on="GEOIDFQ", right_on="GEO_ID", how="left")
    bg["aland_sqmi"] = bg["ALAND"] / 2_589_988.110336
    bg["pop_density_sqmi"] = np.where(bg["aland_sqmi"] > 0, bg["pop_total"] / bg["aland_sqmi"], np.nan).round(1)
    bg["pct_under18"] = (100 * bg["pop_under18"] / bg["pop_total"].replace(0, np.nan)).round(2)
    bg["pct_65plus"] = (100 * bg["pop_65plus"] / bg["pop_total"].replace(0, np.nan)).round(2)
    bg["acs_vintage"] = "ACS 2020-2024 5-year"
    keep = ["GEOID", "TRACTCE", "BLKGRPCE", "NAMELSAD", "intersects_city", "share_of_bg_in_city",
            "pop_total", "pop_total_moe", "pop_under18", "pop_65plus", "pct_under18", "pct_65plus",
            "aland_sqmi", "pop_density_sqmi", "acs_vintage", "geometry"]
    out = bg[keep].to_crs(CRS_WGS)
    out.to_parquet(PROCESSED / "census_blockgroups.parquet", index=False)
    f = PROCESSED / "census_blockgroups.geojson"
    f.unlink(missing_ok=True)
    out.to_file(f, driver="GeoJSON")
    inc = out[out["intersects_city"]]
    print(f"  -> census_blockgroups: {len(out)} BGs in study area, {len(inc)} intersect the city; "
          f"missing ACS: {int(out['pop_total'].isna().sum())}")
    city_pop_est = (inc["pop_total"] * inc["share_of_bg_in_city"]).sum()
    print(f"  area-weighted city population estimate (sanity check only): {city_pop_est:,.0f}")
    return out


# --------------------------------------------------------------------------- 5. join
def _count_within(pts_ft: gpd.GeoSeries, layer_ft: gpd.GeoDataFrame, radius: float, key: str | None = None) -> np.ndarray:
    if len(layer_ft) == 0:
        return np.zeros(len(pts_ft), dtype=int)
    lx, ly = layer_ft.geometry.x.values, layer_ft.geometry.y.values
    keys = layer_ft[key].values if key else None
    out = np.zeros(len(pts_ft), dtype=int)
    for i, (x, y) in enumerate(zip(pts_ft.x.values, pts_ft.y.values)):
        m = np.hypot(lx - x, ly - y) <= radius
        out[i] = len(set(keys[m])) if key else int(m.sum())
    return out


def _nearest(pts_ft: gpd.GeoSeries, layer_ft: gpd.GeoDataFrame, name_col: str):
    if len(layer_ft) == 0:
        return np.full(len(pts_ft), np.nan), [None] * len(pts_ft)
    lx, ly = layer_ft.geometry.x.values, layer_ft.geometry.y.values
    names = layer_ft[name_col].values
    d_out, n_out = [], []
    for x, y in zip(pts_ft.x.values, pts_ft.y.values):
        d = np.hypot(lx - x, ly - y)
        k = int(np.argmin(d))
        d_out.append(round(float(d[k]), 1))
        n_out.append(names[k])
    return np.array(d_out), n_out


def build_join() -> pd.DataFrame:
    print("\n[5] join -> intersection_features")
    ix = gpd.read_parquet(PROCESSED / "intersections.parquet")
    ix = ix.to_crs(CRS_FT) if ix.crs else gpd.GeoDataFrame(
        ix, geometry=gpd.points_from_xy(ix["lon"], ix["lat"]), crs=CRS_WGS).to_crs(CRS_FT)
    pts = ix.geometry if (ix.geometry.geom_type == "Point").all() else ix.geometry.centroid

    bus = gpd.read_parquet(PROCESSED / "bus_stops.parquet").to_crs(CRS_FT)
    bus_gtfs = bus[bus["source"] == "GTFS"]
    bus_osm_only = bus[bus["source"] == "OSM-only"]
    sch = gpd.read_parquet(PROCESSED / "schools.parquet").to_crs(CRS_FT)
    k12 = sch[sch["use_in_metrics"]]
    sen = gpd.read_parquet(PROCESSED / "seniors.parquet").to_crs(CRS_FT)
    sen = sen[sen["senior_serving"]]
    bg = gpd.read_parquet(PROCESSED / "census_blockgroups.parquet").to_crs(CRS_FT)

    f = pd.DataFrame({"intersection_id": ix["intersection_id"].values})
    for c in ["name", "in_city", "lat", "lon"]:
        if c in ix.columns:
            f[c] = ix[c].values
    # bus stops: distinct physical GTFS stops (stop_group merges Metro/Foothill records at one pole)
    f["bus_stops_300ft"] = _count_within(pts, bus_gtfs, NEAR_FT, key="stop_group")
    f["bus_stops_qmi"] = _count_within(pts, bus_gtfs, QMI_FT, key="stop_group")
    f["bus_trips_feed_300ft"] = [int(bus_gtfs.loc[np.hypot(bus_gtfs.geometry.x - x, bus_gtfs.geometry.y - y) <= NEAR_FT, "n_trips_feed"].sum())
                            for x, y in zip(pts.x, pts.y)]
    f["osm_only_bus_stops_300ft"] = _count_within(pts, bus_osm_only, NEAR_FT)
    f["dist_school_ft"], f["nearest_school"] = _nearest(pts, k12, "name")
    f["schools_qmi"] = _count_within(pts, k12, QMI_FT)
    pubs = k12[k12["category"] == "K-12 public"]
    f["dist_public_school_ft"], f["nearest_public_school"] = _nearest(pts, pubs, "name")
    f["public_schools_qmi"] = _count_within(pts, pubs, QMI_FT)
    f["dist_senior_ft"], f["nearest_senior_facility"] = _nearest(pts, sen, "name")
    f["senior_sites_qmi"] = _count_within(pts, sen, QMI_FT, key="site_group")

    j = gpd.sjoin(gpd.GeoDataFrame({"i": range(len(pts))}, geometry=pts.values, crs=CRS_FT),
                  bg[["GEOID", "pop_density_sqmi", "pct_under18", "pct_65plus", "pop_total", "geometry"]],
                  how="left", predicate="within").drop_duplicates("i").sort_values("i")
    f["bg_geoid"] = j["GEOID"].values
    f["bg_pop_total"] = j["pop_total"].values
    f["bg_pop_density_sqmi"] = j["pop_density_sqmi"].values
    f["bg_pct_under18"] = j["pct_under18"].values
    f["bg_pct_65plus"] = j["pct_65plus"].values

    f.to_parquet(PROCESSED / "intersection_features.parquet", index=False)
    f.to_csv(PROCESSED / "intersection_features.csv", index=False)
    print(f"  -> intersection_features: {len(f)} rows")
    return f


# --------------------------------------------------------------------------- reporting
def report(f: pd.DataFrame | None) -> None:
    print("\n=== coverage ===")
    for name in ["bus_stops", "schools", "seniors", "census_blockgroups"]:
        p = PROCESSED / f"{name}.parquet"
        if p.exists():
            g = pd.read_parquet(p)
            nulls = {c: int(v) for c, v in g.isna().sum().items() if v and c != "geometry"}
            print(f"{name}: {len(g)} rows; in_city={int(g['in_city'].sum()) if 'in_city' in g else 'n/a'}; nulls={nulls}")
    if f is None:
        return
    print(f"\nintersection_features: {len(f)} rows")
    print("nulls:", {c: int(v) for c, v in f.isna().sum().items() if v})
    print(f.describe().T[["mean", "min", "50%", "max"]].round(1).to_string())
    pd.set_option("display.width", 200)
    cols = ["intersection_id", "name", "bus_stops_300ft", "bus_stops_qmi", "bus_trips_feed_300ft"]
    print("\nTop 10 by bus stops within 300 ft (tie-break: trips):")
    print(f.sort_values(["bus_stops_300ft", "bus_trips_feed_300ft"], ascending=False)[cols].head(10).to_string(index=False))
    print("\nTop 10 by school proximity:")
    print(f.sort_values("dist_school_ft")[["intersection_id", "name", "dist_school_ft", "nearest_school", "schools_qmi"]]
          .head(10).to_string(index=False))
    print("\nTop 10 by senior-facility proximity:")
    print(f.sort_values("dist_senior_ft")[["intersection_id", "name", "dist_senior_ft", "nearest_senior_facility",
                                           "senior_sites_qmi"]].head(10).to_string(index=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layers", action="store_true", help="fetch/clean layers only")
    ap.add_argument("--join", action="store_true", help="join only")
    a = ap.parse_args()
    PROCESSED.mkdir(parents=True, exist_ok=True)
    if not a.join:
        boundary = get_boundary()
        fetch_bus_stops(boundary)
        fetch_schools(boundary)
        fetch_seniors(boundary)
        fetch_census(boundary)
    f = None
    if not a.layers:
        if (PROCESSED / "intersections.parquet").exists():
            f = build_join()
        else:
            print("\n[5] join skipped: data/processed/intersections.parquet not found yet")
    report(f)


if __name__ == "__main__":
    main()
