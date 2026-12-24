"""Safe Routes to School: one printable safety brief per school + a ranked index, for every city with data.

    .venv/bin/python src/safe_routes.py              # -> outputs/safe_routes/ (+ outputs/safe_routes.json)
    build_site.py calls build() to write site/schools/

Schools: California Dept. of Education school sites (public 2025-26, private 2024-25 affidavits),
fetched once for the whole San Gabriel Valley bounding box and cached in data/raw/sgv/. Homeschool
programs (an office address, not a campus), fully virtual schools and juvenile court schools are left
out; schools at the same address are merged into one site. A school belongs to the city it sits in;
schools in unincorporated county areas are skipped (no crash data there).

Crashes: every configured city's processed crash file, POOLED, so a school near a city line sees the
crashes on both sides (Temple City from TIMS, the other cities from CHP CCRS; config/cities/*.toml).
temple-city-ccrs is skipped (same city as temple-city). One window for every school, Jan 2016 (CCRS's
first year) to the end of the data, so schools can be ranked against each other.

Walk shed = a straight-line circle around the school's CDE point: 1/4 mile (the close-in zone) and
1/2 mile (a typical elementary walk zone). Straight-line, not along streets, and a point, not the
campus outline: say so on every page.

After school = weekdays 2-6 PM, all year (the data can't tell school days from holidays).
"Hurt a kid" = at least one person aged 17 or under injured or killed in the crash (any role).

Privacy (same rules as the map + risk reports): counts and hours only, never dates or report
numbers; no individual is described.

TODO(i18n): English only, like /risk/. Translate site_src/schools/*.j2 once the copy is final.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import requests
from jinja2 import Environment, FileSystemLoader, select_autoescape
from shapely.geometry import Point

import risk_model as rm
import risk_report as rr

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = [ROOT / "site_src" / "schools", ROOT / "site_src" / "risk"]
RAW_SGV = ROOT / "data" / "raw" / "sgv"
CDE = {
    "public": ("https://services3.arcgis.com/fdvHcZVgB2QSRNkL/arcgis/rest/services/SchoolSites2526/FeatureServer/0/query",
               RAW_SGV / "cde_public_sgv_2526.geojson"),
    "private": ("https://services3.arcgis.com/fdvHcZVgB2QSRNkL/arcgis/rest/services/cprs2425/FeatureServer/0/query",
                RAW_SGV / "cde_private_sgv_2425.geojson"),
}
CRS_FT = "EPSG:2229"
QMI, HMI = 1320.0, 2640.0
AFTER = {14, 15, 16, 17}             # 2-6 PM
KID_MAX = 17
START = pd.Timestamp("2016-01-01")   # CCRS starts in 2016; TIMS is clipped to match
SKIP = {"temple-city-ccrs"}
OUTSIDE_FT = 660.0                   # crash points more than 1/8 mile outside their own city are dropped
DROPPED_OUTSIDE = 0
MERGE_FT = 60.0                      # schools this close = one campus (e.g. two programs at one address)
EXCLUDE_TYPES = {"Juvenile Court"}
CHART_HOURS = range(6, 21)           # 6 AM - 8 PM bars on the page
TOP_INTERS = 8
PRV_GRADE = {"Kindergarten": "K", "Transitional Kindergarten": "TK", "Preschool": "PK", "First Grade": "1",
             "Second Grade": "2", "Third Grade": "3", "Fourth Grade": "4", "Fifth Grade": "5", "Sixth Grade": "6",
             "Seventh Grade": "7", "Eighth Grade": "8", "Ninth Grade": "9", "Tenth Grade": "10",
             "Eleventh Grade": "11", "Twelfth Grade": "12"}


# --------------------------------------------------------------------------- data
def fetch_cde() -> None:
    """Download both CDE layers for the bounding box of every configured city (once; cached)."""
    if all(p.exists() for _, p in CDE.values()):
        return
    b = pd.concat([gpd.read_file(f).to_crs(4326)[["geometry"]] for f in boundary_files().values()]).total_bounds
    RAW_SGV.mkdir(parents=True, exist_ok=True)
    for url, path in CDE.values():
        params = {"where": "1=1", "geometry": ",".join(f"{v:.5f}" for v in b), "geometryType": "esriGeometryEnvelope",
                  "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "*", "outSR": 4326,
                  "f": "geojson", "resultRecordCount": 5000}
        r = requests.get(url, params=params, headers={"User-Agent": "safer-streets-client"}, timeout=120)
        r.raise_for_status()
        d = r.json()
        assert not d.get("exceededTransferLimit"), f"{url}: more schools than one page; page the query"
        path.write_text(json.dumps(d))


def city_slugs() -> list[str]:
    out = []
    for s in rm.all_slugs():
        if s in SKIP:
            continue
        c = rm.load_city(s)
        if (c.processed / "crashes.parquet").exists():
            out.append(s)
    return out


def boundary_files() -> dict[str, Path]:
    out = {}
    for s in city_slugs():
        f = sorted(rm.load_city(s).processed.glob("*_boundary.geojson"))
        assert f, f"{s}: no *_boundary.geojson in its processed folder"
        out[s] = f[0]
    return out


def load_crashes() -> tuple[pd.DataFrame, gpd.GeoDataFrame, dict]:
    """Pooled crashes (one row per crash, with per-crash people counts) + city boundaries."""
    rows, bounds, names = [], [], {}
    for slug, bf in boundary_files().items():
        city = rm.load_city(slug)
        names[slug] = city.name
        P = city.processed
        cr = pd.read_parquet(P / "crashes.parquet", columns=["CASE_ID", "collision_date", "hour", "is_weekday", "is_ksi",
                                                             "number_killed", "is_pedestrian", "is_bicycle", "lat", "lon"])
        cr = cr[pd.to_datetime(cr["collision_date"]) >= START]
        v = pd.read_parquet(P / "victims.parquet", columns=["CASE_ID", "victim_age", "victim_role_desc", "is_injured",
                                                           "is_killed", "is_ksi"])
        v = v[(v["is_injured"] | v["is_killed"]) & v["CASE_ID"].isin(cr["CASE_ID"])]
        age = v["victim_age"].astype("float")
        kid = age.le(KID_MAX).fillna(False).to_numpy(bool)
        wb = v["victim_role_desc"].isin(["Pedestrian", "Bicyclist"]).to_numpy(bool)
        ksi = v["is_ksi"].astype(bool).to_numpy()
        per = pd.DataFrame({"CASE_ID": v["CASE_ID"].to_numpy(), "kids": kid.astype(int), "kid_wb": (kid & wb).astype(int),
                            "wb_ksi": (wb & ksi).astype(int), "ksi_people": ksi.astype(int),
                            "killed": v["is_killed"].astype(bool).astype(int).to_numpy()}).groupby("CASE_ID").sum()
        cr = cr.merge(per, left_on="CASE_ID", right_index=True, how="left")
        for k in per.columns:
            cr[k] = cr[k].fillna(0).astype(int)
        cr["city"] = slug
        rows.append(cr)
        b = gpd.read_file(bf).to_crs(CRS_FT)
        bounds.append(gpd.GeoDataFrame({"city": [slug]}, geometry=[b.union_all()], crs=CRS_FT))
    c = pd.concat(rows, ignore_index=True)
    c = c[c["lat"].notna() & c["lon"].notna()].reset_index(drop=True)
    pts = gpd.GeoSeries(gpd.points_from_xy(c["lon"], c["lat"]), crs=4326).to_crs(CRS_FT)
    c["x"], c["y"] = pts.x.to_numpy(), pts.y.to_numpy()
    # a crash plotted far outside the city that filed it is a bad coordinate (the SGV caveats flag these):
    # keep it in city totals elsewhere, but don't let it land next to a school in another town
    bb = pd.concat(bounds, ignore_index=True).set_index("city").geometry.buffer(OUTSIDE_FT)
    ok = np.zeros(len(c), bool)
    for ci, geom in bb.items():
        m = (c["city"] == ci).to_numpy()
        ok[m] = pts[m].within(geom).to_numpy()
    global DROPPED_OUTSIDE
    DROPPED_OUTSIDE = int((~ok).sum())
    c = c[ok].reset_index(drop=True)
    c["after"] = c["is_weekday"].astype(bool) & c["hour"].isin(list(AFTER))
    c["kid"] = c["kids"] > 0
    c["d"] = pd.to_datetime(c["collision_date"])
    return c, pd.concat(bounds, ignore_index=True), names


def _grade(g) -> str:
    g = str(g or "").strip()
    if g in PRV_GRADE:
        return PRV_GRADE[g]
    return {"KG": "K"}.get(g, g.lstrip("0") or g)


def load_schools(bounds: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    fetch_cde()
    pub = gpd.read_file(CDE["public"][1])
    pub = pub[(pub["Status"] == "Active") & ~pub["SchoolType"].isin(EXCLUDE_TYPES) & (pub["Virtual"] != "F")]
    a = gpd.GeoDataFrame({
        "name": pub["SchoolName"], "sector": np.where(pub["Charter"] == "Y", "Public charter", "Public"),
        "kind": pub["SchoolType"], "lo": pub["GradeLow"].map(_grade), "hi": pub["GradeHigh"].map(_grade),
        "enrollment": pd.to_numeric(pub["EnrollTotal"], errors="coerce"), "district": pub["DistrictName"],
        "address": pub["Street"] + ", " + pub["City"]}, geometry=pub.geometry.values, crs=pub.crs)
    prv = gpd.read_file(CDE["private"][1])
    prv = prv[~prv["USER_Name"].fillna("").str.contains(r"homeschool|home school|independent study", case=False)]
    b = gpd.GeoDataFrame({
        "name": prv["USER_Name"], "sector": "Private", "kind": "Private",
        "lo": prv["USER_LowGrade"].map(_grade), "hi": prv["USER_HighGrade"].map(_grade),
        "enrollment": pd.to_numeric(prv["USER_TotalEnroll"], errors="coerce"), "district": prv["USER_District"],
        "address": prv["USER_Street"] + ", " + prv["USER_City"]}, geometry=prv.geometry.values, crs=prv.crs)
    s = gpd.GeoDataFrame(pd.concat([a, b], ignore_index=True), crs=a.crs).to_crs(CRS_FT)
    s = s[s.geometry.notna() & ~s.geometry.is_empty]
    s = gpd.sjoin(s, bounds, predicate="within", how="inner").drop(columns="index_right")
    # merge programs sharing a campus (same point, give or take): one walk shed, names joined
    s = s.reset_index(drop=True)
    xy = np.c_[s.geometry.x, s.geometry.y]
    grp = -np.ones(len(s), int)
    for i in range(len(s)):
        if grp[i] < 0:
            near = np.hypot(*(xy - xy[i]).T) <= MERGE_FT
            grp[near & (grp < 0)] = i
    out = []
    for g, d in s.groupby(grp):
        d = d.sort_values("enrollment", ascending=False)
        r = d.iloc[0]
        out.append(dict(name=" / ".join(dict.fromkeys(d["name"])), sector=" / ".join(dict.fromkeys(d["sector"])),
                        kind=" / ".join(dict.fromkeys(d["kind"])), lo=r["lo"], hi=r["hi"],
                        enrollment=float(d["enrollment"].sum(min_count=1)) if d["enrollment"].notna().any() else None,
                        enroll_parts=[int(e) for e in d["enrollment"].dropna()], district=r["district"],
                        address=r["address"], city=r["city"], n_programs=len(d), geometry=r.geometry))
    s = gpd.GeoDataFrame(out, geometry="geometry", crs=CRS_FT)
    used, slugs = set(), []
    for n, c in zip(s["name"], s["city"]):
        sl = rr.slugify(n)[:70].strip("-")
        if sl in used:
            sl = f"{sl}-{c}"
        used.add(sl)
        slugs.append(sl)
    s["slug"] = slugs
    return s


# --------------------------------------------------------------------------- metrics
def shed(c: pd.DataFrame, m: np.ndarray) -> dict:
    w = c[m]
    return dict(n=len(w), ksi=int(w["is_ksi"].astype(bool).sum()), killed=int(w["killed"].sum()),
                after=int(w["after"].sum()), kid=int(w["kid"].sum()), after_kid=int((w["after"] & w["kid"]).sum()),
                kids_hurt=int(w["kids"].sum()), kids_after=int(w.loc[w["after"], "kids"].sum()),
                kid_wb=int(w["kid_wb"].sum()), kid_wb_after=int(w.loc[w["after"], "kid_wb"].sum()),
                wb_ksi=int(w["wb_ksi"].sum()), ped_bike=int((w["is_pedestrian"].astype(bool) | w["is_bicycle"].astype(bool)).sum()),
                untimed=int(w["hour"].isna().sum()))


def svg_hours(counts: list[int], kid: list[int]) -> str:
    """Weekday crashes within 1/2 mile by hour, 2-6 PM highlighted; the darker inner bar = crashes that hurt a kid.
    Inline SVG, no script (CSP)."""
    step, bw, H, top = 30, 22, 70, 14
    mx = max(counts + [1])
    W = len(counts) * step
    out = [f'<svg class="hrs" viewBox="0 0 {W} {H + top + 16}" role="img" aria-label="Weekday injury crashes within half a mile, by hour">']
    for i, (h, n, k) in enumerate(zip(CHART_HOURS, counts, kid)):
        x = i * step + (step - bw) / 2
        bh = round(n / mx * H)
        hot = h in AFTER
        if n:
            out.append(f'<rect x="{x:.0f}" y="{top + H - bh}" width="{bw}" height="{bh}" rx="2" class="{"hot" if hot else "b"}">'
                       f'<title>{rr_hour(h)}: {n} crashes, {k} hurt a kid</title></rect>')
            if k:
                kh = max(round(k / mx * H), 2)
                out.append(f'<rect x="{x + 5:.0f}" y="{top + H - kh}" width="{bw - 10}" height="{kh}" rx="1" class="k"/>')
            out.append(f'<text x="{x + bw / 2:.0f}" y="{top + H - bh - 3}" class="v">{n}</text>')
        if h % 2 == 0:
            out.append(f'<text x="{x + bw / 2:.0f}" y="{top + H + 13}" class="y{" hot" if hot else ""}">{rr_hour(h, short=True)}</text>')
    out.append(f'<line x1="0" x2="{W}" y1="{top + H + .5}" y2="{top + H + .5}" stroke="#c4c6bf"/></svg>')
    return "".join(out)


def rr_hour(h: int, short: bool = False) -> str:
    ap = "a" if h < 12 else "p"
    hh = h % 12 or 12
    return f"{hh}{ap}" if short else f"{hh}{' AM' if h < 12 else ' PM'}"


def compute(scores: dict[str, pd.DataFrame] | None = None) -> dict:
    """Every school's walk-shed numbers. scores: city slug -> risk_report table (with url) for the
    'riskiest intersections' list; computed here (no pages) when not given."""
    c, bounds, names = load_crashes()
    schools = load_schools(bounds)
    covered = bounds.union_all()
    if scores is None:
        scores = {s: rr.build(s, ROOT / "cache" / "sr_tmp" / s, "", None, max_pages=0, max_corridors=0,
                              keep_table=True)["table"] for s in names}
    inter = []
    for slug, t in scores.items():
        t = t[["title", "score", "rank", "eb_per_yr", "obs", "obs_ksi", "ped_bike", "lat", "lon", "url", "signalized"]].copy()
        t["city"] = slug
        inter.append(t)
    inter = pd.concat(inter, ignore_index=True)
    ip = gpd.GeoSeries(gpd.points_from_xy(inter["lon"], inter["lat"]), crs=4326).to_crs(CRS_FT)
    inter["x"], inter["y"] = ip.x.to_numpy(), ip.y.to_numpy()

    cx, cy = c["x"].to_numpy(), c["y"].to_numpy()
    wk = c["is_weekday"].astype(bool).to_numpy()
    hr = c["hour"].astype("float").to_numpy()
    kid = c["kid"].to_numpy()
    out = []
    for _, s in schools.iterrows():
        sx, sy = s.geometry.x, s.geometry.y
        d = np.hypot(cx - sx, cy - sy)
        q, h = d <= QMI, d <= HMI
        hrs = [int(((hr == k) & wk & h).sum()) for k in CHART_HOURS]
        hrs_kid = [int(((hr == k) & wk & h & kid).sum()) for k in CHART_HOURS]
        di = np.hypot(inter["x"].to_numpy() - sx, inter["y"].to_numpy() - sy)
        near = inter[di <= HMI].assign(ft=di[di <= HMI]).sort_values("eb_per_yr", ascending=False)
        # an intersection on a city line is scored by both cities (each with its own crashes): keep the higher
        keep, seen = [], []
        for _, r in near.iterrows():
            if any(np.hypot(r["x"] - a, r["y"] - b) < 80 for a, b in seen):
                continue
            seen.append((r["x"], r["y"]))
            keep.append(r)
        near = pd.DataFrame(keep)
        circ_h, circ_q = Point(sx, sy).buffer(HMI, 64), Point(sx, sy).buffer(QMI, 64)
        srcs = sorted(set(c.loc[h, "city"]))
        out.append(dict(
            slug=s["slug"], name=s["name"], city=s["city"], city_name=names[s["city"]], sector=s["sector"], kind=s["kind"],
            grades=f"{s['lo']}–{s['hi']}" if s["lo"] and s["hi"] and s["lo"] != s["hi"] else (s["lo"] or ""),
            enrollment=None if s["enrollment"] is None or pd.isna(s["enrollment"]) else int(s["enrollment"]),
            n_programs=int(s["n_programs"]), district=s["district"], address=s["address"],
            lat=float(gpd.GeoSeries([s.geometry], crs=CRS_FT).to_crs(4326).iloc[0].y),
            lon=float(gpd.GeoSeries([s.geometry], crs=CRS_FT).to_crs(4326).iloc[0].x),
            q=shed(c, q), h=shed(c, h), hours=hrs, hours_kid=hrs_kid,
            cover_h=float(circ_h.intersection(covered).area / circ_h.area),
            cover_q=float(circ_q.intersection(covered).area / circ_q.area),
            sources=[names[x] for x in srcs],
            inters=[dict(title=r["title"], city=names[r["city"]], city_slug=r["city"], score=int(r["score"]),
                         eb=float(r["eb_per_yr"]), obs=int(r["obs"]), ksi=int(r["obs_ksi"]), ped_bike=int(r["ped_bike"]),
                         ft=float(r["ft"]), url=r["url"] or "", signal=bool(r["signalized"]))
                    for _, r in near.head(TOP_INTERS).iterrows()],
            n_inters=len(near),
        ))
    out.sort(key=lambda r: (-r["h"]["after_kid"], -r["q"]["after_kid"], -r["h"]["kid"], -r["h"]["n"], r["name"]))
    for i, r in enumerate(out):
        r["rank"] = 1 + sum(1 for x in out if x["h"]["after_kid"] > r["h"]["after_kid"])   # ties share a rank
    by_city: dict[str, list] = {}
    for r in out:
        by_city.setdefault(r["city"], []).append(r)
    for rows in by_city.values():
        for r in rows:
            r["city_rank"] = 1 + sum(1 for x in rows if x["h"]["after_kid"] > r["h"]["after_kid"])
            r["city_n"] = len(rows)
    end = c["d"].max()
    return dict(schools=out, by_city=by_city, names=names, period=f"Jan 2016 – {end:%b %Y}",
                start=str(START.date()), end=str(end.date()), n_crashes=len(c), n_cities=len(names),
                dropped_outside=DROPPED_OUTSIDE,
                years=round(((end - START).days + 1) / 365.25, 1))


# --------------------------------------------------------------------------- pages
def env() -> Environment:
    e = Environment(loader=FileSystemLoader([str(t) for t in TEMPLATES]), autoescape=select_autoescape(["html", "j2"]))
    e.filters["n"] = lambda x: f"{int(round(x)):,}"
    e.filters["r1"] = lambda x: f"{x:.1f}"
    e.filters["r2"] = lambda x: f"{x:.2f}"
    e.filters["ft"] = lambda x: f"{int(round(x / 10.0) * 10):,}"
    e.filters["pct"] = lambda x: f"{100 * x:.0f}%"
    return e


def build(out_dir: Path, scores: dict[str, pd.DataFrame] | None = None, city_urls: dict[str, str] | None = None) -> dict:
    data = compute(scores)
    e = env()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    city_urls = city_urls or {}
    N = len(data["schools"])
    common = dict(period=data["period"], N=N, n_cities=data["n_cities"], years_n=data["years"], base="/schools",
                  city_urls=city_urls, QMI=QMI, HMI=HMI)
    tpl = e.get_template("school.html.j2")
    for r in data["schools"]:
        p = out_dir / r["slug"]
        p.mkdir()
        (p / "index.html").write_text(tpl.render(**common, s=r, chart=svg_hours(r["hours"], r["hours_kid"])))
    cities = sorted(data["by_city"].items(), key=lambda kv: data["names"][kv[0]])
    with_any = sum(1 for r in data["schools"] if r["h"]["after_kid"] > 0)
    (out_dir / "index.html").write_text(e.get_template("index.html.j2").render(
        **common, top=data["schools"][:25], cities=[(s, data["names"][s], rows) for s, rows in cities],
        with_any=with_any, lead=data["schools"][0] if data["schools"] else None, n_crashes=data["n_crashes"]))
    slim = [{k: v for k, v in r.items() if k not in ("hours", "hours_kid")} for r in data["schools"]]
    rm.OUTPUTS.mkdir(exist_ok=True)
    (rm.OUTPUTS / "safe_routes.json").write_text(json.dumps(slim, indent=1, default=str))   # checks.py reads this
    summary = dict(schools=N, cities=data["n_cities"], period=data["period"], with_after_kid=with_any,
                   crashes_placed=data["n_crashes"], dropped_outside=data["dropped_outside"],
                   top10=[(r["name"], r["city_name"], r["h"]["after_kid"], r["q"]["after_kid"]) for r in data["schools"][:10]])
    return dict(summary, data=data)


def main() -> None:
    out = rm.OUTPUTS / "safe_routes"
    res = build(out)
    print(json.dumps({k: v for k, v in res.items() if k != "data"}, indent=1))


if __name__ == "__main__":
    main()
