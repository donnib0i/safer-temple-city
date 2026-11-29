"""Match each crash to an intersection (Safer Temple City / Safer SGV).

Inputs  (<processed>/): crashes.parquet, victims.parquet, intersections.parquet,
                        <city>_boundary.geojson
Outputs (<processed>/): crashes_matched.parquet (+ .csv)
                        intersection_crash_counts.parquet (+ .csv)
        (<outputs>/)  : top_intersections.md, match_report.md
Temple City: data/processed + outputs. Other cities: data/cities/<slug>/... (src/cities.py)

Run:  .venv/bin/python src/match.py [--city "El Monte"]

Method
------
1. Spatial match. Crashes (best lat/lon from load_data.py) are projected to EPSG:2229 (US ft)
   and snapped to the nearest *eligible* intersection (in_city | on_boundary) within
   MAX_DIST_FT = 250 ft. No eligible intersection within 250 ft -> match_method "unmatched"
   (midblock / outside study area), intersection_id null. Buffer-only intersections stay in
   the counts table (with zero crashes) but never receive crashes.
2. Name check. Road names are compared on their *base* name (suffix token dropped, so
   "FREER AVE" == "FREER ST", "OLIVE AVE" == "OLIVE ST"), after a small alias table for
   names whose base differs (see NAME_ALIASES). A crash's agreement with an intersection is
   "both" (primary and secondary are street names of that intersection), "one" or "none".
3. Reassignment rule (documented, deterministic):
       IF the spatial-nearest intersection's agreement is not "both"
       AND at least one other eligible intersection within 250 ft of the crash has
           agreement "both",
       THEN assign the crash to the nearest such "both" intersection
            (match_method = "name_reassigned").
   Nothing else is reassigned: a crash whose names match nothing nearby keeps its spatial
   match, and unmatched crashes are not pulled in from beyond 250 ft. The pure-spatial
   answer is kept in spatial_intersection_id / spatial_dist_ft / spatial_name_agreement.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cities  # noqa: E402

CITY = cities.current()
IS_TC = CITY is cities.TEMPLE_CITY
ROOT = cities.ROOT
PROCESSED = CITY.processed
OUTPUTS = CITY.outputs

CRS_WGS = "EPSG:4326"
CRS_FT = "EPSG:2229"
MAX_DIST_FT = 250.0
STUDY_BUFFER_FT = 300  # same buffer intersections.py keeps around the city
TRAIN_YEARS = (2015, 2021)
TEST_YEARS = (2022, 2026)

TIMS_TOP = list(CITY.tims_top)  # TIMS "rank by intersection" (250 ft); Temple City's is from the roadmap

SUFFIX_TOKENS = {"AVE", "AV", "BLVD", "BL", "DR", "ST", "RD", "LN", "WAY", "WY", "CT", "PL",
                 "CIR", "PKWY", "TER", "HWY"}

# Crash road names (already cleaned by load_data.normalize_road) -> OSM name, for cases where
# the *base* name differs. Suffix-only differences (AV/AVE, BL/BLVD, AVE vs ST) are handled by
# base-name comparison and need no entry. RT 164 / RT 19 were already mapped to ROSEMEAD BLVD.
NAME_ALIASES = CITY.name_aliases  # per city, see src/cities.py

# Generic / non-street names that geocoders tend to dump at a default point.
GENERIC_NAME_RE = re.compile(
    r"\b(ALLEY|ALY|PRIVATE|PVT|PARKING|LOT|DRIVEWAY|DWY|ENTRANCE|ENTRY|EXIT|MALL|PLAZA|CENTER|"
    r"UNKNOWN|UNK|NOT STATED|N/A|DRIVE ?THRU|GAS STATION|STRUCTURE|RAMP|FWY|FREEWAY|RIVER|WASH|"
    r"RT \d+)\b")


# --------------------------------------------------------------------------- names
def base_name(name) -> str | None:
    if name is None or (isinstance(name, float) and np.isnan(name)):
        return None
    s = NAME_ALIASES.get(str(name), str(name)).upper().strip()
    toks = s.split()
    if len(toks) > 1 and toks[-1] in SUFFIX_TOKENS:
        toks = toks[:-1]
    return " ".join(toks) or None


def agreement(prim_b, sec_b, inter_bases: frozenset) -> str:
    hits = sum(b is not None and b in inter_bases for b in (prim_b, sec_b))
    return {2: "both", 1: "one", 0: "none"}[hits]


# --------------------------------------------------------------------------- load
def load():
    c = pd.read_parquet(PROCESSED / "crashes.parquet")
    v = pd.read_parquet(PROCESSED / "victims.parquet")
    inter = gpd.read_parquet(PROCESSED / "intersections.parquet").to_crs(CRS_FT)
    boundary = gpd.read_file(CITY.boundary_file).to_crs(CRS_FT)
    cg = gpd.GeoDataFrame(c, geometry=gpd.points_from_xy(c["lon"], c["lat"]), crs=CRS_WGS).to_crs(CRS_FT)
    cg["x_ft"], cg["y_ft"] = cg.geometry.x, cg.geometry.y
    cg["distance_num"] = pd.to_numeric(cg["DISTANCE"], errors="coerce")
    cg["prim_base"] = cg["primary_rd_clean"].map(base_name)
    cg["sec_base"] = cg["secondary_rd_clean"].map(base_name)
    inter["bases"] = inter["street_names"].map(lambda ns: frozenset(base_name(n) for n in ns))
    inter["eligible"] = inter["in_city"] | inter["on_boundary"]
    return cg, v, inter, boundary


# --------------------------------------------------------------------------- matching
def _located(cg) -> pd.Series:
    """Crashes with a usable point. TIMS rows always have one; CCRS rows can lack both a
    street-name geocode and officer lat/long (they stay in the data, unmatched)."""
    g = cg.geometry
    return g.notna() & ~g.is_empty & np.isfinite(g.x) & np.isfinite(g.y)


def candidates_within(cg, inter, radius=MAX_DIST_FT) -> pd.DataFrame:
    """All (crash, intersection) pairs within radius ft, with distance and name agreement."""
    pts = cg.loc[_located(cg), ["CASE_ID", "prim_base", "sec_base", "geometry"]].copy()
    buf = pts.copy()
    buf["geometry"] = pts.buffer(radius)
    j = gpd.sjoin(buf, inter[["intersection_id", "bases", "eligible", "geometry"]],
                  predicate="contains", how="inner").drop(columns="index_right")
    ixy = inter.set_index("intersection_id").geometry
    cxy = pts.set_index("CASE_ID").geometry
    j["dist_ft"] = [cxy[a].distance(ixy[b]) for a, b in zip(j["CASE_ID"], j["intersection_id"])]
    j = j[j["dist_ft"] <= radius]
    j["agree"] = [agreement(p, s, b) for p, s, b in zip(j["prim_base"], j["sec_base"], j["bases"])]
    return pd.DataFrame(j.drop(columns=["geometry", "bases"]))


def spatial_match(cg, inter) -> pd.DataFrame:
    elig = inter[inter["eligible"]][["intersection_id", "geometry"]]
    m = gpd.sjoin_nearest(cg.loc[_located(cg), ["CASE_ID", "geometry"]], elig, how="left",
                          max_distance=MAX_DIST_FT, distance_col="dist_ft")
    # equidistant ties produce duplicate rows: keep the lowest intersection_id, deterministically
    m = m.sort_values(["CASE_ID", "dist_ft", "intersection_id"]).drop_duplicates("CASE_ID")
    return pd.DataFrame(m[["CASE_ID", "intersection_id", "dist_ft"]])


def match(cg, inter):
    cand = candidates_within(cg, inter)
    cand_elig = cand[cand["eligible"]]
    sp = spatial_match(cg, inter).rename(columns={"intersection_id": "spatial_intersection_id",
                                                  "dist_ft": "spatial_dist_ft"})
    out = cg[["CASE_ID", "primary_rd_clean", "secondary_rd_clean", "DISTANCE", "DIRECTION",
              "INTERSECTION", "year", "lat", "lon", "x_ft", "y_ft", "coord_outlier"]].merge(
        sp, on="CASE_ID", how="left")
    ag = cand_elig.set_index(["CASE_ID", "intersection_id"])["agree"]
    out["spatial_name_agreement"] = [
        ag.get((c, i), None) if isinstance(i, str) else None
        for c, i in zip(out["CASE_ID"], out["spatial_intersection_id"])]
    out["n_eligible_within_250"] = out["CASE_ID"].map(cand_elig.groupby("CASE_ID").size()).fillna(0).astype(int)
    out["n_any_within_250"] = out["CASE_ID"].map(cand.groupby("CASE_ID").size()).fillna(0).astype(int)

    # reassignment rule
    both = cand_elig[cand_elig["agree"] == "both"].sort_values(["CASE_ID", "dist_ft", "intersection_id"])
    best_both = both.drop_duplicates("CASE_ID").set_index("CASE_ID")
    out["intersection_id"] = out["spatial_intersection_id"]
    out["dist_ft"] = out["spatial_dist_ft"]
    out["name_agreement"] = out["spatial_name_agreement"]
    out["match_method"] = np.where(out["spatial_intersection_id"].notna(), "spatial", "unmatched")
    rule = (out["spatial_intersection_id"].notna() & (out["spatial_name_agreement"] != "both")
            & out["CASE_ID"].isin(best_both.index))
    idx = out.index[rule]
    cid = out.loc[idx, "CASE_ID"]
    out.loc[idx, "intersection_id"] = cid.map(best_both["intersection_id"]).values
    out.loc[idx, "dist_ft"] = cid.map(best_both["dist_ft"]).values
    out.loc[idx, "name_agreement"] = "both"
    out.loc[idx, "match_method"] = "name_reassigned"
    out["name_agreement"] = out["name_agreement"].fillna("unmatched")
    out["spatial_name_agreement"] = out["spatial_name_agreement"].fillna("unmatched")
    for col in ["dist_ft", "spatial_dist_ft"]:
        out[col] = out[col].astype(float).round(1)
    return out, cand


# --------------------------------------------------------------------------- counts
def crash_counts(cg, v, inter, matched, key="intersection_id") -> pd.DataFrame:
    c = cg[["CASE_ID", "is_ksi", "is_fatal", "is_pedestrian", "is_bicycle", "is_weekday", "hour",
            "year"]].merge(matched[["CASE_ID", key]], on="CASE_ID")
    c = c[c[key].notna()]
    vv = v[v["CASE_ID"].isin(c["CASE_ID"])].copy()
    vv["inj"] = vv["VICTIM_DEGREE_OF_INJURY"].fillna("0").ne("0")
    vv["kil"] = vv["VICTIM_DEGREE_OF_INJURY"].eq("1")
    vagg = vv.groupby("CASE_ID")[["inj", "kil"]].sum()
    c = c.join(vagg, on="CASE_ID").fillna({"inj": 0, "kil": 0})
    c["pm"] = c["is_weekday"].fillna(False) & c["hour"].between(15, 17).fillna(False)
    c["train"] = c["year"].between(*TRAIN_YEARS)
    c["test"] = c["year"].between(*TEST_YEARS)
    g = c.groupby(key).agg(
        crashes_total=("CASE_ID", "size"), crashes_ksi=("is_ksi", "sum"), crashes_fatal=("is_fatal", "sum"),
        crashes_ped=("is_pedestrian", "sum"), crashes_bike=("is_bicycle", "sum"),
        victims_injured=("inj", "sum"), victims_killed=("kil", "sum"),
        crashes_2015_2021=("train", "sum"), crashes_2022_2026=("test", "sum"),
        crashes_wkday_3_6pm=("pm", "sum"), latest_crash_year=("year", "max"))
    base = inter[["intersection_id", "name", "street_names", "in_city", "on_boundary", "eligible",
                  "signalized", "lat", "lon", "x_ft", "y_ft"]].rename(columns={"eligible": "match_eligible"})
    out = base.merge(g, left_on="intersection_id", right_index=True, how="left")
    num = [col for col in g.columns if col != "latest_crash_year"]
    out[num] = out[num].fillna(0).astype(int)
    out["latest_crash_year"] = out["latest_crash_year"].astype("Int64")
    return out


# --------------------------------------------------------------------------- reporting helpers
def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join("" if (isinstance(x, float) and np.isnan(x)) else str(x) for x in row) + " |")
    return "\n".join(lines)


def find_inter(inter, a, b):
    ba, bb = base_name(a), base_name(b)
    m = inter[inter["bases"].map(lambda s: ba in s and bb in s)]
    return m


def tims_check(cg, inter, out, cand, counts, L):
    if not TIMS_TOP:
        L += ["## Comparison with TIMS's own ranking", "",
              f"- No TIMS ranking on file for {CITY.name}. Pull TIMS's \"rank by intersection\" (250 ft) "
              "and add it as `tims_top` in src/cities.py to check the top intersections.", ""]
        return pd.DataFrame(), []
    L += ["## Comparison with TIMS's own ranking (top 3, 250 ft)", ""]
    rows, notes = [], []
    cg_idx = cg.set_index("CASE_ID")
    for a, b, tims in TIMS_TOP:
        m = find_inter(inter, a, b)
        if m.empty:
            L.append(f"- {a} & {b}: no OSM intersection found")
            continue
        iid = m.sort_values("n_osm_nodes", ascending=False).iloc[0]["intersection_id"]
        r = inter.set_index("intersection_id").loc[iid]
        excl_final = int((out["intersection_id"] == iid).sum())
        excl_spatial = int((out["spatial_intersection_id"] == iid).sum())
        within = cand[cand["intersection_id"] == iid]
        nonexcl = len(within)
        nonexcl_both = int((within["agree"] == "both").sum())
        ba, bb = base_name(a), base_name(b)
        pair = cg[((cg.prim_base == ba) & (cg.sec_base == bb)) | ((cg.prim_base == bb) & (cg.sec_base == ba))]
        pair_le250 = pair[pair["distance_num"] <= 250]
        # where do the name-pair crashes end up?
        pair_ids = set(pair["CASE_ID"])
        pm = out[out["CASE_ID"].isin(pair_ids)]
        pair_here = int((pm["intersection_id"] == iid).sum())
        pair_unm = int(pm["intersection_id"].isna().sum())
        pair_else = pm[pm["intersection_id"].notna() & (pm["intersection_id"] != iid)]
        pair_dist = cg[cg.CASE_ID.isin(pair_ids)].geometry.distance(r.geometry)
        # crashes inside 250 ft here but assigned to a neighbour
        lost = within[~within["CASE_ID"].isin(out.loc[out["intersection_id"] == iid, "CASE_ID"])]
        lost_to = out[out["CASE_ID"].isin(lost["CASE_ID"])]["intersection_id"].map(
            inter.set_index("intersection_id")["name"]).value_counts()
        yrs_ne = cg_idx.loc[within["CASE_ID"], "year"]
        rows.append({
            "intersection": f"{a} & {b}", "id": iid, "osm_nodes_in_cluster": int(r["n_osm_nodes"]),
            "TIMS": tims, "ours_final": excl_final, "ours_spatial_only": excl_spatial,
            "every_int_within_250": nonexcl, "within_250_names_both": nonexcl_both,
            "name_pair_any_dist": len(pair), "name_pair_DISTANCE<=250": len(pair_le250),
            "same_CASE_IDs_as_ours": set(pair_le250["CASE_ID"]) == set(out.loc[out["intersection_id"] == iid, "CASE_ID"]),
        })
        notes.append(
            f"- **{a} & {b}** ({iid}, cluster of {int(r['n_osm_nodes'])} OSM node(s)): "
            f"name-pair crashes {len(pair)}; of those {pair_here} assigned here, {len(pair_else)} to another "
            f"intersection, {pair_unm} unmatched; geocoded distance from this node: "
            f"<=250 ft {int((pair_dist <= 250).sum())}, >250 ft {int((pair_dist > 250).sum())} "
            f"(max {pair_dist.max():.0f} ft). Coded DISTANCE of the pair crashes: "
            f"0 ft {int((pair['distance_num'] == 0).sum())}, 1-250 ft {int(pair['distance_num'].between(0.01, 250).sum())}, "
            f">250 ft {int((pair['distance_num'] > 250).sum())}. "
            f"Within 250 ft but assigned elsewhere: {len(lost)} "
            f"({'; '.join(f'{k}: {v}' for k, v in lost_to.items()) or 'none'}). "
            f"Every-crash-within-250 ft by year: 2015-2021 {int(yrs_ne.between(2015, 2021).sum())}, "
            f"2022-2026 {int(yrs_ne.between(2022, 2026).sum())}.")
    t = pd.DataFrame(rows)
    L += [md_table(t), ""] + notes + [""]
    return t, notes


def generic_names_and_alley(cg, inter, out, L):
    L += ["## Geocoding checks: alleys, generic road names, stacked points"
          + (", Baldwin Ave" if IS_TC else ""), ""]
    raw = pd.concat([cg["PRIMARY_RD"], cg["SECONDARY_RD"]]).astype(str)
    alley = cg[cg["PRIMARY_RD"].str.contains("ALLEY|ALY", na=False) | cg["SECONDARY_RD"].str.contains("ALLEY|ALY", na=False)]
    alley_baldwin = alley[alley["road_pair"].str.contains("BALDWIN", na=False)]
    L.append(f"- Crash records with ALLEY/ALY in PRIMARY_RD or SECONDARY_RD: **{len(alley)}** "
             f"(with Baldwin: **{len(alley_baldwin)}**).")
    gen = raw[raw.str.contains(GENERIC_NAME_RE.pattern.replace("(", "(?:", 1))].value_counts()
    L.append(f"- Raw road names matching a generic/non-street pattern: "
             + (", ".join(f"{k} ({v})" for k, v in gen.items()) if len(gen) else "none"))
    osm_names = {base_name(n) for ns in inter["street_names"] for n in ns}
    cn = pd.concat([cg["prim_base"], cg["sec_base"]]).value_counts()
    nomatch = cn[~cn.index.isin(osm_names)]
    L.append(f"- Cleaned crash road names whose base name is not any OSM intersection street "
             f"({int(nomatch.sum())} name uses, {len(nomatch)} names): "
             + ", ".join(f"{k} ({v})" for k, v in nomatch.items()))

    # coordinate stacking: same POINT_X/POINT_Y shared by many crashes
    key = cg["POINT_X"].astype(str) + "," + cg["POINT_Y"].astype(str)
    stacks = cg.assign(k=key).groupby("k").agg(n=("CASE_ID", "size"), pairs=("road_pair", "nunique"),
                                               top_pair=("road_pair", lambda s: s.value_counts().index[0]),
                                               dist0=("distance_num", lambda s: int((s == 0).sum())))
    stacks = stacks.sort_values("n", ascending=False)
    in_stack = stacks[stacks.n > 1]
    L.append(f"- TIMS coordinate stacking: {len(stacks)} distinct POINT_X/Y for {len(cg)} crashes; "
             f"{int(in_stack.n.sum())} crashes share a point with at least one other crash "
             f"({len(in_stack)} stacked points, largest stack {int(stacks.n.max())}). "
             f"Stacked points with >2 different road pairs: {int((in_stack.pairs > 2).sum())}.")
    L += ["", "Largest coordinate stacks (TIMS POINT_X/Y):", "",
          md_table(stacks.head(10).reset_index().rename(columns={"k": "POINT_X,POINT_Y",
                                                                  "dist0": "n_DISTANCE_0"})), ""]

    if not IS_TC:  # the Baldwin corridor check below was a Temple City question
        return alley, stacks
    # Baldwin corridor: spread of each Baldwin cross-street group
    b = cg[cg["road_pair"].str.contains("BALDWIN", na=False)].merge(
        out[["CASE_ID", "intersection_id", "dist_ft"]], on="CASE_ID")
    b["officer_vs_tims_ft"] = np.nan
    has_off = b["LATITUDE"].notna() & b["LONGITUDE"].notna()
    if has_off.any():
        lo = pd.to_numeric(b.loc[has_off, "LONGITUDE"], errors="coerce")
        lo = lo.where(lo <= 0, -lo)
        off = gpd.GeoSeries(gpd.points_from_xy(lo, pd.to_numeric(b.loc[has_off, "LATITUDE"], errors="coerce")),
                            crs=CRS_WGS, index=b.index[has_off]).to_crs(CRS_FT)
        b.loc[has_off, "officer_vs_tims_ft"] = off.distance(b.loc[has_off, "geometry"])
    names = inter.set_index("intersection_id")["name"]
    rows = []
    for pair, g in b.groupby("road_pair"):
        cx, cy = g.x_ft.mean(), g.y_ft.mean()
        spread = np.hypot(g.x_ft - cx, g.y_ft - cy)
        ident = g.groupby(["POINT_X", "POINT_Y"]).size().max()
        snaps = g["intersection_id"].map(names).fillna("unmatched").value_counts()
        rows.append({"road_pair": pair, "n": len(g), "max_ft_from_centroid": round(spread.max()),
                     "largest_identical_stack": int(ident), "DISTANCE_0": int((g.distance_num == 0).sum()),
                     "median_officer_vs_tims_ft": round(g["officer_vs_tims_ft"].median()) if g["officer_vs_tims_ft"].notna().any() else None,
                     "snaps_to": "; ".join(f"{k} ({v})" for k, v in snaps.items())})
    L += ["Baldwin Ave road pairs: coordinate spread and where they snap:", "",
          md_table(pd.DataFrame(rows).sort_values("n", ascending=False)), ""]
    return alley, stacks


def _title(s) -> str:
    return " ".join(w if w == "&" else w.capitalize() for w in str(s).split())


def _period(cg) -> str:
    d0, d1 = cg["collision_date"].min(), cg["collision_date"].max()
    return f"{d0:%b %Y} – {d1:%b %Y}"


def top_intersections_md(top, counts, n_matched, n_all, cg=None) -> str:
    """Plain-language top-25 table (report text only; counts come straight from crash_counts)."""
    if not IS_TC:
        return top_intersections_md_generic(top, n_matched, n_all, cg)
    t3 = top.head(3)
    on = lambda k: int(top["name"].str.contains(k).sum())
    top_ksi = top.sort_values(["crashes_ksi", "crashes_total"], ascending=False).iloc[0]
    fatal = top[top["crashes_fatal"] > 0]
    tims = {f"{a} & {b}": v for a, b, v in TIMS_TOP}
    same = all(tims.get(r.name) == r.crashes_total for r in t3.itertuples())
    L = ["# Top 25 Intersections by Crashes", "",
         "*Temple City, CA · reported injury crashes, Jan 2015 – Jun 2026 (UC Berkeley TIMS / SWITRS) · "
         "generated by `src/match.py`*", "", "## Key findings", "",
         "- **The three worst intersections are all on Las Tunas Dr:** "
         + ", ".join(f"{_title(r.name)} ({r.crashes_total})" for r in t3.itertuples())
         + (". These match TIMS's own intersection ranking exactly." if same else "."),
         f"- **The top 25 account for {int(top['crashes_total'].sum()):,} of the {n_matched:,} crashes at "
         f"intersections ({top['crashes_total'].sum() / n_matched:.0%}).** {on('LAS TUNAS')} are on Las Tunas Dr, "
         f"{on('ROSEMEAD')} on Rosemead Blvd and {on('TEMPLE CITY BLVD')} on Temple City Blvd (a corner of two of these "
         "counts for both).",
         f"- **Most killed-or-severe crashes ({int(top_ksi['crashes_ksi'])} each):** "
         + ", ".join(_title(x) for x in top.loc[top["crashes_ksi"] == top_ksi["crashes_ksi"], "name"]) + ". "
         f"Fatal crashes occurred at {len(fatal)} of the 25: "
         + ", ".join(_title(x) for x in fatal["name"]) + ".", "",
         "## Table", "",
         f"Each crash counts at one intersection only: the nearest within 250 ft, or a slightly farther one when both "
         f"road names match. {n_all - n_matched:,} of {n_all:,} crashes were not within 250 ft of any intersection. "
         "*Within 250 ft (any)* counts every crash within 250 ft even if it was assigned elsewhere (how TIMS counts). "
         "Tied intersections share a rank. The two periods differ in length: 2015–2021 is 7 years, 2022–Jun 2026 is 4.5.", ""]
    t = pd.DataFrame({
        "Rank": top["crashes_total"].rank(method="min", ascending=False).astype(int), "Intersection": top["name"].map(_title), "Crashes": top["crashes_total"],
        "Pedestrian": top["crashes_ped"], "Bicycle": top["crashes_bike"], "Killed or severe": top["crashes_ksi"],
        "Fatal": top["crashes_fatal"], "People hurt or killed": top["victims_injured"],
        "2015–2021": top["crashes_2015_2021"], "2022–Jun 2026": top["crashes_2022_2026"],
        "Weekday 3–6 PM": top["crashes_wkday_3_6pm"], "Within 250 ft (any)": top["crashes_within_250_nonexclusive"]})
    return "\n".join(L) + "\n" + md_table(t) + "\n"


def top_intersections_md_generic(top, n_matched, n_all, cg) -> str:
    """Same table for any city, with findings written from the numbers (no hand-written street names)."""
    t3 = top.head(3)
    top_ksi = top.sort_values(["crashes_ksi", "crashes_total"], ascending=False).iloc[0]
    fatal = top[top["crashes_fatal"] > 0]
    L = ["# Top 25 Intersections by Crashes", "",
         f"*{CITY.name}, CA · reported injury crashes, {_period(cg)} (UC Berkeley TIMS / SWITRS) · "
         "generated by `src/match.py`*", "", "## Key findings", "",
         "- **The three worst intersections:** "
         + ", ".join(f"{_title(r.name)} ({r.crashes_total})" for r in t3.itertuples()) + ".",
         f"- **The top 25 account for {int(top['crashes_total'].sum()):,} of the {n_matched:,} crashes at "
         f"intersections ({top['crashes_total'].sum() / n_matched:.0%}).**",
         f"- **Most killed-or-severe crashes ({int(top_ksi['crashes_ksi'])} each):** "
         + ", ".join(_title(x) for x in top.loc[top["crashes_ksi"] == top_ksi["crashes_ksi"], "name"]) + ". "
         f"Fatal crashes occurred at {len(fatal)} of the 25"
         + (": " + ", ".join(_title(x) for x in fatal["name"]) if len(fatal) else "") + ".", "",
         "## Table", "",
         f"Each crash counts at one intersection only: the nearest within 250 ft, or a slightly farther one when both "
         f"road names match. {n_all - n_matched:,} of {n_all:,} crashes were not within 250 ft of any intersection. "
         "*Within 250 ft (any)* counts every crash within 250 ft even if it was assigned elsewhere (how TIMS counts). "
         "Tied intersections share a rank. Period columns split at 2015–2021 / 2022 onward.", ""]
    t = pd.DataFrame({
        "Rank": top["crashes_total"].rank(method="min", ascending=False).astype(int), "Intersection": top["name"].map(_title), "Crashes": top["crashes_total"],
        "Pedestrian": top["crashes_ped"], "Bicycle": top["crashes_bike"], "Killed or severe": top["crashes_ksi"],
        "Fatal": top["crashes_fatal"], "People hurt or killed": top["victims_injured"],
        "2015–2021": top["crashes_2015_2021"], "2022 on": top["crashes_2022_2026"],
        "Weekday 3–6 PM": top["crashes_wkday_3_6pm"], "Within 250 ft (any)": top["crashes_within_250_nonexclusive"]})
    return "\n".join(L) + "\n" + md_table(t) + "\n"


# --------------------------------------------------------------------------- main
def main():
    cg, v, inter, boundary = load()
    out, cand = match(cg, inter)
    L = ["# Crash-to-intersection match report (internal methods record)" + ("" if IS_TC else f" - {CITY.name}"), "",
         "How each crash was assigned to an intersection, and the checks behind the counts used in "
         + ("`top_intersections.md`, `pedestrian_ranking.md` and `schools_crash_ranking.md`." if IS_TC
            else "`top_intersections.md` and `key_stats.md`."), "",
         f"Radius {MAX_DIST_FT:.0f} ft (EPSG:2229). Eligible intersections: in_city | on_boundary "
         f"({int(inter.eligible.sum())} of {len(inter)}). See src/match.py docstring for the rules.", ""]

    # --- match rate / distances
    n = len(out)
    matched = out["intersection_id"].notna()
    L += ["## Match rate", "",
          f"- Matched within 250 ft: **{int(matched.sum())} / {n} ({matched.mean():.1%})**; "
          f"unmatched (midblock / outside): {int((~matched).sum())}",
          f"- match_method: {out['match_method'].value_counts().to_dict()}",
          f"- Unmatched by INTERSECTION flag: {out.loc[~matched, 'INTERSECTION'].value_counts(dropna=False).to_dict()}; "
          f"coded DISTANCE of unmatched: median {cg.loc[~matched.values, 'distance_num'].median():.0f} ft, "
          f"> 250 ft: {int((cg.loc[~matched.values, 'distance_num'] > 250).sum())}",
          f"- coord_outlier crashes: {int(out.coord_outlier.sum())}, of which matched: "
          f"{int((out.coord_outlier & matched).sum())}", ""]
    d = out.loc[matched, "spatial_dist_ft"]
    bins = [-0.1, 10, 25, 50, 100, 150, 200, 250]
    hist = pd.cut(d, bins).value_counts().sort_index()
    L += ["## Distance to spatial-nearest intersection (matched crashes, ft)", "",
          f"- min {d.min():.1f}, p25 {d.quantile(.25):.1f}, median {d.median():.1f}, p75 {d.quantile(.75):.1f}, "
          f"p90 {d.quantile(.9):.1f}, max {d.max():.1f}",
          "- bins: " + ", ".join(f"{str(k)}: {v}" for k, v in hist.items())]
    z = cg["distance_num"].values == 0
    L += [f"- crashes coded DISTANCE = 0: median {out.loc[matched & z, 'spatial_dist_ft'].median():.1f} ft "
          f"(n={int((matched & z).sum())} matched of {int(z.sum())}); DISTANCE > 0: median "
          f"{out.loc[matched & ~z, 'spatial_dist_ft'].median():.1f} ft (n={int((matched & ~z).sum())} matched "
          f"of {int((~z).sum())})", ""]

    # --- name agreement
    sa = out.loc[matched, "spatial_name_agreement"].value_counts()
    fa = out.loc[matched, "name_agreement"].value_counts()
    ms = int(matched.sum())
    L += ["## Name agreement (matched crashes)", "",
          "| agreement | pure spatial | after reassignment |", "|---|---|---|"]
    for k in ["both", "one", "none"]:
        L.append(f"| {k} | {int(sa.get(k, 0))} ({sa.get(k, 0) / ms:.1%}) | {int(fa.get(k, 0))} ({fa.get(k, 0) / ms:.1%}) |")
    re_n = int((out.match_method == "name_reassigned").sum())
    L += ["", f"- Reassigned by the name rule: **{re_n}** crashes "
          f"(from 'one': {int(((out.match_method == 'name_reassigned') & (out.spatial_name_agreement == 'one')).sum())}, "
          f"from 'none': {int(((out.match_method == 'name_reassigned') & (out.spatial_name_agreement == 'none')).sum())})"]
    if re_n:
        r = out[out.match_method == "name_reassigned"]
        nm = inter.set_index("intersection_id")["name"]
        moves = (r["spatial_intersection_id"].map(nm) + " -> " + r["intersection_id"].map(nm)).value_counts()
        extra = r["dist_ft"] - r["spatial_dist_ft"]
        L += [f"- Extra distance of reassigned crashes vs nearest: median {extra.median():.0f} ft, max {extra.max():.0f} ft",
              "- Most common moves: " + "; ".join(f"{k} ({v})" for k, v in moves.head(8).items())]
    L.append("")

    # --- write crashes_matched
    cm_cols = ["CASE_ID", "intersection_id", "dist_ft", "match_method", "name_agreement",
               "spatial_intersection_id", "spatial_dist_ft", "spatial_name_agreement",
               "n_eligible_within_250", "primary_rd_clean", "secondary_rd_clean", "DISTANCE", "DIRECTION",
               "year", "lat", "lon", "x_ft", "y_ft", "coord_outlier"]
    cm = out[cm_cols].copy()
    cm.to_parquet(PROCESSED / "crashes_matched.parquet", index=False)
    cm.to_csv(PROCESSED / "crashes_matched.csv", index=False)

    # --- counts
    counts = crash_counts(cg, v, inter, out)
    sp = crash_counts(cg, v, inter, out, key="spatial_intersection_id")
    counts["crashes_total_spatial_only"] = counts["intersection_id"].map(
        sp.set_index("intersection_id")["crashes_total"]).fillna(0).astype(int)
    counts["crashes_within_250_nonexclusive"] = counts["intersection_id"].map(
        cand.groupby("intersection_id").size()).fillna(0).astype(int)
    counts = counts.sort_values(["crashes_total", "crashes_ksi"], ascending=False).reset_index(drop=True)
    counts.to_parquet(PROCESSED / "intersection_crash_counts.parquet", index=False)
    csv = counts.copy()
    csv["street_names"] = csv["street_names"].map(lambda x: "; ".join(x))
    csv.to_csv(PROCESSED / "intersection_crash_counts.csv", index=False)

    top = counts.head(25)[["intersection_id", "name", "crashes_total", "crashes_ped", "crashes_ksi",
                           "crashes_fatal", "crashes_bike", "victims_injured", "crashes_2015_2021",
                           "crashes_2022_2026", "crashes_wkday_3_6pm", "crashes_within_250_nonexclusive"]]
    top.insert(0, "rank", range(1, len(top) + 1))
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    (OUTPUTS / "top_intersections.md").write_text(top_intersections_md(top, counts, int(matched.sum()), n, cg))

    # --- TIMS check, alley
    tims_check(cg, inter, out, cand, counts, L)
    generic_names_and_alley(cg, inter, out, L)

    # --- sanity checks
    N_EXPECTED = (CITY.expected_rows or {}).get("crashes", len(cg))
    city = boundary.geometry.union_all()
    in_city = cg.within(city)
    in_buf = cg.within(city.buffer(STUDY_BUFFER_FT))
    checks = [
        ("every crash appears exactly once", cm["CASE_ID"].is_unique and len(cm) == len(cg)
         and set(cm.CASE_ID) == set(cg.CASE_ID)),
        (f"matched + unmatched == {N_EXPECTED}", int(matched.sum()) + int((~matched).sum()) == len(cg) == N_EXPECTED),
        ("sum(crashes_total) == matched", int(counts.crashes_total.sum()) == int(matched.sum())),
        ("sum(spatial-only totals) == spatial matched", int(counts.crashes_total_spatial_only.sum())
         == int(out.spatial_intersection_id.notna().sum())),
        ("counts table has all intersections", len(counts) == len(inter) and counts.intersection_id.is_unique),
        ("no crash assigned to an ineligible intersection",
         not out.intersection_id.dropna().isin(inter.loc[~inter.eligible, "intersection_id"]).any()),
        ("final dist <= 250", bool((out.dist_ft.dropna() <= MAX_DIST_FT).all())),
    ]
    L += ["## Sanity checks", ""] + [f"- [{'PASS' if ok else 'FAIL'}] {name}" for name, ok in checks]
    L += [f"- crashes outside city polygon: {int((~in_city).sum())}; outside city + {STUDY_BUFFER_FT} ft buffer: "
          f"{int((~in_buf).sum())} (CASE_IDs: {', '.join(cg.loc[~in_buf, 'CASE_ID'].astype(str))})",
          f"- victims joined to matched crashes: injured {int(counts.victims_injured.sum())}, "
          f"killed {int(counts.victims_killed.sum())}", ""]

    text = "\n".join(L)
    (OUTPUTS / "match_report.md").write_text(text + "\n")
    print(text)
    print("\nTop 10:\n" + top.head(10)[["rank", "name", "crashes_total", "crashes_ped", "crashes_ksi",
                                         "crashes_within_250_nonexclusive"]].to_string(index=False))
    print(f"\nwrote {PROCESSED / 'crashes_matched.parquet'} (+csv), "
          f"{PROCESSED / 'intersection_crash_counts.parquet'} (+csv), "
          f"{OUTPUTS / 'top_intersections.md'}, {OUTPUTS / 'match_report.md'}")
    assert all(ok for _, ok in checks), "sanity check failed"


if __name__ == "__main__":
    main()
