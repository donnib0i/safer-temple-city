"""Sidewalk coverage from OpenStreetMap for Safer Temple City (Project 2: Safe Routes to School).

Pulls, for Temple City + 300 ft (osmnx features_from_polygon, cached under cache/sidewalks/):
  - highway=footway + footway=sidewalk     separately mapped sidewalk lines
  - footway=crossing ways, highway=crossing nodes
  - street ways tagged sidewalk / sidewalk:both / sidewalk:left / sidewalk:right

Then, for every drivable segment in data/processed/streets.geojson:
  1. tag evidence: the segment's OSM way ids (streets.osmid) are joined to the tagged street ways, and
     left/right is translated into the segment's own drawing direction;
  2. geometry evidence: sidewalk lines within 60 ft on each side are projected onto the segment; a side is
     covered when the projected sidewalk covers >= 50% of the segment length;
  3. divided roads (one-way carriageway with a same-name twin within 150 ft) are judged on their outer sides only:
     own outer side + twin's outer side.

Classes: both sides / one side / none mapped (OSM explicitly says sidewalk=no) / unknown (no OSM sidewalk info).
"Unknown" is NOT "no sidewalk": OSM sidewalk mapping in Temple City is mostly limited to arterials.

Outputs:
  data/processed/sidewalks.geojson                 OSM sidewalk + crossing features (lines and points)
  data/processed/street_sidewalk_coverage.parquet  one row per street segment (GeoParquet, WGS84)
  outputs/sidewalks.md                             coverage stats by road class, school-area flags, caveats

Distance math in EPSG:2229 (US survey feet).
Run:  .venv/bin/python src/sidewalks.py
"""

from __future__ import annotations

import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import osmnx as ox
import pandas as pd
from shapely.geometry import LineString, MultiLineString, Point

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"
CACHE = ROOT / "cache" / "sidewalks"
RAW = CACHE / "raw"

CRS_WGS = "EPSG:4326"
CRS_FT = "EPSG:2229"
BUFFER_FT = 300.0  # study area = city + 300 ft (same as streets.geojson)
SIDE_OFFSET_FT = 60.0  # sidewalk centreline searched up to this far from the street centreline, per side
COVERED_FRAC = 0.5  # a side counts as covered when sidewalk runs along >= 50% of the segment
TWIN_FT = 150.0  # divided-road carriageways of the same street closer than this are twins
CROSSING_NEAR_FT = 30.0
SCHOOL_FT = 1320.0  # 0.25 mi walk-zone radius, same as src/features.py

TAGS = {"highway": ["footway", "crossing"], "footway": ["sidewalk", "crossing"], "sidewalk": True,
        "sidewalk:both": True, "sidewalk:left": True, "sidewalk:right": True}
ROAD_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
                "living_street", "service", "primary_link", "secondary_link", "tertiary_link"}
CLASS_ORDER = ["primary", "secondary", "tertiary", "residential"]
CLASSES = ["both sides", "one side", "none mapped", "unknown"]

ox.settings.use_cache = True
ox.settings.cache_folder = str(CACHE / "osm")
ox.settings.log_console = False


# --------------------------------------------------------------------------- fetch
def study_polygon():
    b = gpd.read_file(PROCESSED / "temple_city_boundary.geojson")
    city_ft = b.to_crs(CRS_FT).union_all()
    poly_wgs = gpd.GeoSeries([city_ft.buffer(BUFFER_FT)], crs=CRS_FT).to_crs(CRS_WGS).iloc[0]
    return city_ft, poly_wgs


def fetch_osm(poly_wgs) -> gpd.GeoDataFrame:
    """OSM features (raw HTTP responses cached by osmnx; a flat GeoJSON snapshot is kept in cache/sidewalks/raw)."""
    snap = RAW / "osm_sidewalk_features.geojson"
    if snap.exists():
        g = gpd.read_file(snap)
    else:
        g = ox.features_from_polygon(poly_wgs, TAGS).reset_index()
        g = g[[c for c in g.columns if c in {"element", "id", "geometry", "highway", "footway", "sidewalk",
                                               "sidewalk:both", "sidewalk:left", "sidewalk:right", "crossing",
                                               "crossing:markings", "name", "surface", "kerb", "tactile_paving",
                                               "oneway"}]]
        for c in g.columns:
            if c != "geometry" and g[c].dtype == object:
                g[c] = g[c].map(lambda v: None if v is None or (isinstance(v, float) and math.isnan(v)) else str(v))
        RAW.mkdir(parents=True, exist_ok=True)
        g.to_file(snap, driver="GeoJSON")
    g["osm_ref"] = g["element"].astype(str) + "/" + g["id"].astype(str)
    for c in ["highway", "footway", "sidewalk", "sidewalk:both", "sidewalk:left", "sidewalk:right", "crossing",
              "crossing:markings"]:
        if c not in g:
            g[c] = None
    return g


def kind_of(r) -> str | None:
    if r["element"] == "node":
        return "crossing_node" if r["highway"] == "crossing" else None
    if r["highway"] == "footway" and r["footway"] == "sidewalk":
        return "sidewalk"
    if r["highway"] == "footway" and r["footway"] == "crossing":
        return "crossing_way"
    if r["highway"] == "footway":
        return "footway_other"
    if r["highway"] in ROAD_CLASSES:
        return "street_tagged"
    return None


# --------------------------------------------------------------------------- geometry helpers
def lines_of(geom):
    if geom is None or geom.is_empty:
        return []
    if isinstance(geom, LineString):
        return [geom]
    if isinstance(geom, MultiLineString):
        return list(geom.geoms)
    if hasattr(geom, "geoms"):
        return [x for g in geom.geoms for x in lines_of(g)]
    return []


def side_of(seg: LineString, pt: Point) -> int:
    """+1 if pt is left of seg (in seg's drawing direction), -1 if right."""
    d = seg.project(pt)
    a = seg.interpolate(max(d - 1.0, 0.0))
    b = seg.interpolate(min(d + 1.0, seg.length))
    cross = (b.x - a.x) * (pt.y - a.y) - (b.y - a.y) * (pt.x - a.x)
    return 1 if cross >= 0 else -1


def projected_coverage(seg: LineString, pieces) -> float:
    """Fraction of seg's length covered by the projections of the sidewalk pieces onto seg."""
    iv = []
    for ln in pieces:
        ds = [seg.project(Point(c)) for c in ln.coords]
        lo, hi = min(ds), max(ds)
        if hi - lo > 0.5:
            iv.append((lo, hi))
    if not iv or seg.length == 0:
        return 0.0
    iv.sort()
    total, (cl, ch) = 0.0, iv[0]
    for lo, hi in iv[1:]:
        if lo <= ch:
            ch = max(ch, hi)
        else:
            total += ch - cl
            cl, ch = lo, hi
    total += ch - cl
    return min(total / seg.length, 1.0)


def norm_tag(v) -> str | None:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return None
    v = str(v).strip().lower()
    if v in {"yes", "separate", "both"}:
        return "yes"  # 'separate' = sidewalk exists, drawn as its own way
    if v in {"no", "none"}:
        return "no"
    return None


def way_sides(r) -> tuple[str | None, str | None]:
    """(left, right) in the OSM way's own direction, each 'yes' / 'no' / None."""
    left = right = None
    s = str(r["sidewalk"]).strip().lower() if r["sidewalk"] is not None else None
    if s in {"both", "separate", "yes"}:
        left = right = "yes"
    elif s == "left":
        left, right = "yes", "no"
    elif s == "right":
        left, right = "no", "yes"
    elif s in {"no", "none"}:
        left = right = "no"
    if norm_tag(r["sidewalk:both"]):
        left = right = norm_tag(r["sidewalk:both"])
    if norm_tag(r["sidewalk:left"]):
        left = norm_tag(r["sidewalk:left"])
    if norm_tag(r["sidewalk:right"]):
        right = norm_tag(r["sidewalk:right"])
    return left, right


def combine(a, b):
    if "yes" in (a, b):
        return "yes"
    if "no" in (a, b):
        return "no"
    return None


# --------------------------------------------------------------------------- coverage
def coverage(streets_ft: gpd.GeoDataFrame, feats_ft: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    sw = feats_ft[feats_ft["kind"] == "sidewalk"].reset_index(drop=True)
    cross_nodes = feats_ft[feats_ft["kind"] == "crossing_node"].reset_index(drop=True)
    tagged = feats_ft[feats_ft["kind"] == "street_tagged"].copy()
    tagged["way_id"] = tagged["id"].astype("int64")
    tagged = tagged.set_index("way_id")
    sw_idx = sw.sindex

    rows = []
    for i, r in streets_ft.iterrows():
        seg = r.geometry
        ids = [int(x) for x in str(r["osmid"]).split(";") if x.strip().isdigit()]
        # --- tag evidence, translated into the segment's direction
        t_left = t_right = None
        tag_src = []
        mid = seg.interpolate(0.5, normalized=True)
        for wid in ids:
            if wid not in tagged.index:
                continue
            w = tagged.loc[wid]
            wl, wr = way_sides(w)
            if wl is None and wr is None:
                continue
            wg = w.geometry
            d = wg.project(mid)
            a, b = wg.interpolate(max(d - 1.0, 0.0)), wg.interpolate(min(d + 1.0, wg.length))
            dx, dy = b.x - a.x, b.y - a.y
            n = math.hypot(dx, dy) or 1.0
            p = wg.interpolate(d)
            left_pt = Point(p.x - dy / n * 10.0, p.y + dx / n * 10.0)
            same = side_of(seg, left_pt) == 1
            sl, sr = (wl, wr) if same else (wr, wl)
            t_left, t_right = combine(t_left, sl), combine(t_right, sr)
            tag_src.append(f"way/{wid}")
        # --- geometry evidence
        cov = {}
        for name, dist in (("left", SIDE_OFFSET_FT), ("right", -SIDE_OFFSET_FT)):
            zone = seg.buffer(dist, single_sided=True)
            cand = sw_idx.query(zone, predicate="intersects")
            pieces = [ln for j in cand for ln in lines_of(sw.geometry.iloc[j].intersection(zone))]
            cov[name] = projected_coverage(seg, pieces)
        nc = len(cross_nodes.sindex.query(seg.buffer(CROSSING_NEAR_FT), predicate="intersects"))
        rows.append({"idx": i, "tag_left": t_left, "tag_right": t_right, "tag_ways": ";".join(tag_src) or None,
                     "geom_cov_left": round(cov["left"], 3), "geom_cov_right": round(cov["right"], 3),
                     "n_crossing_nodes": nc})
    c = pd.DataFrame(rows).set_index("idx")
    out = streets_ft.join(c)

    def status(tag, g):
        if tag == "yes" or g >= COVERED_FRAC:
            return "yes"
        if tag == "no":
            return "no"
        return "unknown"

    out["left_status"] = [status(t, g) for t, g in zip(out["tag_left"], out["geom_cov_left"])]
    out["right_status"] = [status(t, g) for t, g in zip(out["tag_right"], out["geom_cov_right"])]

    # --- divided roads: twin carriageway of the same name, both one-way, within TWIN_FT
    out["divided"] = False
    out["twin_index"] = pd.NA
    out["outer_side"] = None
    ow = out[out["oneway"] & out["name"].notna()]
    for i, r in ow.iterrows():
        m = r.geometry.interpolate(0.5, normalized=True)
        cand = ow[(ow["name"] == r["name"]) & (ow.index != i)]
        if cand.empty:
            continue
        d = cand.geometry.distance(m)
        j = d.idxmin()
        if d[j] > TWIN_FT:
            continue
        twin_pt = cand.geometry[j].interpolate(cand.geometry[j].project(m))
        if twin_pt.distance(m) < 5:  # touching, not parallel
            continue
        inner = side_of(r.geometry, twin_pt)
        out.at[i, "divided"] = True
        out.at[i, "twin_index"] = j
        out.at[i, "outer_side"] = "right" if inner == 1 else "left"

    def outer_status(i):
        side = out.at[i, "outer_side"]
        return out.at[i, f"{side}_status"]

    cls, note = [], []
    for i, r in out.iterrows():
        if r["divided"]:
            s = [outer_status(i), outer_status(r["twin_index"]) if out.at[r["twin_index"], "divided"] else "unknown"]
            note.append("divided road: own outer side + twin carriageway's outer side")
        else:
            s = [r["left_status"], r["right_status"]]
            note.append(None)
        y = s.count("yes")
        if y == 2:
            cls.append("both sides")
        elif y == 1:
            cls.append("one side")
        elif "no" in s:
            cls.append("none mapped")
        else:
            cls.append("unknown")
    out["sidewalk_class"] = cls
    out["class_note"] = note
    out["tag_geom_conflict"] = ((out["tag_left"] == "no") & (out["geom_cov_left"] >= COVERED_FRAC)) | \
                               ((out["tag_right"] == "no") & (out["geom_cov_right"] >= COVERED_FRAC))
    out["twin_index"] = out["twin_index"].astype("Int64")
    return out


def school_flags(cov_ft: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    s = pd.read_parquet(PROCESSED / "schools.parquet")
    s = s[s["use_in_metrics"].fillna(False).astype(bool)]
    sg = gpd.GeoDataFrame(s, geometry=gpd.points_from_xy(s["x_ft"], s["y_ft"]), crs=CRS_FT)
    near = gpd.sjoin_nearest(cov_ft[["geometry"]], sg[["name", "geometry"]], how="left", distance_col="d")
    near = near[~near.index.duplicated()]
    cov_ft["nearest_school"] = near["name"]
    cov_ft["dist_to_school_ft"] = near["d"].round(0)
    cov_ft["near_school"] = cov_ft["dist_to_school_ft"] <= SCHOOL_FT
    cov_ft["school_flag"] = cov_ft["near_school"] & cov_ft["sidewalk_class"].isin(["none mapped", "unknown"])
    # every school within the radius (a segment can be near several)
    buf = sg.copy()
    buf["geometry"] = buf.buffer(SCHOOL_FT)
    j = gpd.sjoin(cov_ft[["geometry"]], buf[["name", "geometry"]], how="inner", predicate="intersects")
    cov_ft["schools_within_qmi"] = j.groupby(level=0)["name"].agg(lambda v: "; ".join(sorted(set(v))))
    return cov_ft


# --------------------------------------------------------------------------- report
def fmt(v, d=0):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "–"
    return f"{v:,.{d}f}"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(lines)


def write_report(cov: gpd.GeoDataFrame, city_ft) -> str:
    c = cov[cov["in_city"]].copy()
    c["mi"] = c["length_ft"] / 5280.0
    tot = c["mi"].sum()
    known = c.loc[c["sidewalk_class"] != "unknown", "mi"].sum() / tot * 100

    nm = cov[cov["school_flag"] & (cov["sidewalk_class"] == "none mapped")].copy()
    nm["out_ft"] = nm.geometry.distance(city_ft)
    nm["inside"] = nm.geometry.intersection(city_ft).length > 1.0
    n_in = int(nm["inside"].sum())

    L = ["# Sidewalks near Temple City schools (OpenStreetMap)\n",
         "Built by `src/sidewalks.py` from OpenStreetMap (© OpenStreetMap contributors, ODbL). "
         f"Covers the {len(c):,} street segments ({tot:,.1f} miles) that touch the city.\n"]

    L.append("## Key findings\n")
    L.append(f"1. **OSM has sidewalk data for only about {known:.0f}% of street miles in and along the city.** Volunteers mapped mostly "
             "arterials (Rosemead, Las Tunas, Longden, Oak). Most residential streets have no sidewalk information.\n"
             "2. **Unmapped is not the same as missing.** \"Unknown\" means nobody has tagged that street in OSM. It "
             "does not mean the street lacks a sidewalk, so use it as a field-check list, not as a finding.\n"
             f"3. **{len(nm)} street segments within 0.25 mi of a school are explicitly tagged `sidewalk=no`** "
             f"({n_in} inside the city, {len(nm) - n_in} just outside it). These are volunteer tags with no survey "
             "date, so check them in person before citing them.\n")
    g = (nm.groupby(["nearest_school", "name", "inside"], dropna=False)
           .agg(segments=("length_ft", "size"), ft=("length_ft", "sum"), dist=("dist_to_school_ft", "min"),
                out=("out_ft", "max"))
           .reset_index().sort_values(["inside", "dist"], ascending=[False, True]))
    L.append(md_table(pd.DataFrame({
        "Street": g["name"].fillna("(unnamed)").str.title(),
        "Nearest school": g["nearest_school"],
        "Segments": g["segments"],
        "Length (ft)": g["ft"].map(fmt),
        "Ft from school": g["dist"].map(fmt),
        "In Temple City?": np.where(g["inside"], "yes", [f"no (~{fmt(v)} ft outside)" for v in g["out"]]),
    })) + "\n")

    L.append("## Coverage by road class\n")
    L.append("Share of centerline miles, for street segments that touch the city.\n")
    rows = []
    for hw in CLASS_ORDER + ["all"]:
        gg = c if hw == "all" else c[c["highway"] == hw]
        if gg.empty:
            continue
        t = gg["mi"].sum()
        row = {"Road class": hw if hw != "all" else "**all**", "Miles": fmt(t, 1)}
        for k_ in CLASSES:
            row[k_.capitalize()] = f"{gg.loc[gg['sidewalk_class'] == k_, 'mi'].sum() / t * 100:.0f}%"
        rows.append(row)
    L.append(md_table(pd.DataFrame(rows)) + "\n")
    L.append("Method: a side counts as covered if OSM tags a sidewalk on that side, or a mapped sidewalk line runs "
             f"within {SIDE_OFFSET_FT:.0f} ft of the street for at least half its length. \"None mapped\" = tagged "
             "`sidewalk=no`. Per-segment detail (and every school-area street) is in "
             "`data/processed/street_sidewalk_coverage.parquet`.\n")
    L.append("**To improve the data:** add `sidewalk=both/left/right/no` tags in OSM from a field walk or openly "
             "licensed imagery (Mapillary, Panoramax). Google Street View is not allowed as an OSM source.\n")
    return "\n".join(L)


def main():
    city_ft, poly_wgs = study_polygon()
    print("OSM sidewalk features ...")
    feats = fetch_osm(poly_wgs)
    feats["kind"] = feats.apply(kind_of, axis=1)
    feats = feats[feats["kind"].notna()].copy()
    feats_ft = feats.to_crs(CRS_FT)
    feats_ft = feats_ft[feats_ft.intersects(city_ft.buffer(BUFFER_FT))]
    print(f"  {feats_ft['kind'].value_counts().to_dict()}")

    streets = gpd.read_file(PROCESSED / "streets.geojson").to_crs(CRS_FT)
    print(f"Coverage for {len(streets)} street segments ...")
    cov = coverage(streets, feats_ft)
    cov = school_flags(cov)

    # outputs
    out_feats = feats_ft[feats_ft["kind"] != "street_tagged"].copy()
    out_feats["in_city"] = out_feats.intersects(city_ft)
    out_feats["length_ft"] = np.where(out_feats.geom_type.str.contains("Line"), out_feats.length.round(1), np.nan)
    keep = ["osm_ref", "kind", "highway", "footway", "crossing", "crossing:markings", "in_city", "length_ft",
            "geometry"]
    out_feats[[c for c in keep if c in out_feats]].to_crs(CRS_WGS).to_file(
        PROCESSED / "sidewalks.geojson", driver="GeoJSON")
    cols = ["u", "v", "osmid", "name", "highway", "lanes", "maxspeed_mph", "oneway", "length_ft", "in_city",
            "tag_left", "tag_right", "tag_ways", "geom_cov_left", "geom_cov_right", "left_status", "right_status",
            "divided", "outer_side", "sidewalk_class", "class_note", "tag_geom_conflict", "n_crossing_nodes",
            "nearest_school", "dist_to_school_ft", "near_school", "schools_within_qmi", "school_flag", "geometry"]
    cov_out = cov[cols].to_crs(CRS_WGS)
    cov_out.to_parquet(PROCESSED / "street_sidewalk_coverage.parquet", index=False)
    OUTPUTS.mkdir(exist_ok=True)
    (OUTPUTS / "sidewalks.md").write_text(write_report(cov, city_ft))
    print(cov[cov["in_city"]]["sidewalk_class"].value_counts().to_dict())
    print("wrote sidewalks.geojson, street_sidewalk_coverage.parquet, outputs/sidewalks.md")


if __name__ == "__main__":
    main()
