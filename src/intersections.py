"""Build the OpenStreetMap intersection + street layer for a city (default Temple City).

Outputs (<processed>/, data/processed for Temple City):
  <city>_boundary.geojson       city boundary polygon (OSM)
  intersections.parquet         one row per consolidated intersection
  intersections.geojson         same, for mapping
  streets.geojson               drivable street segments with name/class/lanes/maxspeed

Run:  .venv/bin/python src/intersections.py [--city "El Monte"] [--tolerance 45] [--sweep]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import osmnx as ox
import pandas as pd
from shapely.geometry import Point

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cities  # noqa: E402

CITY = cities.current()
ROOT = cities.ROOT
PROCESSED = CITY.processed
CACHE = ROOT / "cache"

PLACE = CITY.place
CRS_WGS = "EPSG:4326"
CRS_FT = "EPSG:2229"  # NAD83 / California zone V (US survey feet)

BUFFER_FT = 300  # keep intersections/streets this far outside the city so boundary streets still match
TOPO_BUFFER_FT = 1000  # download a wider graph so intersections near the 300 ft edge keep all their legs
ON_BOUNDARY_FT = 100  # intersections this close to the city line are flagged on_boundary
DEFAULT_TOLERANCE_FT = 45  # consolidation buffer radius (nodes within ~2x this merge)
SIGNAL_RADIUS_FT = 120  # signal nodes on approaches/stop lines of big intersections
CROSSING_RADIUS_FT = 100
DUP_THRESHOLD_FT = 60

# Highway class ranking (higher = more major). *_link maps to its parent class.
CLASS_RANK = {
    "motorway": 9, "trunk": 8, "primary": 7, "secondary": 6, "tertiary": 5,
    "unclassified": 4, "residential": 3, "living_street": 2, "service": 1,
}

SUFFIXES = {
    "AVENUE": "AVE", "BOULEVARD": "BLVD", "STREET": "ST", "DRIVE": "DR", "ROAD": "RD",
    "LANE": "LN", "PLACE": "PL", "COURT": "CT", "CIRCLE": "CIR", "PARKWAY": "PKWY",
    "HIGHWAY": "HWY", "TERRACE": "TER", "TRAIL": "TRL", "WAY": "WAY",
}
DIRECTIONS = {"NORTH": "N", "SOUTH": "S", "EAST": "E", "WEST": "W"}


# --------------------------------------------------------------------------- helpers
def as_list(v) -> list:
    if v is None:
        return []
    if isinstance(v, (list, tuple, set, np.ndarray)):
        return [x for x in v if x is not None and not (isinstance(x, float) and math.isnan(x))]
    if isinstance(v, float) and math.isnan(v):
        return []
    return [v]


def normalize_name(name: str) -> str:
    """'Las Tunas Drive' -> 'LAS TUNAS DR'; 'South Baldwin Avenue' -> 'BALDWIN AVE'.

    Leading directional prefixes are dropped (neighbouring cities sign 'S Baldwin Ave' /
    'W Longden Ave' for the same street; SWITRS road names usually omit them too).
    """
    s = re.sub(r"[^\w\s/&-]", "", str(name).upper()).strip()
    toks = s.split()
    if not toks:
        return ""
    if len(toks) > 2 and toks[0] in {**DIRECTIONS, **{v: v for v in DIRECTIONS.values()}}:
        toks = toks[1:]
    toks[-1] = SUFFIXES.get(toks[-1], toks[-1])
    return " ".join(toks)


def base_class(hw) -> str | None:
    best, best_rank = None, -1
    for h in as_list(hw):
        h = str(h).replace("_link", "")
        r = CLASS_RANK.get(h, 0)
        if r > best_rank:
            best, best_rank = h, r
    return best


def parse_num(v, speed: bool = False) -> float | None:
    """Max numeric value from OSM lanes/maxspeed strings like '2;3', '35 mph', ['25 mph','35 mph']."""
    vals = []
    for item in as_list(v):
        for part in re.split(r"[;|,]", str(item)):
            m = re.search(r"\d+(\.\d+)?", part)
            if m:
                x = float(m.group())
                if speed and "mph" not in part and x > 90:  # km/h fallback (rare in US)
                    x = round(x * 0.621371)
                vals.append(x)
    return max(vals) if vals else None


def bearing_from(node_xy, geom, other_xy, probe_ft=150.0) -> float:
    """Bearing (deg) of an edge leaving node, measured at a point ~probe_ft along it."""
    nx_, ny_ = node_xy
    if geom is not None:
        # orient geometry so it starts at the node
        c0, c1 = geom.coords[0], geom.coords[-1]
        if math.dist(c1, node_xy) < math.dist(c0, node_xy):
            geom = type(geom)(list(geom.coords)[::-1])
        p = geom.interpolate(min(probe_ft, geom.length))
        px, py = p.x, p.y
    else:
        px, py = other_xy
    return math.degrees(math.atan2(px - nx_, py - ny_)) % 360


def count_legs(bearings: list[float], merge_deg: float = 30.0) -> int:
    """Cluster circular bearings; parallel carriageways of a divided road count as one leg."""
    if not bearings:
        return 0
    b = sorted(bearings)
    gaps = [(b[(i + 1) % len(b)] - b[i]) % 360 for i in range(len(b))]
    if len(b) == 1:
        return 1
    return max(1, sum(g > merge_deg for g in gaps))


# --------------------------------------------------------------------------- data pulls
def get_boundary() -> gpd.GeoDataFrame:
    q = (f"R{CITY.osm_relation}", True) if CITY.osm_relation else (PLACE, False)
    b = ox.geocode_to_gdf(q[0], by_osmid=q[1])[["geometry", "display_name", "osm_id"]].to_crs(CRS_WGS)
    return b


def get_graph(poly_wgs):
    return ox.graph_from_polygon(poly_wgs, network_type="drive", simplify=True,
                                 retain_all=False, truncate_by_edge=True)


def get_point_features(poly_wgs) -> gpd.GeoDataFrame:
    tags = {"highway": ["traffic_signals", "crossing"], "crossing": True, "footway": "crossing"}
    f = ox.features_from_polygon(poly_wgs, tags=tags)
    return f.reset_index()


# --------------------------------------------------------------------------- build
def consolidate(Gp, tolerance: float):
    # dead_ends=False would *delete* dead-end nodes and their edges, dropping cul-de-sac legs
    # (and their names) from T-intersections. Instead keep them but give them no buffer, so
    # they only join a cluster if they sit inside an intersection's own buffer.
    spn = ox.stats.streets_per_node(Gp)
    tol = {n: tolerance for n, c in spn.items() if c >= 2}
    Gc = ox.consolidate_intersections(Gp, tolerance=tol, rebuild_graph=True,
                                      dead_ends=True, reconnect_edges=True)
    return Gc


def near_duplicates(gdf: gpd.GeoDataFrame, thresh: float) -> pd.DataFrame:
    xy = np.c_[gdf["x_ft"].values, gdf["y_ft"].values]
    from scipy.spatial import cKDTree  # scipy ships with osmnx deps

    pairs = cKDTree(xy).query_pairs(thresh, output_type="ndarray")
    rows = []
    for i, j in pairs:
        rows.append({
            "id_a": gdf.iloc[i]["intersection_id"], "name_a": gdf.iloc[i]["name"],
            "id_b": gdf.iloc[j]["intersection_id"], "name_b": gdf.iloc[j]["name"],
            "dist_ft": float(np.hypot(*(xy[i] - xy[j]))),
        })
    return pd.DataFrame(rows)


def build_intersections(Gc, boundary_ft, features_ft: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    Gu = ox.convert.to_undirected(Gc)
    recs = []
    for n, d in Gc.nodes(data=True):
        if (d.get("street_count") or 0) < 3:
            continue
        node_xy = (d["x"], d["y"])
        names, name_rank = set(), {}
        classes, lanes, speeds, refs, bearings, named_bearings = [], [], [], set(), [], []
        seen_nbr = set()
        for u, v, k, e in Gu.edges(n, keys=True, data=True):
            other = v if u == n else u
            if other == n:  # self-loop inside a cluster
                continue
            cls = base_class(e.get("highway"))
            rank = CLASS_RANK.get(cls, 0)
            classes.append(cls)
            for nm in as_list(e.get("name")):
                nn = normalize_name(nm)
                if nn:
                    names.add(nn)
                    name_rank[nn] = max(name_rank.get(nn, -1), rank)
            for r in as_list(e.get("ref")):
                refs.update(x.strip() for x in str(r).split(";"))
            lanes.append(parse_num(e.get("lanes")))
            speeds.append(parse_num(e.get("maxspeed"), speed=True))
            key = (other, e.get("osmid") if not isinstance(e.get("osmid"), list) else tuple(e["osmid"]))
            if key in seen_nbr:
                continue
            seen_nbr.add(key)
            ox_ = Gc.nodes[other]
            brg = bearing_from(node_xy, e.get("geometry"), (ox_["x"], ox_["y"]))
            bearings.append(brg)
            is_link = any("_link" in str(h) for h in as_list(e.get("highway")))
            if as_list(e.get("name")) and not is_link:
                named_bearings.append(brg)

        top_cls = max(classes, key=lambda c: CLASS_RANK.get(c, 0)) if classes else None
        names_sorted = sorted(names)
        ordered = sorted(names, key=lambda s: (-name_rank[s], s))
        osmids = as_list(d.get("osmid_original"))
        node_hw = {str(h) for h in as_list(d.get("highway"))}
        lanes_v = [x for x in lanes if x is not None]
        speeds_v = [x for x in speeds if x is not None]
        recs.append({
            "node": n,
            "x_ft": d["x"], "y_ft": d["y"],
            "osm_node_ids": [int(o) for o in osmids],
            "street_names": names_sorted,
            "name": " & ".join(ordered) if ordered else None,
            "n_street_names": len(names_sorted),
            "refs": sorted(r for r in refs if r),
            "highest_class": top_cls,
            "class_rank": CLASS_RANK.get(top_cls, 0),
            "street_count": int(d["street_count"]),
            "legs": count_legs(bearings),
            "_named_legs": count_legs(named_bearings),
            "max_lanes": max(lanes_v) if lanes_v else None,
            "max_speed_mph": max(speeds_v) if speeds_v else None,
            "_signal_on_node": "traffic_signals" in node_hw,
            "n_osm_nodes": len(osmids),
        })

    gdf = gpd.GeoDataFrame(recs, geometry=gpd.points_from_xy([r["x_ft"] for r in recs],
                                                             [r["y_ft"] for r in recs]), crs=CRS_FT)

    # stable id: derived from the smallest OSM node id in the cluster (survives reruns and
    # tolerance tweaks as long as the cluster keeps that node)
    gdf["intersection_id"] = gdf["osm_node_ids"].map(lambda ids: f"{CITY.id_prefix}{min(ids)}")
    assert gdf["intersection_id"].is_unique

    # ---- signals: snap each traffic_signals node to its nearest intersection within radius
    hw = features_ft.get("highway", pd.Series(index=features_ft.index, dtype=object)).astype(str)
    cr = features_ft.get("crossing", pd.Series(index=features_ft.index, dtype=object)).astype(str)
    pts = features_ft[features_ft.geom_type == "Point"]
    sig = pts[hw.loc[pts.index] == "traffic_signals"]
    snapped = gpd.sjoin_nearest(sig[["geometry"]], gdf[["intersection_id", "geometry"]],
                                max_distance=SIGNAL_RADIUS_FT, distance_col="d")
    sig_ids = set(snapped["intersection_id"].dropna())
    gdf["signalized"] = gdf["_signal_on_node"] | gdf["intersection_id"].isin(sig_ids)
    gdf["n_signal_nodes"] = gdf["intersection_id"].map(snapped.groupby("intersection_id").size()).fillna(0).astype(int)

    # ---- crosswalks: highway=crossing nodes (+ footway=crossing ways not already represented)
    cross_nodes = pts[(hw.loc[pts.index] == "crossing") | (cr.loc[pts.index] != "nan")]
    lines = features_ft[features_ft.geom_type.isin(["LineString", "MultiLineString"])]
    fw = lines.get("footway", pd.Series(index=lines.index, dtype=object)).astype(str)
    cross_ways = lines[fw == "crossing"].copy()
    if len(cross_ways):
        cross_ways["geometry"] = cross_ways.geometry.centroid
        if len(cross_nodes):
            dd = gpd.sjoin_nearest(cross_ways[["geometry"]], cross_nodes[["geometry"]],
                                   max_distance=40, distance_col="d")
            cross_ways = cross_ways.loc[~cross_ways.index.isin(dd.index)]
    crossings = pd.concat([cross_nodes, cross_ways], ignore_index=True)
    c_cr = crossings.get("crossing", pd.Series(index=crossings.index, dtype=object)).astype(str)
    c_mk = crossings.get("crossing:markings", pd.Series(index=crossings.index, dtype=object)).astype(str)
    unmarked = (c_cr == "unmarked") | (c_mk == "no")
    crossings = gpd.GeoDataFrame(crossings.assign(marked=~unmarked), geometry="geometry", crs=CRS_FT)

    buf = gdf[["intersection_id", "geometry"]].copy()
    buf["geometry"] = buf.buffer(CROSSING_RADIUS_FT)
    j = gpd.sjoin(crossings[["geometry", "marked"]], buf, predicate="within")
    gdf["crossings_nearby"] = gdf["intersection_id"].map(j.groupby("intersection_id").size()).fillna(0).astype(int)
    gdf["marked_crosswalks"] = gdf["intersection_id"].map(
        j[j["marked"]].groupby("intersection_id").size()).fillna(0).astype(int)

    # ---- in-city flag + distance to boundary line
    poly = boundary_ft.geometry.union_all()
    gdf["in_city"] = gdf.within(poly)
    gdf["dist_to_boundary_ft"] = gdf.geometry.distance(poly.boundary).round(1)
    gdf["on_boundary"] = gdf["dist_to_boundary_ft"] <= ON_BOUNDARY_FT
    # keep only the study area (city + BUFFER_FT); graph was pulled wider for topology
    gdf = gdf[gdf["in_city"] | (gdf["dist_to_boundary_ft"] <= BUFFER_FT)].copy()
    # drop geometric artifacts: >=3 OSM segments but only one street name and <=2 named,
    # non-link legs (divided-road split points, median breaks, free-right slip-lane merges,
    # unnamed service/alley stubs)
    artifact = (gdf["_named_legs"] <= 2) & (gdf["n_street_names"] <= 1)
    print(f"dropped {int(artifact.sum())} non-intersection nodes (single street, <=2 named legs: "
          f"divided-road splits / slip-lane merges / unnamed stubs)")
    gdf = gdf[~artifact].copy()

    # ---- lat/lon
    wgs = gdf.to_crs(CRS_WGS)
    gdf["lat"] = wgs.geometry.y.round(7)
    gdf["lon"] = wgs.geometry.x.round(7)
    gdf["x_ft"] = gdf["x_ft"].round(2)
    gdf["y_ft"] = gdf["y_ft"].round(2)

    cols = ["intersection_id", "name", "street_names", "n_street_names", "refs", "highest_class",
            "class_rank", "legs", "street_count", "max_lanes", "max_speed_mph", "signalized",
            "n_signal_nodes", "marked_crosswalks", "crossings_nearby", "in_city", "on_boundary",
            "dist_to_boundary_ft", "lat", "lon", "x_ft", "y_ft", "n_osm_nodes", "osm_node_ids",
            "geometry"]
    return gdf[cols].sort_values(["class_rank", "intersection_id"], ascending=[False, True]).reset_index(drop=True)


def build_streets(G, boundary_wgs, study_poly_wgs) -> gpd.GeoDataFrame:
    Gu = ox.convert.to_undirected(G)
    e = ox.graph_to_gdfs(Gu, nodes=False).reset_index()
    out = gpd.GeoDataFrame({
        "u": e["u"], "v": e["v"],
        "osmid": e["osmid"].map(lambda v: ";".join(str(x) for x in as_list(v))),
        "name": e["name"].map(lambda v: " / ".join(sorted({normalize_name(x) for x in as_list(v)})) or None)
        if "name" in e else None,
        "name_raw": e["name"].map(lambda v: "; ".join(str(x) for x in as_list(v)) or None) if "name" in e else None,
        "highway": e["highway"].map(base_class),
        "highway_raw": e["highway"].map(lambda v: ";".join(str(x) for x in as_list(v))),
        "ref": e["ref"].map(lambda v: "; ".join(str(x) for x in as_list(v)) or None) if "ref" in e else None,
        "lanes": e["lanes"].map(parse_num) if "lanes" in e else None,
        "maxspeed_mph": e["maxspeed"].map(lambda v: parse_num(v, speed=True)) if "maxspeed" in e else None,
        "oneway": e["oneway"].astype(bool),
        "geometry": e["geometry"],
    }, crs=e.crs)
    out = out[out.intersects(study_poly_wgs)].reset_index(drop=True)
    out["length_ft"] = out.to_crs(CRS_FT).length.round(1)
    poly = boundary_wgs.geometry.union_all()
    out["in_city"] = out.intersects(poly)
    return out


# --------------------------------------------------------------------------- reporting
def report(gdf: gpd.GeoDataFrame, streets: gpd.GeoDataFrame, tolerance: float) -> None:
    print(f"\n=== intersections (tolerance={tolerance} ft) ===")
    print(f"total: {len(gdf)}  in city: {int(gdf.in_city.sum())}  buffer only: {int((~gdf.in_city).sum())}")
    ic = gdf[gdf.in_city]
    print(f"in-city signalized: {int(ic.signalized.sum())} ({ic.signalized.mean():.1%})")
    print(f"in-city with >=1 marked crosswalk within {CROSSING_RADIUS_FT} ft: "
          f"{int((ic.marked_crosswalks > 0).sum())} ({(ic.marked_crosswalks > 0).mean():.1%}); "
          f"total marked crosswalk features counted: {int(ic.marked_crosswalks.sum())}")
    print("in-city by highest class:\n", ic.highest_class.value_counts().to_string())
    print("in-city signalized by class:\n", ic.groupby("highest_class").signalized.agg(["sum", "count"]).to_string())
    print("legs distribution (in city):", ic.legs.value_counts().sort_index().to_dict())
    print(f"unnamed intersections: {int(gdf.name.isna().sum())}; single-name (e.g. loops/forks): "
          f"{int((gdf.n_street_names == 1).sum())}")
    print(f"intersections missing max_lanes: {gdf.max_lanes.isna().mean():.1%}; "
          f"missing max_speed: {gdf.max_speed_mph.isna().mean():.1%}")

    # key intersection checks
    def find(*parts):
        m = gdf[gdf.street_names.map(lambda ns: all(any(p in s for s in ns) for p in parts))]
        return m

    # Temple City spot checks; other cities print their busiest-named corners in match.py instead
    checks = [("LAS TUNAS", "ENCINITA"), ("LAS TUNAS", "TEMPLE CITY BLVD"), ("LAS TUNAS", "ROSEMEAD"),
              ("BALDWIN", "LAS TUNAS"), ("BALDWIN", "LOWER AZUSA"), ("BALDWIN", "LIVE OAK"),
              ("BALDWIN", "OLIVE"), ("ROSEMEAD", "LONGDEN"), ("TEMPLE CITY BLVD", "LONGDEN")
              ] if CITY is cities.TEMPLE_CITY else []
    print("\n=== key intersection checks ===")
    for parts in checks:
        m = find(*parts)
        if m.empty:
            print(f"  MISSING: {' & '.join(parts)}")
        for _, r in m.iterrows():
            print(f"  {r.intersection_id:<16} {r['name']:<45} lat={r.lat:.6f} lon={r.lon:.6f} "
                  f"x={r.x_ft:.0f} y={r.y_ft:.0f} class={r.highest_class} legs={r.legs} "
                  f"sig={r.signalized} xwalks={r.marked_crosswalks} lanes={r.max_lanes} "
                  f"mph={r.max_speed_mph} refs={list(r.refs)} in_city={r.in_city} nodes={r.n_osm_nodes}")

    dups = near_duplicates(gdf, DUP_THRESHOLD_FT)
    print(f"\n=== near-duplicates (<{DUP_THRESHOLD_FT} ft) after consolidation: {len(dups)} pairs ===")
    if len(dups):
        print(dups.sort_values("dist_ft").to_string(index=False))

    print("\n=== street attribute coverage (by length) ===")
    s = streets.copy()
    tot = s.length_ft.sum()
    print(f"edges: {len(s)}, named: {s.name.notna().mean():.1%} of edges")
    print(f"lanes present: {s.loc[s.lanes.notna(), 'length_ft'].sum() / tot:.1%} of length; "
          f"maxspeed present: {s.loc[s.maxspeed_mph.notna(), 'length_ft'].sum() / tot:.1%} of length")
    cov = s.groupby("highway").apply(lambda g: pd.Series({
        "miles": g.length_ft.sum() / 5280,
        "lanes_pct": g.loc[g.lanes.notna(), "length_ft"].sum() / g.length_ft.sum(),
        "maxspeed_pct": g.loc[g.maxspeed_mph.notna(), "length_ft"].sum() / g.length_ft.sum(),
    }), include_groups=False).sort_values("miles", ascending=False)
    print(cov.round(2).to_string())


def sweep(Gp, boundary_ft, tols=(25, 30, 35, 40, 45, 50, 60)):
    print("\n=== tolerance sweep ===")
    poly = boundary_ft.geometry.union_all()
    for t in tols:
        Gc = consolidate(Gp, t)
        rows = [(d["x"], d["y"], len(as_list(d.get("osmid_original"))))
                for _, d in Gc.nodes(data=True) if (d.get("street_count") or 0) >= 3]
        g = pd.DataFrame(rows, columns=["x_ft", "y_ft", "n"])
        pts = gpd.GeoSeries(gpd.points_from_xy(g.x_ft, g.y_ft), crs=CRS_FT)
        g["in_city"] = pts.within(poly).values
        g = g[pts.within(poly.buffer(BUFFER_FT)).values].reset_index(drop=True)
        g["intersection_id"] = range(len(g))
        g["name"] = ""
        d = near_duplicates(g, DUP_THRESHOLD_FT)
        d100 = near_duplicates(g, 100)
        print(f"tol={t:>3} ft: intersections={len(g):4d} (city {int(g.in_city.sum())}), "
              f"multi-node clusters={int((g.n > 1).sum())}, max nodes/cluster={g.n.max()}, "
              f"pairs<60ft={len(d)}, pairs<100ft={len(d100)}")


# --------------------------------------------------------------------------- overpass mirror
# Public Overpass instances we trust. The env var only picks one of these; anything else is refused,
# so a stray / hostile OVERPASS_URL can't send our queries (or osmnx's cache) somewhere unknown.
OVERPASS_HOSTS = {"overpass-api.de", "maps.mail.ru", "overpass.kumi.systems", "overpass.private.coffee"}


def overpass_url_from_env(env: dict | None = None) -> str | None:
    """OVERPASS_URL -> validated base URL (no /interpreter, no trailing slash), or None if unset.

    Must be https, no user:pass@, no port, no query/fragment, and a host in OVERPASS_HOSTS.
    Exits with a clear message otherwise. The returned string is what osmnx caches by, so
    https://maps.mail.ru/osm/tools/overpass/api keeps hitting the same cache as before.
    """
    from urllib.parse import urlsplit

    raw = (env if env is not None else os.environ).get("OVERPASS_URL", "").strip()
    if not raw:
        return None
    try:
        u = urlsplit(raw)
        port = u.port  # raises ValueError on a junk port
    except ValueError as e:
        raise SystemExit(f"OVERPASS_URL refused ({e}): {raw!r}")
    host = (u.hostname or "").lower()
    problems = []
    if u.scheme != "https":
        problems.append("scheme must be https")
    if u.username is not None or u.password is not None or "@" in u.netloc:
        problems.append("no user:password@ allowed")
    if port is not None:
        problems.append("no explicit port allowed")
    if u.query or u.fragment:
        problems.append("no ?query or #fragment allowed")
    if host not in OVERPASS_HOSTS:
        problems.append(f"host {host or '(none)'!r} not in allowlist {sorted(OVERPASS_HOSTS)}")
    if problems:
        raise SystemExit(f"OVERPASS_URL refused: {'; '.join(problems)}.\n  got: {raw!r}\n"
                         "  e.g. OVERPASS_URL=https://maps.mail.ru/osm/tools/overpass/api")
    path = u.path.rstrip("/").removesuffix("/interpreter").rstrip("/")
    return f"https://{host}{path}"


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", default=None, help="city name (read by src/cities.py); default Temple City")
    ap.add_argument("--tolerance", type=float, default=DEFAULT_TOLERANCE_FT)
    ap.add_argument("--sweep", action="store_true", help="print a consolidation tolerance sweep")
    args = ap.parse_args()

    PROCESSED.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(exist_ok=True)
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(CACHE)
    ox.settings.log_console = False
    # Overpass mirror when overpass-api.de is overloaded (validated, see overpass_url_from_env)
    mirror = overpass_url_from_env()
    if mirror:
        ox.settings.overpass_url = mirror
    ox.settings.useful_tags_node = list(dict.fromkeys(ox.settings.useful_tags_node + ["crossing"]))

    boundary = get_boundary()
    boundary.to_file(CITY.boundary_file, driver="GeoJSON")
    boundary_ft = boundary.to_crs(CRS_FT)
    area_sqmi = boundary_ft.area.sum() / 5280**2
    print(f"boundary: {boundary.display_name.iloc[0]} (osm_id {boundary.osm_id.iloc[0]}), {area_sqmi:.2f} sq mi")

    poly_buf_wgs = gpd.GeoSeries(boundary_ft.buffer(BUFFER_FT), crs=CRS_FT).to_crs(CRS_WGS).union_all()
    poly_topo_wgs = gpd.GeoSeries(boundary_ft.buffer(TOPO_BUFFER_FT), crs=CRS_FT).to_crs(CRS_WGS).union_all()
    G = get_graph(poly_topo_wgs)
    print(f"raw drive graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")
    Gp = ox.project_graph(G, to_crs=CRS_FT)

    if args.sweep:
        sweep(Gp, boundary_ft)

    Gc = consolidate(Gp, args.tolerance)
    feats = get_point_features(poly_topo_wgs).to_crs(CRS_FT)
    print(f"OSM features: {len(feats)} (traffic_signals/crossing nodes + crossing ways)")

    gdf = build_intersections(Gc, boundary_ft, feats)
    streets = build_streets(G, boundary, poly_buf_wgs)

    # write outputs (lists -> JSON strings for GeoJSON; native lists in parquet)
    out_wgs = gdf.to_crs(CRS_WGS)
    out_wgs.to_parquet(PROCESSED / "intersections.parquet", index=False)
    gj = out_wgs.copy()
    for c in ["street_names", "refs", "osm_node_ids"]:
        gj[c] = gj[c].map(lambda v: json.dumps([x if isinstance(x, str) else int(x) for x in v]))
    gj.to_file(PROCESSED / "intersections.geojson", driver="GeoJSON")
    streets.to_file(PROCESSED / "streets.geojson", driver="GeoJSON")
    print(f"wrote {len(gdf)} intersections, {len(streets)} street edges -> {PROCESSED}")

    report(gdf, streets, args.tolerance)


if __name__ == "__main__":
    main()
