"""Data file for one city's interactive crash map (Safer SGV redesign).

    .venv/Scripts/python src/city_map_data.py --city el-monte --out mockups/el-monte.js

Reuses the Temple City map's own payload (build_map.crash_payload), so severity, flags, wording and the
privacy rule are the same on both sites: month + hour only, never an exact date or a report number.
Every figure on the page is computed here, from the same frames the dots come from, so they can't disagree.
"""
from __future__ import annotations

import argparse
import html
import json
import re
from collections import Counter
from pathlib import Path

import geopandas as gpd
import pandas as pd
from shapely.ops import linemerge, unary_union

import audience
import build_map as bm
import risk_model as rm
import risk_report as rr
from public_place import clean

ROOT = Path(__file__).resolve().parents[1]
MAJOR = {"primary", "secondary", "tertiary"}
FT = 2229  # state-plane feet


def who_involved(p: pd.DataFrame) -> pd.Series:
    """CASE_ID -> 'a person walking + 1 driver', from the police report's party list. No ages, no fault."""
    kind = p["party_type_desc"].fillna("Other").astype(str)
    rider = p["STWD_VEHICLE_TYPE"].isin(["Motorcycle", "MotorDrivenCycleScooter15HpOrLess"])
    kind = kind.where(~((kind == "Driver") & rider), "Motorcyclist")
    names = [("Pedestrian", "person walking", "people walking"), ("Bicyclist", "person biking", "people biking"),
             ("Motorcyclist", "motorcycle rider", "motorcycle riders"), ("Driver", "driver", "drivers"),
             ("Parked vehicle", "parked vehicle", "parked vehicles"), ("Other", "other party", "other parties")]

    def line(ks) -> str:
        n = Counter(ks)
        return ", ".join(f"{n[k]} {one if n[k] == 1 else many}" for k, one, many in names if n[k])
    return kind.groupby(p["CASE_ID"]).agg(line)


def lines(g: gpd.GeoDataFrame, tol_ft: float) -> list:
    """Merged, simplified polylines as flat [lon, lat, lon, lat, ...] lists."""
    if g.empty:
        return []
    m = unary_union(g.to_crs(FT).geometry.values)
    m = linemerge(m) if m.geom_type != "LineString" else m
    parts = [m] if m.geom_type == "LineString" else list(m.geoms)
    s = gpd.GeoSeries([x.simplify(tol_ft) for x in parts], crs=FT).to_crs(4326)
    return [[round(v, 5) for xy in x.coords for v in xy] for x in s]


def build(slug: str) -> dict:
    city = rm.load_city(slug)
    proc = Path(city.processed)
    c = pd.read_parquet(proc / "crashes.parquet")
    v = pd.read_parquet(proc / "victims.parquet")
    p = pd.read_parquet(proc / "parties.parquet")
    st = gpd.read_file(proc / "streets.geojson")
    bnd = gpd.read_file(proc / f"{slug.replace('-', '_')}_boundary.geojson")

    # same filter + order crash_payload uses, so its rows line up with the extra columns below
    plot = c[c["lat"].notna() & ~c["coord_outlier"]].copy()
    sev = {s[0]: i for i, s in enumerate(bm.SEVERITY)}
    plot["sev"] = plot["collision_severity_desc"].map(sev)
    plot = plot.sort_values(["sev", "collision_datetime"], ascending=[False, True])
    pay = bm.crash_payload(c, v)
    assert len(pay["rows"]) == len(plot)
    who = who_involved(p).reindex(plot["CASE_ID"]).fillna("not recorded").tolist()
    dark = plot["LIGHTING"].astype(str).isin(audience.DARK_LIGHTING).tolist()
    whos, locs = sorted(set(who)), sorted({r[7] for r in pay["rows"]})
    wi, li = {k: i for i, k in enumerate(whos)}, {k: i for i, k in enumerate(locs)}
    rows = []
    for r, w, dk, (_, src) in zip(pay["rows"], who, dark, plot.iterrows()):
        assert r[0] == round(float(src["lat"]), 6) and r[2] == src["sev"]
        # lat, lon, severity, flags (+64 = after dark), when, place, killed, injured, who, year
        rows.append([r[0], r[1], r[2], r[3] + 64 * int(dk), r[4], li[r[7]], r[8], r[9], wi[w], int(src["year"])])

    hv = v[v["is_injured"] | v["is_killed"]]
    wb = hv[hv["victim_role_desc"].isin(["Pedestrian", "Bicyclist"])]
    is_dark = c["LIGHTING"].astype(str).isin(audience.DARK_LIGHTING)
    years = list(range(int(c["year"].min()), int(c["year"].max()) + 1))
    figures = dict(
        crashes=len(c), mapped=len(plot), unmapped=len(c) - len(plot),
        killed=int(hv["is_killed"].sum()), serious=int(hv["is_serious_injury"].sum()), ksi=int(hv["is_ksi"].sum()),
        hurt=len(hv), wb_ksi=int(wb["is_ksi"].sum()), wb_hurt=len(wb),
        ksi_crashes=int(c["is_ksi"].sum()), dark=int(is_dark.sum()), dark_ksi=int((is_dark & c["is_ksi"]).sum()),
        after=int(audience.after_school_mask(c).sum()), ped=int(c["is_pedestrian"].sum()), bike=int(c["is_bicycle"].sum()),
        kids_hurt=int((hv["victim_age"] <= audience.KID_MAX_AGE).sum()),
        seniors_hurt=int((hv["victim_age"] >= audience.SENIOR_MIN_AGE).sum()),
        by_year=c.groupby("year").size().reindex(years, fill_value=0).astype(int).tolist(), years=years,
        by_hour=c["hour"].value_counts().reindex(range(24), fill_value=0).astype(int).tolist(),
        first=f"{c['collision_datetime'].min():%b %Y}", last=f"{c['collision_datetime'].max():%b %Y}",
    )
    assert figures["killed"] + figures["serious"] == figures["ksi"]

    named = st[st["name"].notna()]
    major = [dict(n=rr.title_road(nm), c=g["highway"].mode()[0], l=lines(g, 12))
             for nm, g in named[named["highway"].isin(MAJOR)].groupby("name")]
    b = bnd.to_crs(FT).simplify(20).to_crs(4326).union_all()
    polys = [b] if b.geom_type == "Polygon" else list(b.geoms)
    return dict(name=city.name, slug=slug, source=city.source, figures=figures, rows=rows, who=whos, places=locs,
                boundary=[[round(x, 5) for xy in q.exterior.coords for x in xy] for q in polys],
                major=major, minor=lines(st[~st["highway"].isin(MAJOR | {"motorway", "busway"})], 15),
                freeway=lines(st[st["highway"] == "motorway"], 15))


def ranked(s: str) -> dict:
    """The top 10 corners and every corridor, read off a city's ranked list page (risk_report.py)."""
    txt = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
    num = lambda x: int(x.replace(",", ""))
    corridors = [dict(name=html.unescape(n), slug=sl, corners=num(i), crashes=num(k), ksi=num(q)) for sl, n, i, k, q in re.findall(
        r'corridor/([a-z0-9-]+)/"><b>([^<]+)</b><span>([\d,]+) intersections · ([\d,]+) crashes · ([\d,]+) (?:that )?killed', s)]
    corners = []
    for tr in re.findall(r"<tr>(.*?)</tr>", s.split("<tbody>")[1].split("</tbody>")[0], flags=re.S)[:10]:
        t = [txt(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)]
        m = re.search(r'href="[^"]*/([a-z0-9-]+)/"', tr)
        corners.append(dict(name=t[1], slug=m.group(1) if m else None, score=num(t[0]), crashes=num(t[3]), ksi=num(t[4]), wb=num(t[5])))
    assert corridors and corners
    return dict(corridors=corridors, corners=corners)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", help="that city's index.html from risk_report.py: corners + corridors are read from it")
    a = ap.parse_args()
    d = clean(build(a.city))        # no house numbers
    if a.report:
        d.update(ranked(Path(a.report).read_text(encoding="utf-8")))
    out = Path(a.out)
    out.write_text("window.CITY=" + json.dumps(d, separators=(",", ":"), ensure_ascii=False) + ";\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in d["figures"].items() if not isinstance(v, list)}))
    print(f"{out}: {out.stat().st_size / 1e3:.0f} KB, {len(d['rows'])} dots, {len(d['major'])} major streets, {len(d['minor'])} minor lines")


if __name__ == "__main__":
    main()
