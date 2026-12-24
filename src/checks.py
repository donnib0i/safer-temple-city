"""End-to-end pipeline checks for Safer Temple City.

Run:  .venv/bin/python src/checks.py
Writes outputs/pipeline_checks.md (PASS / WARN / FAIL per check) and exits 1 if any FAIL.

Wherever possible numbers are recomputed straight from data/raw/*.csv (own CSV read, own
parsing) instead of trusting data/processed/. Processed files are only *compared* against
those independent values.

Severity convention
  FAIL  pipeline integrity broken (lost/duplicated rows, wrong coords, bad matches, wrong sums,
        map/summary showing a number that contradicts the data)
  WARN  a roadmap claim that does not reproduce exactly, a data-quality caveat, or a
        downstream artifact that is not there yet
  PASS  reproduced / consistent
"""
from __future__ import annotations

import html as htmlmod
import json
import re
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROC = ROOT / "data" / "processed"
OUT = ROOT / "outputs"
REPORT = OUT / "pipeline_checks.md"

CRS_WGS, CRS_FT = "EPSG:4326", "EPSG:2229"
MAX_DIST_FT = 250.0
BUFFER_FT = 300.0
EXPECTED_ROWS = {"crashes": 1057, "pedestrian": 108, "parties": 2277, "victims": 1785}

RESULTS: list[tuple[str, str, str, str]] = []   # (section, check, status, detail)
DETAILS: dict[str, list[str]] = {}              # section -> extra markdown lines


def rec(section: str, name: str, status: str, detail: str = "") -> None:
    RESULTS.append((section, name, status, detail))


def note(section: str, *lines: str) -> None:
    DETAILS.setdefault(section, []).extend(lines)


def pct(n, d, nd=1):
    return f"{100 * n / d:.{nd}f}%" if d else "n/a"


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    out = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        out.append("| " + " | ".join("" if (isinstance(x, float) and np.isnan(x)) else str(x)
                                     for x in row) + " |")
    return "\n".join(out)


# --------------------------------------------------------------------------- raw (independent)
def read_raw(name: str) -> pd.DataFrame:
    df = pd.read_csv(RAW / name, dtype=str, keep_default_na=False)
    return df.apply(lambda s: s.str.strip()).replace({"": np.nan})


def load_raw():
    c = read_raw("temple_city_crashes_all.csv")
    p = read_raw("temple_city_crashes_pedestrian.csv")
    pa = read_raw("temple_city_parties.csv")
    v = read_raw("temple_city_victims.csv")
    c["_year"] = pd.to_datetime(c["COLLISION_DATE"]).dt.year
    c["_px"], c["_py"] = pd.to_numeric(c["POINT_X"]), pd.to_numeric(c["POINT_Y"])
    t = c["COLLISION_TIME"].str.zfill(4)
    c["_hour"] = pd.to_numeric(t.str[:2], errors="coerce")
    c["_wkday"] = pd.to_numeric(c["DAY_OF_WEEK"], errors="coerce").between(1, 5)
    v["_deg"] = v["VICTIM_DEGREE_OF_INJURY"].fillna("0")
    v["_age"] = pd.to_numeric(v["VICTIM_AGE"], errors="coerce")
    v.loc[v["_age"] >= 998, "_age"] = np.nan
    return c, p, pa, v


# --------------------------------------------------------------------------- 1. raw vs processed
def check_raw_vs_processed(c, p, pa, v):
    S = "1. Raw vs processed"
    actual = {"crashes": len(c), "pedestrian": len(p), "parties": len(pa), "victims": len(v)}
    ok = actual == EXPECTED_ROWS
    rec(S, "raw row counts 1,057 / 108 / 2,277 / 1,785", "PASS" if ok else "FAIL",
        ", ".join(f"{k} {actual[k]}" for k in actual))

    dups = {"crashes": int(c.CASE_ID.duplicated().sum()), "pedestrian": int(p.CASE_ID.duplicated().sum()),
            "parties (CASE_ID,PARTY_NUMBER)": int(pa.duplicated(["CASE_ID", "PARTY_NUMBER"]).sum()),
            "victims (CASE_ID,PARTY,VICTIM)": int(v.duplicated(["CASE_ID", "PARTY_NUMBER", "VICTIM_NUMBER"]).sum())}
    rec(S, "no duplicate keys in raw files", "PASS" if not any(dups.values()) else "FAIL",
        ", ".join(f"{k} {n}" for k, n in dups.items()))
    sub = set(p.CASE_ID) <= set(c.CASE_ID)
    rec(S, "pedestrian file is a subset of crash file", "PASS" if sub else "FAIL",
        f"{len(set(p.CASE_ID) - set(c.CASE_ID))} ped CASE_IDs missing from crash file")

    pc = pd.read_parquet(PROC / "crashes.parquet")
    ppa = pd.read_parquet(PROC / "parties.parquet")
    pv = pd.read_parquet(PROC / "victims.parquet")
    pcsv = pd.read_csv(PROC / "crashes.csv", dtype={"CASE_ID": str}, usecols=["CASE_ID"])
    for nm, raw, proc, key in [("crashes", c, pc, ["CASE_ID"]), ("parties", pa, ppa, ["CASE_ID", "PARTY_NUMBER"]),
                               ("victims", v, pv, ["CASE_ID", "PARTY_NUMBER", "VICTIM_NUMBER"])]:
        same_n = len(raw) == len(proc)
        same_keys = (set(map(tuple, raw[key].values)) == set(map(tuple, proc[key].values))
                     and not proc.duplicated(key).any())
        # every original column carried through unchanged (as stripped strings)
        rcols = [col for col in raw.columns if not col.startswith("_")]
        m = raw[rcols].merge(proc[rcols], on=key, suffixes=("_r", "_p"))
        diff_cols = [col for col in rcols if col not in key and
                     not (m[f"{col}_r"].fillna("<NA>") == m[f"{col}_p"].fillna("<NA>").astype(str)).all()]
        status = "PASS" if same_n and same_keys and not diff_cols else "FAIL"
        rec(S, f"{nm}: no rows lost/duplicated in cleaning, original columns unchanged", status,
            f"raw {len(raw)} -> processed {len(proc)}; keys identical: {same_keys}; "
            f"columns differing: {diff_cols or 'none'}")
    rec(S, "crashes.csv has same CASE_IDs as crashes.parquet",
        "PASS" if set(pcsv.CASE_ID) == set(pc.CASE_ID) and len(pcsv) == len(pc) else "FAIL",
        f"{len(pcsv)} rows")

    # coordinates: processed lat/lon == raw POINT_Y/POINT_X except documented officer fallbacks
    m = c[["CASE_ID", "_px", "_py", "LATITUDE", "LONGITUDE"]].merge(
        pc[["CASE_ID", "lat", "lon", "coord_source"]], on="CASE_ID")
    eq = np.isclose(m["lat"], m["_py"], atol=1e-9) & np.isclose(m["lon"], m["_px"], atol=1e-9)
    fb = m["coord_source"].eq("LATLON_geocode_outside_city")
    la = pd.to_numeric(m["LATITUDE"], errors="coerce")
    lo = pd.to_numeric(m["LONGITUDE"], errors="coerce")
    lo = lo.where(lo <= 0, -lo)
    fb_ok = np.isclose(m["lat"], la, atol=1e-9) & np.isclose(m["lon"], lo, atol=1e-9)
    bad = m[~eq & ~(fb & fb_ok)]
    rec(S, "processed lat/lon == raw POINT_Y/POINT_X except officer fallbacks",
        "PASS" if bad.empty else "FAIL",
        f"{int(eq.sum())} equal to POINT_Y/X; {int(fb.sum())} documented fallbacks "
        f"({', '.join(m.loc[fb, 'CASE_ID'])}) equal to officer LATITUDE/LONGITUDE: {bool(fb_ok[fb].all())}; "
        f"unexplained differences: {len(bad)}")
    return pc, pv


# --------------------------------------------------------------------------- 2. years
def check_years(c, pa, v, pc):
    S = "2. Year totals"
    raw_y = c["_year"].value_counts().sort_index()
    acc_y = pd.to_numeric(c["ACCIDENT_YEAR"]).value_counts().sort_index()
    proc_y = pc["year"].astype(int).value_counts().sort_index()
    cm = pd.read_parquet(PROC / "crashes_matched.parquet")
    cmy = cm.assign(y=cm["year"].astype(int), m=cm["intersection_id"].notna())
    mat_y = cmy[cmy.m].y.value_counts().sort_index()
    unm_y = cmy[~cmy.m].y.value_counts().sort_index()
    tab = pd.DataFrame({"raw COLLISION_DATE": raw_y, "raw ACCIDENT_YEAR": acc_y, "processed": proc_y,
                        "matched": mat_y, "unmatched": unm_y}).fillna(0).astype(int)
    tab["matched+unmatched"] = tab["matched"] + tab["unmatched"]
    same = (tab["raw COLLISION_DATE"].eq(tab["raw ACCIDENT_YEAR"]) & tab["raw COLLISION_DATE"].eq(tab["processed"])
            & tab["raw COLLISION_DATE"].eq(tab["matched+unmatched"])).all()
    rec(S, "crashes per year identical: raw vs processed vs matched+unmatched", "PASS" if same else "FAIL",
        ", ".join(f"{y}: {n}" for y, n in tab["raw COLLISION_DATE"].items()))

    last = pd.to_datetime(c["COLLISION_DATE"]).max()
    first = pd.to_datetime(c["COLLISION_DATE"]).min()
    n26 = int(raw_y.get(2026, 0))
    d = pd.to_datetime(c["COLLISION_DATE"])
    hist = c[c["_year"].between(2015, 2025)]
    h1_share = float((pd.to_datetime(hist["COLLISION_DATE"]).dt.month <= 6).mean())
    days26 = (last - pd.Timestamp("2026-01-01")).days + 1
    rec(S, "2026 is partial (Jan-Jun)", "WARN",
        f"data runs {first:%Y-%m-%d} to {last:%Y-%m-%d}; 2026 has {n26} crashes in Jan-Jun "
        f"(last crash {last:%Y-%m-%d}); never compare 2026 to full years without annualizing")

    # orphans: case ids in parties/victims but not in crash export
    orph = pd.concat([pa[["CASE_ID", "ACCIDENT_YEAR"]], v[["CASE_ID", "ACCIDENT_YEAR"]]]).drop_duplicates()
    orph = orph[~orph.CASE_ID.isin(c.CASE_ID)]
    oy = pd.to_numeric(orph.drop_duplicates("CASE_ID")["ACCIDENT_YEAR"]).value_counts().sort_index()
    tab["orphan cases (parties/victims only)"] = oy.reindex(tab.index).fillna(0).astype(int)
    tab["crash file + orphans"] = tab["raw COLLISION_DATE"] + tab["orphan cases (parties/victims only)"]
    note(S, md_table(tab.reset_index().rename(columns={"index": "year"})), "")

    def claim(year, val):
        cf = int(tab.loc[year, "raw COLLISION_DATE"]); wo = int(tab.loc[year, "crash file + orphans"])
        st = "PASS" if cf == val else ("WARN")
        why = (f"crash file {cf}; crash file + {wo - cf} orphan case(s) = {wo}"
               + (" -> roadmap number = crash file + orphan cases" if wo == val else ""))
        rec(S, f"roadmap: {year} = {val}", st, why)

    claim(2021, 64)
    claim(2025, 91)
    pace_naive = n26 * 2
    pace_days = n26 * 365 / days26
    pace_seasonal = n26 / h1_share
    st = "PASS" if round(pace_naive) == 90 else "WARN"
    rec(S, "roadmap: 2026 on pace for ~90", st,
        f"{n26} in Jan-Jun x2 = {pace_naive}; by day count ({days26} days to {last:%b %d}) = {pace_days:.1f}; "
        f"seasonally adjusted (2015-2025 Jan-Jun share {h1_share:.1%}) = {pace_seasonal:.1f}. "
        f"No orphan cases in 2026, so ~90 reproduces on the crash file alone")
    return cm


# --------------------------------------------------------------------------- 3. geography
def check_geography(c, pc):
    S = "3. Geography"
    bnd = gpd.read_file(PROC / "temple_city_boundary.geojson").to_crs(CRS_FT)
    poly = bnd.geometry.union_all()
    buf = poly.buffer(BUFFER_FT)
    g = gpd.GeoDataFrame(pc[["CASE_ID", "lat", "lon", "primary_rd_clean", "secondary_rd_clean", "DISTANCE",
                             "DIRECTION", "JURIS", "CNTY_CITY_LOC", "LATITUDE", "LONGITUDE", "coord_source"]],
                         geometry=gpd.points_from_xy(pc.lon, pc.lat), crs=CRS_WGS).to_crs(CRS_FT)
    g["in_city"] = g.within(poly)
    g["in_buf"] = g.within(buf)
    g["dist_ft"] = g.geometry.distance(poly.boundary).round(0).astype(int)
    n_in, n_buf, n_out = int(g.in_city.sum()), int((~g.in_city & g.in_buf).sum()), int((~g.in_buf).sum())
    rec(S, "location classes (city / 300 ft buffer / outside)",
        "PASS" if n_in + n_buf + n_out == len(g) else "FAIL",
        f"inside city {n_in}, buffer only {n_buf}, outside buffer {n_out}; outside polygon total {n_buf + n_out}")
    rec(S, "reported 44 outside polygon / 10 outside buffer",
        "PASS" if (n_buf + n_out, n_out) == (44, 10) else "WARN", f"found {n_buf + n_out} / {n_out}")

    juris = c["JURIS"].value_counts().to_dict()
    ccl = c["CNTY_CITY_LOC"].value_counts().to_dict()
    rec(S, "every crash's reporting location is Temple City (CNTY_CITY_LOC 1971)",
        "PASS" if set(ccl) == {"1971"} else "WARN",
        f"CNTY_CITY_LOC {ccl}; JURIS {juris} (1900 = LA County / LASD, which polices Temple City "
        f"under contract; 9535 = a CHP area code)")

    # verdicts. Streets layer = OSM drivable streets within city + 300 ft.
    st = gpd.read_file(PROC / "streets.geojson").to_crs(CRS_FT)
    st = st[st["name"].notna()].copy()

    def base(n):
        if not isinstance(n, str):
            return None
        t = n.upper().split()
        if len(t) > 1 and t[-1] in {"AVE", "BLVD", "DR", "ST", "RD", "LN", "WAY", "CT", "PL"}:
            t = t[:-1]
        return " ".join(t)

    st["bases"] = st["name"].map(lambda s: {base(x.strip()) for x in s.split("/")})
    bnd_line = poly.boundary
    st["near_boundary"] = st.distance(bnd_line) <= 150

    off_ll = gpd.GeoSeries(gpd.points_from_xy(
        -pd.to_numeric(g["LONGITUDE"], errors="coerce").abs(), pd.to_numeric(g["LATITUDE"], errors="coerce")),
        crs=CRS_WGS, index=g.index).to_crs(CRS_FT)
    g["officer_vs_geocode_ft"] = off_ll.distance(g.geometry).round(0)

    rows = []
    for i, r in g[~g.in_city].sort_values("dist_ft").iterrows():
        names = [base(r.primary_rd_clean), base(r.secondary_rd_clean)]
        near = st[st.distance(r.geometry) <= 250]
        hit = [n for n in names if n and any(n in b for b in near["bases"])]
        on_bnd_road = [n for n in hit if near[near["bases"].map(lambda b: n in b) & near["near_boundary"]].shape[0]]
        ovg = r.officer_vs_geocode_ft
        if r.dist_ft <= BUFFER_FT and on_bnd_road:
            verdict = "boundary street"
            why = f"{' / '.join(on_bnd_road)} runs along/across the city line here; geocode on the named road"
        elif r.dist_ft <= BUFFER_FT and hit:
            verdict = "boundary street"
            why = f"named road {' / '.join(hit)} within 250 ft; just outside the line"
        elif r.dist_ft <= BUFFER_FT:
            verdict = "unclear"
            why = "neither named road found within 250 ft of the geocode"
        elif pd.notna(ovg) and ovg > 5000:
            verdict = "unclear"
            why = (f"officer lat/lon invalid ({ovg / 5280:.0f} mi from geocode); geocode {r.dist_ft / 5280:.1f} mi "
                   f"outside the city; no coordinate places it in Temple City - likely not a Temple City crash")
        elif r.dist_ft > 5280:
            verdict = "unclear"
            why = (f"{'geocode and officer lat/lon agree (' + str(int(ovg)) + ' ft apart)' if pd.notna(ovg) else 'no officer lat/lon'}; "
                   f"{r.dist_ft / 5280:.1f} mi outside the city yet coded CNTY_CITY_LOC 1971: a location/"
                   f"jurisdiction coding issue rather than a geocode error - likely not a Temple City crash")
        else:
            verdict = "unclear"
            why = (f"{'geocode and officer lat/lon agree (' + str(int(ovg)) + ' ft apart)' if pd.notna(ovg) else 'no officer lat/lon to cross-check'}; "
                   f"{r.dist_ft:,} ft outside the line (beyond the 300 ft streets layer, so road names not "
                   f"verified); both sources put it just outside Temple City although it is coded Temple City")
        rows.append({"CASE_ID": r.CASE_ID, "roads": f"{r.primary_rd_clean} & {r.secondary_rd_clean}",
                     "coded offset": f"{r.DISTANCE} {r.DIRECTION if isinstance(r.DIRECTION, str) else ''}".strip(),
                     "JURIS": r.JURIS, "dist_to_boundary_ft": int(r.dist_ft),
                     "class": "buffer" if r.in_buf else "outside buffer", "verdict": verdict, "why": why})
    vt = pd.DataFrame(rows)
    summ = vt.groupby(["class", "verdict"]).size().to_dict()
    rec(S, "outside-polygon verdicts", "WARN" if (vt.verdict != "boundary street").any() else "PASS",
        "; ".join(f"{k[0]} / {k[1]}: {n}" for k, n in summ.items()))
    fb = pc[pc.coord_source.eq("LATLON_geocode_outside_city")]
    note(S, f"Boundary: OSM polygon, {poly.area / 5280 ** 2:.2f} sq mi. Distances in EPSG:2229 ft to the "
            f"boundary line. Verdict 'boundary street' = within 300 ft and the geocode sits on a named road "
            f"that runs along or across the city line (OSM streets layer). Already-fixed bad geocodes "
            f"(officer lat/lon fallback, both now inside the city): "
            + ", ".join(f"{r.CASE_ID} ({r.PRIMARY_RD} & {r.SECONDARY_RD})" for r in fb.itertuples()) + ".",
         "", md_table(vt), "")
    return g, vt


# --------------------------------------------------------------------------- 4. matching
def check_matching(c, v, cm):
    S = "4. Matching integrity"
    counts = pd.read_parquet(PROC / "intersection_crash_counts.parquet")
    inter = gpd.read_parquet(PROC / "intersections.parquet").to_crs(CRS_FT)
    elig = inter["in_city"] | inter["on_boundary"]

    once = cm.CASE_ID.is_unique and set(cm.CASE_ID) == set(c.CASE_ID) and len(cm) == len(c)
    rec(S, "each crash assigned exactly once (1,057 rows, unique CASE_IDs)", "PASS" if once else "FAIL",
        f"{len(cm)} rows, {cm.CASE_ID.nunique()} unique")
    matched = cm[cm.intersection_id.notna()]
    rec(S, "matched + unmatched = 1,057", "PASS" if len(matched) + int(cm.intersection_id.isna().sum()) == len(c)
        else "FAIL", f"matched {len(matched)}, unmatched {int(cm.intersection_id.isna().sum())}")

    # independent distance: crash point (processed lat/lon) -> assigned intersection point
    pts = gpd.GeoSeries(gpd.points_from_xy(matched.lon, matched.lat), crs=CRS_WGS, index=matched.index).to_crs(CRS_FT)
    ig = inter.set_index("intersection_id").geometry
    d = pts.distance(gpd.GeoSeries(matched.intersection_id.map(ig).values, index=matched.index, crs=CRS_FT))
    rec(S, "every matched distance <= 250 ft (recomputed)", "PASS" if (d <= MAX_DIST_FT + 0.05).all() else "FAIL",
        f"max {d.max():.1f} ft; |recomputed - stored dist_ft| max {np.abs(d - matched.dist_ft).max():.2f} ft")
    unknown = set(matched.intersection_id) - set(inter.intersection_id)
    buf_only = matched.intersection_id.isin(inter.loc[~elig, "intersection_id"])
    rec(S, "no crash assigned to a buffer-only / unknown intersection",
        "PASS" if not unknown and not buf_only.any() else "FAIL",
        f"buffer-only assignments {int(buf_only.sum())}, unknown ids {len(unknown)}")

    # unmatched really have no eligible intersection within 250 ft
    um = cm[cm.intersection_id.isna()]
    upts = gpd.GeoSeries(gpd.points_from_xy(um.lon, um.lat), crs=CRS_WGS).to_crs(CRS_FT)
    eg = inter[elig]
    nearest = upts.apply(lambda p: eg.distance(p).min())
    rec(S, "unmatched crashes have no eligible intersection within 250 ft",
        "PASS" if (nearest > MAX_DIST_FT).all() else "FAIL",
        f"{len(um)} unmatched; min distance to an eligible intersection {nearest.min():.1f} ft")

    rec(S, "counts table: one row per intersection, sum(crashes_total) = matched",
        "PASS" if counts.intersection_id.is_unique and len(counts) == len(inter)
        and int(counts.crashes_total.sum()) == len(matched) else "FAIL",
        f"{len(counts)} rows vs {len(inter)} intersections; sum crashes_total {int(counts.crashes_total.sum())} "
        f"vs matched {len(matched)}")

    # independent recomputation from raw crash + victim files
    rc = c[["CASE_ID", "COLLISION_SEVERITY", "PEDESTRIAN_ACCIDENT", "BICYCLE_ACCIDENT", "_year", "_hour", "_wkday"]].merge(
        matched[["CASE_ID", "intersection_id"]], on="CASE_ID")
    rc["ksi"] = rc.COLLISION_SEVERITY.isin(["1", "2"])
    rc["fatal"] = rc.COLLISION_SEVERITY.eq("1")
    rc["ped"] = rc.PEDESTRIAN_ACCIDENT.eq("Y")
    rc["bike"] = rc.BICYCLE_ACCIDENT.eq("Y")
    rc["pm"] = rc._wkday & rc._hour.between(15, 17)
    vv = v[v.CASE_ID.isin(rc.CASE_ID)].assign(inj=lambda x: x._deg.ne("0"), kil=lambda x: x._deg.eq("1"))
    rc = rc.merge(vv.groupby("CASE_ID")[["inj", "kil"]].sum(), left_on="CASE_ID", right_index=True, how="left").fillna(
        {"inj": 0, "kil": 0})
    agg = rc.groupby("intersection_id").agg(
        crashes_total=("CASE_ID", "size"), crashes_ksi=("ksi", "sum"), crashes_fatal=("fatal", "sum"),
        crashes_ped=("ped", "sum"), crashes_bike=("bike", "sum"), victims_injured=("inj", "sum"),
        victims_killed=("kil", "sum"), crashes_wkday_3_6pm=("pm", "sum"),
        crashes_2015_2021=("_year", lambda s: int(s.between(2015, 2021).sum())),
        crashes_2022_2026=("_year", lambda s: int(s.between(2022, 2026).sum())))
    agg = agg.reindex(counts.intersection_id).fillna(0).astype(int)
    ct = counts.set_index("intersection_id")[agg.columns]
    bad_cols = {col: int((agg[col] != ct[col]).sum()) for col in agg.columns if (agg[col] != ct[col]).any()}
    rec(S, "per-intersection KSI / fatal / ped / bike / victims / 3-6 PM / period counts = independent recompute",
        "PASS" if not bad_cols else "FAIL",
        f"intersections with a mismatch by column: {bad_cols or 'none'}; totals: "
        + ", ".join(f"{col} {int(agg[col].sum())}" for col in agg.columns))
    return counts, inter


# --------------------------------------------------------------------------- 5. headline numbers
def check_headlines(c, p, pa, v, counts, inter, cm, pc):
    S = "5. Headline numbers (roadmap)"
    H: dict[str, float] = {}
    rows = []

    def claim(name, claimed, real, status, why, caveat=False):
        rows.append({"claim": name, "roadmap": claimed, "recomputed": real, "verdict": status, "why / note": why})
        st = "PASS" if status == "reproduced" and not caveat else "WARN"
        rec(S, f"roadmap: {name}", st, f"{status}: {real}" + (f" - {why}" if why else ""))

    crash_ids = set(c.CASE_ID)
    all_cases = set(pa.CASE_ID) | set(v.CASE_ID)
    inj_cases = set(v.loc[v._deg.ne("0"), "CASE_ID"])
    H["crashes_file"] = len(c)
    H["injury_cases_all"] = len(all_cases | crash_ids)
    claim("1,073 injury crashes", "1,073", f"{len(c)} in crash file; {len(all_cases | crash_ids)} distinct cases in "
          f"crash+party+victim files ({len(inj_cases)} with an injured victim)",
          "reproduced" if len(all_cases | crash_ids) == 1073 else "differs",
          f"1,073 = 1,057 crash-file rows + {len(all_cases - crash_ids)} orphan cases present only in the "
          f"party/victim files. Any crash-level stat (map, intersections, years) covers 1,057", caveat=True)

    killed = int(v._deg.eq("1").sum())
    killed_cf = int(pd.to_numeric(c.NUMBER_KILLED).sum())
    H["killed"], H["killed_crashfile"] = killed, killed_cf
    claim("14 killed", 14, f"{killed} (victims file); {killed_cf} (crash file NUMBER_KILLED, "
          f"{int(c.COLLISION_SEVERITY.eq('1').sum())} fatal crashes)",
          "reproduced" if killed == 14 else "differs",
          "the 14th death is on orphan case 84902498 (2025 pedestrian), absent from the crash export; "
          "crash-level analyses (map, intersections) can only show 13", caveat=True)
    ser = int(v._deg.isin(["2", "5"]).sum())
    ser_cf = int(pd.to_numeric(c.COUNT_SEVERE_INJ).sum())
    H["serious"] = ser
    claim("77 seriously injured", 77, f"{ser} (victims deg 2/5); crash file COUNT_SEVERE_INJ {ser_cf}",
          "reproduced" if ser == 77 else "differs", "")

    # top 3 intersections (assigned, exclusive) + independent non-exclusive 250 ft count
    ig = inter.set_index("intersection_id")
    cpts = gpd.GeoSeries(gpd.points_from_xy(cm.lon, cm.lat), crs=CRS_WGS, index=cm.CASE_ID).to_crs(CRS_FT)
    for label, want, iid in [("Las Tunas & Encinita 39", 39, "TC-122759019"),
                             ("Las Tunas & Temple City Blvd 37", 37, "TC-123534988"),
                             ("Las Tunas & Rosemead 33", 33, "TC-36550357")]:
        assigned = int((cm.intersection_id == iid).sum())
        within = int((cpts.distance(ig.loc[iid, "geometry"]) <= MAX_DIST_FT).sum())
        H[f"top_{iid}"] = assigned
        claim(label, want, f"{assigned} assigned ({ig.loc[iid, 'name']}); {within} within 250 ft non-exclusive",
              "reproduced" if assigned == want else "differs", "")
    top3 = counts.sort_values(["crashes_total", "crashes_ksi"], ascending=False).head(3).intersection_id.tolist()
    rec(S, "top 3 intersections are the three Las Tunas intersections",
        "PASS" if top3 == ["TC-122759019", "TC-123534988", "TC-36550357"] else "WARN", ", ".join(top3))

    # Baldwin: try several rankings
    dist = pd.to_numeric(c.DISTANCE, errors="coerce")

    def norm(s):
        if not isinstance(s, str):
            return None
        s = re.sub(r"\(.*?\)", " ", s.upper())
        t = s.split()
        if t and t[-1] in {"AV", "AVE", "AVENUE"}:
            t[-1] = "AVE"
        if t and t[-1] in {"BL", "BLVD", "BOULEVARD"}:
            t[-1] = "BLVD"
        s = " ".join(t)
        return {"RT 164": "ROSEMEAD BLVD", "RT 19": "ROSEMEAD BLVD", "LOWER AZUSA AVE": "LOWER AZUSA RD"}.get(s, s)

    pr, sr = c.PRIMARY_RD.map(norm), c.SECONDARY_RD.map(norm)
    unordered = pd.Series([" & ".join(sorted([a, b])) if a and b else None for a, b in zip(pr, sr)], index=c.index)
    raw_ord = c.PRIMARY_RD.fillna("") + " / " + c.SECONDARY_RD.fillna("")
    bald_rows = []

    def rank(label, s):
        t = s.value_counts().head(10)
        b = t[t.index.str.contains("BALDWIN")]
        bald_rows.append({"ranking": label, "Baldwin in top 10": len(b), "Baldwin crashes in top 10": int(b.sum()),
                          "Baldwin entries": "; ".join(f"{k} {v}" for k, v in b.items())})

    cleaned = pc.set_index(c.index)["road_pair"].where(pc["primary_rd_clean"].notna().values
                                                       & pc["secondary_rd_clean"].notna().values)
    rank("road-name pair (load_data cleaned names, any distance)", cleaned)
    rank("road-name pair (independent light cleaning, any distance)", unordered)
    rank("road-name pair, coded DISTANCE <= 250 ft (TIMS-style)", unordered[dist <= 250])
    rank("road-name pair, coded DISTANCE = 0", unordered[dist == 0])
    rank("raw PRIMARY / SECONDARY as typed (ordered, uncleaned)", raw_ord)
    rank("raw ordered, DISTANCE <= 250", raw_ord[dist <= 250])
    nm = counts.set_index("intersection_id")["name"]
    for col, lab in [("crashes_total", "spatial match (final, exclusive)"),
                     ("crashes_total_spatial_only", "spatial nearest only (exclusive)"),
                     ("crashes_within_250_nonexclusive", "every crash within 250 ft (non-exclusive, incl. buffer/Arcadia-side nodes)")]:
        t = counts.sort_values(col, ascending=False).head(10)
        b = t[t.name.str.contains("BALDWIN", na=False)]
        bald_rows.append({"ranking": lab, "Baldwin in top 10": len(b), "Baldwin crashes in top 10": int(b[col].sum()),
                          "Baldwin entries": "; ".join(f"{n} {k}" for n, k in zip(b.name, b[col]))})
    bt = pd.DataFrame(bald_rows)
    all_bald = int(cleaned.str.contains("BALDWIN", na=False).sum())
    bald_pairs = cleaned[cleaned.str.contains("BALDWIN", na=False)].value_counts()
    top4 = int(bald_pairs.head(4).sum())
    H["baldwin_all"] = all_bald
    claim("Baldwin Ave 4x in top 10, ~110 crashes", "4 / ~110",
          f"max {bt['Baldwin in top 10'].max()} in any top-10 ranking tested; {all_bald} crashes on Baldwin "
          f"overall ({len(bald_pairs)} cross streets); top-4 Baldwin intersections sum {top4}",
          "differs",
          f"~110 matches ALL Baldwin crashes ({all_bald}), not a top-10 sum. No ranking of this export puts "
          f"Baldwin 4x in a top 10 (see table). Arcadia-side crashes on Baldwin are not in this export "
          f"(CITY = TEMPLE CITY only), so a TIMS run without the city filter could differ")
    note(S, "**Baldwin Ave across rankings**", "", md_table(bt), "",
         "All Baldwin road pairs: " + ", ".join(f"{k} {v}" for k, v in bald_pairs.items()), "")

    # PCF
    cat = c.PCF_VIOL_CATEGORY.fillna("-")
    n = len(c)
    yld, sig, ped_row = int(cat.eq("09").sum()), int(cat.eq("12").sum()), int(cat.eq("10").sum())
    a = yld + sig
    H["pcf_yield_signal_pct"] = a / n
    claim("47% failing to yield or running signals/signs", "47%",
          f"{a}/{n} = {pct(a, n)} (cat 09 auto ROW {yld} + 12 signals/signs {sig}); "
          f"incl. 10 ped ROW ({ped_row}): {pct(a + ped_row, n)}; {a}/1,073 = {pct(a, 1073)}",
          "reproduced" if round(100 * a / n) == 47 else "differs",
          "47.9% rounds to 48%; 47% reproduces only with the 1,073 denominator, or as truncation. "
          "Excludes pedestrian right-of-way (cat 10)")
    br = int(c.TYPE_OF_COLLISION.eq("D").sum())
    H["broadside_pct"] = br / n
    claim("43% broadsides", "43%", f"{br}/{n} = {pct(br, n)}", "reproduced" if round(100 * br / n) == 43 else "differs", "")

    pc_ = c[c.PEDESTRIAN_ACCIDENT.eq("Y")]
    np_ = len(pc_)
    xw = int(pc_.PED_ACTION.eq("B").sum())
    orph_ped = sorted(set(pa.loc[pa.PARTY_TYPE.eq("2") & ~pa.CASE_ID.isin(crash_ids), "CASE_ID"]))
    H["ped_xwalk_pct"] = xw / np_
    claim("66% of ped crashes in a crosswalk at an intersection", "66%",
          f"{xw}/{np_} = {pct(xw, np_)} (PED_ACTION B); {xw}/{np_ + len(orph_ped)} = {pct(xw, np_ + len(orph_ped))}",
          "reproduced" if round(100 * xw / np_) == 66 else "differs",
          f"crash file gives 67.6%; 66% matches if TIMS counted the {len(orph_ped)} orphan pedestrian cases "
          f"({', '.join(orph_ped)}) in the denominator")
    y21950 = int(pc_.PCF_VIOLATION.eq("21950").sum())
    H["ped_21950_pct"] = y21950 / np_
    claim("63% drivers failing to yield (ped crashes)", "63%",
          f"{y21950}/{np_} = {pct(y21950, np_)} (PCF_VIOLATION 21950); category 10 = "
          f"{int(pc_.PCF_VIOL_CATEGORY.eq('10').sum())}",
          "reproduced" if round(100 * y21950 / np_) == 63 else "differs", "")
    clr = int(pc_.WEATHER_1.eq("A").sum())
    clr_all = int(c.WEATHER_1.eq("A").sum())
    H["ped_clear_pct"] = clr / np_
    claim("93% clear weather (ped crashes)", "93%", f"{clr}/{np_} = {pct(clr, np_)}; all crashes {pct(clr_all, n)}",
          "reproduced" if round(100 * clr / np_) == 93 else "differs", "the 93% is the pedestrian-crash figure")

    # worst window: all contiguous 3-hour windows, weekdays vs weekends
    wk = c[c._wkday]
    hc = wk._hour.value_counts().reindex(range(24), fill_value=0)
    wins = {s: int(hc[s:s + 3].sum()) for s in range(22)}
    best = max(wins, key=wins.get)
    vals = np.array(list(wins.values()))
    H["wkday_3_6pm"] = wins[15]
    claim("weekdays 3-6 PM worst window", "3-6 PM",
          f"best weekday 3-hr window starts {best}:00 with {wins[best]} crashes ({pct(wins[best], n)} of all); "
          f"3-6 PM = {wins[15]}; next best {sorted(vals)[-2]}; mean window {vals.mean():.0f}",
          "reproduced" if best == 15 else "differs",
          f"hour 15-17 by COLLISION_TIME; 5 weekdays x 3 h = 8.9% of weekly hours hold {pct(wins[15], n)} of crashes")

    kids = int((v._age.le(14) & v._deg.ne("0")).sum())
    kids_cf = int((v._age.le(14) & v._deg.ne("0") & v.CASE_ID.isin(crash_ids)).sum())
    H["kids_14"] = kids
    claim("about 138 victims 14 or younger", "~138",
          f"{kids} injured/killed victims age <= 14 ({kids_cf} on crash-file cases; "
          f"{int(v._age.le(14).sum())} incl. uninjured)",
          "reproduced" if kids == 138 else "differs", "ages 998/999 treated as unknown")

    note(S, md_table(pd.DataFrame(rows)), "")
    return H


# --------------------------------------------------------------------------- 6. map / summary
def _text(path: Path) -> str:
    t = path.read_text(errors="ignore")
    t = re.sub(r"<script.*?</script>", " ", t, flags=re.S | re.I) if path.suffix == ".html" else t
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = htmlmod.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t)


def check_outputs(H, c, counts):
    S = "6. Map / summary consistency"
    expect = {
        "crashes (crash file)": [f"{H['crashes_file']:,}", str(H["crashes_file"])],
        "killed": [str(H["killed"]), str(H["killed_crashfile"])],
        "seriously injured": [str(H["serious"])],
        "Las Tunas & Encinita": [str(H["top_TC-122759019"])],
        "Las Tunas & Temple City Blvd": [str(H["top_TC-123534988"])],
        "Las Tunas & Rosemead": [str(H["top_TC-36550357"])],
        "pedestrian crashes": [str(int(c.PEDESTRIAN_ACCIDENT.eq("Y").sum()))],
        "weekday 3-6 PM crashes": [str(H["wkday_3_6pm"])],
    }
    # independent Las Tunas corridor: officer-reported primary or secondary road is Las Tunas
    lt = c.PRIMARY_RD.str.contains("TUNAS", na=False) | c.SECONDARY_RD.str.contains("TUNAS", na=False)
    ltc = c[lt]
    LT = {"corridor crashes": len(ltc), "corridor KSI crashes": int(ltc.COLLISION_SEVERITY.isin(["1", "2"]).sum()),
          "corridor ped crashes": int(ltc.PEDESTRIAN_ACCIDENT.eq("Y").sum()),
          "corridor bike crashes": int(ltc.BICYCLE_ACCIDENT.eq("Y").sum()),
          "corridor weekday 3-6 PM": int((ltc._wkday & ltc._hour.between(15, 17)).sum()),
          "KSI crashes citywide": int(c.COLLISION_SEVERITY.isin(["1", "2"]).sum()),
          "fatal crashes citywide": int(c.COLLISION_SEVERITY.eq("1").sum())}
    note(S, "Independent recompute used for the map/summary: " + ", ".join(f"{k} {v}" for k, v in LT.items())
         + f" (corridor = PRIMARY_RD or SECONDARY_RD contains 'TUNAS').", "")
    expect.update({k: [str(v)] for k, v in LT.items()})
    lt_only = {"corridor crashes", "corridor KSI crashes", "corridor ped crashes", "corridor bike crashes",
               "corridor weekday 3-6 PM"}
    # numbers that would be wrong if shown as a crash-file count
    for name in ["temple_city_crash_map.html", "las_tunas_summary.md"]:
        path = OUT / name
        if not path.exists():
            rec(S, f"{name} exists", "WARN", "not produced yet (map agent running in parallel) - rerun checks.py")
            continue
        raw = path.read_text(errors="ignore")
        txt = _text(path)
        exp = {k: vs for k, vs in expect.items()
               if not (name.endswith(".html") and k in {"corridor bike crashes", "corridor weekday 3-6 PM"})
               and not (name.endswith(".md") and k == "weekday 3-6 PM crashes")}  # summary gives corridor 55
        found = {k: any(re.search(rf"(?<![\d,.]){re.escape(v)}(?![\d,]|\.\d)", txt) for v in vs)
                 for k, vs in exp.items()}
        rec(S, f"{name}: headline numbers present", "PASS" if all(found.values()) else "WARN",
            ", ".join(f"{k}: {'yes' if ok else 'not found'}" for k, ok in found.items()))
        # contradictions: phrases with a number next to a known keyword that disagree with the data
        bad = []
        pats = [
            (r"([\d,]+)\s+(?:injury\s+)?(?:crashes|collisions)\b", {H["crashes_file"], H["injury_cases_all"]}, "crash total"),
            # citywide phrasing only ("14 people killed", "citywide: 14 killed"); corridor subsets like
            # "0 killed" or "17 killed-or-seriously-injured crashes" are not headline totals
            (r"(?:([\d,]+)\s+people\s+killed|citywide:\s*([\d,]+)\s+killed)(?!-)", {H["killed"], H["killed_crashfile"]}, "killed"),
            (r"(?:([\d,]+)\s+people\s+seriously\s+injured|killed,\s*([\d,]+)\s+seriously\s+injured\))",
             {H["serious"]}, "seriously injured"),
        ]
        for rx, ok_vals, lab in pats:
            for m in re.finditer(rx, txt, flags=re.I):
                g = next((x for x in m.groups() if x), "")
                val = int(g.replace(",", "")) if g.replace(",", "").isdigit() else None
                if val is None or val in ok_vals:
                    continue
                ctx = txt[max(0, m.start() - 60):m.end() + 20]
                # only flag totals that look like the headline total (>= 500) for the crash label
                if lab == "crash total" and val < 500:
                    continue
                bad.append(f"{lab}: '{ctx.strip()}'")
        rec(S, f"{name}: no headline number contradicts the data", "PASS" if not bad else "FAIL",
            "; ".join(bad[:6]) or "none found")
        note(S, f"- {name}: {len(raw):,} bytes, checked {len(txt):,} chars of visible text.")
    note(S, "")


# --------------------------------------------------------------------------- 7. features
def check_features(inter):
    S = "7. Features"
    path = PROC / "intersection_features.parquet"
    if not path.exists():
        rec(S, "intersection_features.parquet", "WARN", "pending (features agent)")
        return
    f = pd.read_parquet(path)
    rec(S, "one row per intersection_id", "PASS" if f.intersection_id.is_unique else "FAIL",
        f"{len(f)} rows, {f.intersection_id.nunique()} unique")
    missing = set(f.intersection_id) - set(inter.intersection_id)
    absent = set(inter.intersection_id) - set(f.intersection_id)
    rec(S, "every id in intersections.parquet (and full coverage)", "PASS" if not missing and not absent else
        ("FAIL" if missing else "WARN"), f"ids not in intersections: {len(missing)}; intersections without features: {len(absent)}")
    nulls = f.isna().sum()
    nulls = nulls[nulls > 0]
    num = f.select_dtypes("number")
    neg = [col for col in num.columns if col not in ("lon",) and (num[col] < 0).any()]
    issues = []
    if neg:
        issues.append(f"negative values in {neg}")
    for col in [x for x in f.columns if x.startswith("dist_")]:
        nmcol = {"dist_school_ft": "nearest_school", "dist_public_school_ft": "nearest_public_school",
                 "dist_senior_ft": "nearest_senior_facility"}.get(col)
        if nmcol in f and (f[col].notna() & f[nmcol].isna()).any():
            issues.append(f"{int((f[col].notna() & f[nmcol].isna()).sum())} rows have {col} but no {nmcol}")
    pctcols = [x for x in f.columns if x.startswith("bg_pct")]
    for col in pctcols:
        if not f[col].dropna().between(0, 100).all():
            issues.append(f"{col} outside 0-100")
    if "lat" in f:
        il = inter.set_index("intersection_id")
        j = f.set_index("intersection_id").join(il[["lat", "lon"]], rsuffix="_i", how="inner")
        if not (np.isclose(j.lat, j.lat_i, atol=1e-6) & np.isclose(j.lon, j.lon_i, atol=1e-6)).all():
            issues.append("lat/lon differ from intersections.parquet")
    rec(S, "nulls / ranges reasonable", "PASS" if nulls.empty and not issues else "WARN",
        ("nulls: " + ", ".join(f"{k} {v}" for k, v in nulls.items()) if len(nulls) else "no nulls")
        + ("; " + "; ".join(issues) if issues else ""))
    for nm in ["bus_stops.parquet", "schools.parquet", "seniors.parquet", "census_blockgroups.parquet"]:
        ok = (PROC / nm).exists()
        rec(S, f"{nm} present", "PASS" if ok else "WARN", f"{len(pd.read_parquet(PROC / nm))} rows" if ok else "missing")



# --------------------------------------------------------------------------- 8. public site
SITE = ROOT / "site"
HREF = re.compile(r'(?:href|src)="([^"]*)"')
IDS = re.compile(r'\bid="([^"]+)"')


def _target(page: Path, url: str) -> Path | None:
    """File a same-site URL resolves to under Vercel's cleanUrls + trailingSlash, or None if missing."""
    path = url.split("#")[0].split("?")[0]
    if not path:
        return page
    base = SITE if path.startswith("/") else page.parent
    t = (base / path.lstrip("/")).resolve()
    for cand in (t / "index.html", t, t.with_suffix(".html")):
        if cand.is_file():
            return cand
    return None


def check_site():
    """Every internal link + #anchor on the built site resolves; no case numbers or exact dates on public pages."""
    S = "8. public site"
    if not (SITE / "index.html").exists():
        rec(S, "site/ built", "WARN", "run `make site` first")
        return
    pages = sorted(SITE.rglob("*.html"))
    ids = {p: set(IDS.findall(p.read_text())) for p in pages}
    broken, n_links = [], 0
    for p in pages:
        markup = re.sub(r"<script\b.*?</script>", "", p.read_text(), flags=re.S)   # Leaflet's JS builds href="#close" itself
        for u in HREF.findall(markup):
            u = htmlmod.unescape(u)
            if re.match(r"^(https?:|mailto:|tel:|data:|//)", u) or u.startswith(("/_vercel/", "/api/")):
                continue
            n_links += 1
            t = _target(p, u)
            frag = u.split("#", 1)[1] if "#" in u else ""
            if t is None or (frag and t.suffix == ".html" and frag not in ids.get(t, set())):
                broken.append(f"{p.relative_to(SITE)} -> {u}")
    rec(S, "0 broken internal links (cleanUrls, #anchors checked)", "FAIL" if broken else "PASS",
        f"{n_links:,} links on {len(pages):,} pages" + (f"; broken: {broken[:5]}" if broken else ""))
    iso = [str(p.relative_to(SITE)) for p in pages
           if p.parts[len(SITE.parts)] in ("risk", "sgv", "schools") and re.search(r"\b20\d\d-\d\d-\d\d\b", p.read_text())]
    rec(S, "no exact crash dates on risk / SGV / school pages", "FAIL" if iso else "PASS",
        f"pages with an ISO date: {iso[:5]}" if iso else f"{sum(1 for p in pages if p.parts[len(SITE.parts)] in ('risk', 'sgv', 'schools')):,} pages scanned")


def check_safe_routes():
    """Recompute Temple City schools' walk-shed counts a second way (haversine on the processed files, own
    victim join) and compare with what the Safe Routes pages show (outputs/safe_routes.json)."""
    S = "9. safe routes"
    f = OUT / "safe_routes.json"
    if not f.exists():
        rec(S, "safe_routes.json present", "WARN", "run `make site` (or src/safe_routes.py) first")
        return
    rows = json.loads(f.read_text())
    c = pd.read_parquet(PROC / "crashes.parquet")
    c = c[(pd.to_datetime(c["collision_date"]) >= "2016-01-01") & c["lat"].notna()]
    v = pd.read_parquet(PROC / "victims.parquet")
    v = v[(v["is_injured"] | v["is_killed"]) & (v["victim_age"].astype(float) <= 17)]
    kid_cases = set(v["CASE_ID"])
    after = c["is_weekday"].astype(bool) & c["hour"].isin([14, 15, 16, 17])
    R = 20_902_231.0
    bad, n = [], 0
    for r in rows:
        if r["city"] != "temple-city" or r["sources"] != ["Temple City"]:
            continue      # pooled with a neighbour's CCRS crashes: not comparable to the TIMS-only recount
        n += 1
        p1, p2 = np.radians(r["lat"]), np.radians(c["lat"].to_numpy())
        a = (np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(c["lon"].to_numpy() - r["lon"]) / 2) ** 2)
        d = 2 * R * np.arcsin(np.sqrt(a))
        for key, rad in (("q", 1320), ("h", 2640)):
            m = d <= rad
            got = (int(m.sum()), int((m & after & c["CASE_ID"].isin(kid_cases)).sum()))
            want = (r[key]["n"], r[key]["after_kid"])
            if max(abs(g - w) for g, w in zip(got, want)) > 1:
                bad.append(f"{r['name']} {key}: recount {got} vs page {want}")
    rec(S, "Temple City school walk-shed counts reproduce (haversine recount, +/-1 at the circle edge)",
        "FAIL" if bad else ("PASS" if n else "WARN"), f"{n} schools with Temple City-only crashes checked" + (f"; {bad[:4]}" if bad else ""))
    inv = [r["name"] for r in rows if not (r["q"]["n"] <= r["h"]["n"] and r["h"]["after_kid"] <= r["h"]["kid"] <= r["h"]["n"]
                                           and r["q"]["after_kid"] <= r["h"]["after_kid"] and r["h"]["after_kid"] <= r["h"]["after"])]
    rec(S, "walk-shed counts nest (1/4 <= 1/2 mile; after-school kid <= kid <= all)", "FAIL" if inv else "PASS",
        f"{len(rows)} schools" + (f"; broken: {inv[:5]}" if inv else ""))

# --------------------------------------------------------------------------- main
def write_report():
    order = list(dict.fromkeys(s for s, *_ in RESULTS))
    n = pd.Series([st for _, _, st, _ in RESULTS]).value_counts()
    L = ["# Pipeline checks - Safer Temple City", "",
         f"Generated by `src/checks.py` on {pd.Timestamp.now():%Y-%m-%d %H:%M}. Rerun any time: "
         "`.venv/bin/python src/checks.py` (exit code 1 if any FAIL).", "",
         f"**{int(n.get('PASS', 0))} PASS / {int(n.get('WARN', 0))} WARN / {int(n.get('FAIL', 0))} FAIL**", "",
         "| # | section | check | status | detail |", "|---|---|---|---|---|"]
    for i, (s, name, st, det) in enumerate(RESULTS, 1):
        L.append(f"| {i} | {s.split('.')[0]} | {name} | **{st}** | {det.replace('|', '/')} |")
    L.append("")
    for s in order:
        if s in DETAILS:
            L += [f"## {s}", ""] + DETAILS[s]
    OUT.mkdir(exist_ok=True)
    REPORT.write_text("\n".join(L) + "\n")
    return n


def main() -> int:
    c, p, pa, v = load_raw()
    pc, pv = check_raw_vs_processed(c, p, pa, v)
    cm = check_years(c, pa, v, pc)
    check_geography(c, pc)
    counts, inter = check_matching(c, v, cm)
    H = check_headlines(c, p, pa, v, counts, inter, cm, pc)
    check_outputs(H, c, counts)
    check_features(inter)
    check_site()
    check_safe_routes()
    n = write_report()
    w = max(len(x[1]) for x in RESULTS)
    for s, name, st, det in RESULTS:
        print(f"[{st:4}] {name:<{w}}  {det[:160]}")
    print(f"\n{dict(n)} -> {REPORT}")
    return 1 if n.get("FAIL", 0) else 0


if __name__ == "__main__":
    sys.exit(main())
