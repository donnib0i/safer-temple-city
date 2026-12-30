"""Intersection Risk Score + one-page Safety Report, for any city in config/cities.

    .venv/bin/python src/risk_report.py --city temple-city                 # -> outputs/reports/temple-city/
    .venv/bin/python src/risk_report.py --city el-monte                    # any configured city (SGV: CCRS data)
    .venv/bin/python src/risk_report.py --city temple-city --out site/risk # what build_site.py does

Writes a static folder: index.html (ranked list, corridors, method) and one printable page per
intersection with at least one crash (<slug>/index.html), plus one per corridor (corridor/<slug>/).
No scripts, so the site's Content-Security-Policy needs nothing new.

Score = 0-100 percentile of the empirical Bayes expected injury crashes per year (src/risk_model.py),
fit on every year of data. Privacy: years and hours only, never dates or report numbers; people are
counted in groups (kids, 65+, walking, biking), never described one by one.

TODO(i18n): English only. The landing page and map are in 5 languages; translate site_src/risk/*.j2
the same way (one file per language) once the English copy is final.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

import risk_model as rm

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "site_src" / "risk"
SCHOOL_FT = 1320       # 1/4 mile, same as the school report
BUS_FT = 300
KID_MAX, SENIOR_MIN = 17, 65
AFTER_SCHOOL = {15, 16, 17}
DARK = {"C", "D", "E"}
TIME_BUCKETS = [("6–10 AM", range(6, 10)), ("10 AM–3 PM", range(10, 15)),
                ("3–7 PM", range(15, 19)), ("7 PM–6 AM", list(range(19, 24)) + list(range(0, 6)))]
CLASS_LABEL = {"primary": "a major arterial", "secondary": "a secondary arterial",
               "tertiary": "a collector street", "residential": "residential streets only"}
SUFFIX = {"AVE": "Ave", "BLVD": "Blvd", "DR": "Dr", "ST": "St", "RD": "Rd", "LN": "Ln", "WAY": "Way", "PL": "Pl",
          "CT": "Ct", "PKWY": "Pkwy", "HWY": "Hwy", "CIR": "Cir"}


def title_road(s: str) -> str:
    return " ".join(SUFFIX.get(w, w.capitalize() if not re.match(r"^\d", w) else w.lower()) for w in str(s).split())


def title_name(n: str) -> str:
    return " & ".join(title_road(p) for p in str(n).split(" & "))


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace("&", " and ")).strip("-")


FAR_FT = 1000


def end_labels(sc: pd.DataFrame) -> pd.Series:
    """Two streets that meet twice far apart are two corners with one name. Say which end each one is:
    'Arrow Hwy & Live Oak Ave (west end)'. Nearer pairs (offset side streets) keep the plain name."""
    out = sc["title"].copy()
    for _, g in sc.groupby("title"):
        if len(g) != 2:
            continue
        dx, dy = (float(g[c].iloc[1] - g[c].iloc[0]) for c in ("x_ft", "y_ft"))
        if math.hypot(dx, dy) < FAR_FT:
            continue
        a, b = ("west", "east") if abs(dx) >= abs(dy) else ("south", "north")
        first_is_a = (dx if abs(dx) >= abs(dy) else dy) > 0
        for i, end in zip(g.index, (a, b) if first_is_a else (b, a)):
            out[i] = f"{out[i]} ({end} end)"
    return out


def feet(lat1, lon1, lat2, lon2):
    """Haversine distance in feet (vectorized over the second point)."""
    r = 20_902_231.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def load_points(path: Path | None, kind: str) -> pd.DataFrame | None:
    if path is None or not path.exists():
        return None
    if path.suffix == ".parquet":
        d = pd.read_parquet(path)
    else:
        import geopandas as gpd
        g = gpd.read_file(path).to_crs(4326)
        g = g[g.geometry.notna()]
        pt = g.geometry.representative_point()
        d = pd.DataFrame(g.drop(columns="geometry")).assign(lat=pt.y.values, lon=pt.x.values)
    if kind == "schools":
        if "use_in_metrics" in d:
            d = d[d["use_in_metrics"].fillna(False).astype(bool)]
        if "possible_duplicate" in d:
            d = d[~d["possible_duplicate"].fillna(False).astype(bool)]
        d = d[d["name"].notna()]
        return d[["name", "lat", "lon"] + [c for c in ("x_ft", "y_ft") if c in d]].reset_index(drop=True)
    d = d.rename(columns={"stop_name": "name"})
    if "source" in d:                       # same rule as features.py: GTFS stops, one per physical pole
        d = d[d["source"] == "GTFS"]
    d["pole"] = d["stop_group"] if "stop_group" in d else d.index.astype(str)
    return d[["name", "routes", "pole", "lat", "lon"] + [c for c in ("x_ft", "y_ft") if c in d]].reset_index(drop=True)


def nearby(pts: pd.DataFrame | None, lat: float, lon: float, radius: float, xy=None) -> list[dict] | None:
    """Points within radius ft. Uses the pipeline's state-plane feet (EPSG:2229) when both sides have them,
    so counts match features.py exactly; otherwise haversine."""
    if pts is None:
        return None
    if xy is not None and "x_ft" in pts:
        dist = np.hypot(pts["x_ft"].to_numpy() - xy[0], pts["y_ft"].to_numpy() - xy[1])
    else:
        dist = feet(lat, lon, pts["lat"].to_numpy(), pts["lon"].to_numpy())
    m = dist <= radius
    out = pts[m].assign(ft=dist[m]).sort_values("ft")
    return [dict(r) for r in out.to_dict("records")]


def bus_summary(stops: list[dict] | None) -> dict | None:
    if stops is None:
        return None
    routes = sorted({r.strip() for s in stops for r in str(s.get("routes") or "").replace(";", ",").split(",")
                     if r.strip() and r.strip().lower() != "nan"}, key=lambda x: (len(x), x))
    return dict(n=len({s["pole"] for s in stops}), routes=routes)


def history(cr: pd.DataFrame, hv: pd.DataFrame, years: list[int]) -> dict:
    """Everything the report says about one place's crashes (cr) and the people hurt in them (hv)."""
    by_year = cr.groupby("year").size().reindex(years, fill_value=0).astype(int).tolist()
    hours = cr["hour"]
    timed = hours.notna()
    buckets = [(lab, int(hours.isin(list(rng)).sum())) for lab, rng in TIME_BUCKETS]
    wk = cr["is_weekday"].astype(bool)
    vru_role = hv["victim_role_desc"]
    hurt = dict(
        total=len(hv), ksi=int(hv["is_ksi"].sum()), killed=int(hv["is_killed"].sum()),
        walking=int((vru_role == "Pedestrian").sum()), biking=int((vru_role == "Bicyclist").sum()),
        kids=int((hv["victim_age"] <= KID_MAX).sum()), seniors=int((hv["victim_age"] >= SENIOR_MIN).sum()),
        kids_walk_bike=int(((hv["victim_age"] <= KID_MAX) & vru_role.isin(["Pedestrian", "Bicyclist"])).sum()),
        seniors_walk_bike=int(((hv["victim_age"] >= SENIOR_MIN) & vru_role.isin(["Pedestrian", "Bicyclist"])).sum()),
        walk_bike_ksi=int((vru_role.isin(["Pedestrian", "Bicyclist"]) & hv["is_ksi"]).sum()),
    )
    top = lambda col: [(k, int(v)) for k, v in cr[col].dropna().astype(str).value_counts().head(3).items()
                       if k not in ("-", "Not stated", "nan", "", "Unknown")]
    return dict(
        n=len(cr), ksi=int(cr["is_ksi"].sum()), killed=int(cr["number_killed"].sum()),
        ped=int(cr["is_pedestrian"].astype(bool).sum()), bike=int(cr["is_bicycle"].astype(bool).sum()),
        # one crash can hit a person walking AND one biking: count it once, so this is never more than n
        walk_bike=int((cr["is_pedestrian"].astype(bool) | cr["is_bicycle"].astype(bool)).sum()),
        moto=int(cr["is_motorcycle"].astype(bool).sum()),
        by_year=by_year, years=years, year_max=max(by_year) if by_year else 0,
        buckets=buckets, bucket_max=max([b for _, b in buckets] + [1]), untimed=int((~timed).sum()),
        after_school=int((wk & hours.isin(AFTER_SCHOOL)).sum()),
        dark=int(cr["LIGHTING"].astype(str).isin(DARK).sum()),
        factors=top("pcf_viol_category_desc"), types=top("type_of_collision_desc"), hurt=hurt,
    )


def driver_lines(r: pd.Series, coefs: dict[str, float]) -> list[str]:
    """Plain-English reasons the 'typical' part of the score is high or low."""
    cls = str(r["highest_class"])
    lines = [f"Busiest road here is {CLASS_LABEL.get(cls, cls)}"]
    lines.append("Traffic signal" if bool(r["signalized"]) else "No traffic signal")
    lines.append(f"{int(r['legs'])}-way intersection")
    if not math.isnan(float(r["max_lanes"])):
        lines.append(f"Up to {int(r['max_lanes'])} lanes on the widest street (OpenStreetMap)")
    cw = int(r["marked_crosswalks"] or 0)
    lines.append(f"{cw} marked crosswalk{'s' if cw != 1 else ''} mapped" if cw else "No marked crosswalks mapped")
    return lines


def svg_years(by_year: list[int], years: list[int], partial: bool) -> str:
    """Tiny bar chart, no script. Partial last year is hatched."""
    w, h, top = 22, 48, 12
    mx = max(by_year + [1])
    W = len(years) * w
    out = [f'<svg class="yrs" viewBox="0 0 {W} {h + top + 14}" role="img" aria-label="Injury crashes by year">',
           '<defs><pattern id="hatch" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
           '<rect width="4" height="4" fill="#d6d8d2"/><rect width="1.6" height="4" fill="#2b2e33" opacity=".5"/></pattern></defs>']
    for i, (y, v) in enumerate(zip(years, by_year)):
        bh = round(v / mx * h)
        x = i * w + 3
        last = partial and i == len(years) - 1
        if v:
            out.append(f'<rect x="{x}" y="{top + h - bh}" width="{w - 6}" height="{bh}" rx="2" '
                       f'fill="{"url(#hatch)" if last else "#2b2e33"}"><title>{y}: {v}</title></rect>')
            out.append(f'<text x="{i * w + w / 2}" y="{top + h - bh - 3}" class="v">{v}</text>')
        out.append(f'<text x="{i * w + w / 2}" y="{top + h + 12}" class="y">’{str(y)[2:]}{"*" if last else ""}</text>')
    out.append(f'<line x1="0" x2="{W}" y1="{top + h + .5}" y2="{top + h + .5}" stroke="#c4c6bf"/></svg>')
    return "".join(out)


def build(slug: str, out_dir: Path, base_url: str = "", validation: dict | None = None,
          max_pages: int | None = None, max_corridors: int | None = None, keep_table: bool = False,
          unsure: dict | None = None) -> dict:
    """max_pages / max_corridors: only the top N get their own page (the SGV hub ships top 50 per city
    so the static deploy stays small); the index still lists every intersection, unlinked past N.
    keep_table: return the scored table (for the Safe Routes pages) under "table"."""
    city = rm.load_city(slug)
    sc, f, info = rm.full_scores(city)
    fr = rm.load_frames(city)
    crashes, victims = fr["crashes"], fr["victims"]
    hv_all = victims[victims["is_injured"] | victims["is_killed"]]
    schools = load_points(city.schools, "schools")
    stops = load_points(city.bus_stops, "bus")
    d = pd.to_datetime(crashes["collision_date"])
    years = list(range(int(d.dt.year.min()), int(d.dt.year.max()) + 1))
    partial = d.max() < pd.Timestamp(f"{years[-1]}-12-01")
    period = f"{d.min():%b %Y} – {d.max():%b %Y}"
    N = len(sc)
    coefs = dict(info["coefs"])

    sc = sc.sort_values("rank").reset_index(drop=True)
    sc["title"] = sc["name"].map(title_name)
    used: set[str] = set()
    slugs = []
    for t, iid in zip(sc["title"], sc["intersection_id"]):
        s = slugify(t) or slugify(str(iid))
        if s in used:
            s = f"{s}-{slugify(str(iid))}"
        used.add(s)
        slugs.append(s)
    sc["slug"] = slugs
    if city.merge_split:               # after the slugs, so page addresses already shared keep working
        sc["title"] = end_labels(sc)
    sc["has_page"] = (sc["obs"] > 0) & ((sc["rank"] <= max_pages) if max_pages is not None else True)
    sc["ped_bike"] = 0

    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html", "j2"]))
    env.filters["n"] = lambda x: f"{int(round(x)):,}"
    env.filters["r1"] = lambda x: f"{x:.1f}"
    env.filters["r2"] = lambda x: f"{x:.2f}"
    env.filters["ft"] = lambda x: f"{int(round(x / 10.0) * 10):,}"
    tpl_report, tpl_index = env.get_template("report.html.j2"), env.get_template("index.html.j2")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    common = dict(city=city, period=period, years_n=info["years"], N=N, base=base_url,
                  validation=validation, partial=partial, last_year=years[-1], unsure=unsure)

    exploded = sc.explode("street_names")
    # corridor = a street with 4+ intersections whose every intersection involves a collector or bigger road
    # (a residential street's corners are residential-only somewhere, so it drops out)
    cr_ = exploded.groupby("street_names")["class_rank"].agg(["size", "min"])
    cor_streets = set(cr_[(cr_["size"] >= 4) & (cr_["min"] >= 5)].index)
    if max_corridors is not None:      # keep the N corridors with the most expected crashes (same order as below)
        eb_by = exploded[exploded["street_names"].isin(cor_streets)].groupby("street_names")["eb_per_yr"].sum()
        cor_streets = set(eb_by.sort_values(ascending=False).index[:max_corridors])

    rows = []
    for _, r in sc.iterrows():
        cr = crashes[crashes["intersection_id"] == r["intersection_id"]]
        hv = hv_all[hv_all["CASE_ID"].isin(cr["CASE_ID"])]
        h = history(cr, hv, years)
        sc.loc[sc["intersection_id"] == r["intersection_id"], "ped_bike"] = h["walk_bike"]
        row = dict(r)
        row["h"] = h
        rows.append(row)
        if not r["has_page"]:
            continue
        xy = (r["x_ft"], r["y_ft"]) if "x_ft" in r and pd.notna(r["x_ft"]) else None
        sch = nearby(schools, r["lat"], r["lon"], SCHOOL_FT, xy)
        bus = bus_summary(nearby(stops, r["lat"], r["lon"], BUS_FT, xy))
        if bus is not None:
            bus["qmi"] = len({s["pole"] for s in nearby(stops, r["lat"], r["lon"], SCHOOL_FT, xy)})
        ratio = r["eb_per_yr"] / r["spf_per_yr"] if r["spf_per_yr"] > 0 else float("nan")
        page = tpl_report.render(**dict(common, base=".." if base_url == "." else base_url), r=row, h=h, schools=sch, bus=bus, ratio=ratio,
                                 drivers=driver_lines(r, coefs), chart=svg_years(h["by_year"], years, partial),
                                 pct_above=int((sc["eb_per_yr"] < r["eb_per_yr"]).sum() * 100 // max(N - 1, 1)),
                                 corridors=[(title_road(st), slugify(title_road(st))) for st in sorted(r["street_names"])
                                            if st in cor_streets])
        p = out_dir / r["slug"]
        p.mkdir()
        (p / "index.html").write_text(page)

    # corridors
    cors = []
    exploded = sc.explode("street_names")      # re-explode: has_page / slug / title are set now
    for street, g in exploded[exploded["street_names"].isin(cor_streets)].groupby("street_names"):
        ids = set(g["intersection_id"])
        cr = crashes[crashes["intersection_id"].isin(ids)]
        hv = hv_all[hv_all["CASE_ID"].isin(cr["CASE_ID"])]
        h = history(cr, hv, years)
        inter = g.sort_values("rank")[["title", "slug", "score", "obs", "obs_ksi", "eb_per_yr", "has_page"]].to_dict("records")
        cors.append(dict(name=title_road(street), slug=slugify(title_road(street)), h=h, inters=inter,
                         eb=float(g["eb_per_yr"].sum()), spf=float(g["spf_per_yr"].sum()), n_inters=len(g)))
    cors.sort(key=lambda c: -c["eb"])
    for c in cors:
        p = out_dir / "corridor" / c["slug"]
        p.mkdir(parents=True)
        (p / "index.html").write_text(tpl_report.render(**dict(common, base="../.." if base_url == "." else base_url), corridor=c, h=c["h"],
                                                        chart=svg_years(c["h"]["by_year"], years, partial)))

    top_rows = [x for x in rows if x["obs"] > 0]
    (out_dir / "index.html").write_text(tpl_index.render(**common, rows=rows, top=top_rows[:25],
                                                         rest=top_rows[25:], corridors=cors,
                                                         zero=sum(1 for x in rows if not x["obs"] > 0),
                                                         paged=int(sc["has_page"].sum())))
    summary = dict(city=city.name, intersections=N, pages=int(sc["has_page"].sum()), corridors=len(cors),
                   with_crash=int((sc["obs"] > 0).sum()),
                   top5=[(x["title"], int(x["score"]), round(float(x["eb_per_yr"]), 2)) for x in rows[:5]])
    if not out_dir.resolve().is_relative_to(ROOT / "site"):
        (out_dir.parent / f"{out_dir.name}.summary.json").write_text(json.dumps(summary, indent=1))
    if keep_table:
        summary["table"] = sc.assign(url=np.where(sc["has_page"], base_url + "/" + sc["slug"] + "/", ""))
    return summary


def load_validation(slug: str = "temple-city") -> dict | None:
    """Headline proof numbers for the footer, read from the validation outputs (never typed).
    Temple City also gets the cross-city win count; any other city gets its own out-of-time test."""
    one = rm.OUTPUTS / "model_validation.json"
    many = rm.OUTPUTS / "model_validation_all_cities.json"
    if slug != "temple-city":
        if not many.exists():
            return None
        r = next((x for x in json.loads(many.read_text()) if x["slug"] == slug), None)
        return None if r is None else dict(
            auc=r["models"][rm.SCORE]["auc"], auc_naive=r["models"]["Naive: past crash count"]["auc"],
            train=r["train"], test=r["test"], test_ksi=r["test_ksi"])
    if not one.exists():
        return None
    tc = json.loads(one.read_text())[0]
    v = dict(auc=tc["models"][rm.SCORE]["auc"], auc_naive=tc["models"]["Naive: past crash count"]["auc"],
             train=tc["train"], test=tc["test"], test_ksi=tc["test_ksi"])
    if many.exists():
        res = [r for r in json.loads(many.read_text()) if r["slug"] != "temple-city-ccrs"]
        wins = sum(r["models"][rm.SCORE]["auc"] > r["models"]["Naive: past crash count"]["auc"] for r in res)
        v.update(cities=len(res), wins=wins)
    return v


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", default="temple-city")
    ap.add_argument("--out", default=None)
    ap.add_argument("--base", default=".", help="URL prefix the pages live under, e.g. /risk")
    ap.add_argument("--all", action="store_true", help="every city in config/cities -> outputs/reports/<slug>/")
    a = ap.parse_args()
    for slug in (rm.all_slugs() if a.all else [a.city]):
        out = Path(a.out) if (a.out and not a.all) else rm.OUTPUTS / "reports" / slug
        s = build(slug, out, a.base, load_validation(slug))
        print(json.dumps(s) if a.all else json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
